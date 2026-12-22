# Private CasinoClaim dashboard

The dashboard runs in the bot process and uses the same scheduler and TOML
file as the Discord commands. It is **off by default** and does not expose any
public endpoint by itself. Settings shows whether Discord is connected, disconnected,
or disabled, along with the update controls. For a fresh install, follow the [README quick start](../README.md#installation).

## Enable the dashboard on an existing install

These commands assume the host already runs CasinoClaim using its existing
repository checkout, .env, and docker-compose.yml. Keep the existing directory
and Compose project so the deployment uses the same configuration and Chrome
volume. Run the commands on the bot host, not on your laptop.

1. Update the checkout on your current branch (`main` for stable releases or `testing` for previews). Confirm you have Docker Compose 2.24.4+.
2. Create a private directory and copy your current environment file into it:

   ~~~sh
   umask 077
   install -d -m 700 dashboard-secrets
   test -f dashboard-secrets/.env || install -m 600 .env dashboard-secrets/.env
   ~~~

3. Edit dashboard-secrets/.env **on the host**, adding these settings without
   deleting the existing bot settings:

   ~~~dotenv
   DASHBOARD_USERNAME=admin
   DASHBOARD_PASSWORD=<a unique randomly generated password>
   DASHBOARD_NAME=Your name
   DASHBOARD_TIMEZONE=America/New_York
   DASHBOARD_ORIGIN=http://127.0.0.1:8787
   DASHBOARD_DISCORD_INVITE=<your bot invite or Discord server link>
   ~~~

   Choose a password of at least 20 characters (the server requires at least 16). For example, generate one locally
   with openssl rand -hex 24 and save it in your password manager. Do not send
   it in chat or commit .env. The Discord link is optional; once the bot connects, the dashboard can build
   a default invite link without requesting elevated permissions. Set your own
   Discord invite or server link here to override it. The dashboard does not ask
   for a bot token or administer Discord servers.

4. Validate the merged Compose files and apply the dashboard overlay to the
   existing service. This may replace the bot container, not its mounted data:

   ~~~sh
   docker compose -f docker-compose.yml -f docker-compose.dashboard.yml config --quiet
   docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --no-deps casino-bot
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8787/
   ~~~

   Once the bot has started, the last command should return 401 without
   credentials. The dashboard overlay removes the base Compose file’s VNC
   port. Use both Compose files for future bot updates if the dashboard is
   enabled.

## Run without Discord

Fresh installs with neither `DISCORD_TOKEN` nor `DISCORD_CHANNEL` use
dashboard-only mode. The [setup wizard](../ops/setup-dashboard.py) configures
the authenticated dashboard locally without Discord values. Existing installs
with both values continue using Discord unless you opt out.

To disable Discord on an existing dashboard installation, add
`CASINOCLAIM_DASHBOARD_ONLY=1` to the active `dashboard-secrets/.env` and
recreate only `casino-bot` with the same Compose files and project. Keep
`DASHBOARD_PASSWORD` and your exact `DASHBOARD_ORIGIN` configured. Leave the
Discord credentials in place if you may want them later. To restore Discord,
remove the override and recreate with both Discord values set.

The scheduler, dashboard controls, logs, and stored data remain available.
Discord commands and notifications are off, and verification workflows that
require Discord cannot be completed in this mode.

## Enable the live browser viewer

In the authenticated dashboard, choose **Edit layout → Widgets → Live
Browser → Apply selection → Save layout**. Saving enables the widget
immediately and updates the active environment file. No manual edit or
container restart is needed. Press **Start preview** to see the display.
The compact viewer stays inside the dashboard. Choose **Open full view** to
watch the same feed in a separate dashboard tab with more room. Both views
start paused and are read-only: they never send input to the browser.

Keep the dashboard private: anyone with dashboard access can start the
preview while enabled and may see unredacted account details. Use SSH
forwarding or a protected HTTPS route, not public HTTP. The browser does not
connect to port 5900. Frames are sampled only on request and are not written
to disk.

To make the inline preview larger, use **Edit layout**, drag the widget’s bottom-right
corner diagonally, then select **Save layout**. The size controls also work with
the keyboard. Both views fit the whole browser frame without cropping it.

To disable the preview for all dashboard viewers, remove **Live Browser**
from the widget list and **Save layout**. Pausing the preview stops it only
in your tab.

## Open the dashboard from another computer

From your own computer (replace `user@bot-host` with your SSH login):

```sh
ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 user@bot-host
```

Keep that session open and visit [http://127.0.0.1:8787](http://127.0.0.1:8787)
locally. Keep the dashboard and VNC ports off the public internet.

## Optional: use a domain with Cloudflare Access

1. Choose a hostname in a Cloudflare-managed domain that you control. Use
   your own hostname in place of `casinoclaim.example.com`. The SSH option
   above does not require Cloudflare.
2. **Before publishing the route**, create a Cloudflare Zero Trust **Access →
   Applications → Add an application → Self-hosted** app for
   casinoclaim.example.com. Add an **Allow** policy for your sign-in email
   only, with no bypass rule. Use your preferred identity provider or One-Time PIN.
3. In your tunnel's **Published application routes**, add
   casinoclaim.example.com to service **HTTP → 127.0.0.1:8787**.
   Enable **Protect with Access** for that route; select the Access application
   above. The tunnel daemon needs to run on the bot host for this loopback
   destination. If it runs in a separate container or LXC, localhost points to
   that container instead: use a private Docker network with the recognized
   service name, or run the daemon on the bot host. Do not expose 8787 publicly.
4. Change the authoritative dashboard-secrets/.env entry to
   DASHBOARD_ORIGIN=https://casinoclaim.example.com and rerun the Compose
   `up -d --no-deps casino-bot` command with both files. The exact origin is required for browser writes.
5. Check in a private browser window that Cloudflare blocks anonymous access,
   then check that your allowed sign-in reaches the dashboard's own password
   prompt. Keep both authentication layers on.

[Cloudflare's self-hosted application and token validation guide](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

## Data and controls

- **Credentials** are write-only in the dashboard. Managed site logins write
  only their catalogued keys to dashboard-secrets/.env, the overlay's
  authoritative .env. Each integration reads new values on its next run,
  with no restart. An existing signed-in browser session may still be reused;
  sign out of that session before switching accounts. No credentials are
  copied into dashboard-state.json or returned
  to the browser. Credentials for sites without a managed login can be stored for reference;
  the bot never submits them.
- **Settings** is where you edit the scheduler configuration. It writes
  existing settings to /config/config.toml. The bot reloads
  it from disk; it does not accept raw TOML or arbitrary environment variables
  through the browser. Enabling auto data clear can remove the bot's browser
  data; leave it off unless you mean to use that feature.
- **Start** starts or resumes scheduled jobs. **Pause** keeps their next run
  times and lets the current browser job finish. **Stop** stops scheduling.
  A Selenium job already in its worker can finish normally. If enabled,
  Discord stays online. These controls don't power off or restart the container.
  **Restart** uses the same bot restart as Discord's `!restart`; the
  dashboard briefly disconnects and the process supervisor brings the bot
  back. This does not check for a new image, pull one, or reboot the host.
- **Live logs** show recent bot events with timestamps and severity, on the
  private dashboard only. The feed shows selected scheduler, browser, and bot
  events, not raw console output or credentials. Edit the layout to move,
  resize, or pin the panel. Recent events clear when the bot restarts.
- **Countdowns** reflect confirmed timers the bot records. After a successful
  Yay Casino claim, a visible timer can update the dashboard without a second
  Discord message. The scheduler interval isn't used as a site's timer.
- **Balances** are checked on existing browser runs for all 38 catalog
  casinos with a schedule or command, including command-only sites. The
  bot keeps only a sign-in marker during the claim. After claim logic
  and status reporting finish, it returns from a recognized rewards
  view to the same-site lobby if needed. It stops on sign-in, security,
  or transaction screens rather than reusing a pre-claim balance.
  The first wallet pass is passive: it searches the signed-in document for labelled
  wallet rows and already loaded account readouts without clicking or
  navigating. When that confirms an account balance, it stops there; a
  separate redeemable amount is not inferred. On supported coin switches it
  can use a positively identified, populated account counter already in the
  page; hidden zeros are not assumed to be real. Only balance readings and
  scan status leave the browser, never raw page contents, scripts or storage.
  Any supported integration can retry in its known first-party lobby after
  reward processing. If the site provides one, the bot can also read a
  dedicated same-origin balance page or an explicitly identified wallet
  panel or currency display. It confirms repeated readings and uses visible
  currency labels, accessible names and local wallet rows rather than relying
  on generated CSS. Only recognized ordinary promotions can be closed;
  authentication, verification and payment prompts are left alone.
  Zula, Yay Casino, Sportzino, American Luck, Luck Party and Win Bonanza also
  recognize the paired GC/SC lobby switch and its selected-state indicator.
  The scanner waits for the selected SC amount to settle, then restores GC
  if it changed the selection.
  It does not log in separately, save HTML or screenshots for balance
  analysis, or try to read past security and checkout screens. If it
  cannot verify a balance, it keeps the last known value and logs the
  outcome. Tracker-only, legacy and custom sites without a supported
  browser run still use manual entries.
- **Fortune Wins** is normalized once: 100 native FC have $1 of eligible
  prize value (and are equivalent to 1 SC). An already-converted
  SC or USD balance is not divided again. The dashboard shows the
  dollar-equivalent number for Fortune Wins, not a paid-out amount. See the
  [Fortune Wins Sweeps Rules](https://fortunewins.com/sweeps-rules).
- **Fortune Wheelz** uses a separate accounting rule: 1 site FC contributes
  1 SC to the dashboard totals and charts. This is not a redemption valuation.
  Older values with an unknown source unit stay unchanged until replaced;
  they do not contribute to the totals. Movement starts from the first fresh
  account observation, without backfilling earlier history.
- The newest saved manual entry or verified automatic reading wins for each
  field independently. Editing account SC does not change redeemable SC.
  Missing automatic data leaves a previous value alone; a manual edit can
  explicitly clear a field. Manual and automatic readings determine current
  totals and the daily snapshot, not earnings. Redeemable SC is never
  inferred from the account balance. Existing overrides are kept as a manual
  reading until a new reading replaces that specific field.
- Site order, tracker entries, chart layouts, history, and timers persist in
  dashboard-state.json in the existing config mount. Back this up alongside
  TOML and protect the .env separately. Removing a tracker entry does not
  delete its .env credentials, disable its scheduled run, or shut down an
  account. Use Settings to change the bot's scheduled list.

**Observed balance change** shows day, trailing week, and trailing month views
from comparable automatic account-balance reads, grouped by the dashboard's
time zone. The first reading is a baseline, not a gain. Manual edits reset
that site's baseline, and days without comparable reads are not treated as
zero. The chart shows increases, decreases, and net change. Wallet movement
can reflect more than bonus claims; this is not cash earnings or profit, and
it is not backfilled from the older balance snapshots.

The **Redemptions** page is a manual USD ledger. Cleared redemptions and refunds
minus purchases and fees give the recorded net cash flow. Pending entries and
casino account balances are excluded. The dashboard never submits a purchase or
redemption. Keep the ledger in the same private backup as dashboard-state.json.

Use **Edit layout** on Dashboard or Redemptions to arrange its panels. On
Dashboard, the edit controls also include **Add chart**. Save the layout to
keep the chart's placement. Drag a panel by its handle or move it with the
up/down controls. Drag the bottom-right resize handle to change width and height
together; the widget snaps to the grid when you release it. On a single-column
phone layout, the handle changes height. The size controls are also keyboard
accessible. **Save layout** keeps each page's arrangement independently. Pinned charts stay put until unpinned. **Reset**
previews the defaults without changing site data or ledger entries.

For automatic image updates on either branch, follow the [Watchtower setup](../README.md#watchtower).
The optional [Alpine host updater](../docs/dashboard-updater.md) supports only `testing`.
Choose one updater per installation to avoid competing restarts.

### Optional widgets and refresh

On the Dashboard select **Edit layout → Widgets** to add Recent Claims,
System performance, Next recorded unlocks, Balance scan coverage, Social casino
news, or Public freebies. Existing layouts stay as saved. Changes are previews
until you save the layout; removing a widget doesn't delete its data. Pin a
widget to keep its position, then unpin before removing it.

Recent Claims shows the casino, time, and outcome: Claimed, Unavailable, or
Unverified. Live Logs shows the recorded outcome as well as operational events
like a check starting or finishing. A completed check by itself does not mean
the reward was collected. Results that weren't previously recorded cannot be
reconstructed from the live log.

System performance shows CPU, memory, I/O pressure and free space from sources
available to the bot. A container reading is scoped to the available cgroup;
a visible-kernel reading is not necessarily the Proxmox host. Storage reports
the filesystem that holds dashboard state, not ZFS pool health. Unsupported
readings stay blank. The widget only polls while it is added and the tab is
visible. Quiet refresh in Settings slows widget and log polling without
changing scheduled runs. It is not a substitute for host monitoring.

### Persistence and backups

**Settings → Data & backups** covers local persistence. The adjacent
**Security** section points to the [release trust guide](../SECURITY.md) for
optional image pinning and encrypted backups. Opening the page changes neither
the update policy nor your credential storage.

The Settings schedule editor accepts days, hours, or minutes. The scheduler
still stores the original `interval_minutes` values in TOML, so an existing
install doesn't need a configuration rewrite or profile migration.

Back up the bot's mounted config directory, including dashboard-state.json and
the scheduler TOML, to separate storage. Exclude the temporary Teach & Learn
`teach-screenshots/` directory from backup. Keep the runtime .env backup separate
and encrypted, and don't include it in support logs. Appearance and dashboard
behavior live in browser storage; saved widget layouts live in dashboard state.
Customize the dashboard from **Settings → Appearance**. Presets are a starting
point; you can tune colors, typography, and the way panels are spaced without
altering saved layouts or changing the dashboard for other browsers.

**Social casino news** and **Public freebies** are optional RSS panels.
Sources are curated public feeds. Readers only visit a publisher if they
click its article. The bot does not log in to check, buy, or claim offers
from either panel. A public post does not prove a reward is still available,
eligible for your account, or offered in your region.

**Rain on Glass Live** is an opt-in gray palette in Settings → Appearance.
The rain is rendered in the browser without downloaded imagery or a weather
connection. Pause the animation to keep the still droplets. The theme also
honors the device's Reduce Motion setting and stops animating in hidden tabs.
