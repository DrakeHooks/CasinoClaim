# Casino Claim 🎰
Never miss a casino bonus again! A discord app for claiming social casino bonuses.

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


# About 
Casino Claim is a discord bot for claiming social casino bonuses. The bot will automatically claim your bonus, provide a countdown for the next, and authenticate if needed.


# DISCLAIMER 
I am not responsible for any financial loss or gain incurred with the use of this tool. I have no relationship with any business or website. This tool is for educational purposes only and is provided as is with no warranty.


# Having an Issue? 
For direct support, feature/casino requests, and community access, please sponsor me below and I will help you on Discord (exclusive to Sponsors and Contributors only).


[![Sponsor](https://img.shields.io/badge/sponsor-30363D?style=for-the-badge&logo=GitHub-Sponsors&logoColor=white)](https://github.com/sponsors/DrakeHooks)
[![ko-fi](https://img.shields.io/badge/Ko--fi-F16061?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/drakehooks)


# Acknowledgement 
This program is heavily inspired by auto-rsa from Nelson Dane. Go check it out and give it a star here: https://github.com/NelsonDane/auto-rsa


# Installation 
1. Install `git` for your operating system. Then, install `docker` and `docker-compose` for your operating system. You can follow this guide to install docker and docker-compose: https://docs.docker.com/get-docker/ Note: If you are using Windows, I strongly recommend docker desktop for Windows.

2. Clone this repository and cd into it:
```bash
git clone https://github.com/DrakeHooks/CasinoClaim.git
cd CasinoClaim
```
3. Create a discord bot and invite it to your server. You can follow this guide to create a discord bot: [guide](discordBot.md)

4. Create the .env file in the root directory of the project by editing the .env.example file and add the following:
    1. Add `DISCORD_TOKEN` and `DISCORD_CHANNEL` to your `.env` file.
    2. Add your casino login credentials by editing the .env.example file. After editing, rename the file to .env and save. 
5. run `docker compose up -d`
6. The Bot should now appear in Discord and start the 24 hour loop.


# Usage 🎰🤖
The bot is designed to check most casinos automatically in 2-hour intervals, with commands to check status of bonus. Some casinos only check once every 24 hours, but this can be changed with `!config` command.`!start` and `!stop` will start and stop the main loop. Running `!help` at any time provides the available commands. `!cleardatadir` command is useful for sites giving location issues, as well as sites you need to re-authenticate with.


# Config File
To keep your config file persistent across container updates, bind mount the config file in docker-compose.yml 

volumes:
  - ./config.toml:/app/config.toml


# Supported Casinos ✅
**Snapshot: December 4, 2026.** Auto shows the default check interval, not the site’s reset time. A `!command` row is command-only. ✓ means the module can report a site countdown when it can read one. The bot attempts the listed claim; it doesn’t redeem prizes or collect separate promo links, welcome offers, or VIP perks.

**How to read the rankings:** Rows are sorted by listed **cash minimum** (lowest first), then community payout rank; legacy or restricted commands are last. **Peak #** ranks published SC ceilings for the same recurring claim, not averages; unverified amounts, incomplete wheel payouts and one-off rewards aren’t ranked. **Grail daily** is SweepsGrail’s broader freebie rating, not a measured bot claim. **Payout #** ranks [live community](https://sweepsgrail.com/tiers) tiers (S → C), then reported median speed, lower share of slow reports, then larger sample. Instant = same hour; fast = same day; normal = 1–3 days. The number in parentheses is payout reports. This is community evidence, not an audit or guarantee.

**Minimums** are shown as **cash / gift card**. † means [SweepsGrail](https://sweepsgrail.com/?deck=1) reported the figure; where operator rules and reports differ, both are shown. — means not verified or not applicable. Check the in-account method, verification and playthrough rules. SC = sweepstakes coins or the operator’s equivalent; GC = non-redeemable Gold Coins.

| Casino | Bot claim mode | Timer | Recurring claim | Cash / gift min. | Grail daily | Payout rank · tier · median (n) |
| --- | --- | :---: | --- | --- | :---: | --- |
| Crown Coins Casino | `!crowncoins` | ✓ | [Daily coin bonus](https://crowncoinscasino.com/blog/slot-lingo-demystified-lines-win-amounts-wintables-and-more/); check the account for the amount | [$50](https://sweepsgrail.com/casino/crowncoins)† / — | High | #1 · [S](https://sweepsgrail.com/casino/crowncoins) · normal (940) |
| SpinQuest | Auto · 2h | ✓ | [Daily free coins](https://spinquest.com/sweepstakes-rules); check the account for the amount | [$50](https://sweepsgrail.com/casino/spinquest)† / — | High | #2 · [A](https://sweepsgrail.com/casino/spinquest) · instant (356) |
| Modo | `!modo` | ✓ | [Published schedule: 0.30–0.50 SC on non-wheel days](https://blog.modo.us/blog/new-daily-bonus-rewards-are-here); day-seven wheel varies and isn't included in the rank | [$50 / $20](https://modo.us/promo-rules.pdf#page=6) | Low | #3 · [A](https://sweepsgrail.com/casino/modo) · fast (443) |
| Sportzino | Auto · 24h | — | **Peak #2** · [0.20–2 SC on a 7-day streak](https://sportzino.com/promotions/promo/daily-login-bonus) (~0.76 SC/day over the standard cycle; first streak starts at 1 SC) | [$50](https://sportzino.com/api/Document/ContentPage/sweeps-rules#page=7) / — | High | #5 · [A](https://sweepsgrail.com/casino/sportzino) · normal (302) |
| Zula Casino | Auto · 24h | — | **Peak #3** · [Up to 1 SC/day](https://www.zulacasino.com/), subject to [eligibility](https://www.zulacasino.com/api/Document/ContentPage/sweeps-rules.pdf#page=4) | [$50](https://www.zulacasino.com/api/Document/ContentPage/sweeps-rules.pdf#page=7) / — | High | #6 · [A](https://sweepsgrail.com/casino/zula) · normal (341) |
| Yay Casino | Auto · 24h; stops if redirected off-site | — | [Daily reset; consecutive logins affect rewards](https://support.yaycasino.com/portal/en/kb/articles/yay-how-to-get-free-bonus-coins); amount not published | [$50](https://sweepsgrail.com/casino/yay)† / — | Med | #8 · [A](https://sweepsgrail.com/casino/yay) · normal (296) |
| Global Poker | Auto · 2h | ✓ | [Daily SC for eligible verified accounts](https://media.globalpoker.com/vgwholdings89e8-vgw-prod-817c/media/261030-POL-POK-Sweeps-Rules-26-0.pdf#page=2); increases over seven consecutive claims, then resets | [$50 / $50](https://sweepsgrail.com/casino/globalpoker)† | Low | #13 · [B](https://sweepsgrail.com/casino/globalpoker) · normal (217) |
| Win Bonanza | Auto · 24h | — | [Daily GC + SC](https://winbonanza.com/promotions/daily-login-bonus); check the account for the amount | [$50](https://winbonanza.com/blog/how-sweeps-coin-redemptions-work) / — | High | #14 · [B](https://sweepsgrail.com/casino/winbonanza) · normal (209) |
| American Luck | Auto · 24h | — | [Progressive 24-hour login streak](https://americanluck.com/promotions/promo/login-bonus); missing a day resets it | [$50](https://sweepsgrail.com/casino/americanluck)† / — | High | #15 · [B](https://sweepsgrail.com/casino/americanluck) · normal (305) |
| Fortune Wins | Auto · 24h | — | [Daily GC + FC](https://fortunewins.com/promotions/promo/daily-bonus); bigger on day 7; missing a day resets the streak | [$50 (5,000 FC)](https://fortunewins.com/sweeps-rules) / — | High | #18 · [B](https://sweepsgrail.com/casino/fortunecoins) · normal (268) |
| Luck Party | Auto · 24h | — | [Progressive daily GC + SC streak](https://luckparty.com/promotions/promo/daily-bonus); amount varies | [$100](https://sweepsgrail.com/casino/luckparty)† / —; [rules floor 50 SC](https://luckparty.com/api/Document/ContentPage/sweeps-rules.pdf#page=7) | High | #4 · [A](https://sweepsgrail.com/casino/luckparty) · normal (294) |
| Chumba Casino | `!chumba` | ✓ | [Daily bonus](https://www.chumbacasino.com/promotions); [streak chests](https://www.chumbacasino.com/promotions/chests) are separate | [$100 / $10](https://sweepsgrail.com/casino/chumba)† | Med | #7 · [A](https://sweepsgrail.com/casino/chumba) · normal (397) |
| Lone Star Casino | Auto · 24h; stops at site block or human check | — | [Daily reward every 24h](https://lonestarcasino.com/pages/ssr); [VIP boosts GC](https://blog.lonestarcasino.com/lonestar-vip-program-guide/); SC tier amounts not published | [$100 / $45](https://lonestarcasino.com/pages/ssr) | High | #9 · [A](https://sweepsgrail.com/casino/lonestar) · normal (509) |
| RealPrize | Auto · 24h | — | [Daily in-app prize every 24h](https://realprize.com/pages/ppr); excludes separate promo links | [$100 / $45](https://realprize.com/pages/ppr) | High | #10 · [A](https://sweepsgrail.com/casino/realprize) · normal (484) |
| Chanced | `!chanced` | ✓ | [Daily Boost every 24h](https://chanced.com/sweeps-rules/); **not** the old hourly bonus | [$100](https://chanced.com/sweeps-rules/) / — | Med | #11 · [B](https://sweepsgrail.com/casino/chanced) · fast (261) |
| Spree | Auto · 2h | ✓ | [Daily login bonus](https://spree.com/casino); [loyalty wheel](https://support.spree.com/hc/en-us/articles/37658329115154-Understanding-Loyalty-Tiers) is separate | [$100 / $10](https://spree.com/sweepstakes) | Med | #12 · [B](https://sweepsgrail.com/casino/spree) · normal (313) |
| SpinPals | `!spinpals` | ✓ | [Daily login claim](https://assets.spinpals.com/production/assets/desktop/cms/sweepstake-rules-1749032322239.pdf#page=3); [separate promo wheel](https://sweepsgrail.com/casino-reviews/spinpals/) not counted | [$100](https://sweepsgrail.com/casino/spinpals)† / — | Med | #16 · [B](https://sweepsgrail.com/casino/spinpals) · normal (272) |
| Jolly Sweeps | Auto · 24h | — | Daily bonus; check the account for the amount | [$100 / $50](https://sweepsgrail.com/casino/jollysweeps)† | Low | #17 · [B](https://sweepsgrail.com/casino/jollysweeps) · normal (145) |
| Chip’n WIN | Auto · 24h | ✓ | [Daily GC, SC and Crystals](https://chipnwin.com/promotions); Monday streak unlocks day-six reward; separate Crystal Wheel excluded | [$100](https://chipnwin.com/sweepstakes-rules) / [$50](https://sweepsgrail.com/casino/chipnwin)†; rules list a $100 prize floor | Low | #19 · [B](https://sweepsgrail.com/casino/chipnwin) · normal (336) |
| Gains | Auto · 24h | — | **Peak #1** · [0.10–2.50 SC / 24h by VIP tier](https://gains.com/vip); Iron+ only; [daily-claim lifetime redemption cap $100](https://help.gains.com/en/articles/15384833-why-is-my-redemption-under-review) | [$100](https://help.gains.com/en/articles/15384834-redemption-limits) / — | — | — |
| JefeBet | Auto · 2h | ✓ | Six-hour bonus; check the account for the amount | [$100](https://blog.jefebet.com/jefebet-promo-code/) / — | — | — |
| Jumbo88 | Auto · 8h | — | [Daily spin](https://jumbo88.com/faq); reward varies | [$100](https://jumbo88.com/contact-us) / — | — | — |
| Rolling Riches | Auto · 24h | — | Daily GC + SC; [some VIP ranks increase the login reward](https://rollingricheshelp.zendesk.com/hc/en-us/articles/40879434549261-Loyalty-VIP-Program), with no public SC schedule | [$100](https://rollingricheshelp.zendesk.com/hc/en-us/articles/35847450199821-How-do-I-submit-a-redemption-request) / — | — | — |
| Smiles Casino | `!smilescasino` | — | [Daily wheel](https://smilescasino.com/frequently-asked-questions); Smile Coins or GC vary by spin | [$100](https://smilescasino.com/coins-guide) / — | — | — |
| SweepJungle | Auto · 24h | — | [Daily GC + SC at all listed VIP tiers](https://sweepjungle.com/); [variable per SweepsGrail](https://sweepsgrail.com/casino-reviews/sweepjungle/) | [$100](https://sweepsgrail.com/casino-reviews/sweepjungle/)† / — | — | — |
| Wild World | Auto · 24h | — | **Peak #1** · [Up to 2.5 SC/day](https://wildworldcasino.com/sweepstakes-rules/); grows with daily logins | [$100 / $25](https://wildworldcasino.com/sweepstakes-rules/) | — | — |
| Zumo | Auto · 24h | — | [Daily bonus](https://zumo.us/); check the account for the amount | [$100](https://sweepsgrail.com/casino-reviews/zumo/)† / — | [Low†](https://sweepsgrail.com/casino-reviews/zumo/) | — |
| Cashoomo | Auto · 12h | — | Daily reward; check the account for the amount | — | — | — |
| Fortune Wheelz | Auto · 2h | ✓ | Daily bonus; check the account for the amount | — | — | — |
| Funrize | Auto · 24h; stops at site block or human check | ✓ | Daily bonus; check the account for the amount | — | — | — |
| NoLimitCoins | Auto · 2h | ✓ | [Daily virtual coins](https://nolimitcoins.com/); no cash value assumed for this claim | — | — | — |
| Playtana | Auto · 24h | — | [Daily rewards](https://playtana.com/); no fixed SC amount verified | — | — | — |
| Scarlet Sands | Auto · 24h | — | [Daily Blaze seven-day track](https://scarletsands.com/page/daily-blaze/); GC varies, no fixed SC amount verified | — | — | — |
| Stormrush | Auto · 24h | — | Daily bonus; check the account for the amount | — | — | — |
| Sweepico | Auto · 24h | — | [Daily rewards](https://sweepico.com/); check the account for the amount | — | — | — |
| Sweepshark | Auto · 24h | — | [Daily SC when eligible](https://sweepshark.com/page/play-through-policy); 24h from last claim | [25 SC prize floor](https://sweepshark.com/page/play-through-policy); no method-specific floor verified | — | — |
| TaoFortune | Auto · 24h | — | Daily bonus; check the account for the amount | — | — | — |
| Stake.us | Command exists; [site prohibits automation](https://stake.us/policies/terms) | ✓ | [Daily Stake Cash + GC](https://stake.us/policies/terms); check the account for the amount | [$50](https://sweepsgrail.com/casino/stake)† / —; $50 crypto† | High | [S](https://sweepsgrail.com/casino/stake) · instant (520) |
| Gleaming | Not wired into bot | — | [Daily GC + SC](https://www.gleamingcasino.com/how/); [resets at 00:00 UTC](https://www.gleamingcasino.com/sr/) | [$100](https://gleamingcasino.com/tos.html) / — | — | — |
| LuckyLand Slots | Legacy login only; no claim | — | [U.S. operations ended](https://media.ark.org/ag/2026-11-04-VGW-Complaint.pdf#page=1) | — | — | — |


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