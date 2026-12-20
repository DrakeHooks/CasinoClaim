import json
import os
import unittest
from unittest.mock import Mock

from teach_popup import CLOSED_PROMO, SCAN_PROMO, popup_closed, popup_key, scan_popup

URL = "https://reelzappy.com/lobby"


def sample(**updates):
    return {"url": URL, "title": "Special Wheel Offer!", "kind": "paid_wheel_offer",
            "close_label": "Close", "target": Mock(), "panel": Mock(),
            "document_key": "123.45:fixture", **updates}


class TeachPopupTest(unittest.TestCase):
    def test_popup_key_canonicalizes_non_runtime_fields_only(self):
        row = sample()
        key = popup_key(row)
        self.assertEqual(json.loads(key), [URL, "special wheel offer", "close", "paid_wheel_offer"])
        self.assertEqual(popup_key(sample(title=" special  wheel offer ", close_label="×")), key)
        for fields in ({"url": "https://unknown.example/lobby"},
                       {"url": URL + "?private=yes"}, {"url": "https://reelzappy.com/checkout"},
                       {"title": "Jane Doe wheel offer"}, {"title": "Wheel Offer $4.99"},
                       {"title": "Verify identity"}, {"selector": "#raw"},
                       {"close_label": "Continue"}, {"kind": "other"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                popup_key(sample(**fields))

    def test_selenium_and_seleniumbase_only_receive_allowlisted_routes(self):
        for wrapper in (False, True):
            with self.subTest(wrapper=wrapper):
                browser = Mock(spec=("get_current_url","execute_script") if wrapper else
                               ("current_url","execute_script"))
                if wrapper:
                    browser.get_current_url.return_value = URL + "?session=private"
                else:
                    browser.current_url = URL + "?session=private"
                row = sample()
                browser.execute_script.return_value = row
                self.assertIs(scan_popup(browser, "reelzappy"), row)
                browser.execute_script.assert_called_once_with(SCAN_PROMO, URL)
                self.assertEqual(row["target"].mock_calls, [])
        browser = Mock(spec=("current_url","execute_script"))
        for url in ("https://example.com/lobby", "https://reelzappy.com/lobby/login",
                    "https://reelzappy.com/games/interactive"):
            browser.current_url = url
            self.assertIsNone(scan_popup(browser, "reelzappy"))
        browser.execute_script.assert_not_called()

    def test_scan_drops_malformed_result_from_browser(self):
        b = Mock(spec=("current_url","execute_script"))
        b.current_url = URL
        for row in (None, [], sample(target=None), sample(panel=None), sample(document_key=None),
                    sample(url="https://reelzappy.com/"), sample(unknown="raw")):
            b.execute_script.return_value = row
            self.assertIsNone(scan_popup(b, "reelzappy"))

    def test_closed_proof_requires_exact_same_route_and_true_boolean(self):
        b = Mock(spec=("current_url","execute_script"))
        row = sample()
        b.current_url = URL
        b.execute_script.return_value = True
        self.assertTrue(popup_closed(b, "reelzappy", row))
        b.execute_script.assert_called_once_with(CLOSED_PROMO, URL, row["document_key"], row["panel"])
        b.execute_script.return_value = 1
        self.assertFalse(popup_closed(b, "reelzappy", row))
        b.execute_script.reset_mock()
        b.current_url = "https://reelzappy.com/promotions"
        self.assertFalse(popup_closed(b, "reelzappy", row))
        b.execute_script.assert_not_called()
        self.assertEqual(row["target"].mock_calls, [])


class PopupDOMTest(unittest.TestCase):
    def test_rendered_ads_refuse_multiple_close_protection_purchase_and_active_play(self):
        # Fixture only. All browser requests are intercepted before navigation.
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Optional Playwright unavailable")
        chromium = os.environ.get("CHROMIUM")
        if not chromium or not os.path.isfile(chromium):
            self.skipTest("Set CHROMIUM to run the optional offline DOM fixture")
        close = '<button type="button" aria-label="Close">×</button>'

        def ad(body='<p>Limited-time promotion. Special Wheel Offer for $4.99.</p>'
                    '<button type="button">Spin</button>',
               control=close, title="Special Wheel Offer!"):
            return f"<dialog open><h2>{title}</h2>{body}{control}</dialog>"

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium, headless=True, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                fixture = ""
                page.route("**/*", lambda route: (
                    route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html>" + fixture)
                    if route.request.url == URL else route.abort()))

                def scan(html, expected=URL):
                    nonlocal fixture
                    fixture = html
                    page.goto(URL)
                    return page.evaluate("""([code,url])=>{
                        const found=new Function(code)(url);
                        return found && {kind:found.kind,title:found.title,
                            button:found.target.textContent,
                            isPanel:found.panel===document.querySelector('dialog'),
                            key:found.document_key};
                    }""", [SCAN_PROMO, expected])

                seen = scan(ad())
                self.assertEqual(seen["kind"], "paid_wheel_offer")
                self.assertEqual(seen["button"], "×")
                self.assertTrue(seen["isPanel"])
                proof = page.evaluate("""([code,url,key])=>{
                    const test=new Function(code), dlg=document.querySelector('dialog');
                    const before=test(url,key,dlg);
                    dlg.hidden=true; // change only mock page state, never interact with a site
                    const after=test(url,key,dlg);
                    const wrongDoc=test(url,'invalid doc',dlg);
                    dlg.hidden=false;
                    dlg.removeAttribute('open');
                    dlg.style.display='block';
                    const wrongPanel=test(url,key,dlg);
                    return {before,after,wrongDoc,wrongPanel};
                }""", [CLOSED_PROMO, URL, seen["key"]])
                self.assertEqual(proof, {"before": False, "after": True,
                                         "wrongDoc": False, "wrongPanel": False})
                self.assertEqual(scan(ad(title="Spring Promotion", body="<p>Limited-time sale.</p>"))["kind"], "promo")
                self.assertIsNone(scan(ad(), expected="https://reelzappy.com/promotions"))

                blocked = [
                    ad() + "<dialog open><h2>Other Offer</h2></dialog>",
                    ad(control=close + '<button type="button">Dismiss</button>'),
                    ad(control='<button type="button" aria-label="Close">Purchase</button>'),
                    ad(control='<a href="/checkout" aria-label="Close">×</a>'),
                    ad(control='<form action="/checkout"><button>Close</button></form>'),
                    ad(control='<button disabled type="button">Close</button>'),
                    ad(control='<button data-url="/checkout" type="button">Close</button>'),
                    ad(control="""<button type="button" onclick="location.assign('/checkout')">Close</button>"""),
                    ad(control='<button type="button">Continue</button>'),
                    ad(body='<p>Welcome to the daily bonus game.</p><button type="button">Spin</button>'),
                    ad(body='<p>Special offer. Free daily wheel.</p><button type="button">Spin</button>'),
                    ad(body='<p>Special offer $4.99. Bet amount. Active wager.</p>'),
                    ad(body='<p>Special offer $4.99. Wheel. Confirm purchase.</p>'),
                    ad(body='<p>Special offer. Verify your identity or age to continue.</p>'),
                    ad(body='<p>Special offer. Date of birth.</p>'),
                    ad(body='<p>Special offer. Enable location to continue.</p>'),
                    ad(body='<p>Special offer. Sign in to continue.</p>'),
                    ad(title='John Private Wheel Offer'),
                    '<input type="password" value="never read">' + ad(),
                    '<h1>Checkout</h1>' + ad(),
                    '<h1>Verify you are human</h1>' + ad(),
                    '<div data-game-active="true">Running game</div>' + ad(),
                    ad(body='<p>Special offer. ' + 'A' * 1000 + ' Checkout.</p>'),
                    ad(control=close + '<button hidden>Close</button>' * 100),
                ]
                for index, html in enumerate(blocked):
                    with self.subTest(index=index):
                        self.assertIsNone(scan(html))
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
