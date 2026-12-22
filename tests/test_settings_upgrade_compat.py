"""Prove that loading the new Settings page leaves an existing install alone."""

import copy
import json
import unittest

import test_dashboard_server as fixture


class SettingsUpgradeCompatibilityTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    control = fixture.DashboardTests.control
    request = fixture.DashboardTests.request
    state = fixture.DashboardTests.state

    def test_existing_config_layout_and_credentials_survive_upgrade(self):
        # A stand-in from the previous testing build, with a custom layout
        # not showing every optional widget, one recorded outcome, and legacy
        # minute values that should not be rounded or reset on page load.
        old = self.dashboard._default_state()
        old["workspace"] = {"home": [{"id": "logs", "width": 6, "height": 4, "pinned": True}]}
        old["claim_outcomes"] = [{"id": "23456", "site_id": "zula", "status": "claimed",
                                 "timestamp": "2026-12-18T07:00:00+00:00"}]
        old["sites"][0].update({"recorded_balance": 3.24, "balance_source": "manual"})
        self.dashboard.stop()
        self.state_file.write_text(json.dumps(old, sort_keys=True))
        prior_state = self.state_file.read_bytes()
        prior_credentials = self.env_file.read_bytes()

        self.config["casinos"][0]["interval_minutes"] = 95.125
        self.config["autoauth"]["interval_minutes"] = 720
        self.config["autodataclear"]["interval_minutes"] = 2880
        prior_config = copy.deepcopy(self.config)
        self.dashboard = self.new_dashboard()
        self.assertTrue(self.dashboard.start())
        self.addCleanup(self.dashboard.stop)

        self.assertEqual(self.request("GET", "/settings")[0], 200)
        self.assertEqual(self.state()["config"], prior_config)
        self.assertEqual(self.state()["workspace"], old["workspace"])
        self.assertEqual(self.request("GET", "/api/recent-claims")[2]["entries"][0]["id"], "23456")
        self.assertEqual(self.state_file.read_bytes(), prior_state)
        self.assertEqual(self.env_file.read_bytes(), prior_credentials)
