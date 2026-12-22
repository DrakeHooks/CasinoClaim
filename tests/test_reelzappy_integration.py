import asyncio
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from unittest.mock import AsyncMock, Mock, patch

import pytest

from dashboard.bot_bridge import countdown_event
from dashboard.catalog import CATALOG
from dashboard.claim_outcomes import ClaimOutcomeParser
import reelzappyAPI as api


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@pytest.mark.skipif(not CHROMIUM, reason="Chromium required for rendered login and Coin Store fixtures")
def test_real_login_markup_and_daily_card_not_social_or_checkout(tmp_path):
    fixture = tmp_path / "reelzappy.html"
    fixture.write_text(
        "<!doctype html><main></main><pre></pre><script>const FORM="
        + json.dumps(api.REELZAPPY_DOM) + r""";
const main=document.querySelector('main');
const render=(page,action,path='/lobby',origin='https://reelzappy.com')=>{
    main.innerHTML=page;
    const result=new Function('location','return function(){'+FORM+'};')({origin,pathname:path})(action);
    return result instanceof Element ? result.id : result;
};
const login='<form class="rz-auth-form" novalidate action="https://reelzappy.com/login">'+
    '<input type="email" autocomplete="username" id="login-v2-email">'+
    '<input type="password" autocomplete="current-password"><button type="submit" class="rz-auth-form__submit">'+
    '<span class="rz-btn__label">Log in</span><span aria-hidden="true">_ Log in _</span></button></form>';
const card=(extra='',timer='')=>'<article class="daily-bonus-card"><h3>Progressive Daily Bonus</h3>'+
    '<button id="daily" class="daily-bonus-collect-button" '+extra+'>Collect</button>'+timer+'</article>';
const social='<article><h3>Facebook Friendly</h3><button id="social">Collect</button></article>';
const store=cards=>'<div role="dialog"><h2>Coin Store</h2>'+cards+'</div>';
const receipt='<div role="dialog"><h2>Congratulations!</h2><p>You received free reward coins.</p><button>Start Playing</button></div>';
const safeLogin=render(login,'login','/login');
document.querySelector('pre').textContent=JSON.stringify([
    safeLogin?.ready,
    render(login.replace('type="submit"','type="submit" formaction="https://accounts.google.com/signin"'),'login','/login'),
    render(login+'<iframe title="reCAPTCHA challenge"></iframe>','login','/login')?.blocked,
    render(store(social+card()),'collect'),
    render(store(card()+social),'collect'),
    render(store(card('disabled','<span>Next reward in 12:30:00</span>')+social),'daily'),
    render(store(social),'collect'),
    render(store(card()+card()),'collect'),
    render(store(card())+'<div role="dialog"><h2>Checkout</h2></div>','collect')?.blocked,
    render(receipt.replace('Congratulations!', 'Daily Bonus claimed!'),'receipts')?.length,
    render(receipt,'receipts')?.length,
    render(receipt.replace('Congratulations!', 'Daily Bonus claimed! Facebook reward'),'receipts')?.length,
    render(store(card()),'collect','/lobby','https://other.example')?.blocked
]);
</script>""",
        encoding="utf-8",
    )
    p = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                       check=True, capture_output=True, text=True, timeout=30)
    values = json.loads(re.search(r"<pre>(.*?)</pre>", p.stdout, re.S)[1])
    assert values == [
        True, None, "verification or protected dialog", "daily", "daily",
        {"store": True, "daily": True, "candidates": 1, "enabled": False, "locked": True, "timer": "12:30:00"},
        None, None, "verification or protected dialog", 1, 0, 0, "protected or unexpected page",
    ]


