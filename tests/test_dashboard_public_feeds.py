import json
import socket
import threading
import unittest
from unittest.mock import MagicMock, patch

from dashboard import public_feeds as feeds


NEWS, REALPRIZE, LONESTAR = feeds.SOURCES

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item><title>Operator updates &amp; policies</title>
    <link>https://casimo.org/sweeps-report/2026-w49?utm_source=rss</link>
    <pubDate>Mon, 07 Dec 2026 12:00:00 GMT</pubDate>
    <description><![CDATA[<p>Review of public rules.</p><script>hidden()</script>]]></description></item>
  <item><title>Poisoned URL</title><link>https://other.example/sweeps-report/2026-w50</link></item>
  <item><title>Unrelated landing page</title><link>https://casimo.org/redirect/</link></item>
</channel></rss>"""
NOW = feeds._date("2026-12-08T12:00:00Z")


def post(title, excerpt, *, path="/daily-free-gold-coins/", date="2026-12-08T00:00:00"):
    return {
        "title": {"rendered": title},
        "excerpt": {"rendered": excerpt},
        "link": "https://blog.realprize.com" + path,
        "date_gmt": date,
    }


class FeedParserTests(unittest.TestCase):
    def test_rss_filters_to_trusted_publication_paths_and_plain_text(self):
        entries = feeds._parse(RSS, NEWS)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0], {
            "title": "Operator updates & policies",
            "url": "https://casimo.org/sweeps-report/2026-w49",
            "source": NEWS.name,
            "published_at": feeds._date("2026-12-07T12:00:00Z"),
            "summary": "Review of public rules.",
            "kind": "news",
        })

    def test_atom_alternate_link_and_time(self):
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Weekly report</title><link href="https://casimo.org/sweeps-report/2026-w49"/>
        <updated>2026-12-07T12:00:00Z</updated><summary>Text.</summary>
        </entry></feed>"""
        self.assertEqual(feeds._parse(atom, NEWS)[0]["kind"], "news")

    def test_refuses_dtd_or_entity_even_before_xml_parser(self):
        payload = b'<!DOCTYPE rss [<!ENTITY xx SYSTEM "file:///etc/passwd">]><rss/>'
        with self.assertRaises(ValueError):
            feeds._parse(payload, NEWS)
        with self.assertRaises((ValueError, UnicodeError)):
            feeds._parse(payload.decode().encode("utf-16"), NEWS)

    def test_operator_requires_explicit_no_purchase_and_no_wagering_and_filters_paid_promos(self):
        good = post("Free Gold Coins this week", "<p>No purchase necessary. No wagering required.</p>")
        candidates = [
            good,
            post("Free spins when you buy coins", "No purchase necessary. No wagering required."),
            post("Free spins", "No purchase necessary. Join a tournament."),
            post("Free spins", "No purchase necessary."),
            post("Free Gold Coins this week", "No wagering required."),
            post("Guide to free spins", "No purchase necessary. No wagering required."),
            post("Free spins from our VIP tier", "No purchase necessary. No wagering required."),
            post("Free spins", "No purchase necessary. No wagering required.", path="/out/redirect"),
            post("Free spins", "No purchase necessary. No wagering required.", date="bad-date"),
        ]
        self.assertEqual(len(feeds._parse(json.dumps(candidates).encode(), REALPRIZE)), 1)
        item = feeds._parse(json.dumps([good]).encode(), REALPRIZE)[0]
        self.assertEqual(item["kind"], "announcement")
        self.assertEqual(item["url"], "https://blog.realprize.com/daily-free-gold-coins/")
        self.assertEqual(item["published_at"], feeds._date("2026-12-08T00:00:00Z"))

    def test_operator_accepts_combined_explicit_no_purchase_or_play_terms(self):
        payload = json.dumps([post("Free spins", "No purchase or wagering required.")]).encode()
        self.assertEqual(len(feeds._parse(payload, REALPRIZE)), 1)

    def test_strips_auth_port_tokens_and_non_https_links_by_rejecting_url(self):
        for url in (
            "http://casimo.org/sweeps-report/2026-w49",
            "https://casimo.org@other.example/sweeps-report/2026-w49",
            "https://other.example@casimo.org/sweeps-report/2026-w49",
            "https://casimo.org:443/sweeps-report/2026-w49",
            "https://casimo.org/sweeps-report/../2026-w49",
            "https://casimo.org/sweeps-report/%2F2026-w49",
        ):
            self.assertIsNone(feeds._safe_link(url, NEWS), url)


