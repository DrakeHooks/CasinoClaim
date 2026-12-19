"""Private, credential-masked reporting for a single American Luck run."""
import io
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import discord
from PIL import Image, ImageDraw, ImageFont


FIRST_PARTY = {"americanluck.com", "www.americanluck.com"}
PNG = b"\x89PNG\r\n\x1a\n"
_FIELDS = r"""
const sensitive='input,textarea,select,[contenteditable],[role="textbox"],iframe,frame,object,embed';
const nodes=root=>{
    const elements=[...root.querySelectorAll('*')];
    return [...root.querySelectorAll(sensitive),
        ...elements.flatMap(el=>el.shadowRoot ? nodes(el.shadowRoot) : [])];
};
const redact=(root, secrets)=>{
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    const matches=[];
    while(walker.nextNode()){
        const {parentElement: el,nodeValue: text}=walker.currentNode;
        if(el && !el.matches('script,style,noscript,template') &&
           (/[\w.%+\-]+@[\w.\-]+\.[A-Za-z]{2,}/.test(text) ||
            secrets.some(secret=>text.toLowerCase().includes(secret)))) matches.push(el);
    }
    for(const el of root.querySelectorAll('*')) if(el.shadowRoot) matches.push(...redact(el.shadowRoot,secrets));
    return matches;
};
const fields=(root, secrets)=>[...new Set([...nodes(root),...redact(root,secrets)])];
"""
_MASK = _FIELDS + r"""
const token=arguments[0];
const secrets=nodes(document).filter(el=>el.matches(
    'input[type="password"],input[type="email"],input[autocomplete="username"],input[name="username"]'
)).map(el=>(el.value||'').trim().toLowerCase()).filter(value=>value.length>=3);
const masked=fields(document,secrets).map(el=>[
    el,el.style.getPropertyValue('opacity'),el.style.getPropertyPriority('opacity')
]);
window[token]={root:document.documentElement,masked,secrets};
for(const [el] of masked) el.style.setProperty('opacity','0','important');
return true;
"""
_MASK_ACTIVE = _FIELDS + r"""
const s=window[arguments[0]];
return !!s && s.root===document.documentElement &&
    fields(document,s.secrets).every(el=>getComputedStyle(el).opacity==='0');
"""
_RESTORE = """
const s=window[arguments[0]];
if(s) {
    for(const [el,value,priority] of s.masked) {
        if(el.style.getPropertyValue('opacity')!=='0' ||
           el.style.getPropertyPriority('opacity')!=='important') continue;
        if(value) el.style.setProperty('opacity',value,priority);
        else el.style.removeProperty('opacity');
    }
    delete window[arguments[0]];
}
"""


def first_party(url, *, hosts=FIRST_PARTY):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.hostname in hosts and parts.port in (None, 443)
                and parts.username is None and parts.password is None)
    except (ValueError, TypeError, AttributeError):
        return False


def _safe_url(sb, hosts):
    try:
        url = sb.get_current_url()
        if first_party(url, hosts=hosts) and not re.search(
            r"/(?:checkout|payments?|deposit|cashier|redeem|verify|verification|auth/callback|connect/authorize)(?:/|$)",
            urlsplit(url).path, re.I,
        ):
            return url
    except Exception:
        pass
    return None


def _png(image):
    return isinstance(image, bytes) and len(image) > len(PNG) and image.startswith(PNG)


def capture(sb, *, hosts=FIRST_PARTY, site_label="American Luck"):
    """Never attach an external page, a checkout, or a frame with an unverified mask."""
    token = "_ccAmericanLuckShot" + uuid4().hex
    url = _safe_url(sb, hosts)
    if not url:
        return None

    def masked():
        return _safe_url(sb, hosts) == url and sb.execute_script(_MASK_ACTIVE, token) is True

    try:
        if sb.execute_script(_MASK, token) is not True or not masked():
            return None
        try:
            image = sb.driver.get_screenshot_as_png()
        except Exception:
            image = None
        if not _png(image) and masked():
            with tempfile.TemporaryDirectory(prefix="americanluck-shot-") as folder:
                sb.save_screenshot("status.png", folder=folder)
                image = (Path(folder) / "status.png").read_bytes()
        if _png(image) and masked():
            return image
    except Exception as error:
        print(f"[{site_label}] Screenshot capture failed: {type(error).__name__}")
    finally:
        try:
            sb.execute_script(_RESTORE, token)
        except Exception:
            pass
    return None


def diagnostic_image(status, reason):
    """An explicitly labeled image when there is no browser image to send."""
    image = Image.new("RGB", (720, 152), "#121926")
    draw = ImageDraw.Draw(image)
    for y, text, size, color in (
        (18, "CASINOCLAIM / RUN DIAGNOSTIC (NOT A SCREENSHOT)", 16, "#91a6c1"),
        (48, status, 23, "#ffffff"),
        (89, reason, 16, "#c3d1e4"),
        (117, "No safe browser screenshot was available.", 16, "#c3d1e4"),
    ):
        draw.text((23, y), text, font=ImageFont.load_default(size=size), fill=color)
    with io.BytesIO() as stream:
        image.save(stream, "PNG")
        return stream.getvalue()


class Evidence:
    def __init__(self):
        self.latest = None

    def checkpoint(self, browser):
        self.latest = capture(browser) or self.latest

    async def send(self, channel, status, reason, *, current=None):
        print(f"[American Luck] {reason}")
        image = current or self.latest
        if current:
            suffix, filename = f"\n{reason}", "americanluck_status.png"
        elif image:
            suffix, filename = f"\n{reason} Screenshot: earlier in this run.", "americanluck_earlier.png"
        else:
            suffix, filename = f"\n{reason} No safe browser screenshot was available.", "americanluck_diagnostic.png"
            image = diagnostic_image(status, reason)
        with io.BytesIO(image) as payload:
            attachment = discord.File(payload, filename=filename)
            try:
                await channel.send(status + suffix, file=attachment)
                return
            except discord.HTTPException as error:
                if error.status not in {400, 403, 413}:
                    raise
                print(f"[American Luck] Discord rejected the attachment: HTTP {error.status}")
            finally:
                attachment.close()
        await channel.send(f"{status}\n{reason} Discord rejected the image attachment.")
