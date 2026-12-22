# Drake Hooks + WaterTrooper
# Casino Claim 3
# LoneStar Casino API

import asyncio
import io
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from balance_gatherer import checkpoint_wallet

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────
load_dotenv()

SITE_URL = "https://lonestarcasino.com"
LOGIN_URL = f"{SITE_URL}/#!login"
SITE_HOSTS = {"lonestarcasino.com", "www.lonestarcasino.com"}
POLL_INTERVAL = 0.5
LOGIN_POLLS = 30
BONUS_POLLS = 60
DAILY_LOADING_GRACE_POLLS = 30
RECEIPT_GRACE_POLLS = 20
DAY_SEVEN_DISCOVERY_POLLS = 8
MAX_POPUP_DISMISSALS = 6
LOBBY_STABLE_POLLS = 6

CLAIMED = "LoneStar Casino Daily Bonus Claimed!"
UNAVAILABLE = "LoneStar Casino Daily Bonus Unavailable."
UNVERIFIED = "LoneStar Casino Daily Bonus Unverified."
LOGIN_FAILED = "LoneStar Casino Login Failed."
BLOCKED = "[Lone Star Casino] Access Blocked by Site."
VERIFICATION_REQUIRED = "LoneStar Casino Human Verification Required. The bot stopped."

_ACCESS_STATUS = {ACCESS_DENIED: BLOCKED, HUMAN_VERIFICATION: VERIFICATION_REQUIRED}


