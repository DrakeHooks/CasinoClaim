"""Offline cache boundary checks using the packaged fonts."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dashboard import font_library as fonts


class FontCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "dashboard-fonts"
        self.slug = fonts.catalog_payload()["fonts"][0]["id"]
        self.filename = self.slug + ".woff2"
        self.payload = (Path(fonts.__file__).parent / "static/fonts/inter-latin-wght-normal.woff2").read_bytes()
        download = patch.object(fonts, "_download", return_value=self.payload)
        self.download = download.start()
        self.addCleanup(download.stop)

    def test_rejects_non_catalog_ids_before_io(self):
        for slug in (None, [], {}, False, "missing-font-id", "../bad", "/absolute", self.slug + ".woff2",
                     "a%2fb", "a\\b", self.slug + "\n", self.slug + "\0"):
            with self.subTest(slug=slug):
                self.assertIsNone(fonts.read_cached_font(self.root, slug))
                with self.assertRaises(fonts.FontLibraryError):
                    fonts.install_font(self.root, slug)
        self.download.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_does_not_follow_symlink_for_directory_or_entry(self):
        outside = self.root / "other"
        outside.mkdir()
        original = outside / self.filename
        original.write_bytes(self.payload)
        self.cache.symlink_to(outside, target_is_directory=True)
        self.assertIsNone(fonts.read_cached_font(self.root, self.slug))
        with self.assertRaises(fonts.FontLibraryError):
            fonts.install_font(self.root, self.slug)
        self.download.assert_not_called()

        self.cache.unlink()
        self.cache.mkdir()
        entry = self.cache / self.filename
        entry.symlink_to(original)
        self.assertIsNone(fonts.read_cached_font(self.root, self.slug))
        fonts.install_font(self.root, self.slug)
        self.assertFalse(entry.is_symlink())
        self.assertEqual(original.read_bytes(), self.payload)
        self.assertEqual(fonts.read_cached_font(self.root, self.slug), self.payload)

    def test_renaming_cache_during_download_cannot_redirect_publication(self):
        other = self.root / "other"
        other.mkdir()
        moved = self.root / "moved"

        def swap(_url):
            self.cache.rename(moved)
            self.cache.symlink_to(other, target_is_directory=True)
            return self.payload

        self.download.side_effect = swap
        fonts.install_font(self.root, self.slug)
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual((moved / self.filename).read_bytes(), self.payload)
        self.assertIsNone(fonts.read_cached_font(self.root, self.slug))

    def test_cache_cleanup_on_failure_and_retry(self):
        self.cache.mkdir()
        entry = self.cache / self.filename
        entry.write_bytes(b"invalid")
        with patch.object(os, "replace", side_effect=OSError("unavailable")):
            with self.assertRaises(fonts.FontLibraryError):
                fonts.install_font(self.root, self.slug)
        self.assertEqual(list(self.cache.iterdir()), [entry])
        self.assertEqual(entry.read_bytes(), b"invalid")
        fonts.install_font(self.root, self.slug)
        self.assertEqual(entry.stat().st_mode & 0o777, 0o600)
        self.assertEqual(fonts.read_cached_font(self.root, self.slug), self.payload)
