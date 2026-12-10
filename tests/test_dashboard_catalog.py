import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from dashboard.catalog import CATALOG


ROOT = Path(__file__).resolve().parents[1]


class DashboardCatalogTests(unittest.TestCase):
    def test_order_and_names_match_readme_tables(self):
        names = []
        for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
            if not line.startswith("| "):
                continue
            columns = [cell.strip() for cell in line.split("|")[1:-1]]
            if len(columns) == 8 and columns[0] not in ("Casino", "---"):
                names.append(columns[0])
        self.assertEqual([site["name"] for site in CATALOG], names)

    def test_auto_ids_match_active_scheduler_entries(self):
        bot = (ROOT / "main.py").read_text(encoding="utf-8")
        expected = set(re.findall(r'^    CasinoLoopEntry\("([^"]+)"', bot, flags=re.MULTILINE))
        self.assertEqual({site["id"] for site in CATALOG if site["mode"] == "auto"}, expected)

    def test_ids_and_credential_keys_are_unique_and_explicit(self):
        ids = [site["id"] for site in CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        creds = set()
        for site in CATALOG:
            keys = site.get("credential_keys") or [site["credential_key"]]
            for key in filter(None, keys):
                self.assertRegex(key, r"^[A-Z][A-Z0-9_]+$")
                self.assertNotIn(key, creds)
                self.assertFalse(key.startswith(("DASHBOARD", "DISCORD", "GOOGLE")))
                creds.add(key)
            if site["mode"] in {"legacy", "tracker"}:
                self.assertIsNone(site["credential_key"])
            if site["url"] is not None:
                url = urlsplit(site["url"])
                self.assertEqual(url.scheme, "https")
                self.assertTrue(url.hostname)
                self.assertIsNone(url.username)
                self.assertIsNone(url.password)
                self.assertIsNone(url.port)
            else:
                self.assertEqual(site["mode"], "legacy")


if __name__ == "__main__":
    unittest.main()
