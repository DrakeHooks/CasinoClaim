# Casino Claim 3
# Read-only classification of visible website access interstitials.

import re

from selenium.common.exceptions import WebDriverException


ACCESS_DENIED = "access_denied"
HUMAN_VERIFICATION = "human_verification"


def classify_site_access(title, visible_text, challenge_form=False):
    title = " ".join((title or "").casefold().split())
    body = " ".join((visible_text or "").casefold().split())
    if (
        re.search(r"\bsorry[, ]+you (?:have been|are) blocked\b", body)
        or ("you are unable to access" in body and
            ("why have i been blocked" in body or "cloudflare ray id" in body))
        or re.match(r"^(?:access denied|403 forbidden)(?:\b|$)", title)
    ):
        return ACCESS_DENIED
    if (
        challenge_form
        or ("performing security verification" in body and
            re.search(r"\bverify (?:that )?you are human\b", body))
        or ("just a moment" in title and
            re.search(r"security verification|verifying (?:you are human|your browser)|verify (?:that )?you are human|review the security of your connection", body))
    ):
        return HUMAN_VERIFICATION
    return None


def observe_site_access(driver):
    """Read the rendered page only. Never interact with a verification control."""
    try:
        page = driver.execute_script("""
            const form = document.querySelector('#challenge-form');
            return {
                title: document.title,
                body: (document.body?.innerText || '').slice(0, 6000),
                challengeForm: !!(form && form.getClientRects().length &&
                    getComputedStyle(form).visibility !== 'hidden')
            };
        """)
    except (AttributeError, WebDriverException):
        return None
    if not isinstance(page, dict):
        return None
    return classify_site_access(page.get("title"), page.get("body"), page.get("challengeForm"))
