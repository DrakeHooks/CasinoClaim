#!/usr/bin/env python3
"""OpenRC host worker for one existing CasinoClaim testing deployment.

The web process can request a check or install of an already-staged image.
It cannot pass paths, Docker commands, image names, URLs, or environment.
"""
import argparse
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
import uuid

ROOT = Path("/etc/casinoclaim-updater")
SERVICE = Path("/etc/init.d/casinoclaim-updater")
IMAGE = "drakehooks/casinoclaim:testing"
LOCAL_IMAGE = "casinoclaim-updater-local:active"
ROLLBACK_IMAGE = "casinoclaim-updater-local:rollback"
SOURCE = "https://github.com/DrakeHooks/CasinoClaim"
REQUEST = ".casinoclaim-update-request.json"
STATUS = ".casinoclaim-update-status.json"
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}\Z")
JOB_ID = re.compile(r"[a-f0-9]{32}\Z")
PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
WORKER_SERVICE = """#!/sbin/openrc-run
description="CasinoClaim dashboard updater"
command="/usr/bin/python3"
command_args="/etc/casinoclaim-updater/worker.py --serve"
supervisor="supervise-daemon"
respawn_delay=3
depend() {
    need docker
}
"""
OVERRIDE = """services:
  casino-bot:
    image: casinoclaim-updater-local:active
    pull_policy: never
    labels:
      com.centurylinklabs.watchtower.enable: "false"
"""


class UpdateError(RuntimeError):
    pass


def command(argv, *, timeout=25, cwd=None):
    try:
        result = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise UpdateError("host-command-failed") from None
    if result.returncode:
        raise UpdateError("host-command-failed")
    return result.stdout


def inspect(kind, ref):
    result = json.loads(command(["docker", kind, "inspect", ref]))
    if not isinstance(result, list) or len(result) != 1:
        raise UpdateError("unexpected-docker-result")
    return result[0]


def valid_id(value):
    return isinstance(value, str) and IMAGE_ID.fullmatch(value) is not None


def version(img):
    labels = img.get("Config", {}).get("Labels") or {}
    revision = labels.get("org.opencontainers.image.revision", "")
    if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{40}", revision):
        return "testing " + revision[:8]
    id_ = img.get("Id")
    if not valid_id(id_):
        raise UpdateError("unexpected-docker-result")
    return "testing " + id_.split(":")[1][:8]


