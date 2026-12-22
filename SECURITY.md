# CasinoClaim security and release trust

## What the bot can access

CasinoClaim runs a browser on your machine and signs in as you. The running bot can read the credentials, browser session cookies, and files you grant it. A malicious image gets the same access. Encrypting a backup protects the backup, **not** credentials or sessions from code running inside the bot. The project cannot promise that installing arbitrary future maintainer builds is safe.

The base Compose file follows a mutable image tag (`:main` for stable releases or `:testing` for previews). [Watchtower](README.md#watchtower) can update that image automatically. There is no independent release-signature verification in the current installer. An OCI source or revision label is metadata, not a signature.

## Recommended setup for secrets you care about

1. Start with isolated casino credentials, a dedicated Discord bot token and Chrome profile, and the minimum files and roles needed. Do not share your personal Chrome profile, password-manager data, unrelated host folders, or the Docker socket with CasinoClaim. Protect browser profile backups like credentials: active sessions can be usable without a password.
2. Keep the dashboard private. The dashboard Compose overlay replaces the base file's unauthenticated VNC port with a loopback-only dashboard port. Use the [private-access instructions](dashboard/DEPLOY.md) if you need remote access. If you keep base-only VNC, bind it to loopback and use an SSH tunnel or a private network; do not expose port 5900 publicly. Watchtower itself has a Docker socket mount; only run it if you accept that broad host authority.
3. Restrict the runtime `.env` and the dashboard secret directory to the host account that manages the deployment. On a typical single-owner Linux install, use file mode `0600` and directory mode `0700`. Confirm the current service owner before changing permissions. Keep secrets and Chrome data out of Git, build contexts, support screenshots, and logs. Do not paste full `docker inspect` or `docker compose config` output; they can contain environment values.

### Opt in to manually approved images

Use an independently approved image digest, not a mutable tag. Verify the artifact or build it yourself from a source revision you have reviewed. A digest copied from the same untrusted release page does not establish trust. See [Docker's digest pinning guidance](https://docs.docker.com/reference/cli/docker/image/pull/).

On an existing tracked installation, first stop its Watchtower service and disable the optional `casinoclaim-updater` host service using your service manager. Do this before recreating the bot so a queued update cannot race the transition. Keep the existing Compose project name, directory, mounts and options; append `docker-compose.pinned.yml` **last**. Example for an existing dashboard install, from its project directory:

```sh
export CASINOCLAIM_APPROVED_SHA256='<64 lowercase hex characters, without sha256:>'
printf '%s\n' "$CASINOCLAIM_APPROVED_SHA256" | grep -Eq '^[0-9a-f]{64}$' &&
  docker compose -f docker-compose.yml -f docker-compose.dashboard.yml \
    -f docker-compose.pinned.yml config --images
```

Check that the bot image shown is `docker.io/drakehooks/casinoclaim@sha256:<approved digest>` before proceeding. Skip `docker-compose.dashboard.yml` if your deployment never used it, and pass the same `-p` project name as before if you use one. When ready to recreate **only** the bot:

```sh
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml \
  -f docker-compose.pinned.yml up -d --no-deps casino-bot
docker inspect --format '{{.Config.Image}} {{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}' casino-bot
```

Verify the approved reference and the label `false`. For later upgrades or rollbacks, save the previous approved digest, back up the config and profile to private storage, then review and pin a different digest using the same process. Keep the override in every deployment command. This opt-in mode does not block an administrator or a different Docker-socket client from changing the container. It does not automatically apply security updates.

### Encrypt credential backups

On a separate trusted machine, generate a native recipient with [age](https://age-encryption.org/). Store the private identity separately from the bot and backups; copy only the public `age1…` recipient to the bot host. With `age` installed independently on the bot host, use the following helper. For a legacy base-only deployment, use `--source .env` instead.

```sh
python3 ops/backup-credentials.py --source dashboard-secrets/.env \
  --recipient "$AGE_PUBLIC_RECIPIENT" --output /your/private/backup/casinoclaim-2026-12-18.age
```

The helper streams the file directly to age, never creates a plaintext copy, and refuses to overwrite an existing backup. Verify that you can decrypt a copy on the trusted machine before relying on it: `age -d -i /path/to/identity.txt backup.age >/dev/null`. Restore only after reviewing the target and ownership; this helper never replaces your active credentials. Use host disk encryption for live data at rest. Compose secret files and disk encryption do not hide credentials from the bot after startup.

## Maintainer checklist

- Use passkeys or hardware-backed MFA on GitHub and the registry, with recovery codes stored separately. Use separate narrowly scoped publisher credentials, not a personal token with broad access.
- Apply branch and tag protection without unilateral bypass where possible. Require independent review for installer, updater, workflow and Docker changes. Confirm that protected releases and recovery controls work before imposing rules on contributors. See [GitHub's ruleset guidance](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
- Pinned Actions and a narrower build context reduce accidental exposure, but the base image and runtime dependencies still have their own supply chains. Review dependency changes, keep a tested known-good image, and scan before promotion.
- For a stronger future release process, sign reviewed image digests with a key or approval system outside the day-to-day publishing account and distribute the verification trust root separately. An attacker who controls both publishing and signing can still approve a malicious image. Do not advertise independent signature verification until the installer actually enforces it.
- If a bad image may have run, stop it, preserve relevant logs and digests, and rotate casino credentials and the Discord token from a clean device. Revoke existing sessions where possible. Rebuild or restore from reviewed sources and a clean profile; changing the tag alone is not remediation.
- Report a vulnerability privately through [GitHub Security](https://github.com/DrakeHooks/CasinoClaim/security) if private reporting is available. Do not include live credentials, browser databases, or session tokens in a public issue.
