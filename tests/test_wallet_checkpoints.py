"""Wallet observation is between existing lobby and rewards stages."""
from contextlib import asynccontextmanager
import unittest
from unittest import mock

import fortunecoinsAPI as fortune
import sportzinoAPI as sportzino


class FortuneCheckpointTests(unittest.TestCase):
    def test_checkpoint_after_lobby_cleanup_before_rewards_navigation(self):
        browser = mock.Mock()
        stages = []
        with mock.patch.multiple(
            fortune,
            login_fortunewins=mock.Mock(return_value=True),
            login_form_visible=mock.Mock(return_value=False),
            accept_cookie_banner=mock.Mock(),
            wait_ready=mock.Mock(),
            sleep=mock.Mock(),
            close_popups=mock.Mock(side_effect=lambda _: stages.append("cleaned")),
            checkpoint_wallet=mock.Mock(side_effect=lambda *_: stages.append("checkpoint")),
            open_coin_store=mock.Mock(side_effect=lambda _: stages.append("store") or False),
        ):
            self.assertEqual(fortune.run_claim_flow(browser), "store_failed")
            fortune.checkpoint_wallet.assert_called_once_with("fortunecoins", browser)
            self.assertEqual(stages, ["cleaned", "checkpoint", "store"])

    def test_no_checkpoint_after_login_redirect_loses_session(self):
        browser = mock.Mock()
        with mock.patch.multiple(
            fortune,
            login_fortunewins=mock.Mock(return_value=True),
            login_form_visible=mock.Mock(side_effect=[False, True]),
            wait_ready=mock.Mock(),
            sleep=mock.Mock(),
            accept_cookie_banner=mock.Mock(),
            checkpoint_wallet=mock.Mock(),
            open_coin_store=mock.Mock(),
        ):
            self.assertEqual(fortune.run_claim_flow(browser), "login_failed")
            fortune.checkpoint_wallet.assert_not_called()
            fortune.open_coin_store.assert_not_called()


class SportzinoCheckpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_lobby_checkpoint_is_before_store_and_never_on_lost_session(self):
        for lost in (False, True):
            with self.subTest(lost=lost):
                browser = mock.Mock()
                evidence = mock.Mock(send=mock.AsyncMock())
                stages = []

                @asynccontextmanager
                async def local_browser(_):
                    yield browser, evidence

                with mock.patch.multiple(
                    sportzino,
                    read_login=lambda _: "unused:fixture",
                    _report_browser_errors=local_browser,
                    _login=mock.Mock(return_value={"status": "authenticated"}),
                    _page_snapshot=mock.Mock(return_value={"url": sportzino.HOME_URL}),
                    _handle_cookie_consent=mock.Mock(),
                    _close_popups_before_rewards=mock.Mock(),
                    _is_login_page=mock.Mock(return_value=lost),
                    checkpoint_wallet=mock.Mock(side_effect=lambda *_: stages.append("checkpoint")),
                    capture_sportzino_header=mock.Mock(side_effect=lambda _: stages.append("balance")),
                    _open_rewards=mock.Mock(side_effect=lambda _: stages.append("store") or False),
                    _current_state=mock.Mock(return_value={"status": "ready"}),
                ):
                    await sportzino.Sportzino(None, None, mock.Mock())
                    evidence.send.assert_awaited_once()
                    if lost:
                        sportzino.checkpoint_wallet.assert_not_called()
                        sportzino.capture_sportzino_header.assert_not_called()
                        sportzino._open_rewards.assert_not_called()
                        self.assertEqual(stages, [])
                    else:
                        sportzino.checkpoint_wallet.assert_called_once_with("sportzino", browser)
                        sportzino.capture_sportzino_header.assert_called_once_with(browser)
                        self.assertEqual(stages, ["checkpoint", "balance", "store"])