# ───────────────────────────────────────────────────────────
# Visible DOM Candidates & State
# ───────────────────────────────────────────────────────────
_STATE_SCRIPT = r"""
const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
const stylesVisible = new WeakMap();
const visible = e => {
    if (!e || !e.getClientRects().length ||
            e.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
    for (let p = e; p; p = p.parentElement) {
        if (!stylesVisible.has(p)) {
            const s = getComputedStyle(p);
            stylesVisible.set(p, s.visibility !== 'hidden' && s.visibility !== 'collapse' &&
                s.display !== 'none' && Number(s.opacity || '1') !== 0);
        }
        if (!stylesVisible.get(p)) return false;
    }
    return true;
};
const samples = e => {
    const r = e.getBoundingClientRect();
    const x = Math.max(0, r.left), y = Math.max(0, r.top);
    const w = Math.min(innerWidth, r.right)-x, h = Math.min(innerHeight, r.bottom)-y;
    return w > 0 && h > 0 ? [[.5,.5],[.2,.2],[.8,.2],[.2,.8],[.8,.8]]
        .map(([a,b]) => [x+a*w, y+b*h]) : [];
};
const onTop = e => {
    const center = samples(e)[0];
    return !!center && e.contains(document.elementFromPoint(...center));
};
const enabled = e => !e.matches(':disabled') &&
    !e.closest('[disabled], [aria-disabled="true"], .disabled');
const text = e => norm(e.innerText);
const label = e => norm(e.getAttribute('aria-label') || e.innerText ||
    (e.tagName === 'INPUT' && e.value) || e.title);
const all = (q, scope = document) => [...scope.querySelectorAll(q)].filter(visible);
const known = (e, q) => e.matches(q);
const pick = entries => {
    if (!entries.length) return null;
    entries.sort((a, b) => b.score - a.score);
    return entries.length > 1 && entries[0].score === entries[1].score ?
        null : entries[0].element;
};
const choices = (items, score) => pick(items.map(element =>
    ({element, score: score(element)})).filter(row => row.score > 0));

const controlSelector = 'button, a, [role="button"], input[type="submit"], ' +
    'input[type="button"], #logemailnbtn, #poploginbtn, #daily_button, .daily_button';
const visibleControls = all(controlSelector);
const controls = visibleControls.filter(enabled);
const isProvider = t => /\b(google|facebook|apple|mobile|phone|sign up|register|create account|forgot|reset)\b/.test(t);
const loginLabel = /^(?:log\s?in|sign\s?in|continue|submit|log\s?in with email|sign\s?in with email)$/;
const emailLabel = /^(?:(?:log\s?in|sign\s?in|continue|connect)(?: with| using)? (?:your )?(?:e-mail|email)(?: address)?|use (?:your )?(?:e-mail|email)|email)$/;
const emailEntry = choices(controls, e =>
    known(e, '#logemailnbtn') && !isProvider(label(e)) ? 20 :
    emailLabel.test(label(e)) ? 10 : 0);
const loginEntry = choices(controls, e => {
    const t = label(e);
    if (isProvider(t)) return 0;
    if (e.hash === '#!login' || known(e, '.btn-login, .site-header__login-btn')) return 20;
    return /^(log\s?in|sign\s?in)$/.test(t) ? 10 : 0;
});

const isEmail = e => e.matches('input[type="email"], input[autocomplete="email"], input[autocomplete="username"], #poplogin_email') ||
    (!e.matches('input[type="hidden"], input[type="password"]') &&
     /\b(e-?mail|username)\b/.test(norm([e.name, e.id, e.placeholder, e.getAttribute('aria-label')].join(' ').replace(/[_-]+/g, ' '))));
const visiblePasswords = all('input[type="password"]');
const passwords = visiblePasswords.filter(enabled);
const forms = [];
for (const password of passwords) {
    for (let p = password.parentElement, i = 0;
            p && i < 8 && p !== document.body; p = p.parentElement, i++) {
        const fields = all('input', p).filter(enabled).filter(isEmail);
        const owned = visibleControls.filter(e => e !== emailEntry && p.contains(e) &&
            !isProvider(label(e)));
        const submit = choices(owned, e =>
            known(e, '#poploginbtn') ? 30 :
            loginLabel.test(label(e)) ? 20 :
            e.matches('button[type="submit"], input[type="submit"]') &&
                /^(?:log\s?in|sign\s?in)$/.test(norm(p.getAttribute('aria-label'))) ? 10 : 0);
        if (fields.length !== 1 || !submit) continue;
        const rootText = text(p);
        const isLogin = known(submit, '#poploginbtn') ||
            /\b(?:log\s?in|sign\s?in)\b/.test(label(submit)) ||
            /\b(?:log\s?in|sign\s?in|forgot password)\b/.test(rootText);
        const containedPasswords = passwords.filter(candidate => p.contains(candidate));
        if (isLogin && containedPasswords.length === 1) {
            forms.push({email: fields[0], password, submit,
                score: known(submit, '#poploginbtn') ? 2 : 1});
        }
        break;
    }
}
forms.sort((a, b) => b.score - a.score);
const form = forms.length === 1 || (forms.length > 1 && forms[0].score > forms[1].score) ?
    forms[0] : null;
const wallet = all('.gc.coinswitcher, .coinsloc.gc, [data-testid="wallet-balance"], [data-test="wallet-balance"]').some(e =>
    /\d/.test(text(e)) || e.matches('.gc.coinswitcher, .coinsloc.gc'));
const accountWallet = all('[data-test="top-bar-menu-button"]').length > 0 &&
    all('[aria-label], [title]').some(e => {
        const context = norm(e.getAttribute('aria-label') || e.title);
        return /\b(?:balance|wallet|coins)\b/.test(context) && /\d/.test(context + ' ' + text(e));
    });
const logout = controls.some(e => /^(?:log\s?out|sign\s?out)$/.test(label(e)));

const loginError = all('[role="alert"], .login-error, #poploginerror, [aria-live="assertive"]').some(e =>
    /invalid (?:email|password|credentials)|incorrect password|wrong password|unable to (?:log|sign) in|credentials (?:are )?incorrect|account (?:locked|disabled)/.test(text(e)));

const title = norm(document.title);
const challenge = /just a moment|attention required/.test(title) ||
    all('#challenge-form, iframe[title*="challenge" i], iframe[title*="captcha" i]').length > 0;
const daily = /\b(?:daily (?:bonus|rewards?|prize|login bonus)|today[’']?s (?:bonus|reward))\b/;
const dailyTitle = /^(?:daily (?:bonus|rewards?|prize|login bonus)|today[’']?s (?:bonus|reward))$/;
const action = /^(?:collect|claim)(?: (?:now|(?:your |the )?daily (?:bonus|reward|prize)))?!?$/;
const dailyAction = /^(?:collect|claim) (?:your |the )?daily (?:bonus|reward|prize)!?$/;
const todaysReward = /^(?:collect|claim) (?:today[’']s|today’s) (?:free )?(?:daily )?reward[!.]?$/;
const claimLabel = t => action.test(t) || todaysReward.test(t);
const safeModernTile = e => !e.matches('a,input[type="submit"]') &&
    e.matches('button:not([type]),button[type="button"],[role="button"][tabindex]') &&
    !/\b(?:scratch|spin|wheel|play|bet|wager|buy|purchase|checkout|deposit|redeem)\b|\$\s*\d/i.test(
        [e.innerText, e.getAttribute('title'), e.getAttribute('data-action'),
            ...all('img[alt],[role="img"][aria-label]', e).map(img=>img.alt || img.getAttribute('aria-label'))].join(' '));
const todayCollected = /^(?:(?:today[’']s|today’s) (?:daily )?reward (?:is )?(?:already )?(?:collected|claimed)|(?:collected|claimed) today[’']s (?:daily )?reward)[!.]?$/;
const excluded = /\b(?:purchase|buy now|checkout|credit card|payment method|(?:play|spin) now|google grab|connect (?:with |your )?google|refer a friend|welcome bonus|verification bonus|vip bonus|weekly (?:bonus|reward)|social (?:bonus|reward)|bonus code|grand prize)\b|\$\s*\d/;
// The shared copy "Come back tomorrow to multiply prizes" and the
// streak-reset clock are present even when today's reward is collectable.
const unavailableText = /\b(?:already (?:claimed|collected)|(?:daily (?:bonus|reward|prize)|today.s (?:bonus|reward|prize)) (?:is )?(?:unavailable|already claimed|already collected)|no daily (?:bonus|reward|prize) (?:is )?available|claimed today|collected today)\b/;
const readyButton = e => enabled(e) && onTop(e) &&
    !e.closest('[aria-busy="true"],[data-loading="true"],[data-state="loading"],[data-state="pending"],[data-state="disabled"]') &&
    !e.matches('.loading,.is-loading,.pending,.is-pending') &&
    !e.querySelector('[role="progressbar"],[aria-busy="true"]');
const receiptText = /\b(?:daily (?:bonus|reward|prize) (?:has been |was |is )?(?:successfully )?(?:claimed|collected|received)|(?:successfully )?(?:claimed|collected|received) (?:your |the )?daily (?:bonus|reward|prize))\b/;
const todayReceiptText = /\b(?:today[’']s (?:daily )?reward (?:has been |was |is )?(?:successfully )?(?:claimed|collected|received)|(?:claimed|collected|received) (?:your )?(?:free )?reward for today)\b/;
const rejectedReceipt = /\b(?:not (?:been )?(?:claimed|collected|received)|unable to (?:claim|collect)|failed|already (?:claimed|collected|received)|have you|can be|can now|can claim)\b|\?/;
const offerCopy = /\b(?:welcome(?: offer| bonus)?|promotion|special offer|limited.time offer|exclusive (?:offer|deal)|great deal|announcement|what.s new|news|notification|google grab|connect (?:with |your )?google|rewards? calendar|free spins|install (?:our |the )?app)\b/;
const popupSelector = 'dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"], ' +
    '.modal, .popup, [data-modal], [data-popup], [data-testid$="-modal"], [data-testid$="-popup"], ' +
    '[class*="promo-modal" i], [class*="offer-popup" i], [class*="promotion-popup" i]';
const pageSection = 'main,header,nav,footer,article,[role="banner"]';
const overlay = e => e.matches('dialog, [role="dialog"], [aria-modal="true"], [role="status"], [role="alert"], [aria-live], [class*="toast" i]') ||
    /(?:modal|dialog|popup|overlay)/i.test(String(e.className || '') + ' ' + e.id);
const knownDaily = '#daily_prize_popup, #daily_bonus_popup, #daily_bonus_card, #daily_reward_popup, ' +
    '[data-testid="daily-bonus"], [data-testid="daily-reward"], .daily-bonus, .daily-reward';
const dailyArtwork = 'img[alt], img[src*="daily-prize" i], img[src*="daily_prize" i], [role="img"][aria-label]';
const dailySkin = e => e.matches(knownDaily) ||
    dailyTitle.test(norm(e.getAttribute('aria-label'))) ||
    all('h1,h2,h3,h4,[role="heading"]', e).some(h => dailyTitle.test(text(h))) ||
    all(dailyArtwork, e).some(img => dailyTitle.test(norm(img.alt || img.getAttribute('aria-label'))) ||
        /daily[-_]prize\/(?:title|header)[.\-_]/i.test(img.getAttribute('src') || ''));
const dailyLayout = t => /\btoday\b/.test(t) && /\btomorrow\b/.test(t) &&
    (/\bresets? in\b/.test(t) || /\bmultiply prizes\b/.test(t));
const calendarLayout = t => /\btoday\b/.test(t) && /\bday\s*2\b/.test(t) && /\bday\s*3\b/.test(t);
const dailyCalendar = e => dailySkin(e) && (calendarLayout(text(e)) ||
    all(controlSelector, e).some(button => todaysReward.test(label(button)) && safeModernTile(button)));
const dailyPhase = '#daily_prize_popup, #daily_bonus_popup, #daily_reward_popup, dialog, [role="dialog"], [aria-modal="true"]';
const candidateRoots = new Set(all(knownDaily));
for (const e of all(popupSelector)) {
    const t = text(e);
    if (t.length < 900 && !excluded.test(t) && (daily.test(t) || dailySkin(e) || dailyLayout(t))) candidateRoots.add(e);
}
for (const e of document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"],span,p,div,' + dailyArtwork)) {
    if (e.closest(controlSelector) || !visible(e) ||
        !(dailyTitle.test(norm(e.textContent)) && dailyTitle.test(text(e)) ||
            e.matches(dailyArtwork) && (dailyTitle.test(norm(e.alt || e.getAttribute('aria-label'))) ||
                /daily[-_]prize\/(?:title|header)[.\-_]/i.test(e.getAttribute('src') || '')))) continue;
    for (let p = e.parentElement, i = 0; p && i < 5 && p !== document.body; p = p.parentElement, i++) {
        const t = text(p);
        if (t.length > 650 || excluded.test(t) || p.matches('main, header, nav, footer')) break;
        if (unavailableText.test(t) || all(controlSelector, p).some(b =>
                claimLabel(label(b)) || todayCollected.test(label(b)) || /^(?:claimed|collected)!?$/.test(label(b)))) {
            candidateRoots.add(p);
            break;
        }
    }
}
const fixedShell = e => {
    for (let p=e, depth=0; p && p!==document.body && depth<5; p=p.parentElement,depth++) {
        if (p.matches(pageSection) || p.querySelector(pageSection)) break;
        if (getComputedStyle(p).position === 'fixed') return p;
    }
    return null;
};
// The title can be artwork, and custom portals sometimes omit a dialog role.
for (const e of visibleControls.filter(e => claimLabel(label(e)) || /^(?:claimed|collected)!?$/.test(label(e))).slice(0, 35)) {
    for (let p=e.parentElement,i=0; p && p!==document.body && i<7; p=p.parentElement,i++) {
        if (p.matches(pageSection) || p.querySelector(pageSection)) break;
        const t = text(p);
        if (t.length > 900 || excluded.test(t)) break;
        if (!dailyLayout(t) && !dailyCalendar(p)) continue;
        const shell = p.closest(popupSelector) || fixedShell(p);
        if (shell) {
            candidateRoots.add(shell);
            break;
        }
    }
}
// Identify the real foreground, not an underlying card to which Radix
// gave aria-hidden or a stale Collect left in the lobby.
const starterSale = /\b(?:ftd\s+d30\+\s+starter sale|starter sale)\b/;
const exactStarter = /^ftd\s+d30\+\s+starter sale(?:\s+login trigger\b|\s*$)/;
const saleOffer = e => {
    const copy = text(e);
    if (copy.length > 1700 || daily.test(copy)) return false;
    const caption = norm(e.getAttribute('aria-label'));
    // Current offer canvas: the rendered artwork has empty alt and the
    // price is painted into it. The accessible launcher supplies the proof.
    if (exactStarter.test(caption) || all('[aria-label]', e).slice(0,30)
            .some(node => exactStarter.test(norm(node.getAttribute('aria-label'))))) return true;
    return starterSale.test([copy, caption, ...all('img[alt]', e).slice(0,12).map(img=>norm(img.alt))].join(' ')) &&
        (/\$\s*\d+(?:\.\d{2})?\b/.test(copy) ||
            all(controlSelector, e).some(btn=>/^(?:buy|purchase|get (?:this|the) offer)\b/.test(label(btn))));
};
const rolelessStarterSales = new Set();
const saleTitleMarks = [...document.querySelectorAll('h1,h2,h3,h4,span,p,img[alt],[aria-label]')]
    .filter(e => starterSale.test(norm(e.getAttribute('aria-label') || e.alt || e.textContent).slice(0,100)) &&
        visible(e)).slice(0,24);
for (const e of saleTitleMarks) {
    for (let p=e,i=0; p && p!==document.body && i<7; p=p.parentElement,i++) {
        if (p.matches(pageSection) || p.querySelector(pageSection)) break;
        const expectedCard = exactStarter.test(norm(e.getAttribute('aria-label'))) && p===e.parentElement &&
            [...p.children].some(button=>button!==e && button.matches('button[type="button"]') &&
                /^(?:close|dismiss)(?: (?:starter sale|offer|promotion))?$/.test(label(button))) &&
            (fixedShell(p) || p.closest(popupSelector));
        if ((expectedCard || p.matches(popupSelector) || getComputedStyle(p).position === 'fixed') && saleOffer(p)) {
            rolelessStarterSales.add(p);
            break;
        }
    }
}
const customPromos = controls.filter(e => /^(?:buy now|buy ?\$[\d,.]+|get (?:this|the) (?:offer|deal))$/.test(label(e)))
    .slice(0, 18).map(fixedShell).filter(e => e && text(e).length<=1700 &&
        offerCopy.test(text(e)+' '+all('img[alt]', e).slice(0,12).map(img=>img.alt).join(' ')));
const layers = [...new Set([...all(popupSelector), ...customPromos, ...rolelessStarterSales, ...[...candidateRoots].filter(e =>
    overlay(e) || ['fixed','absolute'].includes(getComputedStyle(e).position))])]
    .filter(e => samples(e).length && !e.matches('dialog:not([open])'));
const covered = new Set();
const front = layers.filter(root => {
    let exposed = false;
    for (const p of samples(root)) {
        const stack = document.elementsFromPoint(...p);
        const top = stack[0];
        const owner = top && layers.find(layer => layer.contains(top) && !layer.contains(root));
        if (owner && owner!==root && !owner.contains(root) && !root.contains(owner) &&
            stack.some(e => root.contains(e))) covered.add(root);
        if (root.contains(top)) exposed = true;
    }
    return exposed;
}).filter(root => !covered.has(root));
const foreground = front.filter(root => !front.some(other => other !== root && root.contains(other)));
const topLayer = foreground.length === 1 ? foreground[0] : null;
const dailyForeground = !!topLayer && (
    candidateRoots.has(topLayer) || [...candidateRoots].some(root => topLayer.contains(root))) &&
    !excluded.test(text(topLayer)) && (dailySkin(topLayer) || dailyLayout(text(topLayer)) ||
    [...candidateRoots].some(root => topLayer.contains(root) && dailySkin(root)));
const privatePrompt = /\b(?:verify (?:that )?you are human|captcha|security (?:check|verification)|access denied|(?:age|identity|location|account|phone|email|address) verification|verify (?:your )?(?:identity|account|location|age|email|phone)|(?:please )?(?:allow|enable) (?:location access|location services|geolocation)|verification (?:required|code)|one[- ]time code|session (?:has )?expired|responsible (?:gaming|play)|reality check|self.exclusion|spending limit|updated terms|agree to (?:the |our )?terms|location restricted|confirm (?:your )?(?:age|location|identity))\b/;
const transactional = /\b(?:order summary|payment (?:method|details|processing)|billing information|confirm (?:your )?(?:purchase|payment|redemption)|checkout|redeem (?:your )?(?:balance|prize))\b/;
const protectedRoute = /\/(?:checkout|payments?|deposit|cashier|redeem|verification|captcha|accessdenied)(?:\/|$)/i.test(location.pathname);
const sensitive = all('input[autocomplete="one-time-code"], input[autocomplete^="cc-"], input[type="file"], iframe[src*="challenges.cloudflare.com" i], iframe[title*="payment" i]').length;
const manual = !!(sensitive || protectedRoute || layers.some(e => {
    const copy = text(e).slice(0, 3000) + ' ' + norm(e.getAttribute('aria-label'));
    return privatePrompt.test(copy) || transactional.test(copy);
}));
const dailyActionInView = dailyForeground && all(controlSelector, topLayer).some(e =>
    claimLabel(label(e)) || todayCollected.test(label(e)) || /^(?:already )?(?:claimed|collected)!?$/.test(label(e)));
const dailySession = !!(dailyActionInView && !visiblePasswords.length && !challenge && !manual);
const memberMarker = '[data-test="top-bar-menu-button"],[data-testid="account-menu"],nav[aria-label="Account navigation"]';
const account = [...document.querySelectorAll(memberMarker)].some(e =>
    e.closest('header,nav,[role="banner"],[class*="top-bar" i],[class*="topbar" i],[class*="site-header" i]') &&
    (visible(e) || (layers.length && !e.closest('[hidden]') && samples(e).length &&
        e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true}) === true)));
const loggedIn = !visiblePasswords.length && !challenge && !manual &&
    (dailySession || !loginEntry && !emailEntry && (wallet || accountWallet || logout || account));
const lobbyReady = loggedIn && !layers.length && ['/', '/lobby', '/lobby/'].includes(location.pathname) &&
    document.readyState === 'complete' && !all('main[aria-busy="true"], [role="main"][aria-busy="true"]').length;
let popup = null;
if (layers.length && !dailyForeground && !form && !visiblePasswords.length) {
    const root = topLayer;
    const value = root && (text(root).slice(0, 1700) + ' ' + norm(root.getAttribute('aria-label')) + ' ' +
        all('img[alt],[role="img"][aria-label]', root).slice(0, 16).map(e => norm(e.alt || e.getAttribute('aria-label'))).join(' ') +
        ' ' + all('[aria-label]', root).slice(0, 30).map(e => norm(e.getAttribute('aria-label')))
            .filter(copy=>exactStarter.test(copy)).join(' '));
    const cookie = value && /\b(?:cookie (?:consent|preferences|settings)|we (?:use|value).*cookies|we value your privacy)\b/.test(value);
    const starter = root && saleOffer(root);
    const promo = value && (offerCopy.test(value) || starter);
    const closeMarkers = '[data-dismiss="modal"],[data-bs-dismiss="modal"],[data-dialog-close],'+
        '[data-testid="close-button"],[data-testid="modal-close"],.modal-close,.popup-close,.btn-close';
    const elements = root && (cookie || promo) && !manual ? all(controlSelector + ',' + closeMarkers, root) : [];
    if (starter && !manual && root.parentElement && !root.parentElement.matches(pageSection + ',body,html')) {
        // The FTD D30+ offer's Close button can be beside the sale artwork.
        // A tightly scoped sibling with an explicit close label is the only
        // candidate allowed outside the offer card. Never select a global X.
        const r = root.getBoundingClientRect();
        const nearby = e => {
            const b = e.getBoundingClientRect();
            return b.width <= 180 && b.height <= 100 &&
                b.right >= r.left - 48 && b.left <= r.right + 48 &&
                b.bottom >= r.top - 55 && b.top <= r.bottom + 55;
        };
        for (const sibling of [...root.parentElement.children].filter(e=>e!==root).slice(0,10)) {
            if (sibling.matches(pageSection + ',' + popupSelector)) continue;
            const nested = [...(sibling.matches('button,[role="button"][tabindex]') ? [sibling] : []),
                ...all('button,[role="button"][tabindex]', sibling).slice(0,6)];
            for (const e of nested) {
                if (nearby(e) && /^(?:close|dismiss)(?: (?:starter sale|offer|promotion|dialog))?$/.test(label(e)))
                    elements.push(e);
            }
        }
    }
    const element = choices(elements, e => {
        if (!enabled(e) || !onTop(e) || e.closest('form') ||
            (e.hasAttribute('href') && e.getAttribute('href') !== '#') ||
            ['submit','reset'].includes(e.getAttribute('type'))) return 0;
        const t = label(e);
        if (cookie) return /^(?:reject all(?: cookies)?|reject optional cookies|decline optional cookies|(?:only |use only )?(?:necessary|essential) cookies(?: only)?)$/.test(t) ? 50 : 0;
        if (/^(?:close|dismiss)(?: (?:dialog|modal|popup|promotion|offer|announcement|notification|starter sale))?$/.test(t)) return root.contains(e) ? 50 : 48;
        if (/^[×✕✖x⨯]$/.test(t)) return 45;
        if (!t && e.matches(closeMarkers)) return 40;
        return /^(?:not now|no,? thanks|maybe later|skip for now)$/.test(t) ? 30 : 0;
    });
    popup = {kind: cookie ? 'cookies' : promo ? 'promotion' : 'unknown overlay', element,
        key: value ? [...value.replace(/\d+/g, '#').slice(0, 400)]
            .reduce((hash, c) => Math.imul(hash, 31) + c.charCodeAt(0) | 0, 0) : 0};
}
const ownedDaily = e => {
    for (let p = e; p && p !== document.body; p = p.parentElement) {
        if (candidateRoots.has(p) && !excluded.test(text(p))) return p;
        if (overlay(p) && (excluded.test(text(p)) || !daily.test(text(p)))) break;
    }
    return null;
};

const specialMechanic = /\b(?:scratch|spin|wheel|play|bet|wager|buy|purchase|deposit|redeem|checkout)\b|\$\s*\d/;
const daySevenDialog = topLayer && topLayer.matches(popupSelector) &&
    !manual && !challenge && !form && !visiblePasswords.length && !specialMechanic.test(text(topLayer)) &&
    !specialMechanic.test(norm(topLayer.getAttribute('aria-label'))) &&
    !all('img[alt],[role="img"][aria-label]', topLayer).some(e => specialMechanic.test(norm(e.alt || e.getAttribute('aria-label')))) &&
    text(topLayer).length <= 650 && /\bday\s*7\b/.test(
        [norm(topLayer.getAttribute('aria-label')), ...all('h1,h2,h3,h4,[role="heading"]',topLayer).map(text)].join(' ')) &&
    /\b(?:reward|bonus|prize)\b/.test(text(topLayer) + ' ' + norm(topLayer.getAttribute('aria-label')));
const secondFreeClaim = /^(?:collect|claim) (?:your |the )?(?:free (?:day\s*7 )?(?:reward|bonus|prize)|day\s*7 (?:reward|bonus|prize))[!.]?$/;
const followup = daySevenDialog ? choices(all(controlSelector, topLayer), e => {
    if (!safeModernTile(e) || !readyButton(e) || e.hasAttribute('href') || e.closest('form')) return 0;
    const t = label(e);
    if (!secondFreeClaim.test(t)) return 0;
    if (/\bfree\b/.test(t)) return 30;
    return /\b(?:free (?:day\s*7 )?(?:reward|bonus|prize)|(?:reward|bonus|prize) is free)\b/.test(text(topLayer)) ? 20 : 0;
}) : null;
const daySevenReceiptText = /\b(?:day\s*7 (?:reward|bonus|prize) (?:has been |was |is )?(?:successfully )?(?:claimed|collected|received)|(?:claimed|collected|received) (?:your |the )?(?:free )?day\s*7 (?:reward|bonus|prize))\b/;
const claimRows = [];

const openRows = [];
const collectCandidates = [];
for (const e of visibleControls) {
    if (manual || popup || (topLayer && !topLayer.contains(e))) continue;
    const t = label(e);
    if (excluded.test(t) || unavailableText.test(t) || daySevenDialog ||
            e.closest('[class*="grand_prize" i], [id*="grand_prize" i], [class*="grand-prize" i]')) continue;
    const scope = ownedDaily(e);
    const phase = e.closest(dailyPhase);
    const relevantPopup = phase && (phase.matches(knownDaily) || daily.test(text(phase))) &&
        !excluded.test(text(phase));
    if (phase && !relevantPopup && !scope) continue;
    const legacy = known(e, '#daily_button, .daily_button');
    const knownId = known(e, '#daily_button');
    const outbound = e.hasAttribute('href') && !['', '#'].includes(e.getAttribute('href'));
    const modern = todaysReward.test(t);
    const calendar = [scope, relevantPopup ? phase : null, dailyForeground ? topLayer : null]
        .find(root=>root && dailyCalendar(root));
    const isClaim = !outbound && !e.closest('form') && (modern ?
        (calendar && safeModernTile(e)) :
        !calendar && (dailyAction.test(t) || (action.test(t) && (scope || relevantPopup || knownId))));
    if (isClaim) {
        collectCandidates.push(e);
        if (readyButton(e)) {
            const root = relevantPopup ? phase : (dailyForeground ? topLayer : scope || e);
            claimRows.push({element:e, score: modern ? 40 : relevantPopup ? 30 : scope ? 20 : knownId ? 15 : 10,
                phase: relevantPopup || dailyForeground ? 'dialog' : 'initial', root, modern});
        }
    } else if (!phase && readyButton(e) && (dailyTitle.test(t) ||
            (legacy && /^daily (?:bonus|reward|prize)\s*!?$/.test(t)))) {
        openRows.push({element:e, score: legacy ? 20 : 10});
    }
}
const claim = pick(claimRows);
const chosen = claimRows.find(row => row.element === claim);
const claimPhase = chosen?.phase || null;
const claimRoot = chosen?.root || null;
const stateRoots = [...new Set([...candidateRoots, ...all('#daily_button')])]
    .filter(e => !topLayer || topLayer.contains(e));
const safeRoot = e => text(e).length <= 900 && !excluded.test(text(e));
const terminalLabel = /^(?:(?:already )?(?:claimed|collected)|(?:daily (?:prize|reward|bonus)) (?:claimed|collected))!?$/;
const statusNode = 'button,[role="button"],[role="status"],[role="alert"],span,p';
const futureRow = (node, root) => {
    for (let e=node,depth=0; e && e!==root && depth<6; e=e.parentElement,depth++) {
        if (/^tomorrow\b|^day\s*[2-7]\b/.test(norm(e.getAttribute('data-day') || e.getAttribute('aria-label'))) &&
                !/\btoday\b/.test(text(e)) && !e.matches('[aria-current="true"],[aria-current="step"],[aria-current="date"],[data-state="today"]') ||
            (/^tomorrow\b/.test(text(e)) && !/\btoday\b/.test(text(e)))) return true;
    }
    return false;
};
const terminalRoots = stateRoots.filter(root => safeRoot(root) &&
    ((known(root, '#daily_button') && terminalLabel.test(label(root))) ||
        all(controlSelector, root).some(b => (terminalLabel.test(label(b)) || todayCollected.test(label(b))) && !futureRow(b, root))) &&
    !claimRows.some(row => root.contains(row.element)));
const explicitUnavailable = stateRoots.some(root => safeRoot(root) &&
    all(statusNode, root).some(e => {
        const copy=text(e) || label(e);
        return copy.length<=125 && (unavailableText.test(copy) || todayCollected.test(label(e))) &&
            !/\b(?:not already|if (?:already|claimed)|when claimed|tomorrow)\b/.test(copy) && !futureRow(e, root);
    }));
const unavailable = !popup && !manual && !claimRows.length && (terminalRoots.length > 0 || explicitUnavailable);
const dailyStage = unavailable ? 'unavailable' : claim ? 'ready' :
    (collectCandidates.length || dailyForeground || stateRoots.length) ? 'pending' : 'none';
const receipts = new Set();
const daySevenReceipts = new Set();
for (const e of all('div,section,dialog,[role="status"],[role="alert"]')) {
    if (!overlay(e) && !candidateRoots.has(e)) continue;
    const t = text(e);
    if (t.length > 550 || excluded.test(t) || rejectedReceipt.test(t)) continue;
    if (daySevenReceiptText.test(t) && !specialMechanic.test(t)) daySevenReceipts.add(t);
    if (receiptText.test(t) || todayReceiptText.test(t) ||
        (ownedDaily(e) && /\bcongratulations[!,.]?\s+you (?:have )?received (?:free )?(?:\d+(?:\.\d+)?\s+)?(?:gc|sc|gold coins|sweep coins)\b/.test(t))) {
        receipts.add(t);
    }
}
if (arguments[0] === "teach-receipts") {
    if (challenge || manual || form || !loggedIn || layers.length > 1) return null;
    const sources = all('div,section,dialog,[role="status"],[role="alert"]').filter(e => {
        if (!overlay(e) && !candidateRoots.has(e) && !e.matches('[role="status"],[role="alert"]')) return false;
        if (topLayer && e!==topLayer && !topLayer.contains(e)) return false;
        const t=text(e), b=e.getBoundingClientRect();
        const hit=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);
        return e.contains(hit) && t.length<=500 && receiptText.test(t) && !excluded.test(t) &&
            !rejectedReceipt.test(t) && !/[$€£]|\b(?:grand prize|pending|will be|play|spin|wager|buy|pay)\b/.test(t);
    });
    const exact=sources.filter(e=>!sources.some(other=>other!==e && e.contains(other)));
    return exact.length<=1 ? exact.map(()=> 'daily-receipt') : null;
}
if (arguments[0] === "wallet") {
    // Only a first-party account header is wallet evidence. The daily card,
    // jackpot tiles, bonus receipts and the store all contain SC amounts too.
    const protectedWalletPath = /(?:^|[#!\/])(?:store|shop|coins?-store|cashier|checkout|redeem|payments?|login|verify|verification)(?:[\/?!&]|$)/i;
    if (location.protocol !== 'https:' || !['lonestarcasino.com','www.lonestarcasino.com'].includes(location.hostname) ||
        (location.port && location.port !== '443') || challenge || manual || visiblePasswords.length || loginEntry || emailEntry ||
        protectedWalletPath.test(location.pathname) || protectedWalletPath.test(location.hash || '')) {
        return {state: 'protected'};
    }
    if (!['/', '/lobby', '/lobby/'].includes(location.pathname)) return {state: 'fallback'};
    const dailyOverlay = e => {
        const copy = text(e).slice(0, 1200);
        return candidateRoots.has(e) || dailySkin(e) || dailyLayout(copy) ||
            ((receiptText.test(copy) || todayReceiptText.test(copy)) && !excluded.test(copy) && !rejectedReceipt.test(copy));
    };
    const rewardOnly = layers.length > 0 && layers.every(e => dailyOverlay(e) ||
        layers.some(other => other !== e && e.contains(other) && dailyOverlay(other) &&
            text(e) === text(other) && !excluded.test(text(e))));
    if (layers.length && !rewardOnly) return {state: 'overlay'};

    const topSelector = 'header,nav,[role="banner"],[class*="site-header" i],' +
        '[class*="top-bar" i],[class*="topbar" i],[data-testid="top-bar"],[data-test="top-bar"]';
    const blockedAncestor = 'article,aside,footer,form,'+popupSelector;
    const isHeader = e => !!e.closest(topSelector) && !e.closest(blockedAncestor);
    const headerVisible = e => {
        if (visible(e)) return true;
        if (!rewardOnly || !e.getClientRects().length || !samples(e).length ||
                e.closest('[hidden],[inert]') ||
                e.checkVisibility?.({checkOpacity: true, checkVisibilityCSS: true}) !== true) return false;
        // A daily dialog can set aria-hidden on the entire app. Only suspend
        // that ancestor check; never read the explicitly inactive GC/SC row.
        const hidden = e.closest('[aria-hidden="true"]');
        return !hidden || !e.closest(topSelector).contains(hidden) || hidden.matches(topSelector);
    };
    const ownLabel = e => norm(e.getAttribute('aria-label') || e.getAttribute('title'));
    const switchToSC = /^switch to (?:sc|sweep(?:s|stakes)? coins?)$/;
    const switchToGC = /^switch to (?:gc|gold coins?)$/;
    const switches = [...document.querySelectorAll('button[role="switch"],[role="switch"][tabindex]')]
        .filter(e => isHeader(e) && headerVisible(e) && (switchToSC.test(ownLabel(e)) || switchToGC.test(ownLabel(e))));
    const currency = value => /^(?:sc|sweep(?:s|stakes)? coins?)$/.test(value) ? 'sc' :
        /^(?:gc|gold coins?)$/.test(value) ? 'gc' : null;
    const number = /^(?:\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{1,2})?$/;
    const numberValue = value => {
        if (!number.test(value)) return null;
        const n = Number(value.replace(/,/g, ''));
        return Number.isFinite(n) && n >= 0 && n <= 100000000 ? n : null;
    };
    const pairs = [];
    const headers = [...document.querySelectorAll(topSelector)].filter(isHeader).slice(0, 25);
    const wrappers = new Set(headers.flatMap(e =>
        [...e.querySelectorAll('button,[role="button"],[data-currency],[data-testid*="balance" i],[data-test*="balance" i]')].slice(0, 110)));
    const readPair = (row, control) => {
        if (!headerVisible(row) || row.matches('[role="switch"],a') || row.closest('a')) return;
        const parts = [...row.children].filter(e => headerVisible(e) &&
            (text(e) || e.matches('img[alt],svg[aria-label],[role="img"][aria-label]')));
        let unit, amount;
        if (parts.length === 2) {
            for (const [code, count] of [parts, [...parts].reverse()]) {
                unit = currency(text(code) || ownLabel(code) ||
                    norm(code.getAttribute('alt') || code.getAttribute('data-currency')));
                amount = numberValue(text(count));
                if (unit && amount !== null) break;
            }
        } else if (parts.length === 1) {
            unit = currency(norm(row.getAttribute('data-currency')));
            amount = numberValue(text(parts[0]));
        } else if (!parts.length && row.matches('[data-currency]')) {
            unit = currency(norm(row.getAttribute('data-currency')));
            amount = numberValue(text(row));
        }
        const point = samples(row)[0];
        if (!unit || amount == null || (!rewardOnly && (!point ||
                !control.contains(document.elementFromPoint(...point))))) return;
        if (!rewardOnly && row.closest('[aria-busy="true"],[data-loading="true"]')) return;
        const semantic = /^(?:(?:view |open |my )?(?:(?:sc|sweep(?:s|stakes)? coins?) )?(?:wallet|balance)|(?:buy|purchase|get) sweep(?:s|stakes)? coins?)$/.test(ownLabel(control)) ||
            /(?:wallet|balance|--balance-reading-)/.test([control.getAttribute('data-testid'), control.getAttribute('data-test'),
                row.getAttribute('class'), row.getAttribute('style'), ...parts.map(e => e.getAttribute('class'))].join(' ').toLowerCase());
        // A switch must belong to the same compact currency group, never
        // merely share the page or global navigation bar.
        const paired = switches.find(sw => {
            for (let p = control.parentElement, depth = 0; p && depth < 4; p = p.parentElement, depth++) {
                if (!isHeader(p)) break;
                const same = p.contains(sw);
                if (same) {
                    const r = p.getBoundingClientRect();
                    return !p.matches('header,nav,[role="banner"]') && r.width <= 500 && r.height <= 155 &&
                        p.querySelectorAll('button,[role="button"],[role="switch"]').length <= 5;
                }
            }
            return false;
        });
        if (!semantic && !paired) return;
        const score = (paired ? 30 : 0) + (semantic ? 20 : 0) + (row.getAttribute('aria-hidden') === 'false' ? 5 : 0);
        if (unit === 'sc' && paired && switchToSC.test(ownLabel(paired))) return;
        pairs.push({unit, amount, score, paired});
    };
    for (const control of wrappers) {
        if (!isHeader(control) || !headerVisible(control) || control.matches('[role="switch"],a') ||
            control.closest('[role="switch"],a')) continue;
        for (const row of [control, ...control.querySelectorAll('span,div,output,strong,b')].slice(0, 90)) {
            readPair(row, control);
        }
    }
    const selected = pairs.filter(row => row.unit === 'sc');
    if (selected.length) {
        const best = Math.max(...selected.map(row => row.score));
        const values = new Set(selected.filter(row => row.score >= best - 5).map(row => row.amount));
        if (values.size > 1) return {state:'conflict'};
        return {state:'ready', balance:[...values][0]};
    }
    const gcSwitches = [...new Set(pairs.filter(row => row.unit === 'gc' && row.paired &&
        switchToSC.test(ownLabel(row.paired))).map(row => row.paired))];
    if (gcSwitches.length === 1 && enabled(gcSwitches[0]) &&
            gcSwitches[0].matches('button[type="button"][role="switch"],button:not([type])[role="switch"]') &&
            !gcSwitches[0].closest('a,form')) {
        if (!layers.length && onTop(gcSwitches[0])) return {state:'switch', element:gcSwitches[0]};
        // Post-claim only: close a visible, confirmed receipt if it prevents
        // opening the SC display. Never close a pending card or unknown dialog.
        const copy = topLayer && text(topLayer).slice(0, 550);
        if (rewardOnly && copy && (receiptText.test(copy) || todayReceiptText.test(copy)) && !rejectedReceipt.test(copy) && !excluded.test(copy)) {
            const close = choices(all('button,[role="button"]', topLayer), e => {
                if (!onTop(e) || !enabled(e) || e.closest('a,form') ||
                    !e.matches('button:not([type]),button[type="button"],[role="button"][tabindex]')) return 0;
                return /^(?:close|dismiss)(?: (?:daily (?:prize|bonus|reward)|modal|dialog|receipt))?$/.test(label(e)) ? 20 :
                    /^[×✕✖x⨯]$/.test(label(e)) ? 10 : 0;
            });
            if (close) return {state:'receipt', element:close};
        }
    }
    return {state:'fallback'};
}
return {form, emailEntry, loginEntry, loggedIn, dailySession, lobbyReady, manual, popup, loginError, challenge,
    claim, claimPhase, claimRoot, modernClaim: chosen?.modern === true,
    followup, followupRoot: followup ? topLayer : null, daySevenReceipts: [...daySevenReceipts],
    openDaily: pick(openRows), dailyStage, unavailable, terminalRoots, receipts: [...receipts]};
"""


