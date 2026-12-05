# Dashboard updater for Alpine / OpenRC

The optional host helper supports an existing **testing** deployment using
`docker-compose.yml` and `docker-compose.dashboard.yml` in the same Compose
project. It is not a general Docker control panel. The web container never
mounts the Docker socket or gains host command execution. It can request only
a check or installation of the exact image the helper has already staged.

## Enable it once

1. On the **Alpine host running Docker** (LXC 104 for Drake), download
   `ops/casinoclaim-updater.py` from a reviewed CasinoClaim commit. Keep the
   helper on the host, not inside the `casino-bot` Docker container.
2. If needed, install Python with `apk add --no-cache python3`.
3. From that host, run `python3 /path/to/casinoclaim-updater.py --install --bootstrap`.
   It enrolls the existing Compose project and installs the current testing
   build, if needed. It does not modify Nginx, Cloudflare, the proxy, or Docker
   volumes. If it reports a bootstrap error, leave the existing containers
   alone and check `rc-service casinoclaim-updater status` first.

After bootstrap, refresh the Dashboard page. Choose **Check for update**.
The check downloads the image while the bot stays running. If there is a
new build, the same button becomes **Install testing <revision>**. A new build
requires a brief bot restart; the tab stays open and polls until the same
dashboard is available again. It uses the same origin, password, Compose
project, config, credentials, and browser volume.

## Operation and recovery

- Before installing, the helper backs up the dashboard JSON and TOML into
  `/etc/casinoclaim-updater/backups` on the LXC (keeps seven). This is not
  an off-host backup and does not copy the credentials file.
- It validates the expected Compose project, mounts, and loopback port,
  pins the staged image, stops the old bot cleanly, and attempts to recover
  the prior build if the authenticated dashboard health check fails.
  It never force-removes containers or removes volumes.
- After the first managed install, Watchtower is opted out for
  **casino-bot only**. It may continue updating other containers. During
  the first managed install the helper briefly stops and then restarts the
  recognized watchtower container, if it was running, to prevent a race.
  Use the dashboard button for future bot updates rather than a separate
  Compose command that omits the updater's image override.
- The local rollback image tag is `casinoclaim-updater-local:rollback`.
  If recovery fails, inspect Docker and the updater service on the host;
  do not force-remove the bot or its volumes.

The helper expects a public HTTPS dashboard origin and a loopback-only
Docker port on 8787. It makes no changes to other services' ingress.
