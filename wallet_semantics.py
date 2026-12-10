"""DOM evidence for a read-only wallet scan across authenticated integrations."""

SEMANTIC_WALLET = r"""
// This extends the site's visible scan with DOM/ARIA relationships, not
// selectors for any individual site's generated CSS.
const sweepsWord = expected==='fortunewheelz.com' ? '(?:FC|fortune[ -]+coins?)' :
    expected==='stake.us' ? '(?:SC|stake[ -]+cash)' :
        '(?:SC|sweep(?:s|stakes)?[ -]+(?:coins?|credits?|cash))';
const onlyUnit = new RegExp('^'+sweepsWord+'$','i');
const hasUnit = new RegExp('(?:^|[^a-z])'+sweepsWord+'(?:$|[^a-z])','i');
const notSweep = /\b(?:GC|gold(?:en)? coins?|dollars?|USD|USDT|USDC|BTC|EUR|GBP)\b|[$€£%]/i;
const walletTitle = /^(?:(?:my |account |player |your |sc |sweeps? coins? )?wallet(?: balances?| details?)?|(?:(?:my |your |account |coin |currency |sweepstakes coins? |sweeps coins? |sc )?balances?)|account overview)$/i;
const titleAttrs = '[aria-label],[aria-labelledby]';
const accountPane = 'dialog[open],[role="dialog"],[role="region"],[role="menu"],[role="group"],section,aside,details';
const advert = 'article,[role="advertisement"],[role="timer"],[role="progressbar"],form,' +
    '[data-testid*="offer" i],[data-testid*="promotion" i],[data-testid*="checkout" i],' +
    '[class*="promo-card" i],[class*="package-card" i],[class*="game-card" i]';
const protectedCopy = /\b(?:age requirement|check your location|reality check|self.exclusion|responsible (?:play|gaming)|verify (?:your|that you are)|order summary|confirm (?:your )?(?:purchase|redemption)|payment method|enter your (?:password|payment)|deposit limit|security check|captcha)\b/i;
const accessible = el=>{
    const direct=clean(el.getAttribute('aria-label') || el.getAttribute('title'));
    if (direct) return direct;
    const ids=clean(el.getAttribute('aria-labelledby')).split(' ').filter(Boolean).slice(0,4);
    const root=el.getRootNode();
    return clean(ids.map(id=>root.getElementById?.(id)?.textContent || '').join(' ')).slice(0,160);
};
const walletHeading = el => {
    const labelled=accessible(el);
    if (labelled) return walletTitle.test(labelled);
    const h = [...el.children].slice(0,15).find(ch=>visible(ch) &&
        ch.matches('summary,h1,h2,h3,h4,[role="heading"]'));
    return !!h && walletTitle.test(text(h));
};
const safeRoot = el=>visible(el) && !el.closest(advert) && !protectedCopy.test(text(el).slice(0,2400));
const composedClosest = (node, selector) => {
    for(let cur=node, i=0;cur && i<5;i++){
        const found=cur.closest(selector);
        if(found) return found;
        cur=cur.getRootNode().host;
    }
    return null;
};
const semanticRoots = new Set([
    ...nodes(document,headerScope).slice(0,28).filter(safeRoot),
    ...nodes(document,accountPane).slice(0,140).filter(el=>safeRoot(el) && walletHeading(el)),
]);
const nativeNumber = '[0-9]{1,9}(?:\\.[0-9]{1,2})?|[0-9]{1,3}(?:(?:,| |[’\'])[0-9]{3}){1,2}(?:\\.[0-9]{1,2})?';
const moneyOnly=new RegExp('^(?:'+sweepsWord+'\\s*)?('+nativeNumber+')(?:\\s*'+sweepsWord+')?$','i');
const accountWords='(?:(?:total|current|account|wallet|your) +)?balance';
const kindFor = label=>{
    label=clean(label).replace(/\s*[:–—-]\s*$/,'');
    if (notSweep.test(label)) return '';
    const withoutUnit=label.replace(new RegExp('(?:^|\\s)'+sweepsWord+'(?=\\s|$)','ig'),' ').replace(/\s+/g,' ').trim();
    if (/^(?:(?:redeemable|cashable)(?: (?:account )?balance)?|available (?:for redemption|to redeem)|eligible for redemption)$/i.test(withoutUnit))
        return 'redeemable';
    if (new RegExp('^'+accountWords+'$','i').test(withoutUnit) ||
        (hasUnit.test(label) && /^(?:total|current|your|wallet|account)?$/i.test(withoutUnit))) return 'balance';
    return '';
};
const symbolsOf = el=>{
    if (!el) return '';
    const marks = [el,...nodes(el,'img,svg[aria-label],[role="img"],[data-currency]').slice(0,16)]
        .filter(visible).flatMap(mark=>[mark.getAttribute('data-currency'),mark.getAttribute('alt'),
            mark.getAttribute('aria-label'),mark.getAttribute('title')]);
    return marks.map(clean).filter(Boolean).join(' ');
};
const semantic = {balance:[],redeemable:[]};
const offerHint = /\b(?:bonus|reward|offers?|price|minimum|maximum|buy|purchase|pending|promo(?:tion)?|package|playthrough|unplayed|non[- ]?redeemable|not (?:yet )?redeemable|earned|tournament|jackpot)\b/i;
const append = (kind, input, clue, score)=>{
    if (!kind || !input || input.length>85 || !hasUnit.test(clue) || notSweep.test(clue) || offerHint.test(clue)) return;
    const m=moneyOnly.exec(input); if (!m) return;
    const n=Number(m[1].replace(/[, ’']/g,''));
    if (Number.isFinite(n) && n>=0 && n<=100000000) semantic[kind].push([n,score]);
};
const scopedEntries = new Set();
const rootQueue = [...semanticRoots];
for (let i=0; i<rootQueue.length && i<65 && scopedEntries.size<2300; i++) {
    const root=rootQueue[i];
    const elements=nodes(root,'*').slice(0,520);
    for (const el of elements) {
        if (el.shadowRoot && rootQueue.length<65) rootQueue.push(el.shadowRoot);
        if (el.matches('span,div,p,li,output,dl,dt,dd,table,tr,th,td,button,strong,b,small,'+
            '[data-currency],[role="row"],[role="group"],[role="cell"],[role="rowheader"],'+titleAttrs)) {
            scopedEntries.add(el);
            if(scopedEntries.size>=2300) break;
        }
    }
}
const linkedParts = el=>{
    if (el.matches('dt') && el.nextElementSibling?.matches('dd')) return el.nextElementSibling;
    if (el.matches('th,[role="rowheader"],[role="columnheader"]') &&
        el.nextElementSibling?.matches('td,[role="cell"],[role="gridcell"]')) return el.nextElementSibling;
    return el.nextElementSibling;
};
const clipped = el=> {
    const v=text(el);
    return v.length<=120 ? v : '';
};
for (const el of scopedEntries) {
    if (!visible(el) || composedClosest(el,advert)) continue;
    const t=clipped(el), a=accessible(el);
    const rowHint=[t,a,symbolsOf(el)].join(' ');
    if (!t && !a) continue;
    for(const label of [t,a]) {
        // "Sweepstakes cash balance — 12.35" and accessible equivalents.
        const pair=label.match(new RegExp('^(.{2,70}?)(?::\\s*| [–—-] |\\s+)('+nativeNumber+'(?:\\s*'+sweepsWord+')?)$','i'));
        if (pair) append(kindFor(pair[1]),pair[2],rowHint,100);
    }
    const exact=kindFor(a);
    if (exact && (exact!=='balance' || !onlyUnit.test(a) || !componentAmount(el))) append(exact,t,rowHint,99);
    const kind=kindFor(t) || exact;
    const next=linkedParts(el);
    const parent=el.parentElement;
    const siblingText=next && clipped(next);
    if (kind && next && parent && !parent.matches(headerScope) &&
        parent.children.length<=8 && visible(next) && !composedClosest(next,advert) &&
        (kind!=='balance' || !onlyUnit.test(t || a) || !componentAmount(next))) {
        // Require one unit in this local pair, never inherited from another
        // wallet in the header. A scoped, labelled two-field row is enough
        // to distinguish an account amount from a separate redeemable one.
        append(kind,siblingText,[t,a,symbolsOf(el),siblingText,accessible(next),symbolsOf(next)].join(' '),92);
    }
    // Icon-only readouts may place an exact currency mark in a sibling.
    // 2-4 small children, no component labels, and exactly one numeric item.
    if (el.matches(headerScope) || componentAmount(el) || !hasUnit.test(rowHint) || offerHint.test(rowHint) ||
        /\b(?:redeemable|cashable|available (?:to redeem|for redemption)|eligible for redemption)\b/i.test(rowHint)) continue;
    const kids=[...el.children].filter(visible);
    if(kids.length<2 || kids.length>4) continue;
    const labels=kids.map(k=>[clipped(k),accessible(k),symbolsOf(k)].map(clean).filter(Boolean));
    if(!labels.some(group=>group.some(x=>onlyUnit.test(x))) || labels.some(group=>group.some(x=>notSweep.test(x)))) continue;
    const numeric = kids.map(clipped).filter(str=>moneyOnly.test(str));
    if(numeric.length===1) append('balance',numeric[0],rowHint,78);
}
const semanticResult = {};
const semanticConflicts = [];
for(const [kind, candidates] of Object.entries(semantic)){
    const top=Math.max(...candidates.map(pair=>pair[1]));
    const best=[...new Set(candidates.filter(pair=>pair[1]>=top-8).map(pair=>pair[0]))];
    if(best.length===1) semanticResult[kind]=best[0];
    if(best.length>1) semanticConflicts.push(kind);
}
"""
