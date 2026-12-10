"""Offline Sportzino header sampling for the authenticated browser."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from sportzino_wallet import WALLET_DOM, read_sportzino_wallet

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


class ReaderTests(unittest.TestCase):
    def test_animated_value_waits_for_stability_and_returns_zero(self):
        driver = Mock()
        driver.execute_script.side_effect = [
            {"state": "ready", "active": "sc", "amount": amount} for amount in [0.8, 0.1, 0.0, 0.0]
        ]
        self.assertEqual(read_sportzino_wallet(driver, pause=lambda _: None), (0.0, "ready"))
        self.assertEqual(driver.execute_script.call_count, 4)

    def test_switches_once_and_restores_only_the_currency_view(self):
        driver, sc, gc = Mock(), Mock(), Mock()
        driver.execute_script.side_effect = [
            {"state": "ready", "active": "gc", "switchable": sc},
            {"state": "ready", "active": "sc", "amount": 0.1},
            *[{"state": "ready", "active": "sc", "amount": 1, "switchable": gc}] * 4,
        ]
        self.assertEqual(read_sportzino_wallet(driver, allow_display_switch=True, pause=lambda _: None), (1, "ready"))
        sc.click.assert_called_once_with()
        gc.click.assert_called_once_with()

    def test_passive_scan_leaves_gold_view_unchanged(self):
        driver, sc = Mock(), Mock()
        driver.execute_script.return_value = {"state": "ready", "active": "gc", "switchable": sc}
        self.assertEqual(read_sportzino_wallet(driver, pause=lambda _: None), (None, "fallback"))
        sc.click.assert_not_called()

    def test_late_facebook_popup_is_closed_before_switching_and_reading(self):
        driver, close, sc, gc = Mock(), Mock(), Mock(), Mock()
        driver.execute_script.side_effect = [
            {"state": "social-overlay", "dismiss": close},
            {"state": "ready", "active": "gc", "switchable": sc},
            *[{"state": "ready", "active": "sc", "amount": 1.65, "switchable": gc}] * 4,
        ]
        self.assertEqual(read_sportzino_wallet(driver, allow_display_switch=True, pause=lambda _: None), (1.65, "ready"))
        close.click.assert_called_once_with()
        sc.click.assert_called_once_with()
        gc.click.assert_called_once_with()

    def test_unrecognized_close_does_not_resume_wallet_guessing(self):
        driver = Mock()
        driver.execute_script.return_value = {"state": "social-overlay", "dismiss": None}
        self.assertEqual(read_sportzino_wallet(driver, allow_display_switch=True, pause=lambda _: None),
                         (None, "social-overlay"))

    def test_gate_appearing_after_switch_stops_and_does_not_restore_through_gate(self):
        driver, sc = Mock(), Mock()
        driver.execute_script.side_effect = [
            {"state": "ready", "active": "gc", "switchable": sc},
            {"state": "protected"}, {"state": "protected"},
        ]
        self.assertEqual(read_sportzino_wallet(driver, allow_display_switch=True, pause=lambda _: None),
                         (None, "protected"))
        sc.click.assert_called_once_with()


@unittest.skipUnless(CHROMIUM, "Chromium required for rendered wallet fixtures")
class RenderedWalletTests(unittest.TestCase):
    def test_screenshot_header_and_relocated_semantic_currency_layout(self):
        js = r"""
const root=document.querySelector('main');
const probe=(html,path='/',host='sportzino.com')=>{
    root.innerHTML=html;
    const scan=new Function('location','return function(){'+FORM+'};')(
        {hostname:host,protocol:'https:',port:'',pathname:path});
    const row=scan();
    return [row.state,row.active || null,row.amount ?? null,row.switchable?.id || null];
};
const sc='<button id="sc" class="balance-switcher-button balance-switcher-button-fc balance-switcher-button-can-grow" '+
    'data-sentry-component="BalanceSwitcherButton"><span>SC</span><span style="display:none">SC</span>'+
    '<span class="balance-switcher-button-numbers"><span class="balance-switcher-button-number-placeholder">888.88</span>'+
    '<span class="balance-switcher-button-number-count-up"><span>1.00</span></span></span></button>';