class FeedTransportTests(unittest.TestCase):
    def test_resolver_rejects_private_and_mixed_dns_answers(self):
        public = (socket.AF_INET, None, None, None, ("1.1.1.1", 443))
        for private in ("127.0.0.1", "10.0.0.123", "169.254.169.254", "224.0.0.1"):
            entry = (socket.AF_INET, None, None, None, (private, 443))
            with patch.object(feeds.socket, "getaddrinfo", return_value=[public, entry]):
                with self.assertRaises(ValueError):
                    feeds._public_addresses("casimo.org")
        with patch.object(feeds.socket, "getaddrinfo", return_value=[public, public]):
            self.assertEqual(feeds._public_addresses("casimo.org"), ["1.1.1.1"])

    def test_rejects_all_redirects_and_size_limit(self):
        connection = MagicMock()
        with patch.object(feeds, "_public_addresses", return_value=["1.1.1.1"]), \
             patch.object(feeds, "_PinnedHTTPS", return_value=connection):
            response = connection.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "https://127.0.0.1"
            with self.assertRaises(ValueError):
                feeds._fetch(NEWS)
            connection.request.assert_called_once()
            response.status = 200
            headers = {"Content-Type": "application/rss+xml", "Content-Length": str(feeds.MAX_BYTES + 1)}
            response.getheader.side_effect = lambda key, default=None: headers.get(key, default)
            with self.assertRaises(ValueError):
                feeds._fetch(NEWS)
            response.read1.assert_not_called()

    def test_does_not_fetch_arbitrary_source_even_if_it_looks_like_feed(self):
        other = feeds.Source("Example", "https://example.com/feed/", "rss", "/.*")
        with patch.object(feeds, "_public_addresses") as dns:
            with self.assertRaises(ValueError):
                feeds._fetch(other)
            dns.assert_not_called()


class FeedCacheTests(unittest.TestCase):
    def wait_for_idle(self, cache):
        for i in range(400):
            snapshot = cache.snapshot()
            if not snapshot["refreshing"]:
                return snapshot
            threading.Event().wait(0.005)
        self.fail("feed refresh did not finish")

    def test_scheduled_refresh_is_single_worker_and_remains_nonblocking(self):
        started, release = threading.Event(), threading.Event()
        called = []

        def fetch(source):
            called.append(source)
            started.set()
            if not release.wait(2):
                raise TimeoutError()
            return RSS

        cache = feeds.PublicFeedCache(fetch=fetch, now=lambda: NOW, sources=(NEWS,))
        before = cache.snapshot()
        self.assertTrue(started.wait(1))
        self.assertTrue(before["refreshing"])
        # Recurring guides are available before the network response.
        self.assertTrue(all(x["kind"] == "guide" for x in before["freebies"]))
        self.assertTrue(cache.snapshot()["refreshing"])
        release.set()
        after = self.wait_for_idle(cache)
        self.assertEqual(called, [NEWS])
        self.assertEqual(after["updated_at"], NOW)
        self.assertEqual(after["sources"][0]["state"], "ready")
        self.assertEqual(len(after["news"]), 1)
        after["news"][0]["title"] = "mutated"
        self.assertNotEqual(cache.snapshot()["news"][0]["title"], "mutated")

    def test_failed_refresh_preserves_dated_news_and_expires_old_announcements(self):
        now = [NOW]
        fail = [False]
        payload = json.dumps([
            post("Free Gold Coins this week", "No purchase required. No play required."),
            post("Free Gold Coins a month ago", "No purchase required. No play required.",
                 path="/old-free-coins/", date="2026-10-01T00:00:00"),
        ]).encode()

        def fetch(source):
            if fail[0]:
                raise OSError("offline")
            return RSS if source is NEWS else payload

        cache = feeds.PublicFeedCache(fetch=fetch, now=lambda: now[0], sources=(NEWS, REALPRIZE), guides=())
        initial = self.wait_for_idle(cache)
        self.assertEqual(len(initial["news"]), 1)
        self.assertEqual(len(initial["freebies"]), 1)
        fail[0] = True
        now[0] += feeds.ANNOUNCEMENT_AGE + 1
        refreshed = self.wait_for_idle(cache)
        self.assertEqual(refreshed["updated_at"], NOW)
        self.assertEqual(refreshed["news"], initial["news"])
        self.assertEqual(refreshed["freebies"], [])
        self.assertEqual([src["state"] for src in refreshed["sources"]], ["stale", "stale"])


if __name__ == "__main__":
    unittest.main()
