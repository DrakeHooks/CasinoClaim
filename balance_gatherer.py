# CasinoClaim: best-effort, read-only SC observations from existing sessions.

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import logging
import math
import time
from urllib.parse import urlsplit
import re

from dara_surfaces import DARA_DOM
from teach_hooks import passive_teach_run, teach_boundary
from funrize_surfaces import FUNRIZE_SURFACE
from sweepico_surfaces import read_entries_wallet
from wallet_semantics import SEMANTIC_WALLET
from wallet_coin_header import COIN_HEADER, COIN_HEADER_HOSTS
from wallet_passive import PASSIVE_WALLET
from wallet_tao_header import TAO_HEADER

LOG = logging.getLogger(__name__)
_MAX_SC = 100_000_000
_sources = {}
_sink = None
_event_sink = None
_claim_countdown_sink = None
_wallet_run = ContextVar("wallet_run", default=None)

# Different site names used in Discord are not different wallets.
_COMMAND_KEYS = {"fortunewins": "fortunecoins", "zulacasino": "zula", "luckyparty": "luckparty"}
_PRIVATE_BROWSERS = frozenset({
    "americanluck", "dara", "fortunecoins", "luckparty", "modo", "reelzappy", "sportzino", "spree",
    "winbonanza", "yaycasino", "zula",
})

# ───────────────────────────────────────────────────────────
# Visible, first-party balance candidates
# ───────────────────────────────────────────────────────────

_PAGE_CONTEXT = r"""
const expected = arguments[0];
if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
    location.hostname.replace(/^www\./,'') !== expected ||
    /\/(?:login|log-in|sign-?in|register|sign-?up|auth|checkout|payment|deposit|cashier|withdraw|identity-verification|verification|reset-password)(?:\/|$)/i.test(location.pathname)) return null;
const visible = node => {
    if (!node || !node.getClientRects().length || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    if (typeof node.checkVisibility === 'function' && !node.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})) return false;
    const style = getComputedStyle(node);
    return style.display !== 'none' && style.visibility === 'visible' && style.opacity !== '0';
};
const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
const nodes = (root, selector) => [...root.querySelectorAll(selector)];
const text = node => clean(node.innerText);
const visibleOne = selector => nodes(document, selector).some(visible);
const authHeader = 'header,nav,[role="banner"],[class*="site-header" i],[class*="topbar" i],[class*="navbar" i],[data-testid*="wallet" i],[data-testid*="balance" i],' +
    '[class*="user-balance" i],[class*="wallet-balance" i],[class*="wallet" i]';
const pageTitle = document.title || '';
if (/^(?:just a moment|access denied|403 forbidden|security verification|request blocked|verify your identity|attention required)\b/i.test(pageTitle) ||
    visibleOne('#challenge-form,input[type="password"],input[autocomplete="one-time-code"],iframe[title*="captcha" i],iframe[title*="security challenge" i],' +
        'iframe[src*="/recaptcha/api2/anchor" i],iframe[src*="hcaptcha.com" i],iframe[src*="challenges.cloudflare.com" i]')) return null;
const danger = /\b(?:buy|purchase|checkout|order summary|payment method|add funds|deposit|bonus|offer|minimum|maximum|pending|wagers?|prize|package|payout|reward)\b/i;
const modalSelector = 'dialog[open],[role="dialog"],[aria-modal="true"],[role="alertdialog"]';
const protectedPath = /\/(?:blocked|403|captcha|security-check|verify(?:-account|-identity)?|account-verification|payouts?|purchases?|redeem|redemption|withdrawals?|buy-coins)(?:\/|$)/i;
if (protectedPath.test(location.pathname)) return null;
"""

_TRANSACTION_GUARD = r"""
const unsafeModal = nodes(document,modalSelector).some(el => visible(el) &&
    /\b(?:checkout|payment method|order summary|verify (?:that )?you are human|(?:identity|location|security|age) verification|verification required|sign in to your account|log in to your account|captcha|session (?:has )?expired|verify (?:your )?(?:identity|account|location|age))\b/i.test(text(el).slice(0,1600)));
"""

_ACCESS_GUARD = r"""
const gatedHeading = nodes(document,'h1,h2,[role="alert"],[role="alertdialog"]')
    .slice(0,48).some(el=>visible(el) &&
        /^(?:sorry, you (?:have been|are) blocked|access denied|you are unable to access|please verify (?:that )?you are human|(?:security|identity|age|location) verification required|human verification required|sign in to continue|your session (?:has )?expired)\b/i.test(text(el).slice(0,160)));
if (gatedHeading) return null;
"""

_ACCOUNT_MARKERS = r"""
const buttons = 'button,[role="button"],a,[role="tab"],[role="radio"]';
const name = el => clean(el.getAttribute('aria-label') || text(el) || el.getAttribute('title'));
const headerScope = 'header,nav,[role="banner"],[data-testid="top-bar"],[data-testid="site-header"],' +
    '[class*="site-header" i],[class*="topbar" i],[class*="navbar" i]';
const topControls = nodes(document, authHeader).slice(0,40).flatMap(el=>nodes(el, buttons).slice(0,80)).filter(visible);
const signedOut = topControls.some(el=>/^(?:log ?in|sign ?in|sign ?up|register|join now)$/i.test(name(el)));
const signedIn = topControls.some(el=>/^(?:(?:open |my |user )?(?:profile|account|account menu|user menu|profile menu|player menu|player profile)|log ?out|sign ?out)$/i.test(name(el))) ||
    visibleOne('[data-testid="user-menu"],[data-testid="profile-menu"],[data-testid="account-menu"],[data-testid="player-menu"]') ||
    nodes(document,headerScope).slice(0,30).some(root=>nodes(root,
        'a[href],button[data-testid],[role="button"][data-testid]').slice(0,90).some(el=>visible(el) &&
        (/^\/(?:my-)?(?:profile|account)(?:\/|[?#]|$)/i.test(el.getAttribute('href') || '') ||
            /^(?:header-)?(?:avatar|user-avatar|account-avatar|profile-button|user-profile)$/i.test(el.getAttribute('data-testid') || ''))));
if (signedOut && !signedIn) return null;
"""

_PAGE_GUARD = _PAGE_CONTEXT + _ACCESS_GUARD + _TRANSACTION_GUARD + "if (unsafeModal) return null;\n" + _ACCOUNT_MARKERS

_BALANCE_CANDIDATES = _PAGE_GUARD + r"""
const sc = expected === 'fortunewheelz.com' ? '(?:FC|fortune[ -]+coins?)' : expected === 'stake.us' ? '(?:SC|stake[ -]+cash)' : '(?:SC|sweep(?:s|stakes)?[ -]+(?:coins?|credits?|cash))';
const num = '((?:\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?:\\.\\d{1,2})?)';
const separator = '\\s*(?::|–|—|\\s)\\s*';
const redeem = '(?:redeemable(?: (?:account )?balance)?(?: ' + sc + ')?|' + sc +
    ' redeemable(?: balance)?|available (?:to redeem|for redemption)(?: ' + sc +
    ')?|cashable(?: balance)?(?: ' + sc + ')?)';
const account = '(?:(?:total |account |current |available |your )?' + sc + '(?: (?:account |total )?balance)|' +
    '(?:(?:account|total|current|wallet|your|available) )?balance(?: (?:in )?' + sc + ')?)';
const scRe = new RegExp('(?:^|[^a-z])' + sc + '(?:$|[^a-z])','i');
const gcRe = /\b(?:GC|gold(?:en)? coins?)\b/i;
const kindRules = {
    balance: new RegExp('^' + account + '$','i'),
    redeemable: new RegExp('^' + redeem + '(?: balance)?$','i'),
};
const inlineRules = {
    balance: new RegExp('^' + account + separator + '(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i'),
    redeemable: new RegExp('^' + redeem + '(?: balance)?' + separator + '(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i'),
};
const amountOnly = new RegExp('^(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i');
const currencyIcon = 'img[alt],img[title],svg[aria-label],[role="img"][aria-label]';
const iconText = el => nodes(el,currencyIcon).filter(visible).map(x=>clean(x.getAttribute('alt')||x.getAttribute('aria-label')||x.getAttribute('title'))).join(' ');
const explicitSC = (el, value) => scRe.test(value + ' ' + iconText(el) + ' ' +
    clean(el.getAttribute('data-currency')) + ' ' + clean(el.getAttribute('aria-label')));
const promoted = el => !!el.closest('[data-testid*="product" i],[data-testid*="offer" i],' +
    '[data-testid*="reward" i],[class*="coin-store-reward" i],[class*="coin-store-package" i],' +
    '[data-testid*="checkout" i],[class*="promo-card" i],[class*="package-card" i],form') ||
    (expected==='realprize.com' && !!el.closest('[aria-label*="buy " i],[aria-label*="purchase " i]'));
const walletsMayMove = ['spree.com','sportzino.com','yaycasino.com','fortunewheelz.com'].includes(expected);
const wallet = headerScope + ',[data-testid*="wallet" i],[data-testid*="balance" i],' +
    '[data-qa*="wallet" i],[data-qa*="balance" i],[data-cy*="wallet" i],[data-cy*="balance" i],' +
    '[data-tid*="wallet" i],[data-tid*="balance" i],' +
    '[class*="wallet" i],[class*="balance" i],[data-currency]' +
    (walletsMayMove ? ',[data-testid*="currency" i],[class*="currency-display" i],[class*="coin-counter" i]' : '');
const scope = el => el.closest(wallet);
const bounded = el => {
    const t = text(el);
    return t.length>0 && t.length<=150 ? t : '';
};
// A displayed SC amount nested in a labeled sub-balance is not a total.
// Look only at the amount's own small row, not the aggregate wallet/header.
const componentAmount = el => {
    if (el.closest('[data-wallet-field="redeemable-balance" i],[data-wallet-field="unplayed-balance" i],[data-wallet-field="pending-balance" i]')) return true;
    const component = /^(?:redeemable|cashable|available (?:to redeem|for redemption)|eligible for redemption|unplayed|non[- ]?redeemable|not (?:yet )?redeemable|pending|playthrough required)(?:\b|$)/i;
    for (let item=el, depth=0; item.parentElement && depth<2; item=item.parentElement,depth++) {
        const parent=item.parentElement;
        if (parent.matches('header,nav,[role="banner"]') || parent.children.length>6) break;
        if ([...parent.children].some(sibling=>sibling!==item && visible(sibling) &&
            (component.test(bounded(sibling)) || component.test(clean(sibling.getAttribute('aria-label')))))) return true;
    }
    return false;
};
const rows = {balance:[],redeemable:[]};
const unitSlug = expected==='fortunewheelz.com' ? '(?:fc|fortune-coins?)' : '(?:sc|sweeps?-coins?)';
const reached = el => {
    const rect=el.getBoundingClientRect();
    const hit=document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
    return !!hit && el.contains(hit);
};
const emit = (key, match, score) => {
    if (!match) return;
    const n = Number(match[1].replace(/,/g,''));
    if (Number.isFinite(n) && n>=0 && n<=100000000 && (n!==0 || signedIn || score>=90)) rows[key].push([n,score]);
};
const roots = nodes(document,wallet).filter(visible).slice(0,120);
const entries = new Set(roots);
for (const root of roots) {
    for (const el of nodes(root,'div,span,p,dd,dt,th,td,label,output,strong,b,small,button,[aria-label],[data-testid],[data-currency]').slice(0,500)) {
        entries.add(el);
        if (entries.size >= 3000) break;
    }
    if (entries.size >= 3000) break;
}
for (const el of entries) {
    if (!visible(el) || promoted(el)) continue;
    const value=bounded(el), aria=clean(el.getAttribute('aria-label')), title=clean(el.getAttribute('title'));
    const ref=clean(el.getAttribute('aria-labelledby'));
    const party=ref && !ref.includes(' ') ? document.getElementById(ref) : null;
    const related=party && visible(party) && scope(el)===scope(party) ? clean(party.textContent).slice(0,100) : '';
    const index = clean(el.getAttribute('data-testid') || el.getAttribute('data-qa') || el.getAttribute('data-cy') || el.getAttribute('data-tid')).toLowerCase();
    const symbols = value + ' ' + iconText(el) + ' ' + aria;
    for (const key of ['balance','redeemable']) {
        for (const content of [value,aria,title]) {
            if (!content || content.length>150 || (gcRe.test(content) && !scRe.test(content))) continue;
            const m=inlineRules[key].exec(content);
            // "Redeemable 12 USD" fails the numeric grammar; an unqualified
            // Redeemable 12 also needs independent SC evidence in its row.
            if (m && (scRe.test(content) || explicitSC(el, symbols))) emit(key,m,100);
        }
        const labelled = [value,aria,title,related].some(x=>kindRules[key].test(x));
        const testid = key==='redeemable' ? /^(?:sc-)?(?:redeemable|cashable)(?:-sc|-sweeps?-coins?)?-(?:balance|amount)$/i :
            /^(?:(?:total-|account-|wallet-)?(?:sc|sweeps?-coins?)-(?:wallet-)?balance(?:-amount)?|total-sc|balance-sc)$/i;
        const walletId = key==='balance' ?
            new RegExp('^(?:wallet-)?(?:'+unitSlug+'-(?:wallet-)?(?:balance|amount)|(?:balance|amount)-'+unitSlug+'|total-'+unitSlug+')(?:-amount)?$', 'i') :
            new RegExp('^(?:'+unitSlug+'-)?(?:redeemable|cashable)(?:-'+unitSlug+')?-(?:balance|amount)$','i');
        if ((testid.test(index) && expected!=='fortunewheelz.com' || walletId.test(index)) &&
            (new RegExp('(?:^|-)'+unitSlug+'(?:-|$)','i').test(index) || explicitSC(el,symbols))) {
            emit(key, amountOnly.exec(value), 95);
        }
        if (!labelled) continue;
        if (kindRules[key].test(related) && (scRe.test(related) || explicitSC(el,symbols)))
            emit(key,amountOnly.exec(value),94);
        if ([aria,title].some(x=>kindRules[key].test(x)) && explicitSC(el,symbols))
            emit(key,amountOnly.exec(value),94);
        // Adjacent amount: stay in the same small wallet row, never pair
        // against an entire header or a neighboring currency/wallet.
        const parent=el.parentElement;
        if (!parent || !scope(parent) || parent.matches('header,nav,[role="banner"]')) continue;
        const peers = [el.nextElementSibling];
        // DT/DD order is local to each description-list row. Never pick
        // the first DD out of a multi-currency description list.
        if (!el.nextElementSibling && parent.matches('tr') && el.matches('th'))
            peers.push([...parent.children].find(child=>child.matches('td')));
        for (const peer of new Set(peers.filter(Boolean))) {
            if (!visible(peer) || promoted(peer) || /\b(?:usd|dollars?)\b|\$/.test(text(peer)) || gcRe.test(text(peer) + ' ' + iconText(peer))) continue;
            if (scRe.test(value+' '+aria+' '+title) || explicitSC(peer,text(peer)) ||
                (explicitSC(parent, '') && !gcRe.test(text(parent)+' '+iconText(parent)))) {
                emit(key,amountOnly.exec(bounded(peer)),92);
            }
        }
    }
    // Some first-party headers put currency on one element and the amount on
    // its sibling without a Balance label. Keep the same small wallet row.
    if (walletsMayMove && signedIn && reached(el) && !el.matches(headerScope) &&
        !componentAmount(el) && !gcRe.test(symbols)) {
        const code = new RegExp('^' + sc + '$','i');
        const children = [...el.children].filter(visible);
        if (children.length===2 && children.every(child=>!promoted(child))) {
            const [a,b]=children;
            for (const [currency, amount] of [[a,b],[b,a]]) {
                const codeText = bounded(currency) || iconText(currency) ||
                    clean(currency.getAttribute('alt') || currency.getAttribute('aria-label') ||
                          currency.getAttribute('data-currency'));
                if (code.test(codeText) && !componentAmount(amount))
                    emit('balance',amountOnly.exec(bounded(amount)),83);
            }
        }
    }
    // Compact header readout with a real currency icon, e.g. SC [0.65].
    // Never turn a plain, unlabeled number, GC, or a coin-store price into SC.
    if (!signedIn || !value || danger.test(value) || danger.test(aria) ||
        /redeemable|cashable|available (?:to redeem|for redemption)|eligible for redemption/i.test(symbols) ||
        !explicitSC(el,symbols) || gcRe.test(symbols) || componentAmount(el)) continue;
    if ((el.closest('header,nav,[role="banner"]') || scope(el)) &&
        !el.matches('header,nav,aside,[role="banner"]') &&
        (scRe.test(value) || scRe.test(iconText(el)) || scRe.test(clean(el.getAttribute('data-currency'))))) {
        emit('balance', amountOnly.exec(value), 75);
    }
}
const results = {};
const ambiguous = [];
for (const [key, candidates] of Object.entries(rows)) {
    if (!candidates.length) continue;
    const top = Math.max(...candidates.map(([,score])=>score));
    const peers = [...new Set(candidates.filter(([,score])=>score>=top-8).map(([value])=>value))];
    if (peers.length===1) results[key]=peers[0];
    else ambiguous.push(key);
}
"""

