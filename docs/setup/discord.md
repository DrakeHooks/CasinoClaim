## How to Setup the Discord Bot For Casino Claim
In order to use this bot in Discord, you have to create a bot account and invite it to your server. This guide will show you how to do that.

Use `dashboard-secrets/.env` if you followed the [dashboard quick start](../../README.md#installation), or the root `.env` for a Discord-only install. That is your **active settings file**.

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click `New Application`.
2. Enter a name for your bot, like `Casino Claim` and click `Create`.
3. Click on `Bot` in the left sidebar, then give it a name and profile picture if you want.
4. Under `Privileged Gateway Intents`, enable `Message Content Intent`.
5. Click on `OAuth2` in the left sidebar, then `URL Generator`. Then scroll down to `OAuth2 URL Generator`.
6. Under `Scopes` select `bot`. Then underneath that in `Bot Permissions` select `View Channel`, `Send Messages`, `Read Message History`, and `Attach Files` so the bot can post screenshots.
7. Under `Integration Type`, select `Guild Install`. Then copy the link in the `Scopes` section and paste it into your browser. Select the server you want to add the bot to and click `Authorize`. The bot should then appear in your server!
8. Click on `Bot` in the left sidebar. Under `Token`, click `Reset Token`. Copy the new token and paste it into your active settings file as `DISCORD_TOKEN`.
9. To get the Channel ID, go to `Advanced` in Discord settings, then turn on `Developer Mode`. Then right click on the channel for the bot and click `Copy ID`. Paste the ID into your active settings file as `DISCORD_CHANNEL`.

If you need a more visual guide, one user found [this guide](https://www.writebots.com/discord-bot-token/) helpful.

## Casino command aliases

Use `!aliases` for the complete list, or `!aliases reelzappy` for a specific command. For example, `!reelzappy`, `!realzappy`, `!reel-zappy` and `!rz` all resolve to the same existing command. See [the full list](../discord-aliases.md). Aliases do not bypass the existing command checks, and may not be used for manually checking a site while the automatic loop is running.