const gc='<button id="gc" class="balance-switcher-button balance-switcher-button-gc" data-sentry-component="BalanceSwitcherButton">'+
    '<span>GC</span><span class="balance-switcher-button-numbers"><span>266,945,650</span></span></button>';
const ad='<article>Special Offer <button>SC 99.99 buy now</button></article>';
const page='<header><div>'+gc+sc+'</div><button>Coin Store</button></header>'+ad;
const gold=page.replace('button-gc"', 'button-gc balance-switcher-button-can-grow"')
    .replace('button-fc balance-switcher-button-can-grow"', 'button-fc"');
const modal='<section role="dialog" style="position:fixed;inset:0;background:#444">Coin Store Special Offers Store Packages</section>';
const changed='<nav><div role="tablist">'+
    '<button id="other-gc" role="tab" aria-selected="false" aria-label="GC">5000</button>'+
    '<button id="other-sc" role="tab" aria-selected="true"><img alt="SC">'+
    '<div class="completely-renamed"><span>1.19</span><span hidden>1234</span></div></button>'+
    '</div><button aria-label="Inbox">✉</button></nav>';
const compact='<nav><div>'+gc.replace('data-sentry-component="BalanceSwitcherButton"','')+
    sc.replace('<span>SC</span>','<img src="sc-mobile.svg" alt="">')
      .replace('<span>1.00</span>','<span>1.65</span>')
      .replace('data-sentry-component="BalanceSwitcherButton"','')+'</div></nav>';
const one='<nav>'+sc.replace('<span>1.00</span>','<span>1.65</span>')+'</nav>';
const collapsed='<header><div>'+
    '<button id="compact-gc" class="balance-switcher-button-gc">'+
    '<span class="balance-switcher-button-number-count-up">266,978,650</span></button>'+
    '<button id="compact-sc" class="balance-switcher-button-fc" aria-label="SC"></button>'+
    '</div><button>Coin Store</button></header>';
const floating='<header><button>Coin Store</button></header>'+
    '<div class="relocated">'+gc.replace('class="balance-switcher-button ', 'class="')+
    sc.replace('class="balance-switcher-button ', 'class="')+'</div>'+ad;
const cases=[
    probe(collapsed),probe(floating),probe(floating.replace('Coin Store','Help')),
    probe(page.replace('button-fc balance-switcher-button-can-grow','button-fc')
        .replace('>266,945,650<','>GC<')),
    probe(page),probe(gold),probe(page+modal),probe(gold+modal),probe(changed),
    probe(page.replace('<span>1.00</span>', '<span>1.00</span><span>2.00</span>')),
    probe(page.replace('header','article').replace('</header>','</article>')),
    probe(page+'<div role="dialog">Verify that you are human</div>'),
    probe(page+'<header><a href="/login">Log in</a></header>'),probe(page, '/checkout'),
    probe(page,'/','other.example'),
    probe(compact,'/casino/lobby'),probe(one,'/slots'),
    probe(one.replace('count-up','placeholder')),
];
document.querySelector('pre').textContent=JSON.stringify(cases);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "wallet.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(WALLET_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        self.assertEqual(json.loads(results[1]), [
            ["ready", "gc", None, "compact-sc"], ["ready", "sc", 1, "gc"],
            ["fallback", None, None, None], ["ready", "sc", 1, "gc"],
            ["ready", "sc", 1, "gc"], ["ready", "gc", None, "sc"],
            ["ready", "sc", 1, None], ["ready", "gc", None, None],
            ["ready", "sc", 1.19, "other-gc"],
            ["conflict", None, None, None], ["fallback", None, None, None],
            *[["protected", None, None, None]] * 4,
            ["ready", "sc", 1.65, "gc"], ["ready", "sc", 1.65, None],
            ["fallback", None, None, None],
        ])