def test_catalog_credential_key_and_standard_dash_events():
    site = next(row for row in CATALOG if row["id"] == "reelzappy")
    assert site["mode"] == "auto"
    assert site["credential_key"] == "REELZAPPY"
    parser = ClaimOutcomeParser({item["id"]: item["name"] for item in CATALOG})
    assert parser.parse(api.CLAIMED) == ("reelzappy", "claimed")
    assert parser.parse(api.UNVERIFIED + "\nHuman verification.") == ("reelzappy", "unverified")
    assert countdown_event("Next Reel Zappy Bonus Available in: 01:02:03", now=100) == ("reelzappy", 3823)


@pytest.mark.parametrize("text,out", [
    ("23:05:02", "23:05:02"), ("1H 05M 45s", "01:05:45"), ("03S", "00:00:03"), ("4 hours 5 min", "04:05:00"),
    ("23:99:00", None), ("00:00:00", None), ("buy now 02:05:02", None),
])
def test_timer_validation(text, out):
    assert api._timer(text) == out


def test_gate_stops_without_wallet_claim_or_credentials_interaction():
    sb = Mock()
    sb.get_current_url.return_value = api.LOGIN_URL
    with (patch.object(api, "observe_site_access", return_value="human_verification"),
          patch.object(api, "capture_reelzappy_header") as wallet):
        outcome = api._run(sb, "fake@example.invalid", "fake", Mock())
    assert outcome == (api.UNVERIFIED, "Sign-in stopped: human verification.", None)
    wallet.assert_not_called()
    sb.driver.get.assert_called_once_with(api.LOGIN_URL)
    sb.execute_script.assert_not_called()


def test_redirect_before_password_stops_sign_in():
    sb, email, password, submit = Mock(), Mock(), Mock(), Mock()
    sb.get_current_url.side_effect = [api.LOGIN_URL] * 3 + ["https://other.example/login"]
    sb.execute_script.return_value = {"email": email, "password": password, "submit": submit, "ready": True}
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._login(sb, "fake@example.invalid", "fake") == "unexpected page"
    email.send_keys.assert_called_once_with("fake@example.invalid")
    password.send_keys.assert_not_called()
    submit.click.assert_not_called()


def test_wallet_precedes_store_and_claim_only_clicks_once_fresh_receipt():
    sb = Mock()
    claim = Mock()
    calls = []

    def observe(_browser, action):
        calls.append(action)
        if action == "receipts":
            return ["fresh reward"] if calls.count(action) == 2 else []
        return {"daily": True} if action == "daily" else claim if action == "collect" else None

    with (patch.object(api, "_login", return_value=None), patch.object(api, "_wait_signed_in", return_value=None),
          patch.object(api, "capture_reelzappy_header", side_effect=lambda _: calls.append("wallet")),
          patch.object(api, "_probe", side_effect=observe)):
        status, _, _ = api._run(sb, "fixture@example.invalid", "test", Mock())
    assert status == api.CLAIMED
    assert calls.index("wallet") < calls.index("store") < calls.index("collect")
    claim.click.assert_called_once_with()


def test_dashboard_supplied_credentials_are_read_for_each_run():
    sb = Mock()
    channel = Mock(send=AsyncMock())
    with (patch.object(api, "read_login", side_effect=["fixture@example.invalid:a:b", "second@example.invalid:c"]) as creds,
          patch.object(api, "SB") as launch, patch.object(api, "balance_browser", return_value=nullcontext(sb)),
          patch.object(api, "_run", return_value=(api.UNAVAILABLE, "Locked.", None)) as run,
          patch.object(api.Evidence, "final_frame", return_value=None)):
        asyncio.run(api.reelzappy_uc(None, channel))
        asyncio.run(api.reelzappy_uc(None, channel))
    assert [call.args for call in creds.call_args_list] == [("REELZAPPY",), ("REELZAPPY",)]
    assert [call.args[1:3] for call in run.call_args_list] == [
        ("fixture@example.invalid", "a:b"), ("second@example.invalid", "c"),
    ]
    assert launch.call_args.kwargs["uc"] is False
    assert channel.send.await_args.args[0].startswith(api.UNAVAILABLE)
