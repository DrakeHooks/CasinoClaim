import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch

import balance_gatherer as gatherer


LOBBY = "https://www.zulacasino.com/lobby"
CATALOG = [
    {"id": "zula", "url": LOBBY, "mode": "auto"},
    {"id": "jumbo", "url": "https://jumbo88.com/", "mode": "auto"},
    {"id": "custom", "url": "https://example.invalid/", "mode": "tracker"},
]


class BalanceGathererTests(unittest.TestCase):
    def setUp(self):
        self.sink = Mock()
        gatherer.configure_balance_gatherer(CATALOG, self.sink)
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)

    def test_shared_run_captures_only_its_site_and_ignores_invalid_values(self):
        driver = Mock()
        driver.execute_script.return_value = {"balance": 0, "redeemable": float("nan"), "GC": 955, "password": "secret"}
        gatherer.capture_shared_balance("jumbo", driver)
        self.sink.assert_called_once_with("jumbo", balance=0)
        self.assertEqual(driver.execute_script.call_args.args[1], "jumbo88.com")
        scan_count = driver.execute_script.call_count
        for site in ("custom", "zula", None):
            gatherer.capture_shared_balance(site, driver)
        self.assertEqual(driver.execute_script.call_count, scan_count)
        self.assertEqual(gatherer.manual_balance_site(type("Command", (), {"name": "fortunewins"})()), "fortunecoins")

    def test_private_browser_recorded_before_context_releases_it(self):
        driver = Mock()
        driver.execute_script.return_value = {"balance": 12, "redeemable": 3}
        browser = Mock(driver=driver)
        closed = False

        @contextmanager
        def active():
            nonlocal closed
            yield browser
            closed = True

        def recorded(*args, **kwargs):
            self.assertFalse(closed)

        self.sink.side_effect = recorded
        with gatherer.balance_browser(active(), "zula") as returned:
            self.assertIs(returned, browser)
            self.sink.assert_not_called()
        self.assertTrue(closed)
        self.sink.assert_called_once_with("zula", balance=12, redeemable=3)

    def test_zula_switch_reads_sc_then_restores_gc_but_does_not_invent_redeemable(self):
        driver, gc, sc = Mock(), Mock(), Mock()
        selected = {"selected": "gc", "sc": sc, "gc": gc}
        sc.click.side_effect = lambda: selected.update(selected="sc")
        gc.click.side_effect = lambda: selected.update(selected="gc")
        driver.execute_script.side_effect = lambda script, host: (selected.copy() if script == gatherer._ZULA_TOGGLE
                                                                    else {"balance": 8.4})
        result = gatherer._read_zula_sc_view(driver, LOBBY, pause=lambda _: None)
        self.assertEqual(result, {"balance": 8.4})
        sc.click.assert_called_once()
        gc.click.assert_called_once()
        self.assertEqual(selected["selected"], "gc")

    def test_zula_read_failure_still_restores_switch_and_keeps_existing_read(self):
        driver, gc, sc = Mock(), Mock(), Mock()
        selected = {"selected": "gc", "sc": sc, "gc": gc}
        sc.click.side_effect = lambda: selected.update(selected="sc")
        gc.click.side_effect = lambda: selected.update(selected="gc")
        def evidence(script, host):
            if script == gatherer._ZULA_TOGGLE:
                return selected.copy()
            if selected["selected"] == "sc":
                raise RuntimeError("transient")
            return {"redeemable": 4}
        driver.execute_script.side_effect = evidence
        with patch.object(gatherer.time,"sleep"), patch.object(gatherer,"_read_zula_sc_view",
            side_effect=lambda d, l: self.real_switch(d,l,pause=lambda _: None)):
            gatherer.capture_balance("zula", driver, allow_display_switch=True)
        gc.click.assert_called_once()
        self.sink.assert_called_once_with("zula", redeemable=4)

    real_switch = staticmethod(gatherer._read_zula_sc_view)

    def test_reader_or_sink_failure_does_not_interrupt_job(self):
        driver = Mock()
        driver.execute_script.side_effect = RuntimeError("closed")
        gatherer.capture_balance("zula", driver)
        self.sink.assert_not_called()
        driver.execute_script.side_effect = None
        driver.execute_script.return_value = {"balance": 2}
        self.sink.side_effect = OSError("disk")
        gatherer.capture_balance("zula", driver)