_VISIBLE_BALANCES = _BALANCE_CANDIDATES + "\nreturn results;"

# RealPrize renders the account number inside the header's shop trigger.
# That accessible name describes what a click would do, not what the visible
# number means. Read its tightly scoped currency/number pair, never click it.
_REALPRIZE_BALANCES = _BALANCE_CANDIDATES + r"""
const loneStar = expected === 'lonestarcasino.com';
if ((!loneStar && expected !== 'realprize.com') || signedOut ||
    /\/(?:cashier|coins?-store|store|purchase|shop|redeem|withdraw|payments?)(?:\/|$)/i.test(location.pathname)) return null;
const top = 'header, [role="banner"], nav' + (loneStar ?
    ',[data-testid="top-bar"],[class*="site-header" i],[class*="topbar" i],[class*="top-bar" i]' : '');
const protectedSurface = /\b(?:checkout|payment (?:details|method)|order summary|confirm (?:your )?purchase|buy now|redeem (?:your )?(?:balance|prize)|(?:security|identity|age|location|account) verification|verification required|verify (?:that )?you are human|captcha|access denied|session (?:has )?expired)\b/i;
const loneDailySelector = '#daily_prize_popup,#daily_bonus_popup,.daily-prize-card,[data-testid="daily-prize"]';
const overlays = nodes(document, modalSelector + (loneStar ?
    ','+loneDailySelector+',.modal,.popup,[data-testid$="-popup"],[data-testid$="-modal"]' : '') + ',[role="alertdialog"],[role="alert"],[data-testid*="checkout" i],[data-testid*="payment" i]')
    .filter(visible).slice(0,30);
if (overlays.some(el => el.matches('[data-testid*="checkout" i],[data-testid*="payment" i]') ||
        protectedSurface.test(text(el).slice(0,1500))) ||
    visibleOne('iframe[title*="captcha" i],iframe[title*="security challenge" i]')) return null;
const namedControl = /^(?:(?:buy|purchase|get) sweep(?:s|stakes)? coins?|(?:view |open |my )?(?:sc|sweep(?:s|stakes)? coins?) (?:wallet|balance))$/i;
const balanceMarker = /--balance-reading-(?:code|sep)/i;
const proofOfDaily = el => {
    const own = text(el).slice(0,1500);
    const title = clean(el.getAttribute('aria-label')) + ' ' + own;
    return (el.matches(loneDailySelector) || /\bdaily (?:prize|bonus|reward)\b/i.test(title) ||
        nodes(el,'img').some(img=>visible(img) && /^(?:daily prize|daily bonus)$/i.test(img.alt || ''))) &&
        (nodes(el,'button,[role="button"]').some(btn=>visible(btn) &&
            /^(?:collect|collected|claim|claimed)(?: (?:daily )?(?:prize|bonus|reward))?!?$/i.test(name(btn))) ||
            /\b(?:already (?:claimed|collected)|daily prize was collected)\b/i.test(own));
};
const knownDaily = loneStar && overlays.length>0 && overlays.every(proofOfDaily);
if (loneStar && ((overlays.length && !knownDaily) ||
    visibleOne('input[autocomplete^="cc-"],input[autocomplete="one-time-code"],iframe[title*="payment" i]'))) return null;
const walletVisible = el => visible(el) || (knownDaily && el.getClientRects().length &&
    !el.closest('[hidden]') && typeof el.checkVisibility === 'function' &&
    el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}));
const scCode = /^(?:sc|sweep(?:s|stakes)? coins?)$/i;
const numeric = new RegExp('^' + num + '$');
const money = /(?:\$|\b(?:usd|gc|gold coins?)\b)/i;
const visibleReceipt = overlays.some(el => /\bdaily (?:bonus|prize|reward) (?:has been |was |is )?(?:successfully )?(?:claimed|collected)\b/i.test(text(el).slice(0,600)));
const accounts = new Set();
let sawWallet = false;
const headerControls = nodes(document, top).filter(el=>walletVisible(el) && !el.closest('article,aside,footer,'+modalSelector))
    .slice(0,12).flatMap(el=>nodes(el,'button[type="button"],button:not([type]),[role="button"]').slice(0,50));
for (const control of new Set(headerControls)) {
    if (!walletVisible(control) || control.closest('form,a,article,[data-testid*="offer" i],'+modalSelector)) continue;
    const label = clean(control.getAttribute('aria-label') || control.getAttribute('title'));
    const children = nodes(control, 'span, output, strong, b, div').slice(0,60);
    const named = namedControl.test(label);
    const marking = e => balanceMarker.test((e.getAttribute('class') || '') + ' ' + (e.getAttribute('style') || ''));
    const scMarked = e => scCode.test(clean(e.getAttribute('data-currency'))) ||
        nodes(e, 'img[alt],svg[aria-label],[role="img"][aria-label]').slice(0,8).some(icon=>walletVisible(icon) &&
            scCode.test(clean(icon.getAttribute('alt') || icon.getAttribute('aria-label'))));
    if (!named && !children.some(el => walletVisible(el) && marking(el)) &&
        !(loneStar && scMarked(control))) continue;
    sawWallet = true;
    if (money.test(text(control))) continue;
    for (const scope of loneStar ? [...children,control] : children) {
        if (!walletVisible(scope)) continue;
        const parts = [...scope.children].filter(el=>walletVisible(el) && (text(el) || loneStar &&
            scCode.test(clean(el.getAttribute('alt') || el.getAttribute('aria-label'))) ||
            loneStar && scMarked(el)));
        const code = parts.find(el => scCode.test(text(el)) || loneStar &&
            (scMarked(el) || scCode.test(clean(el.getAttribute('alt') || el.getAttribute('aria-label'))) ||
             (named && /^s$/i.test(text(el)))));
        let amount = parts.length===2 && code ? parts.find(el=>el!==code) : null;
        if (loneStar && !amount && parts.length===1 && scCode.test(clean(scope.getAttribute('data-currency')))) amount = parts[0];
        if (!amount) continue;
        const match = numeric.exec(text(amount));
        if (!match) continue;
        const rect = amount.getBoundingClientRect();
        const hit = document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2);
        // Some prize receipts dim a still-visible header with a backdrop.
        // Don't read through an unknown overlay, login prompt, or checkout.
        if (!visibleReceipt && !knownDaily && (!hit || !control.contains(hit))) continue;
        const value = Number(match[1].replace(/,/g, ''));
        if (Number.isFinite(value) && value>=0 && value<=100000000) accounts.add(value);
    }
}
const displayed = [...accounts];
if (displayed.length>1 || (displayed.length===1 && results.balance!==undefined &&
    results.balance!==displayed[0])) {
    delete results.balance;
    return {values:results, conflicting:true, sawWallet:true};
}
if (displayed.length===1) results.balance = displayed[0];
else if (sawWallet) delete results.balance;
return {values:results, conflicting:false, sawWallet};
"""

# Fortune Wins itself denominates prizes in FC (100 FC = 1 SC / US$1).
# Keep native fields and already converted USD/SC evidence distinct until
# consistency checks in Python; the dashboard sink sees only canonical values.
_FORTUNE_WINS_BALANCES = _BALANCE_CANDIDATES + r"""
if (expected !== 'fortunewins.com' || signedOut ||
    /\/(?:cashier|coins?-store|store|purchase|shop|redeem|withdraw|payments?|buy-coins)(?:\/|$)/i.test(location.pathname)) return null;
const units = {fc:'(?:FC|fortune[ -]+coins?)', usd:'(?:USD|US\\$|\\$|US dollars?)'};
const bank = {fc:{balance:[],redeemable:[]}, usd:{balance:[],redeemable:[]}};
const word = expression => new RegExp('(?:^|[^a-z])' + expression + '(?:$|[^a-z])','i');
const currencyQualifier = '(?:account|wallet|current|available|your|total)';
const fortuneScope = el => el.closest(headerScope +
    ',[data-testid*="wallet" i],[data-testid*="balance" i],[data-qa*="wallet" i],[data-cy*="wallet" i],[class*="wallet" i],[class*="balance" i]');
function remember(currency, key, match, score) {
    if (!match) return;
    const value = Number(match[1].replace(/,/g,''));
    if (Number.isFinite(value) && value>=0 && value<=100000000) bank[currency][key].push([value,score]);
}
for (const [currency,unit] of Object.entries(units)) {
    const unitWord = word(unit);
    const quantity = new RegExp('^(?:'+unit+'\\s*)?'+num+'(?:\\s*'+unit+')?$','i');
    const bal = '(?:(?:'+currencyQualifier+' )?(?:'+unit+' )?balance(?: (?:in )?'+unit+')?|'+unit+' (?:account )?balance)';
    const red = '(?:redeemable(?: (?:account )?balance)?(?: '+unit+')?|'+unit+' redeemable(?: balance)?|available (?:to redeem|for redemption)(?: '+unit+')?|cashable(?: balance)?(?: '+unit+')?)';
    const headings = {balance:new RegExp('^'+bal+'$','i'), redeemable:new RegExp('^'+red+'$','i')};
    const inline = {balance:new RegExp('^'+bal+separator+'(?:'+unit+'\\s*)?'+num+'(?:\\s*'+unit+')?$','i'),
                    redeemable:new RegExp('^'+red+separator+'(?:'+unit+'\\s*)?'+num+'(?:\\s*'+unit+')?$','i')};
    for (const el of entries) {
        if (!visible(el) || promoted(el) || !fortuneScope(el)) continue;
        const label = clean(el.getAttribute('aria-label') || el.getAttribute('title'));
        const value = bounded(el);
        const attributes = clean(el.getAttribute('data-currency')) + ' ' + iconText(el);
        const symbols = value+' '+label+' '+attributes;
        // A candidate must never blend wallet balances with a pack Price,
        // promotion/reward count, Gold Coins, or two currency measures.
        if (!symbols.trim() || gcRe.test(symbols) || danger.test(symbols)) continue;
        for (const key of ['balance','redeemable']) {
            for (const c of [value,label]) if (c && (unitWord.test(c) || unitWord.test(attributes)))
                remember(currency,key,inline[key].exec(c),100);
            if (headings[key].test(label) && unitWord.test(label+' '+value+' '+attributes))
                remember(currency,key,quantity.exec(value),95);
            const peer = el.nextElementSibling;
            if (!headings[key].test(value) || !visible(peer) || promoted(peer) ||
                !el.parentElement || el.parentElement.matches(headerScope) || fortuneScope(el)!==fortuneScope(peer)) continue;
            const peerText=bounded(peer), peerHints=peerText+' '+iconText(peer)+' '+clean(peer.getAttribute('data-currency'));
            if (gcRe.test(peerHints) || danger.test(peerHints) || !unitWord.test(value+' '+peerHints)) continue;
            remember(currency,key,quantity.exec(peerText),95);
        }
        // Native FC compact header counters are a normal wallet surface when
        // we also have sign-in evidence. Require explicit FC, never a bare
        // dollar value outside a labeled wallet balance.
        if (currency==='fc' && signedIn && value && unitWord.test(symbols) &&
            !componentAmount(el) && !el.matches(headerScope))
            remember(currency,'balance',quantity.exec(value),75);
    }
}
const converted = {sc:results, fc:{}, usd:{}, conflicts:[]};
for (const [currency, buckets] of Object.entries(bank)) {
    for (const [key, candidates] of Object.entries(buckets)) {
        if (!candidates.length) continue;
        const top = Math.max(...candidates.map(([,score])=>score));
        const peers = [...new Set(candidates.filter(([,score])=>score>=top-8).map(([n])=>n))];
        if (peers.length===1) converted[currency][key]=peers[0];
        else converted.conflicts.push(key);
    }
}
return converted;
"""