def file_flags(flags):
    return flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def read_small(fd, name):
    try:
        file = os.open(name, file_flags(os.O_RDONLY), dir_fd=fd)
        with os.fdopen(file, "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
                return None
            value = json.loads(f.read(4097))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def write_status(fd, data):
    temp = ".update-status-" + uuid.uuid4().hex
    try:
        file = os.open(temp, file_flags(os.O_WRONLY | os.O_CREAT | os.O_EXCL), 0o600, dir_fd=fd)
        with os.fdopen(file, "w") as f:
            json.dump({**data, "heartbeat": int(time.time())}, f, separators=(",", ":"))
        os.replace(temp, STATUS, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def validate_request(data, now):
    if not isinstance(data, dict) or set(data) != {"action", "job", "image", "created"}:
        return False
    return (isinstance(data["job"], str) and JOB_ID.fullmatch(data["job"]) is not None and
            type(data["created"]) is int and 0 <= now - data["created"] <= 120 and
            ((data["action"] == "check" and data["image"] is None) or
             (data["action"] == "install" and valid_id(data["image"]))))


def find_mount(container, dest):
    rows = [item for item in container.get("Mounts", []) if item.get("Destination") == dest]
    if len(rows) != 1:
        raise UpdateError("deployment-config-changed")
    return rows[0]


def reject_pinned_install(bot):
    config = bot.get("Config") or {}
    labels = config.get("Labels") or {}
    configured_image = config.get("Image") or ""
    configs = labels.get("com.docker.compose.project.config_files") or ""
    # Inspect the configured image reference, not Image (Docker reports an
    # immutable image ID there even for a floating-tag deployment).
    if "@" in configured_image or valid_id(configured_image) or any(
            Path(filename.strip()).name == "docker-compose.pinned.yml" for filename in configs.split(",")):
        raise UpdateError("operator-pinned-image")


def deployment(bot):
    reject_pinned_install(bot)
    labels = bot.get("Config", {}).get("Labels") or {}
    project = labels.get("com.docker.compose.project", "")
    directory = labels.get("com.docker.compose.project.working_dir", "")
    env = bot.get("Config", {}).get("Env") or []
    if not PROJECT.fullmatch(project) or not directory.startswith("/"):
        raise UpdateError("unsupported-compose-deployment")
    work = Path(directory).resolve(strict=True)
    if str(work) != directory or any(not (work / name).is_file() for name in ("docker-compose.yml", "docker-compose.dashboard.yml")):
        raise UpdateError("unsupported-compose-deployment")
    configs = labels.get("com.docker.compose.project.config_files", "").split(",")
    base = [str(work / "docker-compose.yml"), str(work / "docker-compose.dashboard.yml")]
    if configs not in (base, base + [str(ROOT / "image.yml")]):
        raise UpdateError("unsupported-compose-deployment")
    data = find_mount(bot, "/config")
    secrets = find_mount(bot, "/run/casinoclaim/secrets")
    chrome = find_mount(bot, "/data/chrome")
    if (data.get("Type"), secrets.get("Type"), chrome.get("Type")) != ("bind", "bind", "volume"):
        raise UpdateError("unsupported-compose-deployment")
    if Path(data["Source"]) != work / "config" or Path(secrets["Source"]) != work / "dashboard-secrets":
        raise UpdateError("unsupported-compose-deployment")

    settings = dict(item.split("=", 1) for item in env if "=" in item)
    origin = urllib.parse.urlsplit(settings.get("DASHBOARD_ORIGIN", ""))
    state = settings.get("DASHBOARD_STATE_PATH")
    if (origin.scheme != "https" or not origin.hostname or
            origin.netloc != origin.hostname or origin.path not in ("", "/") or
            origin.fragment or origin.query or state != "/config/dashboard-state.json" or
            not settings.get("DASHBOARD_PASSWORD")):
        raise UpdateError("unsupported-dashboard-settings")
    if not valid_id(bot.get("Image")):
        raise UpdateError("unexpected-docker-result")
    return {"project": project, "work": str(work), "host": origin.hostname, "chrome": chrome["Name"]}


def bake_backup(fd):
    name = time.strftime("%Y%m%d-%H%M%S-", time.gmtime()) + uuid.uuid4().hex[:6]
    target = ROOT / "backups" / name
    target.mkdir(mode=0o700, parents=True)
    for filename in ("dashboard-state.json", "config.toml"):
        try:
            file = os.open(filename, file_flags(os.O_RDONLY), dir_fd=fd)
        except FileNotFoundError:
            continue
        with os.fdopen(file, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 64 * 1024 * 1024:
                raise UpdateError("backup-failed")
            with (target / filename).open("xb") as out:
                shutil.copyfileobj(source, out)
    backups = sorted(x for x in target.parent.iterdir() if x.is_dir() and
                     re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{6}", x.name))
    for old in backups[:-7]:
        # In a root-owned directory with no container mount.
        shutil.rmtree(old)
    return target


class Worker:
    def __init__(self, config, fd):
        self.config, self.fd = config, fd
        self.staged = None
        self.last_publish = 0.0
        self.state = {"phase": "idle", "current": None, "available": None, "image": None, "job": None}

    def publish(self, **changes):
        self.state.update(changes)
        write_status(self.fd, self.state)
        self.last_publish = time.monotonic()

    def docker(self, *args, timeout=25):
        return command(["docker", *args], cwd=self.config["work"], timeout=timeout)

    def bot(self):
        return inspect("container", "casino-bot")

    def active_version(self, bot=None):
        return version(inspect("image", (bot or self.bot())["Image"]))

    def compose(self, *args, timeout=40):
        return self.docker("compose", "-p", self.config["project"], "-f", "docker-compose.yml", "-f",
                           "docker-compose.dashboard.yml", "-f", str(ROOT / "image.yml"), *args, timeout=timeout)

    def validate_compose(self, current):
        cfg = json.loads(self.compose("config", "--format", "json"))
        bot = cfg["services"]["casino-bot"]
        mounts = {row["target"]: row for row in bot.get("volumes", [])}
        ports = bot.get("ports", [])
        vol = cfg["volumes"][mounts["/data/chrome"]["source"]]
        env = bot.get("environment", {})
        old_env = dict(entry.split("=", 1) for entry in current.get("Config", {}).get("Env", []) if "=" in entry)
        origin = urllib.parse.urlsplit(env.get("DASHBOARD_ORIGIN") or "")
        if (bot.get("image") != LOCAL_IMAGE or bot.get("container_name") != "casino-bot" or
                vol.get("name") != self.config["chrome"] or
                origin.scheme != "https" or origin.hostname != self.config["host"] or
                env.get("DASHBOARD_STATE_PATH") != "/config/dashboard-state.json" or
                not env.get("DASHBOARD_PASSWORD") or
                env.get("DASHBOARD_PASSWORD") != old_env.get("DASHBOARD_PASSWORD") or
                (env.get("DASHBOARD_USERNAME") or "admin") != (old_env.get("DASHBOARD_USERNAME") or "admin") or
                str(bot.get("labels", {}).get("com.centurylinklabs.watchtower.enable")).lower() != "false" or
                mounts["/config"]["source"] != self.config["work"] + "/config" or
                mounts["/run/casinoclaim/secrets"]["source"] != self.config["work"] + "/dashboard-secrets" or
                len(ports) != 1 or ports[0].get("host_ip") != "127.0.0.1" or
                str(ports[0].get("published")) != "8787" or str(ports[0].get("target")) != "8787"):
            raise UpdateError("deployment-config-changed")

    def check(self, job):
        self.staged = None
        current = self.bot()
        reject_pinned_install(current)
        self.publish(phase="checking", available=None, image=None, job=job)
        self.docker("pull", IMAGE, timeout=210)
        img = inspect("image", IMAGE)
        labels = img.get("Config", {}).get("Labels") or {}
        if labels.get("org.opencontainers.image.source") != SOURCE or not valid_id(img.get("Id")):
            raise UpdateError("unrecognized-release")
        current = self.bot()
        reject_pinned_install(current)
        current_version = self.active_version(current)
        if current["Image"] == img["Id"]:
            self.publish(phase="current", current=current_version)
        else:
            self.staged = img["Id"]
            self.publish(phase="ready", current=current_version, available=version(img), image=self.staged)

    def health(self, image, *, attempts=45):
        for _ in range(attempts):
            conn = http.client.HTTPConnection("127.0.0.1", 8787, timeout=2)
            try:
                conn.request("GET", "/", headers={"Host": self.config["host"]})
                result = conn.getresponse()
                if result.status == 401 and 'Basic realm="CasinoClaim dashboard"' in (result.getheader("WWW-Authenticate") or ""):
                    current = self.bot()
                    if current["Image"] == image and current.get("State", {}).get("Running") is True:
                        return True
            except (OSError, http.client.HTTPException, UpdateError):
                pass
            finally:
                conn.close()
            time.sleep(1)
        return False

    def start_compose(self):
        self.compose("up", "-d", "--no-deps", "--pull", "never", "casino-bot", timeout=105)

    def restart_watchtower(self, watch_id):
        if watch_id:
            try:
                self.docker("start", watch_id, timeout=25)
            except UpdateError:
                print("[CasinoClaim updater] Watchtower did not restart; check it on the host.", file=sys.stderr)

    def quiet_watchtower(self):
        try:
            watch = inspect("container", "watchtower")
        except UpdateError:
            return None
        if watch.get("State", {}).get("Running") is not True:
            return None
        # No broad stop/prune commands. Refuse an unrelated container.
        img = watch.get("Config", {}).get("Image", "")
        id_ = watch.get("Id", "")
        if not re.fullmatch(r"[a-f0-9]{64}", id_) or not re.fullmatch(
                r"(?:nickfedor/watchtower|containrrr/watchtower)(?::[\w.-]+|@sha256:[a-f0-9]{64})?", img):
            raise UpdateError("unknown-watchtower")
        self.docker("stop", "-t", "8", id_, timeout=25)
        return id_

    def rollback(self, previous, old_container):
        try:
            bot = self.bot()
        except UpdateError:
            bot = {}
        if bot.get("Id") == old_container:
            self.docker("start", old_container, timeout=20)
        else:
            if bot.get("State", {}).get("Running"):
                self.docker("stop", "-t", "12", "casino-bot", timeout=30)
            self.docker("image", "tag", previous, LOCAL_IMAGE)
            self.start_compose()
        return self.health(previous, attempts=25)

    def install(self, job, target):
        if not self.staged or target != self.staged or self.state["phase"] != "ready":
            raise UpdateError("check-again")
        current = self.bot()
        if deployment(current) != self.config:
            raise UpdateError("deployment-config-changed")
        stage = inspect("image", target)
        if stage.get("Id") != target or not valid_id(target):
            raise UpdateError("check-again")
        previous, old_container = current["Image"], current["Id"]
        if previous == target:
            self.staged = None
            self.publish(phase="current", current=version(stage), available=None, image=None, job=job)
            return
        self.validate_compose(current)
        self.docker("image", "tag", previous, ROLLBACK_IMAGE)
        self.docker("image", "tag", target, LOCAL_IMAGE)
        bake_backup(self.fd)
        watch = self.quiet_watchtower()
        self.publish(phase="installing", available=version(stage), job=job)
        try:
            # Stop explicitly before Compose creates a replacement. A dead
            # shim is not permission to force-remove a running container.
            self.docker("stop", "-t", "15", old_container, timeout=40)
            self.start_compose()
            if not self.health(target):
                raise UpdateError("dashboard-not-healthy")
            self.publish(phase="installed", current=version(stage), available=None, image=None)
        except (UpdateError, OSError, ValueError, KeyError):
            try:
                recovered = self.rollback(previous, old_container)
            except (UpdateError, OSError, ValueError, KeyError):
                recovered = False
            if recovered:
                self.publish(phase="rolled_back", current=self.active_version(), available=None, image=None)
            else:
                self.publish(phase="recovery_needed", available=None, image=None)
        finally:
            self.staged = None
            self.restart_watchtower(watch)

    def run(self, action, job, image=None):
        try:
            if action == "check":
                self.check(job)
            elif action == "install":
                self.install(job, image)
        except (UpdateError, OSError, KeyError, ValueError) as exc:
            self.staged = None
            print("[CasinoClaim updater] " + (str(exc) if isinstance(exc, UpdateError) else type(exc).__name__), file=sys.stderr)
            self.publish(phase="error", job=job, available=None, image=None)

    def serve(self):
        try:
            self.publish(phase="idle", current=self.active_version())
        except UpdateError:
            self.publish(phase="error")
        while True:
            try:
                os.stat(REQUEST, dir_fd=self.fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                pending = read_small(self.fd, REQUEST)
                if pending and validate_request(pending, int(time.time())):
                    # The request stays in place until we publish the result.
                    self.run(pending["action"], pending["job"], pending["image"])
                try:
                    os.unlink(REQUEST, dir_fd=self.fd)
                except FileNotFoundError:
                    pass
            if time.monotonic() - self.last_publish >= 8:
                self.publish()
            time.sleep(1.5)


def write_private(path, text, mode=0o600):
    temporary = path.parent / (".update-init-" + uuid.uuid4().hex)
    with temporary.open("x", encoding="utf-8") as f:
        f.write(text)
    temporary.chmod(mode)
    os.replace(temporary, path)


def open_config_mount(config):
    fd = os.open(config["work"] + "/config", file_flags(os.O_RDONLY | os.O_DIRECTORY))
    if not stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise UpdateError("unsupported-compose-deployment")
    return fd


def run_service():
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = json.loads((ROOT / "deployment.json").read_text())
        with_fd = open_config_mount(config)
        try:
            Worker(config, with_fd).serve()
        finally:
            os.close(with_fd)


def install_service(bootstrap):
    if not Path("/sbin/openrc-run").exists():
        raise UpdateError("expected-Alpine-OpenRC")
    config = deployment(inspect("container", "casino-bot"))
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid != 0 or ROOT.stat().st_mode & 0o077:
        raise UpdateError("updater-directory-not-private")
    if SERVICE.exists():
        try:
            command(["rc-service", SERVICE.name, "stop"], timeout=30)
        except UpdateError:
            pass
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        write_private(ROOT / "worker.py", Path(__file__).read_text())
        write_private(ROOT / "image.yml", OVERRIDE)
        write_private(ROOT / "deployment.json", json.dumps(config))
        write_private(SERVICE, WORKER_SERVICE, 0o755)
        command(["rc-update", "add", SERVICE.name, "default"])
        phase = "idle"
        if bootstrap:
            fd = open_config_mount(config)
            try:
                worker = Worker(config, fd)
                worker.run("check", uuid.uuid4().hex)
                if worker.state["phase"] == "ready":
                    worker.run("install", uuid.uuid4().hex, worker.staged)
                phase = worker.state["phase"]
            finally:
                os.close(fd)
    command(["rc-service", SERVICE.name, "start"])
    if bootstrap and phase not in {"current", "installed"}:
        raise UpdateError("bootstrap-" + phase)
    print("Dashboard updater ready. Open CasinoClaim and look for Check for update.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--install", action="store_true")
    task.add_argument("--serve", action="store_true")
    parser.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run on the Alpine LXC host as root")
    os.umask(0o077)
    try:
        if args.install:
            install_service(args.bootstrap)
        else:
            run_service()
    except (OSError, ValueError, KeyError, UpdateError) as exc:
        print("[CasinoClaim updater] " + (str(exc) if isinstance(exc, UpdateError) else type(exc).__name__), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