def _on_site(driver):
    try:
        url = urlparse(driver.current_url)
        return (url.scheme == "https" and url.hostname in SITE_HOSTS
                and url.port in (None, 443) and url.username is None and url.password is None)
    except Exception:
        return False


def _site_stop_status(driver):
    return _ACCESS_STATUS.get(observe_site_access(driver)) if _on_site(driver) else None


def _observe(driver, *, wallet=False):
    if not _on_site(driver):
        return {}
    try:
        result = driver.execute_script(_STATE_SCRIPT, "wallet") if wallet else driver.execute_script(_STATE_SCRIPT)
        return result if isinstance(result, dict) else {}
    except Exception as error:
        print(f"[LoneStar Casino] DOM observation failed: {type(error).__name__}")
        return {}


def _click(element):
    if element is None:
        return False
    try:
        if not element.is_displayed() or not element.is_enabled():
            return False
        element.click()
        return True
    except Exception as error:
        print(f"[LoneStar Casino] Candidate click failed: {type(error).__name__}")
        return False


def read_wallet(driver, *, pause=time.sleep):
    """Read the authenticated header after claim reporting; never enter a store."""
    prior = None
    toggled = False
    closed_receipt = False
    state = "fallback"
    observed = False
    for attempt in range(9):
        if not _on_site(driver) or _site_stop_status(driver):
            return {}, "protected"
        row = _observe(driver, wallet=True)
        state = row.get("state", "fallback")
        if state in {"protected", "overlay"}:
            return {}, state
        if not _on_site(driver):
            return {}, "protected"
        if state == "receipt" and not closed_receipt:
            if not _click(row.get("element")):
                return {}, "fallback"
            closed_receipt = True
            print("[LoneStar Casino] Closed the confirmed Daily Prize receipt to expose the wallet.")
        if state == "switch" and not toggled:
            if not _click(row.get("element")):
                return {}, "fallback"
            toggled = True
            print("[LoneStar Casino] Switched the header display to SC for the wallet scan.")
        value = row.get("balance") if state == "ready" else None
        if value is not None:
            observed = True
            if value == prior:
                print("[LoneStar Casino] Wallet scan confirmed the visible SC header balance.")
                return {"balance": value}, "ready"
        prior = value
        if attempt >= 3 and not toggled and not observed and state == "fallback":
            break
        if attempt < 8:
            pause(0.24)
    return {}, "conflict" if observed or state == "conflict" else "fallback"