# Zula's display selector is optional. Only a recognized pair of currency
# controls with a known selected side may be clicked, after the claim flow.
# There is no generic clicking, discovery of private endpoints, or navigation.
_ZULA_TOGGLE = _PAGE_GUARD + r"""
if (!['zulacasino.com','yaycasino.com','americanluck.com','sportzino.com','luckparty.com','winbonanza.com','spree.com','fortunewheelz.com'].includes(expected) || signedOut || !signedIn) return null;
if (nodes(document, modalSelector).some(visible)) return null;
const groups = nodes(document,
    '[data-testid*="currency-switch" i],[data-testid*="currency-toggle" i],[data-testid*="coin-switch" i],' +
    '[class*="currency-switch" i],[class*="currency-toggle" i],[class*="coin-switch" i],' +
    'header [role="tablist"],header [role="radiogroup"],nav [role="tablist"],nav [role="radiogroup"]');
const code = el => {
    const hints = [name(el), el.querySelector('img[alt]')?.getAttribute('alt'), el.getAttribute('data-currency')]
        .map(hint => clean(hint).toLowerCase()).filter(Boolean);
    if (hints.some(n=>/\b(?:buy|purchase|shop|confirm|submit|deposit|checkout)\b/.test(n))) return '';
    const n = hints.find(hint=>/^(?:(?:switch to |show |use )?(?:sc|gc|fc|fortune coins?|sweep(?:s|stakes)? coins?|gold(?:en)? coins?))$/.test(hint))
        ?.replace(/^(?:switch to |show |use )/, '') || '';
    if (expected==='fortunewheelz.com' ? /^(?:fc|fortune coins?)$/.test(n) : /^(?:sc|sweep(?:s|stakes)? coins?)$/.test(n)) return 'sc';
    if (/^(?:gc|gold(?:en)? coins?)$/.test(n)) return 'gc';
    return '';
};
const pressed = el => ['aria-selected','aria-checked','aria-pressed'].some(attr=>el.getAttribute(attr)==='true') ||
    el.matches('[data-state="active"],[data-state="checked"],[data-selected="true"],.is-active,.active');
const pairs=[];
for (const group of groups) {
    if (!visible(group) || group.closest('form') || !group.closest(headerScope)) continue;
    const controls=nodes(group,'button,[role="tab"],[role="radio"]').filter(el=>
        visible(el) && !el.disabled && el.getAttribute('aria-disabled')!=='true' && !el.closest('a,form') &&
        (!el.hasAttribute('type') || el.getAttribute('type')==='button'));
    if (controls.length!==2) continue;
    const sc=controls.find(el=>code(el)==='sc'), gc=controls.find(el=>code(el)==='gc');
    const reachable = el => {
        const box=el.getBoundingClientRect();
        const hit=document.elementFromPoint(box.x+box.width/2,box.y+box.height/2);
        return !!hit && el.contains(hit);
    };
    if (sc && gc && reachable(sc) && reachable(gc) && pressed(sc)!==pressed(gc) &&
        !pairs.some(row=>row.sc===sc && row.gc===gc)) pairs.push({sc,gc,selected:pressed(sc)?'sc':'gc'});
}
return pairs.length===1 ? pairs[0] : null;
"""


def _hostname(lobby_url):
    try:
        url = urlsplit(lobby_url or "")
        if url.scheme == "https" and url.port in (None, 443) and not (url.username or url.password):
            return (url.hostname or "").removeprefix("www.")
    except (TypeError, ValueError):
        pass
    return ""


def read_visible_balances(driver, lobby_url, *, strict=False):
    """Read only visible account totals on this casino's verified HTTPS origin."""
    hostname = _hostname(lobby_url)
    if not hostname or driver is None:
        return {}
    try:
        amounts = driver.execute_script(_VISIBLE_BALANCES, hostname)
    except Exception:
        if strict:
            raise
        return {}
    return _valid_amounts(amounts)


def _valid_amounts(amounts):
    if not isinstance(amounts, dict):
        return {}
    return {key: value for key, value in amounts.items()
            if key in {"balance", "redeemable"} and type(value) in (int, float)
            and 0 <= value <= _MAX_SC and math.isfinite(value)}


