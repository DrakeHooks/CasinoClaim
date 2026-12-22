"""Private, credential-masked reporting for a single browser run."""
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


def _smaller_png(image):
    with Image.open(io.BytesIO(image)) as frame, io.BytesIO() as output:
        frame.thumbnail((1280, 800))
        frame.convert("RGB").quantize(256).save(output, "PNG", optimize=True)
        return output.getvalue()


class Evidence:
    """Keep only this run's most recent masked frame in memory."""

    def __init__(self, site_label="American Luck", hosts=FIRST_PARTY):
        self.site_label = site_label
        self.hosts = hosts
        self.prefix = site_label.lower().replace(" ", "")
        self.latest = None

    def checkpoint(self, browser):
        try:
            frame = capture(browser, hosts=self.hosts, site_label=self.site_label)
            if frame:
                with Image.open(io.BytesIO(frame)) as png:
                    png.verify()
                self.latest = frame
                return frame
        except Exception as error:
            print(f"[{self.site_label}] Screenshot unavailable ({type(error).__name__}).")
        return None

    def final_frame(self, browser):
        # One more attempt if a route transition invalidated the mask.
        return self.checkpoint(browser) or self.checkpoint(browser)

    async def send(self, channel, status, reason, *, current=None):
        image = current or self.latest
        kind = "status"
        caption = f"{status}\n{reason}"
        if not image:
            kind = "diagnostic"
            image = diagnostic_image(status, reason)
            caption += " No safe screenshot was available."
        elif not current:
            kind = "earlier"
            caption += " Screenshot from earlier in this run."

        for attempt in range(2):
            with io.BytesIO(image) as payload:
                attachment = discord.File(payload, filename=f"{self.prefix}_{kind}.png")
                try:
                    await channel.send(caption, file=attachment)
                    return
                except discord.HTTPException as error:
                    if error.status == 403:
                        break
                    if error.status not in {400, 413}:
                        raise
                finally:
                    attachment.close()
            if not attempt:
                image = _smaller_png(image)
        await channel.send(f"{status}\n{reason} Discord rejected the image attachment.")