async def _pause():
    await asyncio.sleep(POLL_INTERVAL)


# ───────────────────────────────────────────────────────────
# Login Flow
# ───────────────────────────────────────────────────────────
async def _login(driver, username=None, password=None):
    if _on_site(driver) and (stop_status := _site_stop_status(driver)):
        return stop_status
    if _on_site(driver) and _observe(driver).get("dailySession"):
        return True  # Do not reload an already open, signed-in Daily Prize.
    driver.get(SITE_URL)
    opened_login = opened_email = submitted = direct_login = False
    filled_fields = None
    last_navigation = 0

    for attempt in range(LOGIN_POLLS):
        if stop_status := _site_stop_status(driver):
            return stop_status
        if not _on_site(driver):
            print("[LoneStar Casino] Navigation left the expected host.")
            return False
        state = _observe(driver)
        if state.get("challenge"):
            return VERIFICATION_REQUIRED
        if state.get("manual"):
            return UNVERIFIED
        if state.get("loggedIn"):
            return True
        if not username or not password:
            # Allow a saved session to settle, but never open or fill a login
            # modal without a credential configuration.
            if any(state.get(key) for key in ("form", "loginEntry", "emailEntry")):
                return False
            await _pause()
            continue
        if submitted and state.get("loginError"):
            return False

        if not submitted:
            form = state.get("form")
            if form:
                try:
                    fields = (form["email"], form["password"])
                    if filled_fields is None:
                        for field, value in zip(fields, (username, password)):
                            if not field.is_displayed() or not field.is_enabled():
                                raise ValueError("form no longer interactive")
                            field.clear()
                            field.send_keys(value)
                        filled_fields = fields
                    elif fields == filled_fields and form["submit"].is_enabled():
                        submitted = _click(form["submit"])
                        if not submitted:
                            print("[LoneStar Casino] Login form could not be submitted.")
                            return False
                        print("[LoneStar Casino] Submitted visible email login.")
                except Exception as error:
                    print(f"[LoneStar Casino] Login form changed: {type(error).__name__}")
                    return False
            elif filled_fields is not None:
                # A re-render can briefly remove the form after typing.
                pass
            elif not opened_email and state.get("emailEntry"):
                opened_email = _click(state["emailEntry"])
                if opened_email:
                    last_navigation = attempt
            elif not opened_login and state.get("loginEntry"):
                opened_login = _click(state["loginEntry"])
                if opened_login:
                    last_navigation = attempt

            if not form and filled_fields is None and not direct_login and attempt - last_navigation >= 5:
                if stop_status := _site_stop_status(driver):
                    return stop_status
                # An enabled-looking launcher sometimes does not mount the login modal.
                if urlparse(driver.current_url).fragment == "!login":
                    driver.refresh()
                else:
                    driver.get(LOGIN_URL)
                direct_login = opened_login = True

        await _pause()

    print("[LoneStar Casino] Authenticated state not confirmed.")
    return False


