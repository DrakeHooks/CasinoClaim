import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from dashboard.update_api import REQUEST, STATUS, UpdateRequestError, queue_update, update_status

SPEC = importlib.util.spec_from_file_location("host_worker", Path(__file__).resolve().parents[1] / "ops/casinoclaim-updater.py")
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)
OLD = "sha256:" + "1" * 64
NEW = "sha256:" + "2" * 64
JOB = "a" * 32
REV = "4" * 40


class UpdateQueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def status(self, phase="idle", **kwargs):
        (self.root / STATUS).write_text(json.dumps({"phase": phase, "heartbeat": int(time.time()), **kwargs}))

    def test_no_host_worker_or_stale_heartbeat_cannot_write_a_job(self):
        with self.assertRaises(UpdateRequestError):
            queue_update(self.root, {"action": "check"})
        self.status(heartbeat=int(time.time())-200)
        self.assertEqual(update_status(self.root)["phase"], "offline")
        self.assertFalse((self.root / REQUEST).exists())

    def test_atomic_single_check_and_sanitized_api_response(self):
        self.status(current="testing 01234567", secret="never exposed")
        pending = queue_update(self.root, {"action": "check"})
        self.assertEqual(pending["phase"], "queued")
        self.assertNotIn("secret", update_status(self.root))
        self.assertEqual(json.loads((self.root / REQUEST).read_text())["job"], pending["job"])
        with self.assertRaises(UpdateRequestError):
            queue_update(self.root, {"action":"check"})

    def test_install_requires_the_exact_staged_local_image(self):
        self.status("ready", image=NEW, available="testing 44444444")
        for payload in ({"action":"install","image":OLD}, {"action":"install","image":"other/image:latest"},
                        {"action":"install","image":NEW,"command":"unsafe"}):
            with self.assertRaises(UpdateRequestError):
                queue_update(self.root, payload)
        self.assertEqual(queue_update(self.root, {"action":"install","image":NEW})["phase"], "queued")

    def test_refuses_symlink_status_and_never_overwrites_request(self):
        private = self.root / "private"
        private.write_text('{"secret":"not shared"}')
        (self.root / STATUS).symlink_to(private)
        self.assertFalse(update_status(self.root)["enabled"])
        (self.root / STATUS).unlink()
        self.status()
        (self.root / REQUEST).symlink_to(private)
        with self.assertRaises(UpdateRequestError):
            queue_update(self.root, {"action":"check"})
        self.assertEqual(private.read_text(), '{"secret":"not shared"}')


class UpdateWorkerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        fd = os.open(temp.name, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        self.agent = worker.Worker({"work":temp.name, "project":"casino", "chrome":"casino_chrome", "host":"example.invalid"}, fd)
        self.agent.docker = Mock()
        self.agent.bot = Mock(return_value={"Image": OLD, "Id":"b"*64})
        self.agent.active_version = Mock(return_value="testing 11111111")
        self.img = {"Id":NEW, "Config":{"Labels":{"org.opencontainers.image.source":worker.SOURCE,
                                                "org.opencontainers.image.revision":REV}}}

    def test_check_stages_only_the_fixed_release_and_does_not_restart_bot(self):
        with patch.object(worker, "inspect", return_value=self.img):
            self.agent.run("check", JOB)
        self.agent.docker.assert_called_once_with("pull", worker.IMAGE, timeout=210)
        self.assertEqual(self.agent.state["phase"], "ready")
        self.assertEqual(self.agent.staged, NEW)
        self.assertEqual(self.agent.state["available"], "testing 44444444")

    def test_wrong_source_and_unstaged_image_are_rejected(self):
        self.img["Config"]["Labels"]["org.opencontainers.image.source"] = "https://example.invalid/"
        with patch.object(worker,"inspect",return_value=self.img):
            self.agent.run("check", JOB)
            self.assertEqual(self.agent.state["phase"], "error")
            self.agent.docker.reset_mock()
            self.agent.run("install", JOB, NEW)
        self.agent.docker.assert_not_called()

    def stage(self):
        self.agent.staged = NEW
        self.agent.state["phase"] = "ready"
        self.agent.start_compose = Mock()
        self.agent.validate_compose = Mock()
        self.agent.quiet_watchtower = Mock(return_value="c"*64)
        self.agent.restart_watchtower = Mock()
        self.agent.rollback = Mock(return_value=True)
        self.agent.health = Mock(return_value=True)

    def test_install_backs_up_then_stops_only_original_bot_before_compose(self):
        self.stage()
        with patch.object(worker, "inspect",return_value=self.img), patch.object(worker,"deployment",return_value=self.agent.config),                 patch.object(worker,"bake_backup") as backup:
            def start():
                backup.assert_called_once_with(self.agent.fd)
                self.agent.docker.assert_any_call("stop", "-t", "15", "b"*64, timeout=40)
            self.agent.start_compose.side_effect = start
            self.agent.run("install", JOB, NEW)
        self.agent.docker.assert_any_call("image","tag",OLD,worker.ROLLBACK_IMAGE)
        self.agent.docker.assert_any_call("image","tag",NEW,worker.LOCAL_IMAGE)
        self.agent.rollback.assert_not_called()
        self.agent.restart_watchtower.assert_called_once_with("c"*64)
        self.assertEqual(self.agent.state["phase"], "installed")

    def test_failed_start_rolls_back_to_old_image_and_does_not_force_remove(self):
        self.stage()
        self.agent.health.return_value = False
        with patch.object(worker,"inspect",return_value=self.img), patch.object(worker,"deployment",return_value=self.agent.config),                 patch.object(worker,"bake_backup"):
            self.agent.run("install", JOB, NEW)
        self.agent.rollback.assert_called_once_with(OLD,"b"*64)
        self.assertEqual(self.agent.state["phase"], "rolled_back")
        self.assertTrue(all(call.args[0] != "rm" for call in self.agent.docker.call_args_list))

    def test_retryable_runtime_stop_failure_does_not_create_a_replacement(self):
        self.stage()
        def docker(*args, **kwargs):
            if args[0] == "stop":
                raise worker.UpdateError("shim-did-not-exit")
        self.agent.docker.side_effect = docker
        with patch.object(worker,"inspect",return_value=self.img), patch.object(worker,"deployment",return_value=self.agent.config),                 patch.object(worker,"bake_backup"):
            self.agent.run("install", JOB, NEW)
        self.agent.start_compose.assert_not_called()
        self.agent.rollback.assert_called_once_with(OLD,"b"*64)

    def test_compose_preserves_mounts_login_and_loopback_port(self):
        cfg = {"services": {"casino-bot": {
            "image": worker.LOCAL_IMAGE, "container_name": "casino-bot",
            "ports": [{"host_ip": "127.0.0.1", "published": "8787", "target": 8787}],
            "environment": {"DASHBOARD_ORIGIN": "https://example.invalid",
                            "DASHBOARD_STATE_PATH": "/config/dashboard-state.json",
                            "DASHBOARD_USERNAME": "drake", "DASHBOARD_PASSWORD": "same"},
            "labels": {"com.centurylinklabs.watchtower.enable": "false"},
            "volumes": [{"target": "/data/chrome", "source": "chrome"},
                        {"target": "/config", "source": str(self.root / "config")},
                        {"target": "/run/casinoclaim/secrets", "source": str(self.root / "dashboard-secrets")}],
        }}, "volumes": {"chrome": {"name": "casino_chrome"}}}
        self.agent.compose = Mock(side_effect=lambda *args: json.dumps(cfg))
        bot = {"Config": {"Env": ["DASHBOARD_USERNAME=drake","DASHBOARD_PASSWORD=same"]}}
        self.agent.validate_compose(bot)
        env = cfg["services"]["casino-bot"]["environment"]
        env["DASHBOARD_PASSWORD"] = "would-kick-user-out"
        with self.assertRaises(worker.UpdateError):
            self.agent.validate_compose(bot)
        env["DASHBOARD_PASSWORD"] = "same"
        cfg["services"]["casino-bot"]["ports"].append({"host_ip":"0.0.0.0","target":5900,"published":5900})
        with self.assertRaises(worker.UpdateError):
            self.agent.validate_compose(bot)

    def test_digest_pin_rejected_for_install_check_and_queued_install(self):
        labels = {"com.docker.compose.project.config_files":
                  "/srv/casino/docker-compose.yml,/srv/casino/docker-compose.pinned.yml"}
        for config in (
            {"Image": "docker.io/drakehooks/casinoclaim@" + OLD},
            {"Image": "drakehooks/casinoclaim:testing@" + OLD},
            {"Image": OLD},
            {"Image": worker.IMAGE, "Labels": labels},
        ):
            with self.subTest(config=config):
                bot = dict(self.agent.bot.return_value, Config=config)
                self.agent.bot.return_value = bot
                with self.assertRaisesRegex(worker.UpdateError, "^operator-pinned-image$"):
                    worker.deployment(bot)
                with patch.object(worker, "inspect") as inspect_image, patch.object(worker, "bake_backup") as backup:
                    self.agent.run("check", JOB)
                    self.assertEqual(self.agent.state["phase"], "error")
                    self.stage()  # Already staged before a host operator pinned the deployment.
                    self.agent.run("install", JOB, NEW)
                    self.assertEqual(self.agent.state["phase"], "error")
                    self.assertIsNone(self.agent.staged)
                    inspect_image.assert_not_called()
                    backup.assert_not_called()
                self.agent.start_compose.assert_not_called()
                self.agent.docker.assert_not_called()

    def test_digest_pin_appearing_during_check_is_not_staged(self):
        current = self.agent.bot.return_value
        self.agent.bot.side_effect = [current, dict(current, Config={"Image": worker.IMAGE + "@" + OLD})]
        with patch.object(worker, "inspect", return_value=self.img):
            self.agent.run("check", JOB)
        self.assertEqual(self.agent.state["phase"], "error")
        self.assertIsNone(self.agent.staged)

    def test_host_rejects_arbitrary_commands_and_old_requests(self):
        original = {"job":JOB,"action":"install","image":NEW,"created":90}
        self.assertTrue(worker.validate_request(original,100))
        self.assertFalse(worker.validate_request(original,300))
        self.assertFalse(worker.validate_request(dict(original, action="shell"),100))
        self.assertFalse(worker.validate_request(dict(original, command="untrusted"),100))