def _normalize_fortune_wins(payload):
    """Combine matching native FC, SC, and explicit USD without dividing twice."""
    if not isinstance(payload, dict):
        return {}, False
    conflict_keys = payload.get("conflicts")
    conflicts = (set(value for value in conflict_keys if value in ("balance", "redeemable"))
                 if isinstance(conflict_keys, list) else set())
    choices = {"balance": set(), "redeemable": set()}
    for unit in ("sc", "fc", "usd"):
        for key, value in _valid_amounts(payload.get(unit)).items():
            number = Decimal(str(value))
            converted = number / 100 if unit == "fc" else number
            choices[key].add(converted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    result = {}
    for key, options in choices.items():
        if len(options) > 1:
            conflicts.add(key)
        if len(options) == 1 and key not in conflicts:
            result[key] = float(next(iter(options)))
    return result, bool(conflicts)


def _read_fortune_wins_wallet(driver, lobby_url, *, pause=time.sleep):
    if _hostname(lobby_url) != "fortunewins.com":
        return {}, False
    previous = None
    for attempt in range(3):
        payload = driver.execute_script(_FORTUNE_WINS_BALANCES, "fortunewins.com")
        if not isinstance(payload, dict):
            return {}, False
        values, conflict = _normalize_fortune_wins(payload)
        if previous is not None and values == previous:
            return values, conflict
        previous = values
        if attempt < 2:
            pause(0.16)
    return {}, True


def _read_dara_wallet(driver, *, pause=time.sleep):
    """Confirm matching samples of Dara's named Special Coin fields."""
    previous = {}
    conflicts = set()
    stable = {}
    switched = closed = False
    for attempt in range(6):
        if attempt:
            pause(0.22)
        row = driver.execute_script(DARA_DOM, "daracasino.com", "wallet")
        if not isinstance(row, dict) or row.get("stage") is None:
            return {}, "fallback"
        stage = row.get("stage")
        if stage == "overlay":
            return {}, "overlay"
        if stage != "ready":
            return {}, "protected"
        conflicts = set(row.get("conflicts") or ()) & {"balance", "redeemable"}
        current = {key: val for key, val in _valid_amounts(row.get("values")).items() if key not in conflicts}
        stable = {key: val for key, val in current.items() if previous.get(key) == val}
        click = None
        if not closed and "balance" not in current and row.get("closeReceipt") is not None:
            closed, click = True, row["closeReceipt"]
        elif not switched and "balance" not in current and row.get("toggle") is not None:
            switched, click = True, row["toggle"]
        if click is not None:
            try:
                click.click()
            except Exception:
                pass
            previous = {}
            continue
        if current and current == previous and not conflicts:
            return stable, "ready"
        if not current and not previous and not conflicts and attempt >= 2:
            return {}, "fallback"
        previous = current
    return stable, "conflict"


def _read_funrize_wallet(driver, *, pause=time.sleep):
    """Wait for header hydration; require two consecutive matching Entries samples."""
    previous = None
    state = "fallback"
    saw_candidate = False
    for attempt in range(10):
        if attempt:
            pause(0.3)
        row = driver.execute_script(FUNRIZE_SURFACE, "funrize.com", "wallet")
        if not isinstance(row, dict):
            return None, "fallback"
        state = row.get("state")
        if state in {"protected", "login"}:
            return None, "protected"
        if state == "fallback":
            return None, "fallback"
        value = (_valid_amounts({"balance": row.get("value")}).get("balance")
                 if state == "ready" and not row.get("conflict") else None)
        if value is not None and value == previous:
            return value, "ready"
        saw_candidate |= value is not None or bool(row.get("conflict"))
        previous = value  # A transient overlay or guest skeleton breaks the streak.
    if state == "overlay":
        return None, "overlay"
    return None, "conflict" if saw_candidate and state == "ready" else "fallback"


def _read_realprize_wallet(driver, lobby_url, *, pause=time.sleep):
    """Read the shared Prize-style header only after two matching snapshots."""
    host = _hostname(lobby_url)
    if host not in {"realprize.com", "lonestarcasino.com"}:
        return {}, False
    previous = None
    stable = {}
    observed_value = False
    unresolved = False
    for attempt in range(4):
        result = driver.execute_script(_REALPRIZE_BALANCES, host)
        if not isinstance(result, dict):
            # Login, protected UI, or navigation. Never return the last page's data.
            return {}, False
        current = _valid_amounts(result.get("values"))
        conflict = result.get("conflicting") is True
        stable = {key: value for key, value in current.items()
                  if previous is not None and previous.get(key) == value}
        unresolved = conflict or (observed_value and not stable)
        if current and current == previous and not conflict:
            return stable, False
        observed_value |= bool(current)
        if not current and not conflict and not result.get("sawWallet") and not observed_value:
            return {}, False
        if attempt < 3:
            pause(0.22)
        previous = current
    return stable, unresolved or (observed_value and not stable)


_SWITCH_HOSTS = COIN_HEADER_HOSTS | {"spree.com"}


def _toggle(driver, host="zulacasino.com"):
    if host not in _SWITCH_HOSTS:
        return None
    try:
        result = driver.execute_script(_ZULA_TOGGLE, host)
    except Exception:
        return None
    if isinstance(result, dict) and result.get("selected") in {"sc", "gc"}:
        return result
    return None


_ZULA_CLOSE_STORE = _PAGE_GUARD + r"""
if (expected !== 'zulacasino.com' || !signedIn) return null;
const roots = nodes(document, modalSelector + ',[data-sentry-component="CoinStoreDialog"],.new-coin-store-dialog')
    .filter(el=>visible(el) && /\bcoin store\b/i.test(text(el)) && /\bdaily bonus\b/i.test(text(el)));
const choices = [...new Set(roots.flatMap(root=>nodes(root,'button').filter(el=>
    visible(el) && !el.disabled && !el.closest('form,a') && el.getAttribute('aria-disabled')!=='true' &&
    (!el.hasAttribute('type') || el.getAttribute('type')==='button') &&
    /^(?:close(?: (?:coin store|dialog))?|×|✕)$/i.test(name(el)))))];
return choices.length===1 ? choices[0] : null;
"""


def _close_zula_store(driver):
    """Close only Zula's positively identified Coin Store, after its job."""
    try:
        button = driver.execute_script(_ZULA_CLOSE_STORE, "zulacasino.com")
        if button is not None:
            button.click()
            return True
    except Exception:
        pass
    return False


def _read_zula_sc_view(driver, lobby_url, *, pause=time.sleep):
    """Temporarily select SC, verify the selected state, then restore GC."""
    host = _hostname(lobby_url)
    before = _toggle(driver, host)
    reopened_header = False
    if not before and host == "zulacasino.com" and _close_zula_store(driver):
        reopened_header = True
        # A store scroller can keep the underlying header inert. Wait at
        # most 750 ms for its ordinary close animation before reading it.
        for _ in range(3):
            pause(0.25)
            before = _toggle(driver, host)
            if before:
                break
    if not before:
        return read_visible_balances(driver, lobby_url) if reopened_header else {}
    if before["selected"] == "sc":
        return read_visible_balances(driver, lobby_url)
    if before.get("sc") is None:
        return {}
    values = {}
    try:
        before["sc"].click()
        # React may switch the selected tab before updating the wallet. Prefer
        # the most recent stable reading from the selected view, not the first.
        last = None
        for _ in range(4):
            pause(0.25)
            changed = _toggle(driver, host)
            reading = (read_visible_balances(driver, lobby_url)
                       if changed and changed["selected"] == "sc" else {})
            if reading and reading == last:
                values = reading
            else:
                values = {}
            last = reading
    except Exception:
        pass
    finally:
        after = _toggle(driver, host)
        if after and after["selected"] == "sc" and after.get("gc") is not None:
            try:
                after["gc"].click()
            except Exception:
                LOG.debug("[Balances] Currency display could not be restored for %s", host)
    # A top-level SC number is not automatically a redeemable balance.
    return values


_COIN_HEADER_SNAPSHOT = _PAGE_GUARD + COIN_HEADER

# Only an ordinary daily-rewards view is eligible for dismissal here. No
# controls in checkout, sign-in, or verification are ever touched.
_CLOSE_FAMILY_REWARDS = _PAGE_GUARD + r"""
if (!['zulacasino.com','yaycasino.com','sportzino.com','americanluck.com','luckparty.com','winbonanza.com'].includes(expected) ||
    signedOut || (!signedIn && !topControls.some(el=>/^inbox$/i.test(name(el))))) return null;
const selector=modalSelector + ',[data-sentry-component="CoinStoreDialog"],.new-coin-store-dialog';
const daily='.daily-bonus-box-wrap,[data-sentry-component="DailyBonusBox"],.daily-bonus-rolling-timers';
const layers=nodes(document,selector).slice(0,35).filter(visible);
const protectedLayer = el => /\b(?:checkout|order summary|payment (?:method|details)|verify|verification|captcha|responsible (?:gaming|play)|reality check|confirm (?:a |your )?(?:purchase|payment))\b/i.test(text(el).slice(0,2300));
if(layers.some(protectedLayer)) return null;
const rewards=layers.filter(el=>nodes(el,daily).slice(0,12).some(visible) ||
    (/\b(?:coin store|free coins|daily rewards?)\b/i.test(text(el).slice(0,900)) &&
        /\bdaily (?:bonus|prize|rewards?)\b/i.test(text(el).slice(0,1600))));
const options=[...new Set(rewards.flatMap(el=>nodes(el,'button').slice(0,50).filter(btn=>{
    if(!visible(btn) || btn.disabled || btn.closest('form,a') ||
        btn.getAttribute('aria-disabled')==='true' || (btn.hasAttribute('type') && btn.type!=='button') ||
        !/^(?:close(?: (?:coin store|rewards|daily bonus|dialog|modal))?|×|✕|✖)$/i.test(name(btn))) return false;
    const b=btn.getBoundingClientRect();
    return btn.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
})))];
return options.length===1 ? options[0] : null;
"""


def _coin_header_snapshot(driver, host):
    try:
        row = driver.execute_script(_COIN_HEADER_SNAPSHOT, host)
        if row is None and host == "yaycasino.com":
            row = driver.execute_script(_YAY_COIN_HEADER_SNAPSHOT, host)
    except Exception:
        return None
    return row if isinstance(row, dict) and row.get("selected") in {"gc", "sc"} else None


def _read_coin_header(site, driver, lobby, *, allow_switch=True, pause=time.sleep):
    """Read the marked number inside the selected currency control."""
    host = _hostname(lobby)
    if host not in COIN_HEADER_HOSTS:
        return {}, False
    before = _coin_header_snapshot(driver, host)
    if before is None and allow_switch and host != "fortunewheelz.com":
        try:
            closer = driver.execute_script(_CLOSE_FAMILY_REWARDS, host)
            if closer is not None:
                closer.click()
                for _ in range(3):
                    pause(0.20)
                    before = _coin_header_snapshot(driver, host)
                    if before:
                        break
        except Exception:
            pass
    if before is None or (before["selected"] == "gc" and (not allow_switch or before.get("sc") is None)):
        return {}, False
    switched = False
    try:
        if before["selected"] == "gc":
            before["sc"].click()
            switched = True
            _emit_wallet_event("wallet_currency_retry", site)
        last, stable, streak = None, None, 0
        ambiguous = False
        for attempt in range(7 if switched else 4):
            if attempt or switched:
                pause(0.24)
            current = _coin_header_snapshot(driver, host) if attempt or switched else before
            if current is None or current["selected"] != "sc":
                last, stable, streak = None, None, 0
                continue
            ambiguous = current.get("conflicting") is True
            value = _valid_amounts({"balance": current.get("balance")}).get("balance")
            if ambiguous or value is None:
                last, stable, streak = None, None, 0
                continue
            streak = streak + 1 if value == last else 1
            stable = value if streak >= (3 if switched else 2) else None
            last = value
        if stable is None:
            return {}, ambiguous
        values = {"balance": stable}
        if site == "yaycasino" and allow_switch:
            # A header total is never the redeemable value. On Yay, obtain an
            # independent matching wallet breakdown while still in SC view.
            try:
                details = _read_yay_wallet(driver, lobby, pause=pause)
            except Exception:
                details = {}
            if details.get("balance") == stable and details.get("redeemable") is not None:
                values["redeemable"] = details["redeemable"]
        return values, False
    except Exception:
        return {}, False
    finally:
        if switched:
            after = _coin_header_snapshot(driver, host)
            if after and after["selected"] == "sc" and after.get("gc") is not None:
                try:
                    after["gc"].click()
                except Exception:
                    LOG.debug("[Balances] Coin display could not be restored for %s", host)


# A known local currency pair can authenticate the compact Yay header even
# when the Casino header has no accessible Profile or Account control.
_YAY_PAIR = r"""
if (expected !== 'yaycasino.com') return null;
const header = 'header,nav,[role="banner"],[class~="header-auth"],[data-sentry-component="HeaderAuth"]';
const excluded = 'form,a,article,footer,' + modalSelector +
    ',[class*="promo" i],[class*="package" i],[class*="jackpot" i],[data-testid*="offer" i]';
const selector = 'button,[role="button"],[role="tab"],[role="radio"],[role="switch"]';
const labels = el => [el.getAttribute('data-currency'),el.getAttribute('aria-label'),el.getAttribute('title'),text(el),
    ...nodes(el,'img[alt],svg[aria-label],[role="img"][aria-label]').slice(0,8).filter(visible)
        .map(icon=>icon.getAttribute('alt') || icon.getAttribute('aria-label'))].map(clean);
const sc = /^(?:SC|sweep(?:s|stakes)? coins?)$/i, gc = /^(?:GC|gold(?:en)? coins?)$/i;
const unit = el => {
    const values = labels(el);
    const sweep = values.some(value=>sc.test(value)), gold = values.some(value=>gc.test(value));
    return sweep===gold ? '' : sweep ? 'sc' : 'gc';
};
const selected = (button, item) => {
    for (let el = button; el && item.contains(el); el = el.parentElement) {
        for (const attr of ['aria-pressed','aria-checked','aria-selected','data-selected']) {
            const value=el.getAttribute(attr);
            if (value === 'true' || value === 'false') return value === 'true';
        }
        if (el.matches('.inactive,[data-state="inactive"]')) return false;
        if (el.matches('.active,.selected,.is-active,[data-state="active"],[data-state="checked"]')) return true;
    }
    return null;
};
const number = '(?:[0-9]{1,3}(?:[, ][0-9]{3})+|[0-9]{1,9})(?:\\.[0-9]{1,2})?';
const money=new RegExp('^(?:SC\\s*)?('+number+')(?:\\s*SC)?$','i');
const read = btn => {
    // Only the SC control's rendered subtree, never elsewhere on the page.
    const raw=text(btn).replace(/([0-9])\s*\.\s*([0-9])/g,'$1.$2');
    const match=money.exec(raw);
    if (!match) return null;
    const value=Number(match[1].replace(/[, ]/g,''));
    return Number.isFinite(value) && value>=0 && value<=100000000 ? value : null;
};
const knownItem = '.FCButtonItem,.FCoins,.GCoins';
const knownGroup = '.FCButtonSection,[data-sentry-component*="CoinSwitch" i]';
const stateGroup = '[role="tablist"],[role="radiogroup"],[data-testid*="currency-switch" i]';
const records = new Map();
for (const root of nodes(document,header).slice(0,36).filter(visible)) {
    const landmark=nodes(root,'button,a,[role="button"]').slice(0,140).some(el=>visible(el) &&
        /^(?:coin store|free coins|daily rewards|my account|open account|inbox)$/i.test(name(el)));
    const eligible=nodes(root,selector).slice(0,160).filter(btn=>visible(btn) && !btn.closest(excluded) &&
        !btn.hasAttribute('formaction') && !btn.hasAttribute('data-href') &&
        (!btn.hasAttribute('type') || btn.getAttribute('type')==='button') &&
        !labels(btn).some(value=>/\b(?:buy|purchase|checkout|deposit|withdraw|redeem|claim|reward|offer|jackpot|wager|spin)\b/i.test(value)));
    const sweeps=eligible.filter(btn=>unit(btn)==='sc'), gold=eligible.filter(btn=>unit(btn)==='gc');
    // The inactive GC side may collapse entirely. On Yay's own currency
    // bar the active FCoins branch and a distinct GCoins sibling establish
    // the account chip without reading the hidden branch or clicking it.
    for (const sweep of sweeps) {
        const branch=sweep.closest('.FCButtonItem.FCoins');
        const bar=branch?.closest('.FCButtonSection');
        if (!branch || !bar || !root.contains(bar) || selected(sweep,branch)!==true ||
            sweep.closest('[aria-busy="true"],[data-loading="true"]') ||
            !bar.closest('.header-auth-currency-bar,.header-auth,[data-sentry-component="HeaderAuth"]')) continue;
        const goldBranch=nodes(bar,'.FCButtonItem.GCoins').filter(el=>el.closest('.FCButtonSection')===bar);
        if (goldBranch.length!==1 || goldBranch[0].contains(sweep) ||
            goldBranch[0].matches('.active,.selected,.is-active,[data-state="active"],[data-state="checked"]')) continue;
        const value=read(sweep);
        if (value!==null) records.set(sweep,{mode:'sc',amount:value,sweep,gold:null});
    }
    for (const sweep of sweeps) for (const g of gold) {
        let group=sweep.parentElement;
        for (let n=0; group && !group.contains(g) && n<5; ++n) group=group.parentElement;
        if (!group || !root.contains(group) || group===root || group.children.length>8 ||
            eligible.filter(btn=>group.contains(btn)).length!==2) continue;
        const item = btn => {
            let node=btn;
            while (node.parentElement!==group) node=node.parentElement;
            return node;
        };
        const sweepsItem=item(sweep), goldItem=item(g);
        const known=group.matches(knownGroup) || (sweepsItem.matches(knownItem) && goldItem.matches(knownItem));
        if (!known && !landmark && !signedIn && !group.matches(stateGroup)) continue;
        const scState=selected(sweep,sweepsItem), gcState=selected(g,goldItem);
        if (scState===gcState) continue;
        const mode=scState===true ? 'sc' : gcState===true ? 'gc' : '';
        if (!mode) continue;
        records.set(sweep,{mode,amount:mode==='sc' ? read(sweep) : null,sweep,gold:g});
    }
}
const pairs=[...records.values()];
if (!pairs.length) return null;
const modes=[...new Set(pairs.map(pair=>pair.mode))];
const amounts=[...new Set(pairs.filter(pair=>pair.amount!==null).map(pair=>pair.amount))];
if (modes.length!==1 || amounts.length>1) return {conflicting:true,session:true};
return {balance:amounts[0],session:true,mode:modes[0],pair:pairs.length===1 ? pairs[0] : null};
"""

# Yay's wallet shows a header total and separate redeemable/unplayed rows.
# All evidence is visible account UI on the existing authenticated origin.
_YAY_WALLET_SCOPE = r"""
if (expected !== 'yaycasino.com' ||
    visibleOne('iframe[title*="captcha" i],iframe[title*="security challenge" i]')) return null;
const walletText = el=>text(el).replace(/([0-9])\s*\.\s*([0-9])/g,'$1.$2');
const amount = '(?:\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?:\\.\\d{1,2})?';
const scAmount = new RegExp('^(?:SC\\s*(' + amount + ')|(' + amount + ')\\s*SC)$','i');
const panels = nodes(document,'.FCDropDown .FCDropDownContainer').filter(el=>!el.closest('form,a'));
const controls = new Set();
const safeWallet = el => visible(el) && !el.closest('form,a,'+modalSelector) &&
    !el.disabled && el.getAttribute('aria-disabled')!=='true' &&
    (!el.hasAttribute('type') || el.getAttribute('type')==='button');
const scopedRewards = modalSelector + ',[data-sentry-component="CoinStoreDialog"],[class*="CoinStoreModal" i],[class*="coin-store-modal" i]';
const explicitWallet = nodes(document,authHeader + ',' + headerScope).slice(0,48)
    .flatMap(root=>nodes(root,'button[aria-label],button[title],[role="button"][aria-label]')).filter(el=>
        safeWallet(el) && /^(?:open |show |view )?(?:(?:my |sc |sweeps coins? )?wallet|(?:sc |sweep(?:s|stakes)? coins? )balance)(?: details)?$/i.test(name(el)));
for (const el of new Set(explicitWallet)) {
    const raw = walletText(el);
    const hasCode = /^(?:sc|sweep(?:s|stakes)? coins?)$/i.test(clean(el.getAttribute('data-currency'))) ||
        nodes(el,'img[alt="SC" i],svg[aria-label="SC" i]').some(visible);
    const match = scAmount.exec(raw) || (hasCode && new RegExp('^(' + amount + ')$').exec(raw));
    const value = match ? Number((match[1]||match[2]).replace(/,/g,'')) : null;
    controls.add({el,value:Number.isFinite(value) && value<=100000000 ? value : null,linked:true});
}
// Some layouts mount the dropdown only after selection. Require three
// independent clues: the lobby Coin Store landmark, a compact SC amount
// with its currency icon, and the adjacent GC-only side of the same switch.
const yayHeaders = nodes(document,'header,nav,[role="banner"],[class*="header" i],[class*="navbar" i]')
    .filter(visible).slice(0,30);
const exact = (el,currency) => nodes(el,'img[alt],svg[aria-label]').some(icon=>
    visible(icon) && clean(icon.getAttribute('alt')||icon.getAttribute('aria-label')).toUpperCase()===currency);
const amountOnly = new RegExp('^(' + amount + ')$');
const ordinaryControl = el => safeWallet(el) &&
    (el.matches('button,[role="button"],[tabindex="0"]') || getComputedStyle(el).cursor==='pointer');
for (const header of yayHeaders) {
    if (!nodes(header,buttons).some(el=>visible(el) &&
        /^(?:coin store|free coins|get coins|daily rewards)$/i.test(name(el)))) continue;
    for (const el of nodes(header,'button,[role="button"],[tabindex="0"],div,span').slice(0,250)) {
        const raw = walletText(el);
        if (!raw || raw.length>25 || !ordinaryControl(el) || !exact(el,'SC') || exact(el,'GC')) continue;
        const m = scAmount.exec(raw) || amountOnly.exec(raw);
        if (!m) continue;
        const value = Number((m[1]||m[2]).replace(/,/g,''));
        if (!Number.isFinite(value) || value<0 || value>100000000) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width<18 || rect.width>360 || rect.height<16 || rect.height>90) continue;
        let nearGC = false;
        for (let parent=el.parentElement, i=0; parent && i<2 && !nearGC; parent=parent.parentElement,i++) {
            if (parent===header || !header.contains(parent) || parent.children.length>8) break;
            nearGC = [...parent.children].some(sibling=>{
                if (sibling.contains(el) || !visible(sibling) || !exact(sibling,'GC') || exact(sibling,'SC') ||
                    !/^(?:GC)?$/i.test(text(sibling))) return false;
                const b=sibling.getBoundingClientRect();
                const gap=Math.max(0,rect.left-b.right,b.left-rect.right);
                return gap<=36 && b.bottom>rect.top && b.top<rect.bottom;
            });
        }
        if (nearGC) controls.add({el,value,linked:false});
    }
}
for (const panel of panels) {
    const shell = panel.closest('.FCDropDown');
    let area = shell?.parentElement;
    for (let i=0; area && i<3 && area!==document.body; i++,area=area.parentElement) {
        // This is a local comparison with the known dropdown, not a page-wide
        // search for numeric buttons, currency toggles, or game controls.
        if (area.querySelectorAll('a,button,[role="button"]').length > 40) break;
        const candidates = nodes(area,'button,[role="button"],[aria-controls],div,span').filter(el=>
            !shell.contains(el) && !el.contains(shell) && visible(el) &&
            safeWallet(el));
        for (const el of candidates) {
            const raw = walletText(el);
            const scIcon = nodes(el,'img[alt="SC" i],svg[aria-label="SC" i]').some(visible);
            if (raw.length>35 || /\bGC\b/i.test(raw)) continue;
            const match = scAmount.exec(raw) ||
                (scIcon && new RegExp('^(' + amount + ')$').exec(raw));
            const controlled = el.getAttribute('aria-controls');
            const linked = !!controlled && (controlled===panel.id || controlled===shell.id);
            const inHeader = !!el.closest('header,nav,[role="banner"]') ||
                !!el.closest('[class*="header" i],[class*="navbar" i]');
            if (!match || !(linked || inHeader || area===shell.parentElement)) continue;
            const kind = el.matches('button,[role="button"],[aria-controls],[tabindex="0"]') ||
                getComputedStyle(el).cursor==='pointer';
            if (!kind) continue;
            const value = Number((match[1] || match[2]).replace(/,/g,''));
            if (Number.isFinite(value) && value>=0 && value<=100000000)
                controls.add({el,value,linked});
        }
        if (controls.size) break;
    }
}
const distinct = [...new Map([...controls].map(entry=>[entry.el,entry])).values()];
const candidates = distinct.filter(entry=>!distinct.some(other=>other!==entry &&
    other.el.contains(entry.el) && other.value===entry.value));
const linked = candidates.filter(entry=>entry.linked);
const walletControls = linked.length ? linked : candidates;
"""

# Pair fallback for display-only switching; never use passive discovery
# behind overlays as permission to click. Restore the original view after read.
_YAY_COIN_HEADER_SNAPSHOT = _PAGE_GUARD + r"""
if (signedOut || !/^\/(?:lobby\/?)?$/i.test(location.pathname) ||
    visibleOne(modalSelector + ',[data-sentry-component="CoinStoreDialog"],[class*="CoinStoreModal" i],[class*="coin-store-modal" i]'))
    return null;
const result = (()=>{ __YAY_PAIR__ })();
if (!result?.mode || result.conflicting || !result.pair) return null;
const control=el => {
    if (!el || !el.matches('button,[role="tab"],[role="radio"],[role="switch"]') || el.disabled ||
        el.getAttribute('aria-disabled')==='true') return null;
    const rect=el.getBoundingClientRect();
    const hit=document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2);
    return hit && el.contains(hit) ? el : null;
};
return {selected:result.mode,balance:result.balance ?? null,sc:control(result.pair.sweep),gc:control(result.pair.gold)};
""".replace("__YAY_PAIR__", _YAY_PAIR)


_YAY_PASSIVE = (_YAY_WALLET_SCOPE + r"""
if (signedOut || !/^\/(?:lobby\/?|rewards\/?|daily-bonus\/?)?$/i.test(location.pathname)) return null;
const paired = (()=>{ __YAY_PAIR__ })();
if (paired) return paired;
const values = [...new Set(walletControls.map(entry=>entry.value).filter(value=>value!==null))];
// Only a compact currency-identified control with a corroborating label,
// nearby paired GC control, or known wallet dropdown can establish a read.
return values.length===1 ? {balance:values[0],session:true} :
    values.length>1 ? {conflicting:true,session:true} : null;
""").replace("__YAY_PAIR__", _YAY_PAIR)

_YAY_WALLET = _PAGE_GUARD + _YAY_WALLET_SCOPE + r"""
const open = panels.filter(visible);
const unique = list => [...new Set(list)];
const account = unique(walletControls.map(entry=>entry.value).filter(value=>value!==null));
if (open.length > 1) return {recognized:true,values:{}};
if (nodes(document,scopedRewards).some(visible) && !open.length)
    return {recognized:true,values:{}};
if (!open.length) return {recognized:panels.length>0 || walletControls.length>0,
    values:account.length===1 ? {balance:account[0]} : {}};
const panel = open[0];
const rows = {redeemable:[], unplayed:[]};
let seen = false;
for (const row of nodes(panel,'.FCDropDownText').filter(visible).slice(0,12)) {
    const label = [...row.children].find(el=>el.matches('p,dt,span,[data-label]') && visible(el));
    const titles = [...row.children].filter(el=>el.matches('h3,dd,output,[data-value]') && visible(el));
    const noun = 'sweep(?:s|stakes)? coins? balance';
    const kind = ['redeemable','unplayed'].find(k=>label && new RegExp('^'+k+' '+noun+'$','i').test(text(label)));
    if (!kind) continue;
    seen = true;
    if (titles.length!==1) continue;
    const raw = text(titles[0]);
    const scIcon = nodes(titles[0],'img[alt="SC" i],svg[aria-label="SC" i]').some(visible);
    const match = scAmount.exec(raw) || (scIcon && new RegExp('^(' + amount + ')$').exec(raw));
    if (!match || /\bGC\b/i.test(raw)) continue;
    const value = Number((match[1]||match[2]).replace(/,/g,''));
    if (Number.isFinite(value) && value>=0 && value<=100000000) rows[kind].push(value);
}
const r = unique(rows.redeemable), u = unique(rows.unplayed);
if (!seen) return {recognized:true,values:{}};
const values = {};
if (r.length===1) values.redeemable = r[0];
// The wallet equation is only valid for these two explicit components on
// the same open panel. An inconsistent header may be reacting to a claim;
// wait for a fresh stable snapshot, rather than writing a stale mixed pair.
const cents = n => Math.round(n*100);
const sum = r.length===1 && u.length===1 ? (cents(r[0])+cents(u[0]))/100 : null;
if (r.length>1 || u.length>1 || account.length>1 ||
    (sum!==null && account.length===1 && cents(account[0])!==cents(sum)))
    return {recognized:true,values:{}};
if (sum!==null && sum<=100000000) values.balance=sum;
else if (account.length===1) values.balance=account[0];
return {recognized:true,values};
"""

_YAY_OPEN_CLOSE = _PAGE_GUARD + _YAY_WALLET_SCOPE + r"""
const action = arguments[1];
if (action === 'close-rewards') {
    const daily = '.daily-bonus-box-wrap,[data-sentry-component="DailyBonusBox"],.daily-bonus-rolling-timers';
    const dialogs = nodes(document,scopedRewards).filter(el=>visible(el) && nodes(el,daily).some(visible));
    const options = [...new Set(dialogs.flatMap(el=>nodes(el,'button').filter(btn=>
        visible(btn) && !btn.disabled && !btn.closest('form,a') &&
        (!btn.hasAttribute('type') || btn.getAttribute('type')==='button') &&
        /^(?:close(?: (?:coin store|rewards|dialog|modal))?|×|✕)$/i.test(name(btn)))))];
    return options.length===1 ? options[0] : null;
}
if (nodes(document,scopedRewards).some(visible)) return null;
const open = panels.filter(visible);
if ((action==='open-wallet' && open.length!==0) || (action==='close-wallet' && open.length!==1)) return null;
if (walletControls.length!==1) return null;
const button = walletControls[0].el;
// The click must land on the wallet target itself with no modal/overlay or
// unrelated control under the physical click point.
const rect = button.getBoundingClientRect();
const hit = document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
return hit && button.contains(hit) ? button : null;
"""


def _yay_evidence(driver):
    result = driver.execute_script(_YAY_WALLET, "yaycasino.com")
    if isinstance(result, dict) and type(result.get("recognized")) is bool:
        return result
    return None


def _yay_action(driver, action):
    try:
        control = driver.execute_script(_YAY_OPEN_CLOSE, "yaycasino.com", action)
        if control is not None:
            control.click()
            return True
    except Exception:
        pass
    return False


def _read_yay_wallet(driver, lobby_url, *, pause=time.sleep):
    # Refuse to click unless the known wallet has been positively identified.
    # Reading the open Coin Store is never a substitute for the account wallet.
    if _hostname(lobby_url) != "yaycasino.com":
        return {}
    reading = _yay_evidence(driver)
    if not reading or not reading["recognized"]:
        return read_visible_balances(driver, lobby_url) if reading else {}
    if "redeemable" not in (reading.get("values") or {}) and _yay_action(driver, "close-rewards"):
        pause(0.25)
    opened = _yay_action(driver, "open-wallet")
    try:
        last = None
        stable = {}
        read_error = None
        for _ in range(4):
            pause(0.3)
            try:
                current = _yay_evidence(driver)
                values = _valid_amounts(current.get("values")) if current and current["recognized"] else {}
                read_error = None
            except Exception as error:
                # One transient browser error during the animation is not
                # fatal; keep looking, and never confirm across a failed sample.
                values = {}
                read_error = error
            stable = values if values and values == last else {}
            last = values
        if not stable and read_error is not None:
            raise read_error
        return stable
    finally:
        if opened:
            _yay_action(driver, "close-wallet")


# ───────────────────────────────────────────────────────────
# Run integration / persistence
# ───────────────────────────────────────────────────────────

def configure_balance_gatherer(catalog, sink, event_sink=None):
    """Enable observations only while the private dashboard is active."""
    global _sources, _sink, _event_sink
    _sources = {row["id"]: row["url"] for row in catalog if row.get("url") and row.get("mode") in {"auto", "command"}}
    _sink = sink
    _event_sink = event_sink


def emit_casino_event(event, site):
    """Publish a fixed event code, never arbitrary browser text."""
    if _event_sink is not None:
        try:
            _event_sink(event, site)
        except Exception:
            # The log feed must never prevent a wallet observation or job.
            pass


_emit_wallet_event = emit_casino_event


def configure_claim_countdown_sink(sink):
    """Register the private dashboard's trusted post-claim timer sink."""
    global _claim_countdown_sink
    _claim_countdown_sink = sink


def record_claim_countdown(site, value, *, kind="unlock"):
    """Save a normalized timer from an explicitly supported casino module."""
    sink = _claim_countdown_sink
    if not sink or site not in {"yaycasino", "funrize", "scarletsands", "rollingriches", "taofortune", "stormrush", "sweepico", "cashoomo", "reelzappy"}:
        return
    if kind != "unlock" and (kind != "expiry" or site != "funrize"):
        return
    if value is None and kind == "expiry":
        try:
            sink(site, None, kind="expiry")
        except Exception as error:
            LOG.warning("[Countdowns] %s expiration clear skipped (%s)", site, type(error).__name__)
        return
    if not isinstance(value, str):
        return
    digits = value.split(":")
    if (len(digits) != 3 or not 2 <= len(digits[0]) <= 3 or
            any(len(part) != 2 for part in digits[1:]) or
            not all(part.isascii() and part.isdecimal() for part in digits)):
        return
    hours, minutes, seconds = map(int, digits)
    if hours > 720 or minutes > 59 or seconds > 59:
        return
    remaining = hours * 3600 + minutes * 60 + seconds
    if remaining:
        try:
            at = int(time.time()) + remaining
            if kind == "expiry":
                sink(site, at, kind=kind)
            else:
                sink(site, at)
        except Exception as error:
            LOG.warning("[Countdowns] %s observation skipped (%s)", site, type(error).__name__)


def record_yay_claim_countdown(value):
    record_claim_countdown("yaycasino", value)


def manual_balance_site(command):
    name = getattr(command, "name", "")
    return _COMMAND_KEYS.get(name, name)


@dataclass
class _RunCheckpoint:
    site: str
    browser: object
    shared: bool = False
    navigated: bool = False
    remaining_checkpoints: int = 2
    session_seen_at: float | None = None
    post_claim: bool = False
    saved_sportzino_balance: float | None = None
    saved_reelzappy_balance: float | None = None


# The regular scan stops at any checkout copy. This separate preflight
# distinguishes a known daily-reward view with an upsell from an actual
# transaction, security prompt, sign-out, or off-site redirect. It reads
# no amounts and never clicks a button or opens a link from the page.
_POST_CLAIM_VIEW = _PAGE_CONTEXT + _ACCESS_GUARD + _ACCOUNT_MARKERS + _TRANSACTION_GUARD + r"""
const lobby = arguments[1];
const action = arguments[2];
const prior = arguments[3] === true;
if (signedOut || typeof lobby !== 'string' ||
    !/^\/(?:[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*)?$/.test(lobby)) return null;
const path = location.pathname.replace(/\/+$/, '') || '/';
const isLobby = path===lobby || (expected==='yaycasino.com' && [path,lobby].every(p=>p==='/' || p==='/lobby'));
const storeShell = '[data-sentry-component="CoinStoreDialog"],[data-testid="coin-store-modal"],.new-coin-store-dialog,.coin-store-modal' +
    (expected==='sportzino.com' ? ',[data-sentry-component="CoinStoreModal"],.coin-store,.coin-store-content' : '') +
    (expected==='reelzappy.com' ? ',.app-dialog' : '');
const layers = nodes(document, modalSelector + ',' + storeShell).slice(0,45).filter(visible);
const stop = /\b(?:verify|verification|captcha|access denied|restricted account|unavailable in your (?:region|location)|checking your browser|authenticat(?:e|ion)|security check|session (?:has )?expired|log in|sign in|responsible (?:gaming|play)|reality check|self.exclusion|deposit limit|geolocation|order summary|billing address|payment (?:method|details|pending|processing)|card number|confirm (?:your |a )?(?:payment|purchase|redeem|redemption|withdrawal))\b/i;
const checkout = '[data-testid*="payment" i],[data-testid*="checkout" i]:not(button,a,[role="button"]),' +
    '[data-testid*="verification" i],input[autocomplete^="cc-" i],input[name="cardNumber" i],iframe[title*="payment" i],iframe[title*="checkout" i]';
const transactionHeading = nodes(document,'h1,h2,[role="alert"]').slice(0,45).some(el=>visible(el) &&
    /^(?:checkout|order summary|payment (?:method|details|pending|processing)|confirm (?:your )?(?:purchase|withdrawal|redemption)|location verification|account restricted)\b/i.test(text(el)));
if (visibleOne(checkout) || transactionHeading ||
    layers.some(el=>nodes(el, 'form,input,select,textarea').some(visible) ||
        stop.test(text(el).slice(0,4000)))) return null;
const rewardMark = '[data-testid="new-daily-bonus"],[data-sentry-component="DailyBonusBox"],' +
    '.serial-daily-bonus-box,.daily-bonus-box-wrap,.daily-bonus-rolling-timers';
const dailyLayer = el => el.matches(rewardMark) || nodes(el,rewardMark).slice(0,16).some(visible) ||
    (/\b(?:daily bonus|daily rewards?|daily prize)\b/i.test(text(el).slice(0,1600)) &&
        (nodes(el,'button,[role="button"]').slice(0,60).some(btn=>visible(btn) &&
            /^(?:collect|claim)(?: (?:daily )?(?:bonus|rewards?|prize))?[!.]?$/i.test(name(btn))) ||
        /\b(?:already (?:claimed|collected)|(?:bonus|reward|prize) (?:claimed|collected)|successfully (?:claimed|collected)|next daily|available in|come back tomorrow)\b/i.test(text(el).slice(0,1600))));
const storeLayer = el => ['yaycasino.com','winbonanza.com','sportzino.com','reelzappy.com'].includes(expected) &&
    (expected!=='yaycasino.com' || !unsafeModal) && el.matches(storeShell) &&
    ([name(el),...nodes(el,'h1,h2,h3,[role="heading"]').slice(0,18).filter(visible).map(text)]
        .some(value=>/^(?:coin store|free coins|daily rewards|claim free rewards)$/i.test(value)) ||
     (expected==='sportzino.com' && /\bspecial offers\b/i.test(text(el).slice(0,900)) &&
        /\bstore packages\b/i.test(text(el).slice(0,2200))));
const terminal = /(?:^|\/)(?:daily[-_](?:bonus|rewards?)|promotions?|rewards?|coin[-_]?store|bonuses|bonus)(?:\/[a-z0-9_-]+)?$/i.test(path);
const memberHeader = 'header,nav,[role="banner"],[data-sentry-component="HeaderAuth"],[class*="headerAuth" i],[class*="navbar" i]';
const yayPair = (()=>{ __YAY_PAIR__ })();
const account = signedIn || yayPair?.session || nodes(document, memberHeader).slice(0,28).some(root=>visible(root) &&
    nodes(root,'button,a,[role="button"]').slice(0,130).some(el=>visible(el) && /^(?:inbox|my profile|my account)$/i.test(name(el)))) ||
    (expected==='reelzappy.com' && path===lobby && nodes(document, memberHeader).slice(0,28).some(root=>
        visible(root) && nodes(root,'button.coin-store-button').some(visible))) ||
    (expected==='winbonanza.com' && path===lobby &&
        visibleOne('button[data-testid="coin-store-entry"],button.coin-store-button') &&
        visibleOne('[data-testid*="avatar" i],.FCButtonSection,.FCDropDown'));
const rewardView = layers.length > 0 && layers.every(el=>dailyLayer(el) || storeLayer(el));
if (unsafeModal && !rewardView) return null;
const gameplay = /\/(?:game|games|play|sportsbook|bet)(?:\/|$)/i.test(path);
// Lone Star can leave a reward receipt over its still-rendered SC header.
const mayStay = !unsafeModal && ((expected==='lonestarcasino.com' && path===lobby && rewardView) ||
    (expected==='funrize.com' && path==='/promotions') || (expected==='daracasino.com' && path===lobby));
const move = !gameplay && !mayStay && (account || prior) && (rewardView || (!isLobby && terminal && layers.length===0));
if (action==='return') {
    if (!move) return false;
    setTimeout(()=>location.assign(lobby),0);
    return true;
}
return {account:!!account, move:!!move, lobby:isLobby, rewards:rewardView,
    ready:document.readyState!=='loading', documentEpoch:performance.timeOrigin};
""".replace("__YAY_PAIR__", _YAY_PAIR)
_CHECKPOINT_MAX_AGE = 180.0
_STABLE_DOM_HOSTS = frozenset({"sportzino.com", "zulacasino.com", "americanluck.com", "spree.com", "fortunewheelz.com", "taofortune.com"})


def _stable_visible(driver, lobby_url, *, pause=time.sleep):
    """A changing animated counter is not yet a durable wallet reading."""
    previous = read_visible_balances(driver, lobby_url, strict=True)
    stable = {}
    for _ in range(3):
        pause(0.18)
        current = read_visible_balances(driver, lobby_url, strict=True)
        stable = {key: value for key, value in current.items() if previous.get(key) == value}
        if current == previous:
            break
        previous = current
    return stable


_PASSIVE_SNAPSHOT = (
    _BALANCE_CANDIDATES.replace("return null;", "return {state:'protected'};")
    + SEMANTIC_WALLET + PASSIVE_WALLET.replace("__COIN_HEADER__", COIN_HEADER)
    .replace("__TAO_HEADER__", TAO_HEADER).replace("__YAY_HEADER__", _YAY_PASSIVE)
)


def _read_passive_wallet(driver, lobby, *, checkpoint=False, pause=time.sleep):
    """Confirm already-present account values without changing the page."""
    host = _hostname(lobby)
    if not host:
        return {}, set(), "unavailable"
    last, last_path, streaks = {}, None, {}
    stable = {}
    seen = set()
    previous_conflicts = set()
    kind = "unavailable"
    retry_layout = host in COIN_HEADER_HOSTS or host == "taofortune.com"
    for attempt in range(3 if checkpoint else 8):
        if attempt:
            pause(0.22)
        try:
            sample = driver.execute_script(_PASSIVE_SNAPSHOT, host)
        except Exception:
            if attempt == 0:
                continue
            return {}, set(), "unavailable"
        if not isinstance(sample, dict) or sample.get("state") not in {"ready", "protected", "no-session"}:
            return {}, set(), "unavailable"
        if sample["state"] == "protected":
            return {}, set(), "protected"
        if sample["state"] == "no-session":
            session_retries = 5 if retry_layout and not checkpoint else 2 if retry_layout or not checkpoint else 0
            if attempt < session_retries and not last:
                continue  # Account landmarks may be mounted after hydration.
            return {}, set(), "no-session"
        path = sample.get("route")
        if not isinstance(path, str) or not path:
            return {}, set(), "unavailable"
        if last_path is not None and path != last_path:
            last, streaks, stable, seen = {}, {}, {}, set()
            previous_conflicts = set()
        last_path = path
        reported = sample.get("conflicts")
        disputed = {key for key in reported if key in ("balance", "redeemable")} if isinstance(reported, list) else set()
        previous_conflicts = disputed
        current = {key: val for key, val in _valid_amounts(sample.get("values")).items() if key not in disputed}
        proof = sample.get("provenance")
        proof = proof if isinstance(proof, dict) else {}
        staged = {key: (value, proof.get(key)) for key, value in current.items()}
        streaks = {key: 1 + (streaks.get(key, 0) if last.get(key) == reading else 0)
                   for key, reading in staged.items()}
        seen.update(current)
        stable = {key: reading[0] for key, reading in staged.items()
                  if streaks[key] >= (3 if reading[1] == "preloaded" else 2)}
        if "balance" in stable:
            kind = proof.get("balance") if proof.get("balance") in {"preloaded", "tao-header", "yay-header"} else "dom"
            if len(stable) == 2 or attempt >= 2 or checkpoint:
                return stable, previous_conflicts | (seen - stable.keys()), kind
        empty_sample_limit = (2 if retry_layout else 0) if checkpoint else (6 if retry_layout else 4)
        if not current and not last and attempt >= empty_sample_limit:
            break
        last = staged
    return stable, previous_conflicts | (seen - stable.keys()), kind


def checkpoint_wallet(site, browser):
    """Remember only a same-run account marker; the claim owns the browser."""
    teach_boundary(site, browser, allow_popup_close=True)
    run = _wallet_run.get()
    lobby = _sources.get(site)
    if (run is None or not lobby or _sink is None or run.site != site or run.browser is not browser
            or run.post_claim or run.remaining_checkpoints <= 0):
        return
    run.remaining_checkpoints -= 1
    try:
        driver = browser if run.shared else browser.driver
        path = _wallet_lobby_path(lobby)
        if path:
            marker = driver.execute_script(_POST_CLAIM_VIEW, _hostname(lobby), path, "read", False)
            if isinstance(marker, dict) and marker.get("account") is True:
                run.session_seen_at = time.monotonic()
    except Exception:
        # Never delay, retry, or change a claim just to get this marker.
        pass


def _same_run_account(run):
    return (run is not None and run.session_seen_at is not None and
            time.monotonic() - run.session_seen_at <= _CHECKPOINT_MAX_AGE)


def _prepare_post_claim_wallet(site, driver, lobby, run, *, pause=time.sleep):
    """Hand off an ordinary rewards page to the signed-in lobby once."""
    path = _wallet_lobby_path(lobby)
    if not path:
        return True
    host, prior = _hostname(lobby), _same_run_account(run)

    def view(action="read"):
        return driver.execute_script(_POST_CLAIM_VIEW, host, path, action, prior)

    state = view()
    if not isinstance(state, dict):
        return False
    if not state.get("move"):
        return True  # Existing passive-first scanner for ordinary surfaces.
    previous_document = state.get("documentEpoch")
    if view("return") is not True:
        return False
    # Allow the navigation to commit before the first sample. Do not keep
    # attempting navigation if it ends on login, another site, or a gate.
    for _ in range(20):
        pause(0.22)
        state = view()
        if not isinstance(state, dict):
            return False
        if (state.get("lobby") and state.get("ready") and not state.get("rewards") and
                state.get("documentEpoch") != previous_document):
            _emit_wallet_event("wallet_post_claim_lobby", site)
            return True
    _emit_wallet_event("wallet_post_claim_lobby_timeout", site)
    return None


# Use only known first-party paths from the catalog. Dashboard custom and
# tracker-only sites never enter this flow. URL parameters and fragments
# are not carried across a recovery navigation.
_DETAILED_WALLET_SITES = frozenset({"sportzino", "spree", "yaycasino", "fortunewheelz", "taofortune"})


def _wallet_lobby_path(lobby):
    if not _hostname(lobby):
        return None
    parsed = urlsplit(lobby)
    path = parsed.path.rstrip("/") or "/"
    if parsed.query or parsed.fragment or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*)?", path):
        return None
    return path


