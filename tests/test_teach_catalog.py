"""First-party capture safety, with fake existing browser sessions only."""
import unittest
from unittest.mock import Mock, patch

# Import capture first: it must not trigger dashboard's eager Teach import.
from teach_capture import SITES, capture_enabled, catalog_rows, note_gap, observe, safe_page, sanitize
from dashboard.catalog import CATALOG


def item(role, label, scope="", **flags):
    return {"role": role, "label": label, "scope": scope,
            "enabled": True, "visible": True, **flags}


class Driver:
    def __init__(self, url, raw):
        self.current_url = url
        self.execute_script = Mock(return_value=raw)


class TeachCatalogTest(unittest.TestCase):
    def test_all_catalog_rows_in_source_order_with_supported_origin_mode(self):
        rows = catalog_rows()
        self.assertEqual([e["id"] for e in rows], [e["id"] for e in CATALOG])
        self.assertEqual([e["label"] for e in rows], [e["name"] for e in CATALOG])
        exceptions = {"stake": "manual_only", "dingdingding": "unavailable",
                      "luckyland": "unavailable", "gleaming": "unavailable"}
        for metadata, origin in zip(rows, CATALOG):
            with self.subTest(site=metadata["id"]):
                key = metadata["id"]
                self.assertIn(key, SITES)
                self.assertTrue(metadata["note"])
                self.assertEqual(metadata["capture_mode"], exceptions.get(key, "passive"))
                self.assertEqual(bool(safe_page(key, origin["url"])), key not in exceptions)
                self.assertIsNone(safe_page(key, "https://example.test/lobby"))

    def test_origin_and_path_boundaries(self):
        self.assertEqual(safe_page("globalpoker", "https://play.globalpoker.com/"),
                         "https://play.globalpoker.com/")
        self.assertEqual(safe_page("zula", "https://zulacasino.com/lobby?token=hidden#private"),
                         "https://zulacasino.com/lobby")
        self.assertEqual(safe_page("chumba", "https://lobby.chumbacasino.com/"),
                         "https://lobby.chumbacasino.com/")
        self.assertEqual(safe_page("jumbo", "https://www.jumbo88.com/games"),
                         "https://www.jumbo88.com/games")
        for site, url in (
            ("zula", "https://login.zulacasino.com/lobby"),
            ("zula", "https://www.zulacasino.com.attacker.test/lobby"),
            ("chumba", "https://login.chumbacasino.com/"),
            ("chumba", "https://lobby.chumbacasino.com/profile/first-last"),
            ("jumbo", "https://jumbo88.com/games/daily-wheel"),
            ("spree", "https://spree.com/slots/ultimate-slot"),
            ("spree", "https://spree.com/checkout"),
            ("zula", "https://www.zulacasino.com/lobby/first-last"),
            ("zula", "https://www.zulacasino.com/lobby/%2f"),
            ("zula", "https://www.zulacasino.com:8443/lobby"),
            ("zula", "\x00https://www.zulacasino.com/lobby"),
        ):
            with self.subTest(site=site, url=url):
                self.assertIsNone(safe_page(site, url))

    def test_paid_and_play_controls_are_not_wallets_or_candidates(self):
        raw = {"elements": [
            item("button", "Buy SC for $10", "Coin store"),
            item("button", "Spin the Bonus Wheel", "Daily bonus"),
            item("status", "Sweeps wallet"),
            item("heading", "Checkout reward promotion"),
            item("text", "Daily bonus password"),
            item("status", "Congratulations Jane Doe!"),
            item("status", "Your next daily bonus in 04:04:55"),
            item("text", "Welcome back Jane Doe for your daily bonus"),
            item("status", "Sweeps wallet 72"),
        ]}
        rows = sanitize("reelzappy", "https://reelzappy.com/lobby", raw)["elements"]
        self.assertEqual([row["label"] for row in rows],
                         ["Paid action", "Manual play action", "Sweeps wallet",
                          "Reward received", "Next reward"])
        self.assertTrue(all(row["unsafe"] and not row["enabled"] and not row["scope"]
                            for row in rows[:2]))
        self.assertFalse(rows[2].get("unsafe", False))

    def test_blocked_snapshots_hold_fixed_codes_only(self):
        for code in ("paid", "manual_play", "protected", ["malformed"], "unknown"):
            with self.subTest(code=code):
                observed = sanitize("zula", "https://zulacasino.com/lobby?token=secret",
                                   {"blocked": True, "review_code": code,
                                    "elements": [item("heading", "Private reward")]})
                self.assertEqual(observed["url"], "https://zulacasino.com/lobby")
                self.assertEqual(observed["elements"], [])
                self.assertEqual(observed["review_code"],
                                 code if isinstance(code, str) and code != "unknown" else "protected")

    def test_native_driver_and_seleniumbase_sample_and_boolean_result(self):
        native = Driver("https://reelzappy.com/lobby?token=private", {
            "blocked": False, "elements": [item("heading", "Daily bonus")]})
        base = Mock(spec=("get_current_url", "execute_script"))
        base.get_current_url.return_value = native.current_url
        base.execute_script.return_value = native.execute_script.return_value
        store = Mock()
        store.enqueue.return_value = True
        with patch("teach_capture._capture_store", return_value=store):
            for browser in (native, base):
                self.assertTrue(capture_enabled("reelzappy"))
                self.assertTrue(observe(browser, "reelzappy", "sample", run="r"))
                self.assertEqual(browser.execute_script.call_args.args[1],
                                 "https://reelzappy.com/lobby")
                self.assertEqual(store.enqueue.call_args.args[:2], ("reelzappy", "sample"))
            store.enqueue.return_value = False
            self.assertFalse(observe(native, "reelzappy", "sample"))
            self.assertFalse(observe(native, "reelzappy", "invalid"))
            self.assertFalse(observe(None, "reelzappy", "sample"))
            store.enqueue.return_value = True
            self.assertTrue(note_gap("reelzappy", "r"))
            store.enqueue.assert_called_with("reelzappy", "gap", None, run="r")

    def test_protected_url_is_classified_without_dom_and_unverified_origin_is_ignored(self):
        for url, code in (
            ("https://reelzappy.com/lobby/checkout/private?data=secret", "paid"),
            ("https://reelzappy.com/account/private?data=secret", "protected"),
            ("https://reelzappy.com/login?data=secret", None),
            ("https://reelzappy.com/login/verify?data=secret", "protected"),
            ("https://reelzappy.com/games/private?data=secret", "manual_play"),
            ("https://reelzappy.com/lobby/first-last?data=secret", None),
            ("https://verify.reelzappy.com/account/private", None),
        ):
            with self.subTest(url=url):
                browser = Driver(url, {})
                store = Mock()
                store.enqueue.return_value = True
                with patch("teach_capture._capture_store", return_value=store):
                    self.assertEqual(observe(browser, "reelzappy", "sample"), bool(code))
                browser.execute_script.assert_not_called()
                if code:
                    self.assertEqual(store.enqueue.call_args.args[2], {
                        "url": "https://reelzappy.com/lobby", "blocked": True,
                        "review_code": code, "elements": [],
                    })
                else:
                    store.enqueue.assert_not_called()

    def test_capture_disabled_or_excluded_skips_browser(self):
        browser = Mock()
        with patch("teach_capture._capture_store", return_value=None):
            self.assertFalse(capture_enabled("reelzappy"))
            self.assertFalse(observe(browser, "reelzappy", "sample"))
            self.assertFalse(note_gap("reelzappy", "r"))
        with patch.dict("os.environ", {"DASHBOARD_PASSWORD": "fixture"}):
            self.assertFalse(capture_enabled("stake"))
            self.assertFalse(observe(browser, "stake", "sample"))
            self.assertFalse(observe(browser, "dingdingding", "sample"))
        self.assertEqual(browser.mock_calls, [])


if __name__ == "__main__":
    unittest.main()
