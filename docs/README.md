# CasinoClaim repository guide

## Setup and operations

- [Quick start](../README.md#installation): install and open the private dashboard.
- [Discord setup](setup/discord.md): optional commands and notifications.
- [Dashboard deployment](../dashboard/DEPLOY.md): existing installs, remote access, and deployment options.
- [Teach Mode](teach-mode.md): train reward pages, replay examples, and review shadow repairs.
- [Host updater](dashboard-updater.md): optional Alpine updater setup.
- [Security](../SECURITY.md): credentials, release trust, and reporting.

Screenshots used by the documentation live in [images/](images/).

## Where things live

| Path | Purpose |
| --- | --- |
| [`main.py`](../main.py) | Bot startup, scheduling, and dashboard integration. |
| [`entrypoint.sh`](../entrypoint.sh), [`Dockerfile`](../Dockerfile), [`docker-compose.yml`](../docker-compose.yml) | Container startup, packaging, and runtime configuration. |
| Root `*API.py` and shared Python modules | Site integrations and their helpers. |
| [`dashboard/`](../dashboard/) | Private dashboard server and backend. UI files live in [`dashboard/static/`](../dashboard/static/). |
| [`assets/`](../assets/) | Runtime assets grouped by integration; some older templates are still root-relative. |
| [`ops/`](../ops/) | Host-side setup, backup, and update scripts. |
| [`tests/`](../tests/) | Automated tests and container smoke checks. |
| [`config/`](../config/) | Host-side mount point for persistent configuration. |

Deployment paths and runtime imports were not changed by the documentation reorganization.