_RECOVERY_SNAPSHOT = _BALANCE_CANDIDATES + SEMANTIC_WALLET + r"""
const path = arguments[1];
const action = arguments[2];
const prior = arguments[3] === true;
if (typeof path !== 'string' || !/^\/(?:[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*)?$/.test(path) || signedOut ||
    /\/(?:game|play|bet|sportsbook)(?:\/|$)/i.test(location.pathname)) return null;
const cleanPath = p=>p.replace(/\/+$/, '') || '/';
const isLobby = cleanPath(location.pathname) === path || (expected==='yaycasino.com' &&
    [cleanPath(location.pathname),path].every(p=>p==='/' || p==='/lobby'));
const signed = signedIn || (expected==='yaycasino.com' && visibleOne('.FCDropDown .FCDropDownContainer'));
const promoSelector = modalSelector + ',[data-testid*="promotion-modal" i],[data-testid*="offer-popup" i],' +
    '[class*="promo-modal" i],[class*="promotion-modal" i],[class*="promo-popup" i],[class*="popup-overlay" i]';
const allLayers = nodes(document,promoSelector).filter(visible).slice(0,32);
const layers = allLayers.filter(el=>!walletHeading(el));
const guarded = el=>/\b(?:verify|verification|captcha|security check|sign in|log in|session expired|payment|checkout|confirm (?:purchase|redemption)|responsible (?:play|gaming)|self.exclusion|deposit limit|reality check|age requirement|geolocation|gambling limit|terms (?:of|and))\b/i
    .test([text(el),name(el),...nodes(el,'img[alt]').slice(0,20).map(img=>img.alt)].join(' ').slice(0,3500));
if (allLayers.some(guarded)) return null;
if (!signed && !prior) return null;
const isSafeControl = el => visible(el) && reached(el) && !el.disabled &&
    el.getAttribute('aria-disabled')!=='true' && !el.closest('form,a,'+promoSelector) &&
    (!el.hasAttribute('type') || el.getAttribute('type')==='button');
if (action==='sweeps-view' || action==='restore-gold') {
    if (!signed || layers.length || expected==='stake.us') return null;
    const restore = action==='restore-gold';
    const wanted = expected==='fortunewheelz.com' ? /^(?:fc|fortune[ -]+coins?)$/i :
        /^(?:sc|sweep(?:s|stakes)?[ -]+coins?)$/i;
    const gold = /^(?:gc|gold(?:en)?[ -]+coins?)$/i;
    const unit = btn => (accessible(btn) || name(btn)).replace(/^(?:switch to |view |show )/i,'').trim();
    const status = btn=>{
        const attr = btn.getAttribute('role')==='tab' ? 'aria-selected' :
            btn.getAttribute('role')==='radio' ? 'aria-checked' : 'aria-pressed';
        const raw=btn.getAttribute(attr);
        return raw==='true' ? true : raw==='false' ? false : null;
    };
    const pairs=[];
    for(const header of nodes(document,headerScope).filter(visible).slice(0,25)){
        for(const group of nodes(header,'[role="tablist"],[role="radiogroup"],[role="group"][aria-label]').slice(0,35)){
            if(!/^(?:coin|currency|wallet currency|coin mode|currency display|display currency|balance currency|coin type|currency type|switch currency)(?: selector)?$/i.test(accessible(group))) continue;
            const options=nodes(group,'button,[role="tab"],[role="radio"]').filter(isSafeControl);
            if(options.length!==2 || options.some(btn=>status(btn)===null || btn.getAttribute('aria-controls') ||
                btn.getAttribute('aria-haspopup'))) continue;
            const gc=options.find(btn=>gold.test(unit(btn))), sc=options.find(btn=>wanted.test(unit(btn)));
            if(gc && sc && status(gc)===!restore && status(sc)===restore) pairs.push(restore ? gc : sc);
        }
    }
    const distinct=[...new Set(pairs)];
    return distinct.length===1 ? distinct[0] : null;
}
if (action==='open-wallet' || action==='close-wallet') {
    if (layers.length) return null;
    const closing = action==='close-wallet';
    const menuName = /^(?:show |open |view |hide |close )?(?:(?:my |account |sc |sweepstakes coins? )?wallet(?: balances?| details?)?|(?:account |coin |sweepstakes coins? |sc )?balances?)(?: details)?$/i;
    const controls = [];
    for(const header of nodes(document,headerScope).filter(visible).slice(0,25)){
        for(const btn of nodes(header,'button[aria-controls][aria-expanded],[role="button"][aria-controls][aria-expanded]').slice(0,60)){
            if(!isSafeControl(btn) || !menuName.test(accessible(btn) || name(btn))) continue;
            const ids=clean(btn.getAttribute('aria-controls'));
            if(!ids || ids.includes(' ') || btn.getAttribute('aria-expanded')!==(closing?'true':'false')) continue;
            const panel=document.getElementById(ids);
            if(!panel || panel.contains(btn) || panel.closest(advert) || !panel.matches(accountPane) ||
                !walletTitle.test(accessible(panel)) || visible(panel)!==closing) continue;
            if(closing && protectedCopy.test(text(panel).slice(0,2000))) continue;
            controls.push(btn);
        }
        for(const summary of nodes(header,'details > summary').slice(0,20)){
            const parent=summary.parentElement;
            if(isSafeControl(summary) && parent.open===closing &&
                menuName.test(accessible(summary) || name(summary)) &&
                !parent.closest(advert) && !protectedCopy.test(text(parent).slice(0,2000))) controls.push(summary);
        }
    }
    const distinct=[...new Set(controls)];
    return distinct.length===1 ? distinct[0] : null;
}
if (action==='visit-balances') {
    if(layers.length) return null;
    const safePaths = /^\/(?:wallet|account|profile)\/(?:coin-)?balances?\/?$/i;
    const choices = new Set();
    for(const header of nodes(document,headerScope).filter(visible).slice(0,25)) {
        for(const a of nodes(header,'a[href]').slice(0,90)){
            if(!isSafeControlLink(a) || !/^(?:my |account |wallet |coin |view )?balances?$/i.test(accessible(a) || name(a))) continue;
            try{
                const link = new URL(a.getAttribute('href'),location.href);
                if(link.origin===location.origin && !link.search && !link.hash && !link.username && !link.password &&
                    safePaths.test(link.pathname) && cleanPath(location.pathname)!==cleanPath(link.pathname))
                    choices.add(link.pathname);
            } catch {}
        }
    }
    if(choices.size!==1) return null;
    const target=[...choices][0];
    setTimeout(()=>location.assign(target),0);
    return cleanPath(target);
}
function isSafeControlLink(a) {
    return visible(a) && reached(a) && !a.closest(advert+','+promoSelector) &&
        !a.hasAttribute('download') && (!a.target || a.target==='_self') &&
        a.getAttribute('aria-disabled')!=='true';
}
if (action === 'visit') {
    if (isLobby || layers.length) return null;
    // Fixed path, not derived from an offer, dashboard input or arbitrary href.
    setTimeout(()=>location.assign(path),0);
    return true;
}
if (action === 'close-promo') {
    const close = /^(?:close(?: (?:offer|promotion|promo|dialog|modal|popup|rewards?|daily bonus))?|dismiss(?: (?:offer|promotion|promo|popup|rewards?|daily bonus))?|x|×|✕|✖)$/i;
    const offers = layers.filter(el=>{
        const copy = [text(el),name(el),...nodes(el,'img[alt]').filter(visible).slice(0,12).map(img=>img.alt)]
            .join(' ').slice(0,2600);
        // A Play Now CTA is never clicked. An offer timer plus that CTA is
        // useful evidence when the artwork itself has no accessible text.
        const promo = /\b(?:get up to \d+\s*% off|limited.time offer|offers? ends? in|promotional offer|promotion ends)\b/i.test(copy) &&
            !/\b(?:daily bonus|coin store|account settings)\b/i.test(copy);
        const finished = /\bdaily (?:bonus|rewards?|prize)\b/i.test(copy) &&
            /\b(?:already (?:claimed|collected)|successfully (?:claimed|collected)|(?:claimed|collected) successfully|next daily|available in|come back (?:in|tomorrow))\b/i.test(copy) &&
            !nodes(el,'button,[role="button"],a').slice(0,40).some(btn=>visible(btn) &&
                /^(?:claim|collect|redeem|buy|purchase|confirm|pay|play)(?: now| bonus| reward| prize)?[!.]?$/i.test(name(btn)));
        return promo || finished;
    });
    const controls = 'button,[role="button"]';
    const buttons = [...new Set(offers.flatMap(root=>{
        // Portal buttons can be outside the dialog but must explicitly name
        // that exact dialog. Never search by screen position or click an X
        // in another popup merely because it is nearby.
        const portals = root.id ? nodes(document, 'button[aria-controls],[role="button"][aria-controls]')
            .slice(0,80).filter(el=>el.getAttribute('aria-controls')===root.id && !el.closest(promoSelector)) : [];
        return [...nodes(root,controls), ...portals].slice(0,100).filter(el=>
            visible(el) && reached(el) && !el.disabled && !el.closest('form,a') &&
            el.getAttribute('aria-disabled')!=='true' &&
            (!el.hasAttribute('type') || el.getAttribute('type') === 'button') &&
            [el.getAttribute('aria-label'),el.getAttribute('title'),text(el)].some(label=>close.test(clean(label))));
    }))];
    return buttons.length===1 ? buttons[0] : null;
}
// Combine independent readouts without silently favoring one when both
// are credible and disagree. A field's ambiguity never invalidates an
// independently verified *other* field.
const agreement = {...results, ...semanticResult};
const disputes = new Set([...ambiguous, ...semanticConflicts]);
for(const key of ['balance','redeemable']){
    if(key in semanticResult && key in results && semanticResult[key]!==results[key]) disputes.add(key);
    if(disputes.has(key)) delete agreement[key];
}
return {path:cleanPath(location.pathname), lobby:isLobby, ready:document.readyState!=='loading',
    values:agreement, ambiguous:[...disputes], semantic:Object.keys(semanticResult),
    layers:layers.length, trusted:!!(signed || prior)};
"""


