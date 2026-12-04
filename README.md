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
| Casino | Bot claim mode | Site countdown in Discord | Recurring reward (SC = Sweeps Coins, GC = Gold Coins) |
| --- | --- | :---: | --- |
| American Luck | Scheduled | — | [Progressive 24-hour login streak](https://americanluck.com/promotions/promo/login-bonus); missing a day resets it |
| Cashoomo | Scheduled | — | Daily reward; check the account for the amount |
| Chip’n WIN | Scheduled | ✓ | [Daily GC, SC and Crystals](https://chipnwin.com/promotions); consecutive claims from Monday unlock the day-six reward |
| Fortune Wheelz | Scheduled | ✓ | Daily bonus; check the account for the amount |
| Fortune Wins | Scheduled | — | [Daily GC + Fortune Coins](https://fortunewins.com/promotions/promo/daily-bonus); larger day-seven reward, missed day resets |
| Funrize | Scheduled; stops at human verification or a block | ✓ | Daily bonus; check the account for the amount |
| Gains | Scheduled | — | [0.10–2.50 SC daily by eligible VIP tier](https://gains.com/vip) |
| Global Poker | Scheduled | ✓ | [Daily SC for eligible verified accounts](https://media.globalpoker.com/vgwholdings89e8-vgw-prod-817c/media/261030-POL-POK-Sweeps-Rules-26-0.pdf#page=2); increases over seven consecutive claims, then resets |
| JefeBet | Scheduled | ✓ | Six-hour bonus; check the account for the amount |
| Jolly Sweeps | Scheduled | — | Daily bonus; check the account for the amount |
| Jumbo88 | Scheduled | — | [Daily spin](https://jumbo88.com/faq); reward varies |
| Lone Star Casino | Scheduled; stops at a block or human verification | — | [Daily reward every 24h](https://lonestarcasino.com/pages/ssr); [VIP boosts GC](https://blog.lonestarcasino.com/lonestar-vip-program-guide/); SC tier amounts not published |
| Luck Party | Scheduled | — | [Progressive daily GC + SC streak](https://luckparty.com/promotions/promo/daily-bonus); amount varies |
| NoLimitCoins | Scheduled | ✓ | [Daily login reward](https://nolimitcoins.com/); check the account for the amount |
| Playtana | Scheduled | — | [Daily rewards](https://playtana.com/); no fixed SC amount verified |
| RealPrize | Scheduled | — | [Daily prize every 24h](https://realprize.com/pages/ppr); check the account for the amount |
| Rolling Riches | Scheduled | — | Daily GC + SC; [some VIP ranks increase the login reward](https://rollingricheshelp.zendesk.com/hc/en-us/articles/40879434549261-Loyalty-VIP-Program), with no public SC schedule |
| Scarlet Sands | Scheduled | — | [Daily Blaze seven-day track](https://scarletsands.com/page/daily-blaze/); GC varies, no fixed SC amount verified |
| SpinQuest | Scheduled | ✓ | [Daily free coins](https://spinquest.com/sweepstakes-rules); check the account for the amount |
| Sportzino | Scheduled | — | [0.20–2 SC over a seven-day streak](https://sportzino.com/promotions/promo/daily-login-bonus); first streak starts at 1 SC |
| Spree | Scheduled | ✓ | [Daily login bonus](https://spree.com/casino); [loyalty wheel](https://support.spree.com/hc/en-us/articles/37658329115154-Understanding-Loyalty-Tiers) is separate |
| Stormrush | Scheduled | — | Daily bonus; check the account for the amount |
| Sweepico | Scheduled | — | [Daily rewards](https://sweepico.com/); check the account for the amount |
| SweepJungle | Scheduled | — | [Daily GC + SC at all listed VIP tiers](https://sweepjungle.com/); no tier-by-tier daily amounts published |
| Sweepshark | Scheduled | — | [Daily SC when eligible](https://sweepshark.com/page/play-through-policy); 24h from last claim |
| TaoFortune | Scheduled | — | Daily bonus; check the account for the amount |
| Wild World | Scheduled | — | [Up to 2.5 SC daily](https://wildworldcasino.com/sweepstakes-rules/); increases with daily logins |
| Win Bonanza | Scheduled | — | [Daily reward](https://winbonanza.com/promotions); check the account for the amount |
| Yay Casino | Scheduled; stops on off-site navigation | — | [Daily reset; consecutive logins affect rewards](https://support.yaycasino.com/portal/en/kb/articles/yay-how-to-get-free-bonus-coins); amount not published |
| Zula Casino | Scheduled | — | [Up to 1 SC daily](https://www.zulacasino.com/), subject to [eligibility](https://www.zulacasino.com/api/Document/ContentPage/sweeps-rules.pdf#page=4) |
| Zumo | Scheduled | — | [Daily bonus](https://zumo.us/); check the account for the amount |
| Chanced | Command only | ✓ | [Daily Boost every 24h](https://chanced.com/sweeps-rules/); check the account for the amount |
| Chumba Casino | Command only | ✓ | [Daily bonus](https://www.chumbacasino.com/promotions); [streak chests](https://www.chumbacasino.com/promotions/chests) are separate |
| Crown Coins Casino | Command only | ✓ | [Daily coin bonus](https://crowncoinscasino.com/blog/slot-lingo-demystified-lines-win-amounts-wintables-and-more/); check the account for the amount |
| Modo | Command only | ✓ | [Daily SC varies by day](https://modo.us/promo-rules.pdf#page=2); [wheel every seventh streak day](https://blog.modo.us/blog/new-daily-bonus-rewards-are-here) |
| Smiles Casino | Command only | — | [Daily wheel](https://smilescasino.com/frequently-asked-questions); Smile Coins or GC vary by spin |
| SpinPals | Command only | ✓ | [Daily SC when eligible](https://assets.spinpals.com/production/assets/desktop/cms/sweepstake-rules-1749032322239.pdf#page=3); check the account for the amount |
| Stake.us | Command exists; site prohibits automation | ✓ | [Daily Stake Cash + GC](https://stake.us/policies/terms); check the account for the amount |
| Gleaming | Module only; no command or schedule | — | [Daily GC + SC](https://www.gleamingcasino.com/how/); [resets at 00:00 UTC](https://www.gleamingcasino.com/sr/) |
| LuckyLand Slots | Legacy; login only, no claim | — | [U.S. operations ended](https://media.ark.org/ag/2026-11-04-VGW-Complaint.pdf#page=1) |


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