# Drake Hooks + WaterTrooper
# Casino Claim 3
# Reel Zappy API
# Version 1.0.1
# Created 2026.11.30
# Updated 2026.12.09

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
REELZAPPY_CRED = os.getenv("REELZAPPY")  # format "username:password"

SITE_URL = "https://reelzappy.com"
LOGIN_URL = "https://reelzappy.com/login"
LOBBY_URL = "https://reelzappy.com/lobby"

LOGIN_BUTTON_XPATH = "button.rz-btn--quiet"
EMAIL_INPUT_XPATH = "email"
PASSWORD_INPUT_XPATH = "password"
SUBMIT_LOGIN_XPATH = "button.rz-auth-form__submit"

CLOSE_MODAL = [
    "button.app-dialog__close-button",
    "button.retarget-close",
]

COINS_BUTTON_XPATH = "button.coin-store-button"
CLAIM_BUTTON_XPATH = "button.daily-bonus-collect-button"


# ───────────────────────────────────────────────────────────
# Main Flow
# ───────────────────────────────────────────────────────────


async def reelzappy_uc(ctx, channel: discord.abc.Messageable):

    await channel.send("Launching **Reel Zappy** (UC)...")

    if not REELZAPPY_CRED:
        await channel.send("❌ Missing `REELZAPPY` as 'email:password' in your .env.")
        return

    username, password = REELZAPPY_CRED.split(":", 1)

    try:
        with SB(uc=True, headed=True) as sb:

            print("[Reel Zappy] Navigating to site...")
            try:
                sb.maximize()
                sb.uc_open_with_reconnect(SITE_URL, 4)
                sb.wait_for_ready_state_complete()
                print("[Reel Zappy] Site loaded.")
            except Exception as e:
                print(f"[Reel Zappy] Site navigation error: {e}")

            print("[Reel Zappy] Attempting to login...")
            try:
                sb.click(LOGIN_BUTTON_XPATH)
                sb.wait(10)
            except Exception as e:
                print(f"[Reel Zappy] Login button failed: {e}")
                
            try:
                sb.type(f"input[type='{EMAIL_INPUT_XPATH}']", username)
                sb.wait(5)
            except Exception as e:
                print(f"[Reel Zappy] Email input failed: {e}")

            try:
                sb.type(f"input[type='{PASSWORD_INPUT_XPATH}']", password)
                sb.wait(5)
            except Exception as e:
                print(f"[Reel Zappy] Password input failed: {e}")

            try:
                sb.uc_gui_click_captcha()
                sb.wait(5)
            except Exception:
                print(f"[Reel Zappy] Captcha failed: {e}")

            try:
                sb.click(SUBMIT_LOGIN_XPATH)
                print("[Reel Zappy] Submitted credentials.")
                sb.wait(10)
            except Exception as e:
                print(f"[Reel Zappy] Submit login failed: {e}")

            for selector in CLOSE_MODAL:
                try:
                    if sb.is_element_visible(selector):
                        try:
                            sb.click(selector, timeout=5)
                        except Exception:
                            sb.js_click(selector)
                        print(f"[Reel Zappy] Closed modal: {selector}")
                except Exception as e:
                    print(f"[Reel Zappy] Skipped modal {selector}: {e}")

            print("[Reel Zappy] Attempting to click coins button...")
            try:
                sb.click(COINS_BUTTON_XPATH)
                sb.wait(10)
            except Exception as e:
                print(f"[Reel Zappy] Coin button failed: {e}")

            print("[Reel Zappy] Attempting to claim daily bonus...")
            try:
                sb.click(CLAIM_BUTTON_XPATH)
                sb.wait(5)
                screenshot = "reelzappy_claim.png"
                sb.save_screenshot(screenshot)

                await channel.send("Reel Zappy Daily Bonus Claimed!",file=discord.File(screenshot))

                os.remove(screenshot)

            except Exception as e:
                print(f"[Reel Zappy] Claim failed: {e}")
                screenshot = "reelzappy_claim_error.png"
                sb.save_screenshot(screenshot)

                await channel.send("Reel Zappy Daily Bonus Unavailable.",file=discord.File(screenshot))

                os.remove(screenshot)

    except Exception as e:
        print(f"[Reel Zappy][ERROR] Exception during automation: {e}")