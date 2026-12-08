import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallets

import lonestarAPI as api


PNG = b"\x89PNG\r\n\x1a\nfixture"
DENIED_PAGE = {
    "title": "Attention Required! | Cloudflare",
    "body": "Sorry, you have been blocked. You are unable to access LoneStarCasino.com.",
}


class Element:
    def __init__(self, on_click=None, *, enabled=None):
        self.on_click = on_click
        self.enabled = enabled
        self.values = []
        self.clicks = 0

    def is_displayed(self):
        return True

    def is_enabled(self):
        return self.enabled() if self.enabled else True

    def click(self):
        self.clicks += 1
        if self.on_click:
            self.on_click()

    def clear(self):
        self.values.clear()

    def send_keys(self, value):
        self.values.append(value)


class Driver:
    current_url = api.SITE_URL

    def __init__(self, state=None):
        self.state = state or {}
        self.visits = []
        self.captures = 0
        self.screenshot_error = False
        self.masked = False
        self.access_page = {}
        self.ray_id = None

    def get(self, url):
        self.visits.append(url)
        self.current_url = url

    def execute_script(self, script, *args):
        if script == api._STATE_SCRIPT:
            return self.state
        if 'cf-error-footer' in script:
            return self.ray_id
        if 'challengeForm:' in script:
            return self.access_page
        if "setProperty('visibility', 'hidden'" in script:
            self.masked = True
        if "for (const [e, value, priority]" in script:
            self.masked = False
        return []

    def get_screenshot_as_png(self):
        assert self.masked
        self.captures += 1
        if self.screenshot_error:
            raise RuntimeError("fixture screenshot failure")
        return PNG


class Channel:
    def __init__(self):
        self.messages = []

    async def send(self, message, *, file=None):
        self.messages.append((message, file.filename if file else None))
        if file:
            assert file.fp.read() == PNG


class LoneStarFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pause = patch.object(api, "_pause", new_callable=AsyncMock)
        self.pause.start()
        self.addCleanup(self.pause.stop)
        self.credentials = patch.dict(os.environ, {"LONESTAR": "person@example.test:p:a:ss"})
        self.credentials.start()
        self.addCleanup(self.credentials.stop)

    async def run_api(self, driver):
        channel = Channel()
        await api.lonestar_casino(None, driver, channel)
        self.assertEqual(len(channel.messages), 2)
        self.assertEqual(channel.messages[0], ("Launching **LoneStar Casino**…", None))
        self.assertFalse(driver.masked)
        return channel.messages[1]

    async def test_login_then_confirmed_claim_attaches_screenshot(self):
        driver = Driver()
        email, password = Element(), Element()
        collect = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "receipts": ["daily bonus successfully collected"],
        }))
        submit = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "claim": collect, "claimPhase": "initial",
        }), enabled=lambda: bool(email.values and password.values))
        self.assertFalse(submit.is_enabled())
        driver.state = {"form": {"email": email, "password": password, "submit": submit}}

        status = await self.run_api(driver)

        self.assertEqual(email.values, ["person@example.test"])
        self.assertEqual(password.values, ["p:a:ss"])
        self.assertEqual(submit.clicks, 1)
        self.assertEqual(collect.clicks, 1)
        self.assertEqual(driver.captures, 1)
        self.assertEqual(status, (api.CLAIMED, "lonestar_claimed.png"))

    async def test_already_open_daily_prize_proves_session_and_claims_after_promo(self):
        driver = Driver()
        root = object()
        collect = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "terminalRoots": [root], "unavailable": True,
        }))
        dismiss = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "claim": collect, "claimPhase": "dialog", "claimRoot": root,
        }))
        driver.state = {"dailySession": True, "loggedIn": True,
                        "popup": {"kind": "promotion", "element": dismiss, "key": 46}}
        self.assertEqual(await self.run_api(driver), (api.CLAIMED, "lonestar_claimed.png"))
        self.assertEqual(driver.visits, [])
        self.assertEqual((dismiss.clicks, collect.clicks), (1, 1))

    async def test_stuck_promo_is_not_clicked_repeatedly(self):
        dismiss = Element()
        driver = Driver({"loggedIn": True, "popup": {"kind": "promotion", "element": dismiss}})
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))
        self.assertEqual(dismiss.clicks, 1)

    async def test_loaded_lobby_without_reward_is_unavailable(self):
        driver = Driver({"loggedIn": True, "lobbyReady": True})
        self.assertEqual(await self.run_api(driver), (api.UNAVAILABLE, "lonestar_unavailable.png"))

    async def test_post_result_wallet_uses_stable_account_balance_not_prize_values(self):
        sink = Mock()
        wallets.configure_balance_gatherer([{"id": "lonestar", "url": api.SITE_URL, "mode": "auto"}], sink)
        self.addCleanup(wallets.configure_balance_gatherer, [], None)
        trace = []

        class WalletDriver(Driver):
            def execute_script(self, script, *args):
                if script == wallets._POST_CLAIM_VIEW:
                    return {"account": True, "move": False, "lobby": True}
                if script == wallets._REALPRIZE_BALANCES:
                    trace.append("wallet")
                    self.assert_host(args)
                    return {"values": {"balance": 2.35}, "sawWallet": True}
                return super().execute_script(script, *args)

            def assert_host(self, args):
                if args != ("lonestarcasino.com",):
                    raise AssertionError(args)

        driver = WalletDriver()
        collect = Element(lambda: (trace.append("collect"), setattr(driver, "state", {
            "loggedIn": True, "receipts": ["daily prize was collected"],
        })))
        driver.state = {"dailySession": True, "loggedIn": True, "claim": collect, "claimPhase": "dialog"}
        with wallets.shared_balance_run("lonestar", driver):
            self.assertEqual(await self.run_api(driver), (api.CLAIMED, "lonestar_claimed.png"))
            self.assertEqual(trace, ["collect"])
        self.assertEqual(trace, ["collect", "wallet", "wallet"])
        self.assertEqual(driver.visits, [])
        sink.assert_called_once_with("lonestar", balance=2.35)

    async def test_login_launcher_without_form_falls_back_to_direct_hash(self):
        launcher = Element()

        class HashDriver(Driver):
            def get(self, url):
                super().get(url)
                if url == api.LOGIN_URL:
                    self.state = {"loggedIn": True, "unavailable": True}

        driver = HashDriver({"loginEntry": launcher})
        self.assertEqual(await self.run_api(driver), (api.UNAVAILABLE, "lonestar_unavailable.png"))
        self.assertEqual(launcher.clicks, 1)
        self.assertEqual(driver.visits, [api.SITE_URL, api.LOGIN_URL])

    async def test_unavailable_before_collect_attaches_screenshot(self):
        driver = Driver({"loggedIn": True, "unavailable": True})
        self.assertEqual(await self.run_api(driver), (api.UNAVAILABLE, "lonestar_unavailable.png"))

    async def test_gray_button_can_remain_pending_before_enabling_and_collects_once(self):
        driver = Driver({"loggedIn": True, "dailySession": True, "dailyStage": "pending"})
        root = object()
        collect = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "dailyStage": "unavailable", "terminalRoots": [root],
        }))
        waited = 0

        async def render():
            nonlocal waited
            waited += 1
            if waited == api.BONUS_POLLS + 8:
                driver.state = {
                    "loggedIn": True, "dailyStage": "ready", "claim": collect,
                    "claimPhase": "dialog", "claimRoot": root,
                }

        with patch.object(api, "_pause", side_effect=render):
            status = await self.run_api(driver)
        self.assertEqual(status, (api.CLAIMED, "lonestar_claimed.png"))
        self.assertEqual(collect.clicks, 1)
        self.assertEqual(driver.visits, [])

    async def test_disabled_daily_reward_without_explicit_lockout_is_unverified(self):
        driver = Driver({"loggedIn": True, "dailyStage": "pending", "lobbyReady": True})
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))

    async def test_explicit_lockout_must_remain_stable(self):
        driver = Driver({"loggedIn": True, "dailyStage": "unavailable", "unavailable": True})
        with patch.object(api, "_pause", new_callable=AsyncMock) as pause:
            self.assertEqual(await api._claim(driver), api.UNAVAILABLE)
        self.assertEqual(pause.await_count, 2)

    async def test_transition_must_persist_and_not_click_twice(self):
        driver = Driver()
        daily_root = object()
        collect = Element(lambda: setattr(driver, "state", {
            "unavailable": True, "loggedIn": True, "terminalRoots": [daily_root],
        }))
        driver.state = {"loggedIn": True, "claim": collect, "claimPhase": "initial", "claimRoot": daily_root}
        self.assertEqual(await self.run_api(driver), (api.CLAIMED, "lonestar_claimed.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_generic_unavailability_after_click_is_not_a_confirmation(self):
        driver = Driver()
        collect = Element(lambda: setattr(driver, "state", {
            "unavailable": True, "loggedIn": True,
        }))
        driver.state = {"loggedIn": True, "claim": collect, "claimPhase": "initial", "claimRoot": object()}
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_different_card_ending_collected_is_not_a_confirmation(self):
        driver = Driver()
        collect = Element(lambda: setattr(driver, "state", {
            "unavailable": True, "loggedIn": True, "terminalRoots": [object()],
        }))
        driver.state = {"loggedIn": True, "claim": collect, "claimPhase": "initial", "claimRoot": object()}
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))

    async def test_old_receipt_does_not_confirm_new_click(self):
        old = "daily bonus successfully collected"
        driver = Driver()
        collect = Element()
        driver.state = {"loggedIn": True, "claim": collect, "claimPhase": "initial", "receipts": [old]}
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_second_daily_dialog_collect_requires_verification(self):
        driver = Driver()
        final = Element(lambda: setattr(driver, "state", {"loggedIn": True, "receipts": []}))
        initial = Element(lambda: setattr(driver, "state", {
            "loggedIn": True, "claim": final, "claimPhase": "dialog",
        }))
        driver.state = {"loggedIn": True, "claim": initial, "claimPhase": "initial"}
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, "lonestar_unverified.png"))
        self.assertEqual(initial.clicks, 1)
        self.assertEqual(final.clicks, 1)

    async def test_challenge_is_not_attempted_and_attaches_verification_screenshot(self):
        submit = Element()
        driver = Driver({"challenge": True, "form": {"submit": submit}})
        self.assertEqual(await self.run_api(driver), (api.VERIFICATION_REQUIRED, "lonestar_human_verification.png"))
        self.assertEqual(submit.clicks, 0)

    async def test_existing_site_block_is_not_reloaded(self):
        launcher = Element()
        driver = Driver({"loginEntry": launcher})
        driver.access_page = DENIED_PAGE
        self.assertEqual(await self.run_api(driver), ("[Lone Star Casino] Access Blocked by Site.", "lonestar_access_blocked.png"))
        self.assertEqual(launcher.clicks, 0)
        self.assertEqual(driver.visits, [])

    async def test_site_block_on_initial_navigation_prevents_login(self):
        email, password, submit = Element(), Element(), Element()

        class BlockedDriver(Driver):
            def get(self, url):
                super().get(url)
                self.access_page = DENIED_PAGE

        driver = BlockedDriver({"form": {"email": email, "password": password, "submit": submit}})
        self.assertEqual(await self.run_api(driver), (api.BLOCKED, "lonestar_access_blocked.png"))
        self.assertEqual(driver.visits, [api.SITE_URL])
        self.assertEqual(email.values, [])
        self.assertEqual(password.values, [])
        self.assertEqual(submit.clicks, 0)

    async def test_block_after_first_collect_prevents_second_collect(self):
        driver = Driver()
        second = Element()

        def show_block():
            driver.state = {"loggedIn": True, "claim": second, "claimPhase": "dialog"}
            driver.access_page = DENIED_PAGE

        initial = Element(show_block)
        driver.state = {"loggedIn": True, "claim": initial, "claimPhase": "initial"}
        self.assertEqual(await self.run_api(driver), (api.BLOCKED, "lonestar_access_blocked.png"))
        self.assertEqual(initial.clicks, 1)
        self.assertEqual(second.clicks, 0)
        self.assertEqual(driver.visits, [api.SITE_URL])

    async def test_block_screenshot_failure_preserves_block_status(self):
        driver = Driver()
        driver.access_page = DENIED_PAGE
        driver.screenshot_error = True
        self.assertEqual(await self.run_api(driver), (api.BLOCKED, None))
        self.assertEqual(driver.visits, [])

    async def test_unavailable_screenshot_falls_back_to_same_status(self):
        driver = Driver({"loggedIn": True})
        driver.screenshot_error = True
        self.assertEqual(await self.run_api(driver), (api.UNVERIFIED, None))
        self.assertEqual(driver.captures, 1)

    async def test_closed_browser_still_reports_final_status(self):
        class ClosedDriver:
            @property
            def current_url(self):
                raise RuntimeError("browser closed")

            def get(self, url):
                raise RuntimeError("browser closed")

        channel = Channel()
        await api.lonestar_casino(None, ClosedDriver(), channel)
        self.assertEqual(channel.messages[-1], (api.LOGIN_FAILED, None))

    async def test_block_logs_only_valid_support_reference(self):
        driver = Driver()
        driver.access_page = DENIED_PAGE
        driver.ray_id = "89ab01de23ab45cd"
        with patch("builtins.print") as log:
            self.assertEqual(await self.run_api(driver), (api.BLOCKED, "lonestar_access_blocked.png"))
        self.assertIn("Cloudflare Ray ID: 89ab01de23ab45cd", log.call_args.args[0])
        self.assertEqual(driver.visits, [])

    async def test_invalid_block_reference_is_not_logged(self):
        driver = Driver()
        driver.ray_id = "203.0.113.52"
        with patch("builtins.print") as log:
            api._log_block_reference(driver)
        log.assert_not_called()

    async def test_saved_session_works_without_configured_credentials(self):
        driver = Driver({"loggedIn": True, "unavailable": True})
        with patch.dict(os.environ, {"LONESTAR": ""}), patch.object(api, "LONESTAR_CRED", None):
            self.assertEqual(await self.run_api(driver), (api.UNAVAILABLE, "lonestar_unavailable.png"))
        self.assertEqual(driver.visits, [api.SITE_URL])

    async def test_missing_credentials_only_checks_homepage(self):
        entry = Element()
        driver = Driver({"loginEntry": entry})
        with patch.dict(os.environ, {"LONESTAR": ""}), patch.object(api, "LONESTAR_CRED", None):
            self.assertEqual(await self.run_api(driver), (api.LOGIN_FAILED, None))
        self.assertEqual(driver.visits, [api.SITE_URL])
        self.assertEqual(entry.clicks, 0)


if __name__ == "__main__":
    unittest.main()
