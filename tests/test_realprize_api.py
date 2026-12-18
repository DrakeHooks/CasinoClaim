import os
import unittest
from unittest.mock import AsyncMock, patch

import realprizeAPI as api


PNG = b"\x89PNG\r\n\x1a\nfixture"


class Element:
    def __init__(self, on_click=None):
        self.id = id(self)
        self.on_click = on_click
        self.clicks = 0
        self.value = ""

    def click(self):
        self.clicks += 1
        if self.on_click:
            self.on_click()

    def clear(self):
        self.value = ""

    def send_keys(self, value):
        self.value += value


class Driver:
    def __init__(self):
        self.login = {}
        self.daily = {}
        self.visits = []
        self.screenshots = 0
        self.on_get = None
        self.fail_screenshot = False

    def get(self, url):
        self.visits.append(url)
        if self.on_get:
            self.on_get(url)

    def execute_script(self, script):
        if script == api._LOGIN_SCAN:
            return self.login
        if script == api._DAILY_SCAN:
            return self.daily
        return None

    def get_screenshot_as_png(self):
        self.screenshots += 1
        if self.fail_screenshot:
            raise RuntimeError("fixture capture failure")
        return PNG


class Channel:
    def __init__(self):
        self.messages = []

    async def send(self, message, *, file=None):
        self.messages.append((message, None if file is None else file.filename))
        if file:
            assert file.fp.read() == PNG


class RealPrizeFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Driver()
        self.channel = Channel()
        for replacement in (
            patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
            patch.dict(os.environ, {"REALPRIZE": "person@example.test:p:a:ss"}),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    async def run_api(self):
        await api.realprize_casino(None, self.driver, self.channel)
        self.assertEqual(len(self.channel.messages), 2)
        self.assertEqual(self.channel.messages[0], ("Launching **Real Prize**…", None))
        return self.channel.messages[1]

    def daily_action(self, element, phase="daily", **other):
        self.driver.daily = {"candidate": {"element": element, "phase": phase}, "modal": True, **other}

    def form(self, login_result):
        email, password = Element(), Element()
        submit = Element(lambda: setattr(self.driver, "login", login_result))
        return {"email": email, "password": password, "submit": submit, "ready": True}

    async def test_current_login_and_collected_transition_attach_screenshot(self):
        form = self.form({"auth": True})
        entry = Element(lambda: setattr(self.driver, "login", {"form": form}))
        self.driver.login = {"entry": entry}
        collect = Element(lambda: setattr(self.driver, "daily", {"collected": True}))
        self.daily_action(collect)
        status = await self.run_api()
        self.assertEqual(status, (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual(entry.clicks, 1)
        self.assertEqual(form["email"].value, "person@example.test")
        self.assertEqual(form["password"].value, "p:a:ss")
        self.assertEqual(form["submit"].clicks, 1)
        self.assertEqual(collect.clicks, 1)
        self.assertEqual(self.driver.screenshots, 1)

    async def test_fallback_login_hash(self):
        form = self.form({"auth": True})
        self.driver.on_get = lambda url: setattr(self.driver, "login", {"form": form}) if url == api.LOGIN_URL else None
        self.driver.daily = {"collected": True}
        self.assertEqual(await self.run_api(), (api.UNAVAILABLE, "realprize_unavailable.png"))
        self.assertEqual(self.driver.visits, [api.SITE_URL, api.LOGIN_URL])

    async def test_existing_session_can_report_preclaimed_without_credentials(self):
        self.driver.login = {"auth": True}
        self.driver.daily = {"collected": True}
        with patch.dict(os.environ, {"REALPRIZE": ""}):
            self.assertEqual(await self.run_api(), (api.UNAVAILABLE, "realprize_unavailable.png"))
        self.assertEqual(self.driver.visits, [api.SITE_URL])

    async def test_auth_failure_never_claims_or_screenshots_credentials(self):
        form = self.form({"error": True})
        self.driver.login = {"form": form}
        collect = Element()
        self.daily_action(collect)
        self.assertEqual(await self.run_api(), (api.LOGIN_FAILED, None))
        self.assertEqual(form["submit"].clicks, 1)
        self.assertEqual(collect.clicks, 0)
        self.assertEqual(self.driver.screenshots, 0)

    async def test_visible_challenge_stops_before_login_fill(self):
        form = self.form({"auth": True})
        self.driver.login = {"form": form, "challenge": True}
        self.assertEqual(await self.run_api(), (api.LOGIN_FAILED, None))
        self.assertEqual(form["email"].value, "")
        self.assertEqual(form["submit"].clicks, 0)

    async def test_stale_receipt_does_not_verify(self):
        self.driver.login = {"auth": True}
        collect = Element()
        self.daily_action(collect, receipts=["daily bonus successfully collected"])
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_legacy_second_collect_without_receipt_does_not_verify(self):
        self.driver.login = {"auth": True}
        final = Element(lambda: setattr(self.driver, "daily", {}))
        initial = Element(lambda: self.daily_action(final, "legacy-finish"))
        self.daily_action(initial, "legacy")
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual(initial.clicks, 1)
        self.assertEqual(final.clicks, 1)

    async def test_day_seven_followup_can_arrive_after_daily_receipt(self):
        self.driver.login = {"auth": True}
        follow = Element(lambda: setattr(self.driver, "daily", {"followUp": {"confirmed": True}}))
        primary = Element(lambda: setattr(self.driver, "daily", {"collected": True}))
        self.daily_action(primary)
        with patch.object(api.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            async def show_delayed_dialog(_):
                if sleep.await_count == 3:
                    self.driver.daily = {"followUp": {"element": follow}}
            sleep.side_effect = show_delayed_dialog
            self.assertEqual(await self.run_api(), (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual((primary.clicks, follow.clicks), (1, 1))

    async def test_day_seven_without_fresh_daily_click_is_left_alone(self):
        self.driver.login = {"auth": True}
        follow = Element()
        self.driver.daily = {"followUp": {"element": follow}}
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual(follow.clicks, 0)

    async def test_day_seven_unconfirmed_click_is_not_repeated(self):
        self.driver.login = {"auth": True}
        follow = Element()
        primary = Element(lambda: setattr(self.driver, "daily", {
            "followUp": {"element": follow},
        }))
        self.daily_action(primary)
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual((primary.clicks, follow.clicks), (1, 1))

    async def test_failed_collect_is_not_repeated(self):
        self.driver.login = {"auth": True}
        def failed_click():
            raise api.WebDriverException("fixture click error")
        collect = Element(failed_click)
        self.daily_action(collect)
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_post_login_rescans_between_two_popups_and_daily_prize(self):
        self.driver.login = {"auth": True}
        collect = Element(lambda: setattr(self.driver, "daily", {"collected": True}))
        promo = Element(lambda: self.daily_action(collect))
        cookie = Element(lambda: setattr(self.driver, "daily", {"popup": {"kind": "promotion", "element": promo}}))
        self.driver.daily = {"popup": {"kind": "cookie consent", "element": cookie}}
        self.assertEqual(await self.run_api(), (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual((cookie.clicks, promo.clicks, collect.clicks), (1, 1, 1))

    async def test_reused_close_control_can_dismiss_a_new_popup(self):
        self.driver.login = {"auth": True}
        collect = Element(lambda: setattr(self.driver, "daily", {"collected": True}))
        def next_state():
            if close.clicks == 1:
                self.driver.daily = {"popup": {"kind": "promotion", "element": close, "key": 20}}
            else:
                self.daily_action(collect)
        close = Element(next_state)
        self.driver.daily = {"popup": {"kind": "promotion", "element": close, "key": 10}}
        self.assertEqual(await self.run_api(), (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual((close.clicks, collect.clicks), (2, 1))

    async def test_stuck_popup_is_not_clicked_repeatedly(self):
        self.driver.login = {"auth": True}
        close = Element()
        collect = Element()
        self.daily_action(collect, popup={"kind": "promotion", "element": close})
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual((close.clicks, collect.clicks), (1, 0))

    async def test_manual_verification_has_no_click_or_screenshot(self):
        self.driver.login = {"auth": True}
        collect = Element()
        self.daily_action(collect, manual="verification or account prompt")
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, None))
        self.assertEqual((collect.clicks, self.driver.screenshots), (0, 0))

    async def test_no_safe_popup_dismissal_does_not_use_background_collected(self):
        self.driver.login = {"auth": True}
        self.driver.daily = {"popup": {"kind": "unrecognized dialog"}, "collected": True}
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))

    async def test_receipt_dialog_after_collect_verifies_without_closing_receipt(self):
        self.driver.login = {"auth": True}
        close = Element()
        collect = Element(lambda: setattr(self.driver, "daily", {
            "popup": {"kind": "unrecognized dialog", "element": close},
            "receipts": ["daily prize was collected"],
        }))
        self.daily_action(collect)
        self.assertEqual(await self.run_api(), (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual((collect.clicks, close.clicks), (1, 0))

    async def test_settled_signed_in_lobby_without_daily_popup_is_unavailable(self):
        self.driver.login = {"auth": True}
        self.driver.daily = {"lobbyReady": True}
        self.assertEqual(await self.run_api(), (api.UNAVAILABLE, "realprize_unavailable.png"))
        self.assertGreaterEqual(api.asyncio.sleep.await_count, api.LOBBY_STABLE_POLLS)

    async def test_late_daily_popup_still_collects_before_timeout(self):
        self.driver.login = {"auth": True}
        self.driver.daily = {"lobbyReady": True}
        collect = Element(lambda: setattr(self.driver, "daily", {"collected": True}))

        async def reveal_after_lobby(*_):
            if api.asyncio.sleep.await_count == api.LOBBY_STABLE_POLLS + 2:
                self.daily_action(collect)

        api.asyncio.sleep.side_effect = reveal_after_lobby
        self.assertEqual(await self.run_api(), (api.CLAIMED, "realprize_claimed.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_unconfirmed_collect_never_becomes_unavailable_on_lobby(self):
        self.driver.login = {"auth": True}
        collect = Element(lambda: setattr(self.driver, "daily", {"lobbyReady": True}))
        self.daily_action(collect)
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))
        self.assertEqual(collect.clicks, 1)

    async def test_daily_popup_without_usable_collect_remains_unverified(self):
        self.driver.login = {"auth": True}
        self.driver.daily = {"modal": True, "lobbyReady": True}
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, "realprize_unverified.png"))

    async def test_missing_ui_and_screenshot_failure_keep_unverified_status(self):
        self.driver.login = {"auth": True}
        self.driver.fail_screenshot = True
        self.assertEqual(await self.run_api(), (api.UNVERIFIED, None))


if __name__ == "__main__":
    unittest.main()
