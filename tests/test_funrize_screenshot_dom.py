"""Verify the redaction scripts with a rendered offline fixture."""
import json
import os
import re
import shutil
import subprocess

import pytest

from funrizeAPI import _MASK_ACTIVE, _MASK_INPUTS, _RESTORE_INPUTS


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_evidence_redacts_login_and_frames_and_restores_styles(tmp_path):
    page = tmp_path / "masked.html"
    parts = [
        '<!doctype html><input id="secret" type="password" value="fixture-only" '
        'style="opacity:.8!important"><iframe id="frame" srcdoc="fixture"></iframe>'
        '<div id="shadow"></div><pre id="result"></pre><script>',
        'const scripts = ' + json.dumps([_MASK_INPUTS, _MASK_ACTIVE, _RESTORE_INPUTS]) + ';',
        '''
const [mask, active, restore] = scripts.map(source => new Function(source));
const input = document.querySelector('#secret');
const frame = document.querySelector('#frame');
const shadow = document.querySelector('#shadow').attachShadow({mode:'open'});
shadow.innerHTML = '<textarea>fixture-only</textarea>';
const field = shadow.querySelector('textarea');
const key = '_testShot';
const results = [mask(key), active(key),
    getComputedStyle(input).opacity, getComputedStyle(frame).opacity, getComputedStyle(field).opacity];
const late = document.createElement('input');
document.body.append(late);
results.push(active(key));
restore(key);
results.push(input.style.opacity, input.style.getPropertyPriority('opacity'), frame.style.opacity,
    field.style.opacity, active(key), input.value === 'fixture-only');
document.querySelector('#result').textContent = JSON.stringify(results);
</script>''',
    ]
    page.write_text("".join(parts), encoding="utf-8")
    result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                            check=True, capture_output=True, text=True, timeout=30)
    values = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
    assert values == [True, True, "0", "0", "0", False, "0.8", "important", "", "", False, True]