def _recover_lobby_wallet(site, driver, lobby, values, *, checkpoint=None, pause=time.sleep):
    """Recover from missing wallet data with bounded, first-party UI steps."""
    host, path = _hostname(lobby), _wallet_lobby_path(lobby)
    if not path:
        return values, False
    prior = _same_run_account(checkpoint)

    def state(action="read"):
        return driver.execute_script(_RECOVERY_SNAPSHOT, host, path, action, prior)

    def click(action, event=None):
        control = state(action)
        if control is None:
            return False
        try:
            control.click()
        except Exception:
            return False
        if event:
            _emit_wallet_event(event, site)
        return True

    def wait_for_route(predicate):
        for _ in range(16):
            pause(0.25)
            p = state()
            if not isinstance(p, dict):
                # Redirected to login, a gate, or another origin.
                return None
            if p.get("ready") and predicate(p):
                return p
        return None

    def dismiss_promo(p):
        if p.get("layers") and click("close-promo", "wallet_promo_retry"):
            for _ in range(4):
                pause(0.20)
                p = state()
                if not isinstance(p, dict) or not p.get("layers"):
                    break
        return p

    def stable_sample(p, attempts):
        last, current, previous_path = {}, {}, None
        for i in range(attempts):
            if not isinstance(p, dict):
                return {}, set(), None
            observed = _valid_amounts(p.get("values")) if not p.get("layers") else {}
            new_path = p.get("path")
            if new_path != previous_path:
                last = {}
            current = {key: value for key, value in observed.items() if last.get(key) == value}
            if observed and observed == last:
                break
            last, previous_path = observed, new_path
            if i+1<attempts:
                pause(0.24)
                p = state()
        ambiguous = set(p.get("ambiguous") or ())
        return {key: val for key, val in current.items() if key not in ambiguous}, ambiguous, p

    page = state()
    if not isinstance(page, dict) or page.get("trusted") is not True:
        return values, False
    prior = True  # Same-run trust; every subsequent sample still has page gates.
    page = dismiss_promo(page)
    if page is None:
        return {}, False

    # Try the current clean view first; avoid a page load if the data is here.
    found, conflicts, page = stable_sample(page, 3)
    if page is None:
        return {}, False
    if conflicts:
        return {key: val for key, val in {**values, **found}.items() if key not in conflicts}, True
    if found and any(key in values and values[key] != val for key, val in found.items()):
        # A new stable snapshot takes precedence over earlier partial data.
        values = found
    elif found:
        values = {**values, **found}
    if len(values) == 2 or page.get("layers"):
        return values, False

    moved = False
    if not page.get("lobby") and ("balance" not in values or site in _DETAILED_WALLET_SITES) and state("visit") is True:
        _emit_wallet_event("wallet_lobby_retry", site)
        page = wait_for_route(lambda p: p.get("lobby"))
        if page is None:
            return {}, False
        moved = True
        # Re-run the non-click reader on the new lobby DOM before touching
        # any display controls. A promo may cover a perfectly usable header.
        if host in COIN_HEADER_HOSTS or site == "taofortune":
            passive, disputed, passive_state = _read_passive_wallet(driver, lobby, pause=pause)
            if passive_state == "protected":
                return {}, False
            if disputed:
                return {key: val for key, val in passive.items() if key not in disputed}, True
            if "balance" in passive:
                _emit_wallet_event("wallet_lobby_header", site)
                return passive, False
        page = dismiss_promo(page)
        if page is None:
            return {}, False
    if site in {"yaycasino", "realprize", "lonestar", "fortunecoins"} and moved:
        if site == "yaycasino":
            specific, conflict = _read_yay_wallet(driver, lobby), False
        elif site == "lonestar":
            from lonestarAPI import read_wallet
            specific, status = read_wallet(driver, pause=pause)
            if status in {"protected", "overlay"}:
                return {}, False
            conflict = status == "conflict"
            if status == "fallback":
                specific, conflict = _read_realprize_wallet(driver, lobby)
        elif site == "realprize":
            specific, conflict = _read_realprize_wallet(driver, lobby)
        else:
            specific, conflict = _read_fortune_wins_wallet(driver, lobby)
        if conflict:
            return specific, True
        if specific:
            values = specific
        if len(values) == 2:
            return values, False
        page = state()

    if not isinstance(page, dict):
        return {}, False
    if page.get("layers"):
        return values, False
    found, conflicts, page = stable_sample(page, 5 if moved else 2)
    if page is None:
        return {}, False
    if conflicts:
        return {key: val for key, val in {**values, **found}.items() if key not in conflicts}, True
    if found:
        values = found if moved else {**values, **found}
    if len(values) == 2 or page.get("layers"):
        return values, False

    # A genuine display-only coin selector can make SC visible. Recheck
    # the selected view through the same widget and always try to restore it.
    if "balance" not in values and host not in COIN_HEADER_HOSTS and click("sweeps-view", "wallet_currency_retry"):
        try:
            pause(0.25)
            # Only sample after the exact pair reports that the SC side
            # became selected. Otherwise the counter may still be gold.
            for _ in range(5):
                if state("restore-gold") is not None:
                    break
                pause(0.20)
            else:
                return values, False
            found, conflicts, page = stable_sample(state(), 5)
        finally:
            click("restore-gold")
        if page is None:
            return {}, False
        if conflicts:
            return {key: val for key, val in {**values, **found}.items() if key not in conflicts}, True
        if found:
            values = found
        if len(values) == 2:
            return values, False

    # Names alone are not permission to click: require a real ARIA-linked
    # disclosure or native details control, and never an action link.
    if click("open-wallet", "wallet_disclosure_retry"):
        try:
            pause(0.25)
            found, conflicts, page = stable_sample(state(), 5)
        finally:
            click("close-wallet")
        if page is None:
            return {}, False
        if conflicts:
            return {key: val for key, val in {**values, **found}.items() if key not in conflicts}, True
        if found:
            values = (found if any(key in values and values[key] != val for key, val in found.items())
                      else {**values, **found})
    if "balance" not in values:
        target = state("visit-balances")
        if isinstance(target, str):
            _emit_wallet_event("wallet_balance_page_retry", site)
            page = wait_for_route(lambda p: p.get("path") == target)
            if page is None:
                return {}, False
            found, conflicts, page = stable_sample(page, 6)
            if page is None:
                return {}, False
            if conflicts:
                return {key: val for key, val in found.items() if key not in conflicts}, True
            return found or values, False
    return values, False


