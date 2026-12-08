# Drake Hooks + WaterTrooper
# Casino Claim 3
# Dara API
# Version 1.0
# Created 2026.12.06
# Updated 2026.12.06

import os
import asyncio
import discord
import contextlib
from pathlib import Path
from dotenv import load_dotenv
from seleniumbase import SB
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────


load_dotenv()
DARA_CRED = os.getenv("DARA")  # format "email:password"

SITE_URL = "https://daracasino.com"
LOGIN_URL = "https://daracasino.com/login"
LOBBY_URL = "https://daracasino.com/lobby"

LOGIN_BUTTON_XPATH = "button.btn-login.top"
EMAIL_INPUT_XPATH = "username"
PASSWORD_INPUT_XPATH = "password"
SUBMIT_LOGIN_XPATH = "button.btn-login"

CLAIM_BUTTON_XPATH = "button.btn-rotate"


# ───────────────────────────────────────────────────────────
# Main Flow
# ───────────────────────────────────────────────────────────


async def dara_uc(ctx, channel: discord.abc.Messageable):

    await channel.send("Launching **Dara** (UC)...")

    if not DARA_CRED:
        await channel.send("❌ Missing `DARA` as 'email:password' in your .env.")
        return

    username, password = DARA_CRED.split(":", 1)

    try:
        with SB(uc=True, headed=True) as sb:

            print("[Dara] Navigating to site...")
            try:
                sb.maximize()
                sb.uc_open_with_reconnect(SITE_URL, 4)
                sb.wait_for_ready_state_complete()
                print("[Dara] Site loaded.")
            except Exception as e:
                print(f"[Dara] Site navigation error: {e}")

            print("[Dara] Attempting to login...")
            try:
                sb.click(LOGIN_BUTTON_XPATH)
                sb.wait(10)
            except Exception as e:
                print(f"[Dara] Login button failed: {e}")

            try:
                sb.type(f"input[autocomplete='{EMAIL_INPUT_XPATH}']", username)
                sb.wait(5)
            except Exception as e:
                print(f"[Dara] Email input failed: {e}")

            try:
                sb.type(f"input[type='{PASSWORD_INPUT_XPATH}']", password)
                sb.wait(5)
            except Exception as e:
                print(f"[Dara] Password input failed: {e}")

            try:
                sb.click(SUBMIT_LOGIN_XPATH)
                print("[Dara] Submitted credentials.")
                sb.wait(10)
            except Exception as e:
                print(f"[Dara] Submit login failed: {e}")

            print("[Dara] Attempting to claim daily bonus...")
            try:
                sb.click(CLAIM_BUTTON_XPATH)
                sb.wait(8)
                screenshot = "dara_claim.png"
                sb.save_screenshot(screenshot)

                await channel.send("Dara Daily Bonus Claimed!",file=discord.File(screenshot))

                os.remove(screenshot)

            except Exception as e:
                print(f"[Dara] Claim failed: {e}")
                screenshot = "dara_claim_error.png"
                sb.save_screenshot(screenshot)

                await channel.send("Dara Daily Bonus Unavailable.",file=discord.File(screenshot))

                os.remove(screenshot)

    except Exception as e:
        print(f"[Dara][ERROR] Exception during automation: {e}")