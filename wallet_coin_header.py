"""Visible account balance controls shared by the GC/SC lobby family.

The script is appended to the common first-party, signed-out and access guard.
It never grabs a hidden counter, initializes a session, or clicks a link.
"""

COIN_HEADER_HOSTS = frozenset({
    "zulacasino.com", "yaycasino.com", "sportzino.com", "americanluck.com",
    "luckparty.com", "winbonanza.com", "fortunewheelz.com",
})

COIN_HEADER = r"""
if (!__COIN_HEADER_HOSTS__.includes(expected) || signedOut ||
    /\/(?:games?\/[^/]+|play|bet|sportsbook|checkout|payment|cashier)(?:\/|$)/i.test(location.pathname)) return null;
const wheelz = expected==='fortunewheelz.com';
const passive = arguments[1]==='passive' || (typeof passiveWalletMode!=='undefined' && passiveWalletMode===true);
// Passive callers have already checked the shared payment, access and identity
// guard. The exact header evidence below is safe behind a normal rewards view.
const sweepUnit = wheelz ? '(?:FC|fortune[ -]+coins?)' :
    '(?:SC|sweep(?:s|stakes)?[ -]+(?:coins?|cash|credits?))';
const goldUnit = '(?:GC|gold(?:en)?[ -]+coins?)';
const sweepExact = new RegExp('^'+sweepUnit+'$','i');
const goldExact = new RegExp('^'+goldUnit+'$','i');
const n = '(?:[0-9]{1,9}|[0-9]{1,3}(?:(?:,| )[0-9]{3}){1,2})(?:\\.[0-9]{1,2})?';
const numeric = new RegExp('^('+n+')$');
const swAmount = new RegExp('^(?:(?:'+sweepUnit+')\\s*('+n+')|('+n+')\\s*(?:'+sweepUnit+'))$','i');
const goldAmount = new RegExp('^(?:(?:'+goldUnit+')\\s*('+n+')|('+n+')\\s*(?:'+goldUnit+'))$','i');
const amountText = el=>text(el).replace(/([0-9])\s*\.\s*([0-9])/g,'$1.$2');
const asAmount = match => {
    if(!match) return null;
    const value=Number((match[1] || match[2]).replace(/[, ]/g,''));
    return Number.isFinite(value) && value>=0 && value<=100000000 ? value : null;
};
const header = headerScope + ',[data-sentry-component="HeaderAuth"],[class*="headerAuth" i]';
const advert='article,footer,form,[role="alertdialog"],[class*="promo-card" i],[data-testid*="offer" i],' +
    '[class*="package-card" i],[class*="game-card" i],[data-testid*="checkout" i],[data-testid*="payment" i]';
const actionable=/\b(?:buy|purchase|confirm|deposit|checkout|payment|cashier|withdraw|redeem|claim|play now|spin|promo(?:tion)?|offer|bonus|pack(?:age)?)\b/i;
const privateArea = modalSelector + ',[data-sentry-component="CoinStoreDialog"],[class*="coinstoremodal" i]';
if(!passive && nodes(document,privateArea).slice(0,45).some(el=>visible(el) &&
    !/^(?:my |account |sc )?wallet(?: balances?| details?)?$/i.test(name(el)))) return null;
const hit = (el, container=el) => {
    const b=el.getBoundingClientRect();
    if(b.width<1 || b.height<1) return false;
    const front=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
    return !!front && container.contains(front);
};
const label = (el, attr) => clean(el.getAttribute(attr));
const iconHints = el => nodes(el,'img[alt],svg[aria-label],[role="img"][aria-label]').slice(0,12)
    .filter(visible).map(icon=>label(icon,'alt') || label(icon,'aria-label'));
const hintType = value => {
    const compact=clean(value).replace(/^(?:switch to |show |view |use )/i,'');
    if(sweepExact.test(compact) || (wheelz && /^promotional mode$/i.test(compact))) return 'sc';
    if(goldExact.test(compact) || (wheelz && /^tournament mode$/i.test(compact))) return 'gc';
    return '';
};
const controls = 'button,[role="button"],[role="tab"],[role="radio"]';
const isButton = el=> visible(el) && (passive || hit(el)) && !el.closest('a,'+advert+','+privateArea) &&
    !el.disabled && label(el,'aria-disabled')!=='true' && !el.hasAttribute('formaction') &&
    !el.hasAttribute('data-href') && (!el.hasAttribute('type') || label(el,'type')==='button') &&
    !actionable.test([label(el,'aria-label'),label(el,'title'),text(el)].join(' '));
const buttonUnit = el => {
    const options = [label(el,'aria-label'),label(el,'title'),label(el,'data-currency'),
        ...iconHints(el),text(el)].map(hintType).filter(Boolean);
    const raw=amountText(el);
    if(swAmount.test(raw)) options.push('sc');
    if(goldAmount.test(raw)) options.push('gc');
    const kinds=[...new Set(options)];
    return kinds.length===1 ? kinds[0] : '';
};
const roots = nodes(document,header).slice(0,45).filter(el=>visible(el) && !el.closest(advert));
const numericPart = '[data-sentry-component="FitBalance"],[class*="balance-fit" i],' +
    '[class~="textDecimals"],[data-testid*="balance" i],output';
const rewardsLandmark = root => nodes(root,controls+',a').slice(0,130).some(el =>
    visible(el) && /^(?:coin store|free coins|get coins|daily rewards)$/i.test(name(el)));
const accountLike = root=>signedIn || nodes(root,controls+',a').slice(0,130).some(el=>
    visible(el) && /^(?:inbox|my account|profile|account menu|logout|log out|sign out|open account)$/i.test(name(el)));
const selectedFlag = el => {
    for(const attr of ['aria-pressed','aria-selected','aria-checked']){
        const value=label(el,attr);
        if(value==='true') return true;
        if(value==='false') return false;
    }
    if(el.matches('[data-state="active"],[data-state="checked"],[data-selected="true"],.active,.selected,.is-active')) return true;
    return null;
};
const knownItem = '[class~="FCButtonItem"],[class~="GCoins"],[class~="FCoins"],[data-sentry-component*="CoinSwitch" i]';
const knownGroup = '[class~="FCButtonSection"],[data-sentry-component*="CoinSwitch" i],[role="tablist"],[role="radiogroup"],[data-testid*="currency-switch" i]';
function markedNumber(el, currency){
    const pattern=currency==='sc'?swAmount:goldAmount;
    const candidates=new Set();
    for(const piece of nodes(el,numericPart).slice(0,50)){
        if(!visible(piece) || (!passive && !hit(piece,el))) continue;
        const value=asAmount(numeric.exec(amountText(piece)) || pattern.exec(amountText(piece)));
        if(value!==null) candidates.add(value);
    }
    if(candidates.size>1) return {value:null,conflict:true};
    if(candidates.size===1) return {value:[...candidates][0],conflict:false};
    return {value:asAmount(pattern.exec(amountText(el))),conflict:false};
}
// Only the exact first-party paired wallet layout can expose its already
// populated inactive counter. Read its marked amount nodes, not arbitrary
// hidden elements, cookies, scripts, frames or network state. A collapsed
// zero could be an uninitialized placeholder, so let the visible path verify it.
function preloadedCounter(el){
    const qualified = '[data-sentry-component="FitBalance"],[data-testid="sc-wallet-balance"],[data-testid="fc-wallet-balance"]';
    const parts = nodes(el,qualified).slice(0,12);
    const values = new Set();
    for (const part of parts) {
        if (part.closest('form,template,[inert]') || part.querySelector('script,style,input,iframe')) continue;
        if (part.getAttribute('aria-busy') === 'true') continue;
        const raw=clean(part.textContent).replace(/([0-9])\s*\.\s*([0-9])/g,'$1.$2');
        const amount=asAmount(numeric.exec(raw) || swAmount.exec(raw));
        if(amount!==null && amount!==0) values.add(amount);
    }
    return values.size===1 ? [...values][0] : null;
}
const pairs=[];
for(const root of roots){
    const unique=[...new Set(nodes(root,controls).slice(0,150).filter(isButton))];
    const gold=unique.filter(el=>buttonUnit(el)==='gc'), sweeps=unique.filter(el=>buttonUnit(el)==='sc');
    for(const gc of gold) for(const sc of sweeps){
        let pool=gc.parentElement;
        for(let depth=0; pool && root.contains(pool) && !pool.contains(sc) && depth<5;depth++) pool=pool.parentElement;
        if(!pool || !root.contains(pool) || !pool.contains(sc) || pool.children.length>10 ||
            unique.filter(btn=>pool.contains(btn)).length!==2) continue;
        const bothKnown = !!gc.closest(knownItem) && !!sc.closest(knownItem);
        const pairGC=selectedFlag(gc) ?? selectedFlag(gc.closest(knownItem) || gc);
        const pairSC=selectedFlag(sc) ?? selectedFlag(sc.closest(knownItem) || sc);
        const explicit=pairGC===true && pairSC!==true ? 'gc' : pairSC===true && pairGC!==true ? 'sc' : '';
        const shownIndicator=el=>{
            const style=getComputedStyle(el);
            return el.getClientRects().length && !el.closest('[hidden],[inert]') &&
                style.visibility==='visible' && style.display!=='none' && Number(style.opacity)>0;
        };
        const arrows=nodes(pool,'[class~="switcher-arrow--gc"],[class~="switcher-arrow--sc"],[data-active-currency]')
            .slice(0,12).filter(shownIndicator).map(el=>el.matches('.switcher-arrow--gc') ? 'gc' :
                el.matches('.switcher-arrow--sc') ? 'sc' : hintType(label(el,'data-active-currency')));
        const poolActive=hintType(label(pool,'data-active-currency'));
        const modes=[...new Set([explicit,poolActive,...arrows].filter(Boolean))];
        const gcNumber=markedNumber(gc,'gc'), scNumber=markedNumber(sc,'sc');
        if(modes.length>1 || pairGC===true && pairSC===true) continue;
        // For unlabeled styling changes, require a real local currency pair
        // with a balance readout and either structural or explicit state proof.
        const namedWheelzModes = wheelz && explicit && accountLike(root) &&
            /\btournament mode\b/i.test(name(gc)) && /\bpromotional mode\b/i.test(name(sc));
        if(!bothKnown && !pool.matches(knownGroup) && !namedWheelzModes &&
            !(modes.length===1 && (gcNumber.value!==null || scNumber.value!==null))) continue;
        const mode=modes[0] || (gcNumber.value!==null && scNumber.value===null ? 'gc' :
            scNumber.value!==null && gcNumber.value===null ? 'sc' : '');
        const declaredHeader = !!root.closest('[data-sentry-component="HeaderAuth"]') ||
            [gc,sc].some(btn=>!!btn.querySelector('[data-sentry-source-file="HeaderAuth.tsx"][data-sentry-component="FitBalance"]'));
        const fit = '[data-sentry-component="FitBalance"]';
        const exactLobbyPair = bothKnown && /^\/(?:lobby\/?)?$/i.test(location.pathname) &&
            gc.querySelector(fit) && sc.querySelector(fit);
        const trustedPair = !wheelz && modes.length===1 && (accountLike(root) || exactLobbyPair ||
            ((bothKnown || pool.matches(knownGroup)) && (declaredHeader || rewardsLandmark(root))));
        if(!mode || (!accountLike(root) && !trustedPair && !(bothKnown && modes.length===1 &&
                (gcNumber.value!==null || scNumber.value!==null)))) continue;
        if(pairs.some(p=>p.gc===gc && p.sc===sc)) continue;
        const preloaded = passive && mode==='gc' && trustedPair &&
            (bothKnown || pool.matches(knownGroup) || declaredHeader) &&
            !pool.closest('[aria-busy="true"],[inert]') ? preloadedCounter(sc) : null;
        pairs.push({gc,sc,selected:mode,balance:mode==='sc'?scNumber.value:null,
            preloaded,session:trustedPair,conflicting:mode==='sc' && scNumber.conflict});
    }
}
if(pairs.length>1) return null;
if(pairs.length===1 && (!wheelz || pairs[0].selected==='gc' || pairs[0].balance!==null ||
    pairs[0].conflicting)) return pairs[0];

// A fixed account chip can sit apart from the mode control (notably the
// top-right FC balance on Wheelz). Use exact local currency evidence.
const compactAmounts=new Set();
for(const root of roots){
    if(!accountLike(root)) continue;
    for(const row of nodes(root,'span,div,output,[role="group"],button').slice(0,300)){
        if(!visible(row) || (!passive && !hit(row)) || row.closest(advert+','+privateArea) ||
            actionable.test(text(row)+' '+label(row,'aria-label')+' '+label(row,'title')) ||
            /\b(?:redeemable|cashable|winnings|pending|unplayed|USD|GC|gold(?:en)? coins?)\b|[$%]/i.test(text(row))) continue;
        const raw=amountText(row);
        if(raw.length>65 || (!wheelz && !row.closest('button,[role="button"],[data-currency],'+numericPart+','+knownItem+
            ',[class*="wallet" i],[class*="balance" i]'))) continue;
        const local=new Set();
        const exactValue=asAmount(swAmount.exec(raw));
        if(exactValue!==null) local.add(exactValue);
        const kids=[...row.children].filter(el=>visible(el) && (passive || hit(el,row)));
        const unitLabel = new RegExp('^(?:account |wallet |current |total )?'+sweepUnit+'(?: (?:account )?balance)?$','i');
        const ownFC=unitLabel.test(label(row,'data-currency')) || unitLabel.test(label(row,'aria-label')) ||
            unitLabel.test(label(row,'title'));
        const pivot=kids.find(child=>sweepExact.test(text(child)) || sweepExact.test(label(child,'alt')) ||
            iconHints(child).some(value=>sweepExact.test(value)));
        if(ownFC || (pivot && kids.length>=2 && kids.length<=4)){
            const values=[...kids.filter(el=>el!==pivot).map(amountText),...(ownFC?[raw]:[])]
                .map(raw=>asAmount(numeric.exec(raw))).filter(value=>value!==null);
            if(new Set(values).size===1) local.add(values[0]);
        }
        if(local.size===1) compactAmounts.add([...local][0]);
        if(local.size>1) return null;
    }
}
if(compactAmounts.size>1) return {selected:'sc',balance:null,conflicting:true};
if(compactAmounts.size===1) return {selected:'sc',balance:[...compactAmounts][0],conflicting:false};
return pairs[0] || null;
""".replace("__COIN_HEADER_HOSTS__", repr(sorted(COIN_HEADER_HOSTS)))