def _capture_sportzino_wallet(driver, *, checkpoint=None, before_claim=False):
    from sportzino_wallet import read_sportzino_wallet

    sink = _sink
    if sink is None:
        return "fallback"
    amount, state = read_sportzino_wallet(driver, allow_display_switch=True)
    if state == "protected":
        _emit_wallet_event("wallet_protected", "sportzino")
        return state
    if state == "conflict":
        _emit_wallet_event("wallet_conflicting", "sportzino")
        return state
    if state == "social-overlay":
        _emit_wallet_event("wallet_sportzino_social_overlay", "sportzino")
        return state
    values = _valid_amounts({"balance": amount})
    if "balance" not in values:
        return "fallback"
    amount = values["balance"]
    if not before_claim and checkpoint is not None and checkpoint.saved_sportzino_balance == amount:
        # We've already stored this exact observation in this run. Don't
        # write the state again just to refresh its timestamp.
        _emit_wallet_event("wallet_sportzino_unchanged", "sportzino")
    elif sink("sportzino", balance=amount) is False:
        _emit_wallet_event("wallet_not_tracked", "sportzino")
    else:
        if checkpoint is not None:
            checkpoint.saved_sportzino_balance = amount
            checkpoint.session_seen_at = time.monotonic()
        _emit_wallet_event("wallet_sportzino_before" if before_claim else "wallet_sportzino_after", "sportzino")
    return "ready"