# ───────────────────────────────────────────────────────────
# Daily Bonus Flow & Verification
# ───────────────────────────────────────────────────────────
def _teach_after_no_dispatch(driver):
    from teach_claim_fallback import fallback_available, fallback_collect
    if not fallback_available(driver,"lonestar"):
        return None
    if not _on_site(driver) or _site_stop_status(driver):
        return None
    state = _observe(driver)
    if (state.get("loggedIn") is not True or state.get("dailyStage") != "pending" or
            any(state.get(k) for k in ("claim","popup","challenge","manual","form","openDaily","receipts",
                                       "followup","daySevenReceipts","unavailable"))):
        return None
    def verify():
        if not _on_site(driver) or _site_stop_status(driver):
            return None
        result = driver.execute_script(_STATE_SCRIPT,"teach-receipts")
        return True if result == ["daily-receipt"] else False if result == [] else None
    if verify() is not False:
        return None
    return fallback_collect(driver,"lonestar",verify_receipt=verify)


async def _claim(driver):
    opened = False
    before_receipts = set()
    before_terminal = []
    clicked_root = None
    clicked_phase = None
    clicked_modern = False
    clicked_element = None
    before_followup = None
    primary_confirmed_at = None
    followup_poll = None
    before_day_seven_receipts = set()
    before_open_receipts = set()
    clicked_dialog = False
    stable_terminal = 0
    quiet_lobby = 0
    unavailable_polls = 0
    saw_daily = False
    pending_reported = False
    claim_poll = None
    attempts = set()
    last_popup = None

    for poll in range(BONUS_POLLS + DAILY_LOADING_GRACE_POLLS + RECEIPT_GRACE_POLLS):
        if stop_status := _site_stop_status(driver):
            return CLAIMED if primary_confirmed_at is not None else stop_status
        state = _observe(driver)
        if state.get("challenge"):
            return CLAIMED if primary_confirmed_at is not None else VERIFICATION_REQUIRED
        if not _on_site(driver) or state.get("form") or state.get("manual"):
            return CLAIMED if primary_confirmed_at is not None else UNVERIFIED

        stage = state.get("dailyStage")
        if poll >= BONUS_POLLS:
            checking_receipt = claim_poll is not None and poll - claim_poll <= RECEIPT_GRACE_POLLS
            checking_receipt |= (primary_confirmed_at is not None and
                poll - primary_confirmed_at <= DAY_SEVEN_DISCOVERY_POLLS)
            rendering_daily = (not clicked_phase and stage in {"pending", "ready", "unavailable"} and
                               poll < BONUS_POLLS + DAILY_LOADING_GRACE_POLLS)
            if not (checking_receipt or rendering_daily):
                break  # Extend only for the visible daily card or a fresh claim.
        saw_daily |= stage in {"pending", "ready", "unavailable"} or bool(state.get("claim"))
        if stage == "pending" and not pending_reported and not clicked_phase:
            print("[LoneStar Casino] Daily Prize present. Waiting for Collect to become interactive.")
            pending_reported = True
        unavailable_polls = unavailable_polls + 1 if stage == "unavailable" and not state.get("popup") else 0
        popup = state.get("popup")
        if popup and primary_confirmed_at is None and not (
                clicked_phase and set(state.get("receipts", ())) - before_receipts):
            quiet_lobby = stable_terminal = 0
            kind = popup["kind"]
            if kind != last_popup:
                print(f"[LoneStar Casino] Daily Prize waiting on {kind}.")
                last_popup = kind
            element = popup.get("element")
            if element is not None:
                key = (getattr(element, "id", id(element)), popup.get("key"))
                if key not in attempts:
                    if len(attempts) >= MAX_POPUP_DISMISSALS:
                        break
                    attempts.add(key)
                    if _click(element):
                        print(f"[LoneStar Casino] Dismissed {kind}.")
            await _pause()
            continue
        last_popup = None
        if state.get("lobbyReady") and not saw_daily and not state.get("openDaily"):
            quiet_lobby += 1
        else:
            quiet_lobby = 0

        if clicked_phase:
            terminal = state.get("terminalRoots", ())
            if clicked_root is not None and clicked_root in terminal and clicked_root not in before_terminal:
                stable_terminal += 1
            else:
                stable_terminal = 0
            if primary_confirmed_at is None and (
                    set(state.get("receipts", ())) - before_receipts or stable_terminal >= 3):
                primary_confirmed_at = poll
                if not clicked_modern:
                    return CLAIMED
                print("[LoneStar Casino] Today's reward was confirmed. Checking for a separate free Day 7 dialog.")

            if primary_confirmed_at is not None:
                if followup_poll is not None:
                    if set(state.get("daySevenReceipts", ())) - before_day_seven_receipts:
                        print("[LoneStar Casino] Confirmed the separate free Day 7 reward.")
                        return CLAIMED
                    if poll - followup_poll >= RECEIPT_GRACE_POLLS:
                        print("[LoneStar Casino] The separate Day 7 reward could not be confirmed.")
                        return CLAIMED
                else:
                    candidate = state.get("followup")
                    root = state.get("followupRoot")
                    if (candidate is not None and candidate not in (clicked_element, before_followup) and
                            root is not None and root != clicked_root):
                        before_day_seven_receipts = set(state.get("daySevenReceipts", ()))
                        if _click(candidate):
                            followup_poll = claim_poll = poll
                            print("[LoneStar Casino] Clicked the separate free Day 7 reward collect button.")
                        else:
                            return CLAIMED
                    elif poll - primary_confirmed_at >= DAY_SEVEN_DISCOVERY_POLLS:
                        return CLAIMED
            # Retain only the legacy main-page launcher -> daily dialog flow.
            # Modern tiles use verified primary and separate free follow-up.
            elif clicked_phase == "initial" and not clicked_modern and not clicked_dialog and state.get("claimPhase") == "dialog":
                if not _click(state.get("claim")):
                    return UNVERIFIED
                clicked_dialog = True
                claim_poll = poll
                clicked_root = state.get("claimRoot")
                before_terminal = state.get("terminalRoots", ())
        elif opened and set(state.get("receipts", ())) - before_open_receipts:
            return CLAIMED
        elif state.get("unavailable") and not state.get("claim"):
            # Allow transition artifacts a few observations before reporting
            # a real lockout. Disabled Collect alone is never unavailable.
            if stage != "unavailable" or unavailable_polls >= 3:
                return UNAVAILABLE
        elif state.get("claim"):
            before_receipts = set(state.get("receipts", ()))
            before_terminal = state.get("terminalRoots", ())
            clicked_root = state.get("claimRoot")
            clicked_element = state["claim"]
            clicked_modern = state.get("modernClaim") is True
            before_followup = state.get("followup")
            if not _click(clicked_element):
                return UNVERIFIED
            clicked_phase = state.get("claimPhase") or "initial"
            claim_poll = poll
        elif not opened and state.get("openDaily"):
            before_open_receipts = set(state.get("receipts", ()))
            if not _click(state["openDaily"]):
                return UNVERIFIED
            opened = True

        await _pause()

    if primary_confirmed_at is not None:
        return CLAIMED
    if not clicked_phase and not opened and not saw_daily and quiet_lobby >= LOBBY_STABLE_POLLS:
        print("[LoneStar Casino] Signed-in lobby settled without a Daily Prize.")
        return UNAVAILABLE
    if not clicked_phase and not opened and saw_daily:
        try:
            result = _teach_after_no_dispatch(driver)
        except Exception:
            result = "unverified"
        if result == "claimed":
            return CLAIMED
        if result == "unverified":
            print("[LoneStar Casino] Teach fallback did not confirm an explicit daily receipt; not retrying.")
    print("[LoneStar Casino] No fresh daily reward confirmation was observed.")
    return UNVERIFIED


