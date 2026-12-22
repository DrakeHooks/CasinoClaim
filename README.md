# CasinoClaim

A self-hosted Discord bot and private web dashboard for checking and collecting supported social casino bonuses.

[Quick start](#installation) · [Watchtower](#watchtower) · [Supported casinos](#supported-casinos) · [Discord setup](docs/setup/discord.md) · [Deployment guide](dashboard/DEPLOY.md) · [Repository layout](docs/README.md)

## Private web dashboard

![CasinoClaim dashboard showing account and redeemable balances, scheduler controls, and upcoming unlocks](docs/images/dashboard-preview.webp)

*CasinoClaim running with sample data in the Ocean theme.*

- **Balances and unlocks:** See recorded account and redeemable SC separately. Edit balances manually, or let supported integrations record them. See the next 24 hours of observed unlocks.
- **Bot controls:** Start, pause, or stop scheduled checks, restart the bot, review recent logs, and edit its schedule from Settings. Discord commands still work.
- **Your workspace:** Move, resize, and pin panels, choose a theme, and log purchases and redemptions in a separate manual ledger. The dashboard does not submit transactions. In **Settings → Appearance → Typography**, set interface, balance, and timer fonts independently.

The dashboard is optional and designed for private access. [Teach & Learn](docs/teach-mode.md) is an optional widget for reviewing private screenshots, flagging screens with your own notes, tracking what reappears, and testing reward and popup rules.

<p>
<img src="https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54"/>
<img src="https://img.shields.io/badge/-selenium-%43B02A?style=for-the-badge&logo=selenium&logoColor=white"/>
<img src="https://img.shields.io/badge/-opencv-%235C3EE8?style=for-the-badge&logo=opencv&logoColor=white"/>
<img src="https://img.shields.io/badge/-pyautogui-%23FF6F00?style=for-the-badge&logo=python&logoColor=white"/>
<img src="https://img.shields.io/badge/-seleniumbase-%23323330?style=for-the-badge&logo=selenium&logoColor=white"/>
<img src="https://img.shields.io/badge/-requests-%232c2f33?style=for-the-badge&logo=&logoColor=white"/>
<img src="https://img.shields.io/badge/-discord.py-%232c2f33?style=for-the-badge&logo=discord&logoColor=white"/>
<img src="https://img.shields.io/badge/-docker-%232c2f33?style=for-the-badge&logo=docker&logoColor=white"/>

</p>


## Installation

**Security:** See the [release trust and credential guide](SECURITY.md) for private dashboard access, optional digest-pinned updates, and encrypted credential backups.

**New install:** Install Git and [Docker with Compose](https://docs.docker.com/compose/install/). The published container targets **Linux amd64**; the dashboard needs Compose **2.24.4+**. Use `main` for stable releases or `testing` for previews. Each branch’s Compose file follows the matching image tag. If you already run CasinoClaim, use the [existing-install guide](dashboard/DEPLOY.md#enable-the-dashboard-on-an-existing-install) instead of cloning a second copy.

### 1. Clone the project

On the computer that will host the bot:

```sh
git clone --branch testing https://github.com/DrakeHooks/CasinoClaim.git
cd CasinoClaim
```

### 2. Set up the private dashboard

If Python 3 is available on the host, run the local setup wizard. It asks for a dashboard password without displaying it, creates `dashboard-secrets/.env`, and never overwrites an existing environment file.

```sh
python3 ops/setup-dashboard.py
```

<details>
<summary>Set up manually instead</summary>

```sh
umask 077
mkdir -p dashboard-secrets
test -e dashboard-secrets/.env || cp .env.example dashboard-secrets/.env
```

Add the following to **`dashboard-secrets/.env`** on the host. Use a unique password of at least 16 characters (20+ recommended), and keep this file private.

```dotenv
DASHBOARD_USERNAME=admin
DASHBOARD_PASSWORD=
DASHBOARD_ORIGIN=http://127.0.0.1:8787
```

</details>

**Reel Zappy:** Save your email and password in the Reel Zappy row in the dashboard, or set `REELZAPPY=email:password` in the active `.env`. The 24-hour scheduler and `!reelzappy` (aliases `!realzappy`, `!rz`) use the same integration. The SC wallet is read from the signed-in lobby; a countdown is recorded only when labeled on the daily bonus card. If the site asks for human verification, the run stops without claiming.

**Discord is optional.** Leave both Discord fields unset for a dashboard-only install. For Discord commands and notifications, [create a Discord bot](docs/setup/discord.md) and add both `DISCORD_TOKEN` and `DISCORD_CHANNEL` to the same file. An existing install with both values keeps using Discord unless you explicitly opt out. To disable Discord without deleting its settings, set `CASINOCLAIM_DASHBOARD_ONLY=1` and recreate the bot with the same Compose files.

You can add supported casino credentials from the dashboard after signing in. Do not send the password, Discord token, or environment file in chat or commit them to Git.

### 3. Start the bot and open the dashboard

```sh
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --no-deps casino-bot
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787) **on the bot host** and sign in. This starts only the bot; it does not start Watchtower. On a fresh dashboard-only install, open **Settings → Schedule** and enable the sites you want to check. Existing schedules are not changed. The dashboard overlay binds the web UI to loopback and removes the base file’s VNC port. For a remote host, [use an SSH forward](dashboard/DEPLOY.md#open-the-dashboard-from-another-computer) rather than exposing either port.

<details>
<summary>Discord only, without the dashboard</summary>

Copy `.env.example` to `.env` in the project directory, and put your Discord and site settings in that file instead. Before starting the base Compose service, remove its `ports` entry if you do not need VNC. If you do need it, change the mapping to `127.0.0.1:5900:5900` and access it locally or through SSH. VNC is not authenticated by default.

```sh
docker compose up -d --no-deps casino-bot
```

</details>

<a id="watchtower"></a>

### 4. Enable automatic updates with Watchtower (optional)

The Compose file includes `nickfedor/watchtower:latest-dev`. The quick start runs only the bot. To add Watchtower, use the **same directory and Compose project** as your running bot. Compose downloads the image on first use.

**Before you enable it**, back up your configuration and credentials. Updates briefly restart the bot. The bundled service mounts the Docker socket, giving it broad control of the host. It checks **all running containers on this Docker host** with the Watchtower enable label every hour and cleans up old images after updates. Skip this step if another Watchtower instance or the Alpine host updater already manages CasinoClaim, or if you use [digest pinning](SECURITY.md).

**Dashboard installation**

```sh
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --no-deps watchtower
```

**Discord-only installation**

```sh
docker compose up -d --no-deps watchtower
```

**Verify the update channel and service**

```sh
docker inspect --format '{{.Config.Image}} {{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}' casino-bot
docker compose ps watchtower
docker compose logs --tail 50 watchtower
```

The first command should show `drakehooks/casinoclaim:main true` for stable releases or `drakehooks/casinoclaim:testing true` for previews. Check that Watchtower is running and its logs show no Docker connection or image pull errors. It follows the running container’s image tag. Update your Git checkout and apply Compose changes separately.

**Disable automatic updates** without stopping the bot. Run the second command only if you also want to remove the stopped Watchtower container.

```sh
docker compose stop watchtower
docker compose rm watchtower
```

For dashboard installs, include `-f docker-compose.yml -f docker-compose.dashboard.yml` after `docker compose` in the status, log, stop and removal commands above. To re-enable updates, repeat the appropriate start command.

## Usage 🎰🤖

Use **Dashboard** for scheduler controls and **Settings** to edit the active schedule. Dashboard-only mode keeps scheduled checks, dashboard logs, and recent results, but does not run Discord commands, send Discord alerts, or handle verification that requires Discord. If you enabled Discord, use `!help` for commands, `!start` / `!stop` for the scheduler, or a per-site command from the table below. Scheduled intervals vary by site and are not a promise of when the next reward becomes available.

## Config File

The standard Compose file already mounts `./config`. It holds scheduler settings in `config.toml` and, if enabled, dashboard state in `dashboard-state.json`. Back up that directory and keep a separate private backup of your active `.env` or `dashboard-secrets/.env`. Keep the same checkout and Compose project when updating so the bot also keeps its browser profile volume. See the [deployment guide](dashboard/DEPLOY.md) for remote access, backups, and optional updates.

<a id="supported-casinos-"></a>

## Supported Casinos

**Bot support:** **Auto** runs scheduled checks and also accepts the listed Discord command; the interval is the default check frequency, not the site's reset time. **Command only** runs on demand. ✓ means the bot can report the site's countdown when it can read it. The bot attempts the listed claim; it doesn't redeem prizes or collect separate promo links, welcome offers, or VIP perks.

Commands and aliases come from [`main.py`](main.py) and the [complete Discord alias list](docs/discord-aliases.md); a registered command is not proof of a live claim. Use `!aliases` in Discord, or `!aliases reelzappy` for one casino. The table displays selected single-token aliases; Discord reads the command name up to the first space, so use hyphens or underscores instead.

**Rankings (Dec 4, 2026 snapshot):** Within the main table, lower cash minimums come first, then community payout rank. **Peak #** ranks published recurring SC ceilings, not typical payouts. **Grail daily** is SweepsGrail’s freebie rating, not what the bot reliably collects. **Payout #** uses [community tiers](https://sweepsgrail.com/tiers) (S → C), then median speed, fewer slow reports, and larger samples. Instant = same hour; fast = same day; normal = 1–3 days. The number in parentheses is payout reports, not proof of reliability.

**Minimums** are **cash / gift card**. † means a [SweepsGrail](https://sweepsgrail.com/?deck=1) report. Where reports and rules differ, both are shown. — means unverified or not applicable. Check your account’s eligibility and playthrough rules. SC = sweepstakes coins or equivalent; GC = Gold Coins.

| Casino | Discord command / aliases | Claim mode | Timer | Recurring claim | Cash / gift min. | Grail daily | Payout rank · tier · median (n) |
| --- | --- | --- | :---: | --- | --- | :---: | --- |
| Crown Coins Casino | `!crowncoins`<br>`!crown`, `!ccc`, `!crown-coins` | Command only | ✓ | [Daily coin bonus](https://crowncoinscasino.com/blog/slot-lingo-demystified-lines-win-amounts-wintables-and-more/); check the account for the amount | [$50](https://sweepsgrail.com/casino/crowncoins)† / — | High | #1 · [S](https://sweepsgrail.com/casino/crowncoins) · normal (940) |
| SpinQuest | `!spinquest`<br>`!sq`, `!spin-quest`, `!spin_quest` | Auto · 2h | ✓ | [Daily free coins](https://spinquest.com/sweepstakes-rules); check the account for the amount | [$50](https://sweepsgrail.com/casino/spinquest)† / — | High | #2 · [A](https://sweepsgrail.com/casino/spinquest) · instant (356) |
| Modo | `!modo`<br>`!modous`, `!modo.us`, `!modocasino` | Command only | ✓ | [Published schedule: 0.30–0.50 SC on non-wheel days](https://blog.modo.us/blog/new-daily-bonus-rewards-are-here); day-seven wheel varies and isn't included in the rank | [$50 / $20](https://modo.us/promo-rules.pdf#page=6) | Low | #3 · [A](https://sweepsgrail.com/casino/modo) · fast (443) |
| Sportzino | `!sportzino`<br>`!sz`, `!sport-zino`, `!sport_zino` | Auto · 24h | — | **Peak #2** · [0.20–2 SC on a 7-day streak](https://sportzino.com/promotions/promo/daily-login-bonus) (~0.76 SC/day over the standard cycle; first streak starts at 1 SC) | [$50](https://sportzino.com/api/Document/ContentPage/sweeps-rules#page=7) / — | High | #5 · [A](https://sweepsgrail.com/casino/sportzino) · normal (302) |
| Zula Casino | `!zula`<br>`!zulacasino`<br>`!zula-casino`, `!zula_casino` | Auto · 24h | ✓ | **Peak #3** · [Up to 1 SC/day](https://www.zulacasino.com/), subject to [eligibility](https://www.zulacasino.com/api/Document/ContentPage/sweeps-rules.pdf#page=4) | [$50](https://www.zulacasino.com/api/Document/ContentPage/sweeps-rules.pdf#page=7) / — | High | #6 · [A](https://sweepsgrail.com/casino/zula) · normal (341) |
| Global Poker | `!globalpoker`<br>`!gp`<br>`!global-poker`, `!global_poker` | Auto · 2h | ✓ | [Daily SC for eligible verified accounts](https://media.globalpoker.com/vgwholdings89e8-vgw-prod-817c/media/261030-POL-POK-Sweeps-Rules-26-0.pdf#page=2); increases over seven consecutive claims, then resets | [$50 / $50](https://sweepsgrail.com/casino/globalpoker)† | Low | #13 · [B](https://sweepsgrail.com/casino/globalpoker) · normal (217) |
| Win Bonanza | `!winbonanza`<br>`!wb`, `!win-bonanza`<br>`!winbonanzacasino` | Auto · 24h | — | [Daily GC + SC](https://winbonanza.com/promotions/daily-login-bonus); check the account for the amount | [$50](https://winbonanza.com/blog/how-sweeps-coin-redemptions-work) / — | High | #14 · [B](https://sweepsgrail.com/casino/winbonanza) · normal (209) |
| American Luck | `!americanluck`<br>`!aluck`, `!a-luck`<br>`!a_luck` | Auto · 24h | — | [Progressive 24-hour login streak](https://americanluck.com/promotions/promo/login-bonus); missing a day resets it | [$50](https://sweepsgrail.com/casino/americanluck)† / — | High | #15 · [B](https://sweepsgrail.com/casino/americanluck) · normal (305) |
| Fortune Wins | `!fortunewins`<br>`!fw`, `!fc`<br>`!fortunecoins` | Auto · 24h | — | [Daily GC + FC](https://fortunewins.com/promotions/promo/daily-bonus); bigger on day 7; missing a day resets the streak | [$50 (5,000 FC)](https://fortunewins.com/sweeps-rules) / — | High | #18 · [B](https://sweepsgrail.com/casino/fortunecoins) · normal (268) |
| Luck Party | `!luckparty`<br>`!luckyparty`, `!lp`<br>`!luck-party`, `!lucky-party`<br>`!luckpartycasino`, `!luckypartycasino` | Auto · 24h | — | [Progressive daily GC + SC streak](https://luckparty.com/promotions/promo/daily-bonus); amount varies | [$100](https://sweepsgrail.com/casino/luckparty)† / —; [rules floor 50 SC](https://luckparty.com/api/Document/ContentPage/sweeps-rules.pdf#page=7) | High | #4 · [A](https://sweepsgrail.com/casino/luckparty) · normal (294) |
| Chumba Casino | `!chumba`<br>`!chumbacasino`, `!chumba-casino`, `!chumba_casino` | Command only | ✓ | [Daily bonus](https://www.chumbacasino.com/promotions); [streak chests](https://www.chumbacasino.com/promotions/chests) are separate | [$100 / $10](https://sweepsgrail.com/casino/chumba)† | Med | #7 · [A](https://sweepsgrail.com/casino/chumba) · normal (397) |
| RealPrize | `!realprize`<br>`!rp`<br>`!real-prize`, `!real_prize` | Auto · 24h | — | [Daily in-app prize every 24h](https://realprize.com/pages/ppr); excludes separate promo links | [$100 / $45](https://realprize.com/pages/ppr) | High | #10 · [A](https://sweepsgrail.com/casino/realprize) · normal (484) |
| Chanced | `!chanced`<br>`!chancedcasino`, `!chanced-casino`, `!chanced_casino` | Command only | ✓ | [Daily Boost every 24h](https://chanced.com/sweeps-rules/); **not** the old hourly bonus | [$100](https://chanced.com/sweeps-rules/) / — | Med | #11 · [B](https://sweepsgrail.com/casino/chanced) · fast (261) |
| Spree | `!spree`<br>`!spreecasino`, `!spree-casino`, `!spree_casino` | Auto · 2h | ✓ | [Daily login bonus](https://spree.com/casino); [loyalty wheel](https://support.spree.com/hc/en-us/articles/37658329115154-Understanding-Loyalty-Tiers) is separate | [$100 / $10](https://spree.com/sweepstakes) | Med | #12 · [B](https://sweepsgrail.com/casino/spree) · normal (313) |
| SpinPals | `!spinpals`<br>`!spals`, `!spin-pals`, `!spin_pals` | Command only | ✓ | [Daily login claim](https://assets.spinpals.com/production/assets/desktop/cms/sweepstake-rules-1749032322239.pdf#page=3); [separate promo wheel](https://sweepsgrail.com/casino-reviews/spinpals/) not counted | [$100](https://sweepsgrail.com/casino/spinpals)† / — | Med | #16 · [B](https://sweepsgrail.com/casino/spinpals) · normal (272) |
| Jolly Sweeps | `!jollysweeps`<br>`!jolly`, `!js`, `!jolly-sweeps` | Auto · 24h | — | Daily bonus; check the account for the amount | [$100 / $50](https://sweepsgrail.com/casino/jollysweeps)† | Low | #17 · [B](https://sweepsgrail.com/casino/jollysweeps) · normal (145) |
| Chip’n WIN | `!chipnwin`<br>`!cnw`, `!chip-n-win`, `!chip_n_win` | Auto · 24h | ✓ | [Daily GC, SC and Crystals](https://chipnwin.com/promotions); Monday streak unlocks day-six reward; separate Crystal Wheel excluded | [$100](https://chipnwin.com/sweepstakes-rules) / [$50](https://sweepsgrail.com/casino/chipnwin)†; rules list a $100 prize floor | Low | #19 · [B](https://sweepsgrail.com/casino/chipnwin) · normal (336) |
| Dara Casino | `!dara`<br>`!daracasino`, `!dara-casino`, `!dara_casino` | Auto · 24h | ✓ | [Free daily login reward](https://daracasino.com/blog/daily-login-bonus-rules-and-eligibility.html); timer and Special Coin wallet when visible. | [$100](https://sweepsgrail.com/casino/dara) / — | Low | #20 · [B](https://sweepsgrail.com/casino/dara) · normal (186) |
| Reel Zappy | `!reelzappy`<br>`!rz`, `!realzappy`, `!reel-zappy` | Auto · 24h | ✓ | [Progressive daily GC + SC streak](https://reelzappy.com/promotions/daily-login-bonus); amount varies | [$50](https://sweepsgrail.com/casino/reelzappy)† / —; [rules floor 50 SC](https://reelzappy.com/guide/how-to-redeem-sweeps-coins) | Low | #21 · [B](https://sweepsgrail.com/casino/reelzappy) · normal (182) |
| Gains | `!gains`<br>`!gainscasino`, `!gains-casino`, `!gains_casino` | Auto · 24h | — | **Peak #1** · [0.10–2.50 SC / 24h by VIP tier](https://gains.com/vip); Iron+ only; [daily-claim lifetime redemption cap $100](https://help.gains.com/en/articles/15384833-why-is-my-redemption-under-review) | [$100](https://help.gains.com/en/articles/15384834-redemption-limits) / — | — | — |
| JefeBet | `!jefebet`<br>`!jefe`, `!jb`<br>`!jefe-bet` | Auto · 2h | ✓ | Six-hour bonus; check the account for the amount | [$100](https://blog.jefebet.com/jefebet-promo-code/) / — | — | — |
| Jumbo88 | `!jumbo`<br>`!jumbo88`, `!jumbo-88`, `!jumbo_88` | Auto · 8h | ✓ | [Daily spin](https://jumbo88.com/faq); reward varies. Timer from the [Daily Rewards streak](https://jumbo88.com/challenges). | [$100](https://jumbo88.com/contact-us) / — | — | — |
| Rolling Riches | `!rollingriches`<br>`!rr`<br>`!rolling-riches`, `!rolling_riches` | Auto · 24h | — | Daily GC + SC; [some VIP ranks increase the login reward](https://rollingricheshelp.zendesk.com/hc/en-us/articles/40879434549261-Loyalty-VIP-Program), with no public SC schedule | [$100](https://rollingricheshelp.zendesk.com/hc/en-us/articles/35847450199821-How-do-I-submit-a-redemption-request) / — | — | — |
| Smiles Casino | `!smilescasino`<br>`!smiles`<br>`!smilecasino`, `!smiles-casino` | Command only | — | [Daily wheel](https://smilescasino.com/frequently-asked-questions); Smile Coins or GC vary by spin | [$100](https://smilescasino.com/coins-guide) / — | — | — |
| Wild World | `!wildworld`<br>`!ww`, `!wild-world`, `!wild_world` | Auto · 24h | — | **Peak #1** · [Up to 2.5 SC/day](https://wildworldcasino.com/sweepstakes-rules/); grows with daily logins | [$100 / $25](https://wildworldcasino.com/sweepstakes-rules/) | — | — |
| Zumo | `!zumo`<br>`!zumous`, `!zumo.us`, `!zumocasino` | Auto · 24h | — | [Daily bonus](https://zumo.us/); check the account for the amount | [$100](https://sweepsgrail.com/casino-reviews/zumo/)† / — | [Low†](https://sweepsgrail.com/casino-reviews/zumo/) | — |

### Caution, limited data, or legacy support

These are listed separately for a known access issue, a sourced advisory, missing payout data, or a command that is restricted, unwired, or not confirmed to work today. Missing data alone does not mean a casino is unsafe.

| Casino | Discord command / aliases | Claim mode | Timer | Recurring claim | Cash / gift min. | Grail daily | Payout rank · tier · median (n) |
| --- | --- | --- | :---: | --- | --- | :---: | --- |
| Yay Casino | `!yaycasino`<br>`!yay`<br>`!yc`, `!yay-casino` | Auto · 24h<br>Stops off-site; login rollback not live-verified | ✓ | [Daily reset; consecutive logins affect rewards](https://support.yaycasino.com/portal/en/kb/articles/yay-how-to-get-free-bonus-coins); amount not published | [$50](https://sweepsgrail.com/casino/yay)† / — | Med | #8 · [A](https://sweepsgrail.com/casino/yay) · normal (296) |
| Funrize | `!funrize`<br>`!fr`, `!fun-rize`, `!fun_rize` | Auto · 24h<br>Stops at site block or human check | ✓ | Daily bonus; check the account for the amount | — | — | — |
| Lone Star Casino | `!lonestar`<br>`!ls`, `!lone-star`, `!lone_star` | Auto · 24h<br>Site block observed; stops without claiming | — | [Daily reward every 24h](https://lonestarcasino.com/pages/ssr); [VIP boosts GC](https://blog.lonestarcasino.com/lonestar-vip-program-guide/); SC tier amounts not published | [$100 / $45](https://lonestarcasino.com/pages/ssr) | High | #9 · [A](https://sweepsgrail.com/casino/lonestar) · normal (509) |
| SweepJungle | `!sweepjungle`<br>`!sj`, `!sweep-jungle`, `!sweep_jungle` | Auto · 24h<br>[SweepsGrail advisory](https://sweepsgrail.com/casino-reviews/sweepjungle/) | — | [Daily GC + SC at all listed VIP tiers](https://sweepjungle.com/); [variable per SweepsGrail](https://sweepsgrail.com/casino-reviews/sweepjungle/) | [$100](https://sweepsgrail.com/casino-reviews/sweepjungle/)† / — | — | — |
| Cashoomo | `!cashoomo`<br>`!cashomo`, `!cash-oomo`, `!cash_oomo` | Auto · 12h | — | Daily reward; check the account for the amount | — | — | — |
| Fortune Wheelz | `!fortunewheelz`<br>`!fortune-wheelz`, `!fzw`<br>`!fortune_wheelz` | Auto · 2h | ✓ | Daily bonus; check the account for the amount | — | — | — |
| NoLimitCoins | `!nolimitcoins`<br>`!nlc`<br>`!nolimit`, `!no-limit` | Auto · 2h | ✓ | [Daily virtual coins](https://nolimitcoins.com/); no cash value assumed for this claim | — | — | — |
| Playtana | `!playtana`<br>`!pt`, `!play-tana`, `!play_tana` | Auto · 24h | — | [Daily rewards](https://playtana.com/); no fixed SC amount verified | — | — | — |
| Scarlet Sands | `!scarletsands`<br>`!scarlet`, `!scs`, `!scarlet-sands` | Auto · 24h | ✓ | [Daily Blaze seven-day track](https://scarletsands.com/page/daily-blaze/); GC varies, no fixed SC amount verified | — | — | — |
| Stormrush | `!stormrush`<br>`!sr`, `!storm-rush`, `!storm_rush` | Auto · 24h | ✓ | Daily Charger; check the account for the amount | — | — | — |
| Sweepico | `!sweepico`<br>`!sweep-ico`, `!sweep_ico`, `!sweepicocasino` | Auto · 24h | ✓ | [Daily rewards](https://sweepico.com/); check the account for the amount | — | — | — |
| Sweepshark | `!sweepshark`<br>`!sshark`, `!sweep-shark`, `!sweep_shark` | Auto · 24h | — | [Daily SC when eligible](https://sweepshark.com/page/play-through-policy); 24h from last claim | [25 SC prize floor](https://sweepshark.com/page/play-through-policy); no method-specific floor verified | — | — |
| TaoFortune | `!taofortune`<br>`!tao`, `!tf`, `!tao-fortune` | Auto · 24h | ✓ | Daily bonus; check the account for the amount | — | — | — |
| Stake.us | `!stake`<br>`!stakeus`, `!stake.us`, `!stake-us` | Command only; [site prohibits automated claims](https://stake.us/policies/terms) | ✓ | [Daily Stake Cash + GC](https://stake.us/policies/terms); check the account for the amount | [$50](https://sweepsgrail.com/casino/stake)† / —; $50 crypto† | High | [S](https://sweepsgrail.com/casino/stake) · instant (520) |
| Gleaming | — | No command or schedule | — | [Daily GC + SC](https://www.gleamingcasino.com/how/); [resets at 00:00 UTC](https://www.gleamingcasino.com/sr/) | [$100](https://gleamingcasino.com/tos.html) / — | — | — |
| DingDingDing | `!dingdingding`<br>`!ddd`, `!ding`, `!ding-ding-ding` | Legacy command; current claim flow unverified | — | — | — | — | — |
| LuckyLand Slots | `!luckyland`<br>`!ll`, `!lucky-land`, `!lucky_land` | Legacy login only; no claim | — | [U.S. operations ended](https://media.ark.org/ag/2026-11-04-VGW-Complaint.pdf#page=1) | — | — | — |


# DISCLAIMER
I am not responsible for any financial loss or gain incurred with the use of this tool. I have no relationship with any business or website. This tool is for educational purposes only and is provided as is with no warranty.


# Having an Issue?
For direct support, feature/casino requests, and community access, please sponsor me below and I will help you on Discord (exclusive to Sponsors and Contributors only).


[![Sponsor](https://img.shields.io/badge/sponsor-30363D?style=for-the-badge&logo=GitHub-Sponsors&logoColor=white)](https://github.com/sponsors/DrakeHooks)
[![ko-fi](https://img.shields.io/badge/Ko--fi-F16061?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/drakehooks)


# Acknowledgement
This program is heavily inspired by auto-rsa from Nelson Dane. Go check it out and give it a star here: https://github.com/NelsonDane/auto-rsa

# Support 🔮
Casino Claim is the only free and open source social casino claim bot.  
If you get value from this project and want to see it grow, consider sponsoring or donating via Ko-fi.  
A free way to support the project is by using these [**referrals**](https://drakehooks.github.io/referrals/).  

I will do my best to push updates quickly for changes in website structure as well as overall efficiency of the bot.  
If you identify a fix, feel free to submit a pull request and I will review it.


# Stars

  <a href="https://star-history.com/#DrakeHooks/CasinoClaim&Date">
    <img src="https://api.star-history.com/svg?repos=DrakeHooks/CasinoClaim&type=Date&theme=dark" alt="Star History Chart">
  </a>


# Problem Gambling 🎲
Gambling can become addictive. If you start feeling addicted, please seek help before it affects your life negatively. Always remember—you are not alone!

<a href="https://www.ncpgambling.org/help-treatment/"><img src="https://www.ncpgambling.org/wp-content/themes/magneti/assets/build/images/800gamb-logo-header.svg"/></a>
