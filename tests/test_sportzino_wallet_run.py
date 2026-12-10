"""Wallet recording across the authenticated Sportzino browser handoff."""
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import balance_gatherer as wallets
from dashboard.catalog import CATALOG


class SportzinoWalletRunTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.events = Mock(), Mock()
        wallets.configure_balance_gatherer(CATALOG, self.sink, self.events)
        self.addCleanup(wallets.configure_balance_gatherer, [], None)
        self.browser = SimpleNamespace(driver=Mock())

    def test_save_before_rewards_then_save_the_updated_wallet_after_result(self):
        with patch("sportzino_wallet.read_sportzino_wallet",
                   side_effect=[(1.0, "ready"), (2.0, "ready")]) as read:
            with wallets.balance_browser(nullcontext(self.browser), "sportzino"):
                wallets.capture_sportzino_header(self.browser)
                self.sink.assert_called_once_with("sportzino", balance=1.0)
                self.events.assert_any_call("wallet_sportzino_before", "sportzino")
            self.assertEqual(read.call_args_list, [call(self.browser.driver, allow_display_switch=True)] * 2)
            self.assertEqual(self.sink.call_args_list,
                             [call("sportzino", balance=1.0), call("sportzino", balance=2.0)])
            self.events.assert_any_call("wallet_sportzino_after", "sportzino")

    def test_unchanged_balance_does_not_write_twice(self):
        with patch("sportzino_wallet.read_sportzino_wallet", return_value=(0, "ready")):
            with wallets.balance_browser(nullcontext(self.browser), "sportzino"):
                wallets.capture_sportzino_header(self.browser)
        self.sink.assert_called_once_with("sportzino", balance=0)
        self.events.assert_any_call("wallet_sportzino_unchanged", "sportzino")

    def test_protected_post_claim_leaves_verified_lobby_value_alone(self):
        with (patch("sportzino_wallet.read_sportzino_wallet",
                    side_effect=[(1.0, "ready"), (None, "protected")]),
              patch.object(wallets, "_prepare_post_claim_wallet") as recover):
            with wallets.balance_browser(nullcontext(self.browser), "sportzino"):
                wallets.capture_sportzino_header(self.browser)
        self.sink.assert_called_once_with("sportzino", balance=1.0)
        self.events.assert_any_call("wallet_protected", "sportzino")
        recover.assert_not_called()

    def test_recovers_post_claim_wallet_if_header_only_renders_in_lobby(self):
        with (patch("sportzino_wallet.read_sportzino_wallet",
                    side_effect=[(1.0, "ready"), (None, "fallback"), (2.0, "ready")]),
              patch.object(wallets, "_prepare_post_claim_wallet", return_value=True) as recover):
            with wallets.balance_browser(nullcontext(self.browser), "sportzino"):
                wallets.capture_sportzino_header(self.browser)
        recover.assert_called_once()
        self.sink.assert_called_with("sportzino", balance=2.0)