# ───────────────────────────────────────────────────────────
# Discord Status & Screenshot
# ───────────────────────────────────────────────────────────
def _log_block_reference(driver):
    """Log only an opaque support ID, never the block page or visitor IP."""
    try:
        ray = driver.execute_script(r"""
            const footer = document.querySelector('#cf-error-details .cf-error-footer, .cf-error-footer');
            const text = footer?.innerText || document.body?.innerText || '';
            return text.match(/\bCloudflare\s+Ray\s+ID\s*:\s*([a-f0-9]{16,32})(?![a-z0-9])/i)?.[1] || null;
        """)
    except Exception:
        return
    if isinstance(ray, str) and re.fullmatch(r"[a-fA-F0-9]{16,32}", ray):
        time = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(f"[Lone Star Casino] Cloudflare Ray ID: {ray} ({time})")


async def _send_result(channel, driver, status):
    if _on_site(driver):
        if status == BLOCKED:
            _log_block_reference(driver)
        try:
            # Hide form values during the screenshot without altering any input.
            fields = driver.execute_script("""
                const fields = [...document.querySelectorAll(
                    'input[type="password"], input[type="email"], #poplogin_email, ' +
                    '#poplogin_password, input[name*="password" i], input[autocomplete="current-password"], ' +
                    'input[autocomplete="email"], input[autocomplete="username"], ' +
                    'input[name*="email" i], input[name*="username" i], ' +
                    'input[placeholder*="email" i], input[placeholder*="username" i], ' +
                    'input[aria-label*="email" i], input[aria-label*="username" i], ' +
                    'input[autocomplete="one-time-code"], #cf-footer-ip, .cf-footer-ip')];
                return fields.map(e => {
                    const before = e.style.getPropertyValue('visibility');
                    const priority = e.style.getPropertyPriority('visibility');
                    e.style.setProperty('visibility', 'hidden', 'important');
                    return [e, before, priority];
                });
            """)
            try:
                image = driver.get_screenshot_as_png()
            finally:
                try:
                    driver.execute_script("""
                        for (const [e, value, priority] of arguments[0] || []) {
                            if (value) e.style.setProperty('visibility', value, priority);
                            else e.style.removeProperty('visibility');
                        }
                    """, fields)
                except Exception:
                    pass
            if _on_site(driver) and image and image.startswith(b"\x89PNG\r\n\x1a\n"):
                filename = {
                    CLAIMED: "lonestar_claimed.png",
                    UNAVAILABLE: "lonestar_unavailable.png",
                    UNVERIFIED: "lonestar_unverified.png",
                    LOGIN_FAILED: "lonestar_login_failed.png",
                    BLOCKED: "lonestar_access_blocked.png",
                    VERIFICATION_REQUIRED: "lonestar_human_verification.png",
                }[status]
                attachment = discord.File(io.BytesIO(image), filename=filename)
                try:
                    await channel.send(status, file=attachment)
                finally:
                    attachment.close()
                return
        except Exception as error:
            print(f"[LoneStar Casino] Screenshot unavailable: {type(error).__name__}")

    await channel.send(status)