def capture_sportzino_header(browser):
    """Bounded, same-window wallet check after login and before Coin Store."""
    if _sink is None or "sportzino" not in _sources:
        return
    run = _wallet_run.get()
    if run is None or run.site != "sportzino" or run.browser is not browser or run.post_claim:
        return
    _emit_wallet_event("wallet_sportzino_precheck", "sportzino")
    try:
        if _capture_sportzino_wallet(browser.driver, checkpoint=run, before_claim=True) == "fallback":
            _emit_wallet_event("wallet_sportzino_header_missing", "sportzino")
    except Exception as error:
        _emit_wallet_event("wallet_read_error", "sportzino")
        LOG.debug("[Balances] Sportzino pre-claim observation skipped (%s)", type(error).__name__)


def _capture_reelzappy_wallet(driver, *, checkpoint=None, before_claim=False):
    """Use only authenticated Reel Zappy SC header evidence, not generic page numbers."""
    from sportzino_wallet import read_reelzappy_wallet

    sink = _sink
    if sink is None:
        return "fallback"
    amount, state = read_reelzappy_wallet(driver, allow_display_switch=True)
    if state in {"protected", "conflict"}:
        _emit_wallet_event("wallet_protected" if state == "protected" else "wallet_conflicting", "reelzappy")
        return state
    values = _valid_amounts({"balance": amount})
    if "balance" not in values:
        return "fallback"
    amount = values["balance"]
    if checkpoint is not None and checkpoint.saved_reelzappy_balance == amount:
        _emit_wallet_event("wallet_reelzappy_unchanged", "reelzappy")
    elif sink("reelzappy", balance=amount) is False:
        _emit_wallet_event("wallet_not_tracked", "reelzappy")
    else:
        if checkpoint is not None:
            checkpoint.saved_reelzappy_balance = amount
            checkpoint.session_seen_at = time.monotonic()
        _emit_wallet_event("wallet_reelzappy_before" if before_claim else "wallet_reelzappy_after", "reelzappy")
    return "ready"


def capture_reelzappy_header(browser):
    """Take a bounded pre-claim SC observation only in this Reel Zappy browser."""
    run = _wallet_run.get()
    if (_sink is None or "reelzappy" not in _sources or run is None or
            run.site != "reelzappy" or run.browser is not browser or run.post_claim):
        return
    # Independent signed-in marker enables one post-claim lobby recovery,
    # even if the pre-claim amount is unavailable.
    checkpoint_wallet("reelzappy", browser)
    try:
        if _capture_reelzappy_wallet(browser.driver, checkpoint=run, before_claim=True) == "fallback":
            _emit_wallet_event("wallet_reelzappy_header_missing", "reelzappy")
    except Exception as error:
        _emit_wallet_event("wallet_read_error", "reelzappy")
        LOG.debug("[Balances] Reel Zappy pre-claim observation skipped (%s)", type(error).__name__)


def capture_balance(site, driver, *, allow_display_switch=False, checkpoint=None):
    lobby = _sources.get(site)
    sink = _sink
    if not lobby or sink is None:
        return
    _emit_wallet_event("wallet_check", site)
    if driver is None:
        _emit_wallet_event("wallet_read_error", site)
        return
    try:
        conflict = False
        read_error = None
        host = _hostname(lobby)
        # Funrize has a first-party, guarded Entries reader. Try it in the
        # reward browser before generic preflight labels the modal as unsafe.
        # Its own login, transaction and access guards still stop the scan.
        if site == "funrize":
            amount, state = _read_funrize_wallet(driver)
            if amount is not None:
                _emit_wallet_event("wallet_not_tracked" if sink(site, balance=amount) is False
                                   else "wallet_funrize_header", site)
                return
            if state in {"protected", "overlay", "conflict"}:
                _emit_wallet_event({"protected": "wallet_protected", "overlay": "wallet_funrize_overlay",
                                    "conflict": "wallet_conflicting"}[state], site)
                return
        # The Prize-style lobby can render both GC and SC under one
        # shared button. Inspect its selected display before navigation.
        if site == "lonestar":
            from lonestarAPI import read_wallet
            amounts, state = read_wallet(driver)
            if state in {"protected", "overlay", "conflict"}:
                _emit_wallet_event({"protected": "wallet_protected", "overlay": "wallet_no_read",
                                    "conflict": "wallet_conflicting"}[state], site)
                return
            if "balance" in amounts:
                event = "wallet_both" if len(amounts) == 2 else "wallet_account"
                _emit_wallet_event("wallet_not_tracked" if sink(site, **amounts) is False else event, site)
                return
        if site == "sweepico":
            amount, state = read_entries_wallet(driver)
            if amount is not None:
                _emit_wallet_event("wallet_not_tracked" if sink(site, balance=amount) is False
                                   else "wallet_account", site)
                return
            if state in {"protected", "conflict"}:
                _emit_wallet_event("wallet_protected" if state == "protected" else "wallet_conflicting", site)
                return
        if site == "sportzino" and _capture_sportzino_wallet(driver, checkpoint=checkpoint) != "fallback":
            return
        if site == "reelzappy":
            state = _capture_reelzappy_wallet(driver, checkpoint=checkpoint)
            if state != "fallback":
                return
            if checkpoint is not None and checkpoint.post_claim:
                prepared = _prepare_post_claim_wallet(site, driver, lobby, checkpoint)
                if prepared is not True:
                    if prepared is False:
                        _emit_wallet_event("wallet_protected", site)
                    return
                if _capture_reelzappy_wallet(driver, checkpoint=checkpoint) != "fallback":
                    return
            # No page-wide or currency-ambiguous fallback for a new sister site.
            _emit_wallet_event("wallet_reelzappy_header_missing", site)
            return
        if checkpoint is not None and checkpoint.post_claim:
            prepared = _prepare_post_claim_wallet(site, driver, lobby, checkpoint)
            if prepared is not True:
                if prepared is False:
                    _emit_wallet_event("wallet_protected", site)
                return
            if site == "sportzino" and _capture_sportzino_wallet(driver, checkpoint=checkpoint) != "fallback":
                return
            if site == "sweepico":
                amount, state = read_entries_wallet(driver)
                if amount is not None:
                    _emit_wallet_event("wallet_not_tracked" if sink(site, balance=amount) is False
                                       else "wallet_account", site)
                    return
                if state in {"protected", "conflict"}:
                    _emit_wallet_event("wallet_protected" if state == "protected" else "wallet_conflicting", site)
                    return
        if site == "dara":
            amounts, state = _read_dara_wallet(driver)
            if amounts:
                event = "wallet_both" if len(amounts) == 2 else (
                    "wallet_account" if "balance" in amounts else "wallet_redeemable")
                _emit_wallet_event("wallet_not_tracked" if sink(site, **amounts) is False else event, site)
                return
            if state in {"protected", "overlay", "conflict"}:
                _emit_wallet_event({"protected": "wallet_protected", "overlay": "wallet_no_read",
                                    "conflict": "wallet_conflicting"}[state], site)
                return
        passive, disputed, passive_state = (_read_passive_wallet(driver, lobby)
                                              if site not in {"realprize", "lonestar", "fortunecoins"}
                                              else ({}, set(), "unavailable"))
        if passive_state == "protected":
            _emit_wallet_event("wallet_protected", site)
            return
        if "balance" in passive:
            # Do not click or navigate solely to hunt for an optional
            # redeemable breakdown when a confirmed current total exists.
            if sink(site, **passive) is False:
                _emit_wallet_event("wallet_not_tracked", site)
            else:
                event = {"preloaded": "wallet_passive_preloaded", "tao-header": "wallet_tao_header",
                         "yay-header": "wallet_yay_header"}.get(passive_state, "wallet_passive")
                _emit_wallet_event(event, site)
            return
        if site in {"realprize", "lonestar"}:
            values, conflict = _read_realprize_wallet(driver, lobby)
            if site == "lonestar" and "balance" in values and not conflict:
                if sink(site, **values) is False:
                    _emit_wallet_event("wallet_not_tracked", site)
                else:
                    _emit_wallet_event("wallet_both" if len(values) == 2 else "wallet_account", site)
                return
        elif site == "yaycasino":
            try:
                values = _read_yay_wallet(driver, lobby)
            except Exception as error:
                values, read_error = {}, error
        elif site == "fortunecoins":
            values, conflict = _read_fortune_wins_wallet(driver, lobby)
        else:
            try:
                values = (_stable_visible(driver, lobby) if host in _STABLE_DOM_HOSTS
                          else read_visible_balances(driver, lobby, strict=True))
            except Exception as error:
                values = {}
                read_error = error
        header_values, header_conflict = _read_coin_header(site, driver, lobby) if not conflict else ({}, False)
        if not conflict and not header_conflict and not header_values and _wallet_lobby_path(lobby) and len(values) < 2:
            try:
                values, conflict = _recover_lobby_wallet(site, driver, lobby, values, checkpoint=checkpoint)
                # A rewards or promotional route may have hidden the header.
                # Read it again after recovery on the same first-party site.
                if "balance" not in values and not conflict:
                    header_values, header_conflict = _read_coin_header(site, driver, lobby)
            except Exception as error:
                read_error = error
        if header_conflict:
            values.pop("balance", None)
            conflict = True
        elif header_values:
            # The selected, marked wallet beats loosely associated lobby
            # numbers. Do not combine a disagreeing old total's breakdown.
            if conflict or ("balance" in values and values["balance"] != header_values["balance"]):
                values = header_values
            else:
                values.update(header_values)
        if not header_values and not conflict and allow_display_switch and host in _SWITCH_HOSTS and len(values) < 2:
            switched = _read_zula_sc_view(driver, lobby)
            values.update({key: value for key, value in switched.items() if key not in values})
        for key in disputed - header_values.keys():
            values.pop(key, None)
            conflict = True
        if not conflict:
            values = {**passive, **values}
        if not values:
            if read_error is not None:
                raise read_error
            _emit_wallet_event("wallet_conflicting" if conflict else "wallet_session_missing" if passive_state == "no-session" else
                               "wallet_native_fc_missing" if site == "fortunewheelz" else "wallet_no_read", site)
        elif sink(site, **values) is False:
            _emit_wallet_event("wallet_not_tracked", site)
        else:
            event = ("wallet_native_fc" if site == "fortunewheelz"
                     else "wallet_both" if len(values) == 2
                     else "wallet_account" if "balance" in values else "wallet_redeemable")
            _emit_wallet_event(event, site)
    except Exception as error:
        # Telemetry is never allowed to change the claim result or fail a job.
        _emit_wallet_event("wallet_read_error", site)
        LOG.warning("[Balances] %s observation skipped (%s)", site, type(error).__name__)


def capture_shared_balance(site, driver):
    if site not in _PRIVATE_BROWSERS:
        capture_balance(site, driver)


def capture_browser_balance(site, browser, *, allow_display_switch=False):
    if _sink is not None and site in _sources:
        try:
            run = _wallet_run.get()
            cache = run if run is not None and run.site == site and run.browser is browser else None
            capture_balance(site, browser.driver, allow_display_switch=allow_display_switch, checkpoint=cache)
        except Exception as error:
            _emit_wallet_event("wallet_read_error", site)
            LOG.debug("[Balances] %s browser unavailable (%s)", site, type(error).__name__)


def shared_wallet_navigation(driver, url, *, completed=False):
    """Keep a bounded account marker before existing first-party claim navigation."""
    run = _wallet_run.get()
    if (run is None or not run.shared or run.post_claim or run.browser is not driver
            or not isinstance(url, str) or _hostname(url) != _hostname(_sources.get(run.site))):
        return
    if completed:
        run.navigated = True
    elif run.navigated and run.remaining_checkpoints:
        checkpoint_wallet(run.site, driver)


@contextmanager
def shared_balance_run(site, driver):
    """Wrap the existing shared browser; Teach Mode cannot change its result."""
    if site in _PRIVATE_BROWSERS or driver is None:
        yield
        return
    with passive_teach_run(site, driver, shared=True):
        if _sink is None or site not in _sources:
            yield
            return
        run = _RunCheckpoint(site, driver, shared=True)
        token = _wallet_run.set(run)
        try:
            yield
        finally:
            teach_boundary(site, driver, final=True)
            run.post_claim = True
            try:
                capture_balance(site, driver, checkpoint=run, allow_display_switch=(site == "fortunewheelz"))
            finally:
                _wallet_run.reset(token)


@contextmanager
def balance_browser(browser_manager, site):
    """Observe the same existing SeleniumBase window before wallet cleanup/close."""
    with browser_manager as browser:
        with passive_teach_run(site, browser):
            run = _RunCheckpoint(site, browser)
            token = _wallet_run.set(run)
            try:
                yield browser
            finally:
                teach_boundary(site, browser, final=True)
                run.post_claim = True
                try:
                    capture_browser_balance(site, browser, allow_display_switch=(
                        _hostname(_sources.get(site)) in _SWITCH_HOSTS))
                finally:
                    _wallet_run.reset(token)
