"""Fresh dashboard setup wizard never reads or replaces existing credentials."""

from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import tempfile
import unittest


SPEC = spec_from_file_location("setup_dashboard", Path(__file__).parents[1] / "ops/setup-dashboard.py")
SETUP = module_from_spec(SPEC)
SPEC.loader.exec_module(SETUP)
PASSWORD = "FixturePassword.not-production"


class SetupTests(unittest.TestCase):
    def test_fresh_setup_is_private_and_needs_no_discord(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = SETUP.create_settings(root, lambda _: PASSWORD)
            self.assertEqual(os.stat(env).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(env.parent).st_mode & 0o777, 0o700)
            self.assertEqual(env.read_text().splitlines(), [
                "DASHBOARD_USERNAME=admin", f"DASHBOARD_PASSWORD={PASSWORD}",
                "DASHBOARD_ORIGIN=http://127.0.0.1:8787",
            ])
            with self.assertRaises(ValueError):
                SETUP.create_settings(root, lambda _: self.fail("Must not prompt on an existing install"))

    def test_existing_legacy_or_unsafe_paths_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = root / ".env"
            env.write_text("existing settings")
            with self.assertRaises(ValueError):
                SETUP.create_settings(root, lambda _: self.fail("Must not prompt on an existing install"))
            self.assertEqual(env.read_text(), "existing settings")
            env.unlink()
            (root / "dashboard-secrets").symlink_to(root)
            with self.assertRaises(ValueError):
                SETUP.create_settings(root, lambda _: self.fail("Must not prompt when target is a symlink"))

    def test_mismatched_or_unsafe_password_creates_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for choices in ((PASSWORD, PASSWORD + "x"), (PASSWORD + "#",)):
                values = iter(choices)
                with self.assertRaises(ValueError):
                    SETUP.create_settings(root, lambda _: next(values))
                self.assertEqual(list(root.iterdir()), [])
