"""A bounded, passive index of already loaded account-wallet DOM evidence.

This JavaScript runs inside the existing browser. No page contents, credentials,
cookies, scripts or storage are returned to Python; only classified numbers.
It supplements the legacy wallet regions with account-labelled display rows
which may move anywhere in the document.
"""

PASSIVE_WALLET = r"""
const memberNav = nodes(document, 'header,nav,[role="banner"],[data-sentry-component="HeaderAuth"],[class*="headerAuth" i],[class*="navbar" i]')
    .slice(0,28).some(root=>visible(root) && nodes(root,'a,button,[role="button"]').slice(0,130).some(el=>
        visible(el) && /^(?:inbox|my account|my profile|sign out|log out|open account)$/i.test(name(el))));
if (signedOut) return {state:'protected'};
const protectedWall = nodes(document, modalSelector + ',[data-testid*="checkout" i],[data-testid*="payment" i],[data-testid*="verification" i]')
    .slice(0,60).some(el=>visible(el) && (el.matches('[data-testid*="checkout" i],[data-testid*="payment" i],[data-testid*="verification" i]') ||
        /\b(?:access denied|account restricted|checking your browser|security verification|human verification|verify (?:your|that you are)|unavailable in your (?:region|location)|payment (?:method|details)|order summary|self.exclusion|deposit limit|geolocation|sign in to continue|session expired|responsible (?:gaming|play)|reality check)\b/i.test(text(el).slice(0,2000))));
const protectedHeading = nodes(document,'h1,h2,[role="alert"]').slice(0,45).some(el=>visible(el) &&
    /^(?:account restricted|security check|not available in your (?:region|location)|this service is unavailable in your (?:region|location)|checking your browser)\b/i.test(text(el)));
if (protectedWall || protectedHeading) return {state:'protected'};
const passiveWalletMode=true;
const headerReading = (()=>{ __COIN_HEADER__ })();
const taoReading = (()=>{ __TAO_HEADER__ })();
const yayReading = (()=>{ __YAY_HEADER__ })();
if (!(signedIn || memberNav || headerReading?.session || taoReading || yayReading?.session))
    return {state:'no-session'};
const skipNode='script,style,template,input,textarea,select,iframe,[contenteditable],nav[aria-label="breadcrumb" i],' +
    'footer,article,[role="advertisement"],[role="timer"],[role="progressbar"],' +
    '[data-testid*="offer" i],[data-testid*="promotion" i],[data-testid*="reward" i],' +
    '[class*="promo" i],[class*="package-card" i],[class*="game-card" i],form';
const strongLabel = raw => {
    const v=clean(raw);
    // Bare "SC", "balance", "amount", and "available" do not prove
    // that an arbitrary number away from the header is an account total.
    if(/\b(?:buy|package|purchase|bonus|minimum|maximum|reward|prize|earned|pending|unplayed|non[- ]?redeemable|offer|playthrough|example|demo|bet|wager|buy-in|credit limit)\b/i.test(v)) return '';
    if(/\b(?:redeemable|cashable|available (?:for redemption|to redeem)|eligible for redemption)\b/i.test(v)) {
        return kindFor(v)==='redeemable' ? 'redeemable' : '';
    }
    if(!/\b(?:balance|wallet|account|total)\b/i.test(v)) return '';
    const adjusted = v.replace(/\bwallet\s+balance\b/i,'balance');
    return kindFor(adjusted)==='balance' ? 'balance' : '';
};
const supplements={balance:[],redeemable:[]};
const knownRole='output,dd,td,[role="cell"],[role="gridcell"],[data-currency],[aria-label],[aria-labelledby],[data-wallet-field]';
const walletRegion = '[data-wallet],[data-wallet-field],[data-testid*="wallet" i],[role="region"],[role="dialog"],section,dl,table,[role="row"]';
const reserve = (element,kind,value,clues,score)=>{
    if(!kind || !value || value.length>45 || !hasUnit.test(clues) || notSweep.test(clues) || offerHint.test(clues)) return;
    const m=moneyOnly.exec(value);
    if(!m) return;
    const n=Number(m[1].replace(/[, ’']/g,''));
    if(Number.isFinite(n) && n>=0 && n<=100000000) supplements[kind].push([n,score]);
};
const textLeaf = el => {
    if(!el || el.children.length>4) return '';
    const value=text(el);
    return value.length<=120 ? value : '';
};
const currencyHere = el => [clean(el.getAttribute('data-currency')), symbolsOf(el)].filter(Boolean).join(' ');
const balanceRow = '[role="row"],tr,dl,[role="group"],[data-wallet-field],[data-wallet-row]';
// Start with declared account outputs so a long game grid cannot exhaust
// the walk before the scanner reaches a wallet mounted at the end of the page.
const priority='[data-wallet-field],output[aria-label],output[aria-labelledby],'+
    '[aria-label*="balance" i],[data-testid*="wallet" i],[data-wallet],header,[role="banner"]';
const rootsToRead=[...nodes(document,priority).slice(0,18),document.body];
const seenNodes = new Set();
let inspected=0;
for(let i=0;i<rootsToRead.length && i<30 && inspected<8500;i++){
    const root=rootsToRead[i];
    if(!root) continue;
    if(root instanceof Element && composedClosest(root,skipNode)) continue;
    const walk=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT,{
        acceptNode(el){
            if(el.matches(skipNode)) return NodeFilter.FILTER_REJECT;
            return NodeFilter.FILTER_ACCEPT;
        }
    });
    for(let el=root instanceof Element ? root : walk.nextNode(); el && inspected<8500; el=walk.nextNode()){
        if(seenNodes.has(el)) continue;
        seenNodes.add(el);
        inspected++;
        if(el.shadowRoot && rootsToRead.length<30 && visible(el)) rootsToRead.push(el.shadowRoot);
        if(!(el.matches(knownRole+',dt,th,label,[role="rowheader"],span,strong,b,small,p,div') &&
            el.children.length<=4 && visible(el) && !composedClosest(el,skipNode))) continue;
        const raw=textLeaf(el), aria=accessible(el);
        if(!raw && !aria) continue;
        if(!strongLabel(raw) && !strongLabel(aria) && !hasUnit.test(raw+' '+aria) &&
            !el.hasAttribute('data-wallet-field')) continue;
        const currency=currencyHere(el);
        // A semantic own-value label, including aria-labelledby that can
        // point across wrappers, is more durable than a CSS selector.
        const kind=strongLabel(aria);
        if(kind) reserve(el,kind,raw,[aria,currency,raw].join(' '),112);
        const region=composedClosest(el,'[data-wallet],[data-wallet-field],[data-testid*="wallet" i],header,nav,[role="banner"]');
        const namedRegion=composedClosest(el,'section,[role="region"],[role="dialog"]');
        const anchored=!!region || (namedRegion && walletHeading(namedRegion)) ||
            el.matches('output,[data-wallet-field],[aria-label],[aria-labelledby]');
        for(const line of (anchored ? [raw,aria] : [aria])){
            const inline=line.match(new RegExp('^(.{2,75}?)(?::\\s*| [–—-] |\\s+)('+nativeNumber+'(?:\\s*'+sweepsWord+')?)$','i'));
            if(inline) reserve(el,strongLabel(inline[1]),inline[2],line+' '+currency,112);
        }
        const field=clean(el.getAttribute('data-wallet-field')).toLowerCase();
        if(/^(?:account-balance|total-balance|redeemable-balance)$/.test(field)){
            reserve(el,field==='redeemable-balance'?'redeemable':'balance',raw,raw+' '+currency,110);
        }
        const labelKind=strongLabel(raw);
        if(!labelKind) continue;
        // Match one nearby value, not arbitrary numbers later on the page.
        // Decorative wrappers can move a label and its amount apart, so look
        // at two bounded levels and accept only a uniquely associated number.
        let item=el;
        for(let depth=0;item.parentElement && depth<3;depth++){
            const scope=item.parentElement;
            if(scope===document.body || scope.matches(headerScope) || scope.children.length>8) break;
            const associated = item.nextElementSibling;
            const typed = el.matches('label,dt,th,[role="rowheader"]') || !!scope.closest(walletRegion) || scope.matches(balanceRow);
            if(typed && associated && visible(associated) && !composedClosest(associated,skipNode)){
                const candidate=textLeaf(associated);
                if(moneyOnly.test(candidate)){
                    reserve(el,labelKind,candidate,[raw,aria,currency,accessible(associated),currencyHere(associated),candidate].join(' '),108);
                    break;
                }
                // An intervening container with copy or multiple numbers
                // stops the search; do not borrow a value from a different row.
                if(candidate) break;
            }
            if(scope.matches('dl,table,[role="row"],tr')) break;
            if([...scope.children].some(ch=>ch!==item && visible(ch) && textLeaf(ch))) break;
            item=scope;
        }
    }
}
const assessed={};
const disputed=[];
const provenance={};
for(const key of ['balance','redeemable']){
    const offers=supplements[key];
    const strongest=offers.length ? Math.max(...offers.map(x=>x[1])) : 0;
    const broad=offers.filter(x=>x[1]>=strongest-4).map(x=>x[0]);
    const exact = [...new Set([...(key in results?[results[key]]:[]),...(key in semanticResult?[semanticResult[key]]:[]),...broad])];
    const headerValue=key==='balance' && headerReading ?
        (headerReading.selected==='sc' ? headerReading.balance : headerReading.preloaded) : null;
    if(typeof headerValue==='number') exact.push(headerValue);
    if(typeof taoReading?.[key]==='number') exact.push(taoReading[key]);
    if(typeof yayReading?.[key]==='number') exact.push(yayReading[key]);
    const unique=[...new Set(exact)];
    if(ambiguous.includes(key) || semanticConflicts.includes(key) || unique.length>1 ||
        key==='balance' && (headerReading?.conflicting || taoReading?.conflicting || yayReading?.conflicting)){
        disputed.push(key);
    } else if(unique.length===1){
        assessed[key]=unique[0];
        provenance[key]=typeof headerReading?.preloaded==='number' && key==='balance' && broad.length===0 &&
            !(key in results) && !(key in semanticResult) ? 'preloaded' : taoReading?.[key]===unique[0] ? 'tao-header' : yayReading?.[key]===unique[0] ? 'yay-header' : 'dom';
    }
}
// Route identity is only used to avoid confirming readings across views.
let stamp=2166136261;
for(const char of location.pathname) stamp=Math.imul(stamp ^ char.charCodeAt(0),16777619);
return {state:'ready',route:(stamp>>>0).toString(16),values:assessed,conflicts:disputed,provenance};
"""