# ───────────────────────────────────────────────────────────
# Public Entry Points
# ───────────────────────────────────────────────────────────
async def lonestar_casino(ctx, driver, channel):
    await channel.send("Launching **LoneStar Casino**…")
    username, separator, password = read_login("LONESTAR").partition(":")
    has_credentials = bool(separator and username.strip() and password)
    try:
        logged_in = await _login(driver, username.strip() if has_credentials else None,
                                 password if has_credentials else None)
    except Exception as error:
        print(f"[LoneStar Casino] Login failed: {type(error).__name__}")
        logged_in = False
    if not logged_in and not _site_stop_status(driver) and _observe(driver).get("dailySession"):
        # The card can mount as the login wait expires. Recheck before
        # reporting a failure or sending a misleading screenshot.
        logged_in = True
    if logged_in is not True:
        status = logged_in or _site_stop_status(driver) or LOGIN_FAILED
        if status == LOGIN_FAILED and not has_credentials:
            print("[LoneStar Casino] Neither a saved session nor valid LONESTAR credentials are available.")
            await channel.send(status)
            return
        await _send_result(channel, driver, status)
        return

    await claim_lonestar_bonus(ctx, driver, channel)


async def claim_lonestar_bonus(ctx, driver, channel):
    checkpoint_wallet("lonestar", driver)
    try:
        status = await _claim(driver)
    except Exception as error:
        print(f"[LoneStar Casino] Claim verification failed: {type(error).__name__}")
        status = UNVERIFIED
    if status == UNVERIFIED:
        status = _site_stop_status(driver) or status
    await _send_result(channel, driver, status)
