"""Read-only DOM evidence for first-party Sportzino rewards navigation."""

REWARDS_DOM = r"""
const act=arguments[0];
const visible=el=>{
    if(!el || !el.getClientRects().length || el.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    for(let n=el;n && n!==document.body;n=n.parentElement){
        const s=getComputedStyle(n);
        if(s.visibility!=='visible' || s.display==='none' || Number(s.opacity)===0) return false;
    }
    return true;
};
const query=(root,sel)=>[...root.querySelectorAll(sel)];
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const words=el=>clean(el.innerText);
const dailyTitle=/^(?:(?:progressive|serial) )?daily (?:login )?(?:bonus|rewards?|prize)[!.]?$/i;
const labels=el=>[el.getAttribute('aria-label'),el.title,words(el)].map(clean).filter(Boolean);
const controls='button,[role="button"]';
const rewardTitleNodes='h1,h2,h3,h4,h5,h6,[role="heading"],div,span,p,strong,b,[aria-label]';
const titled=(el,pattern)=>visible(el) && !el.closest(controls+',a') &&
    labels(el).some(t=>pattern.test(t));
const dialogs='dialog[open],[role="dialog"],[aria-modal="true"],[role="alertdialog"],.dialog-modal';
const storeShell='.coin-store,.coin-store-content,.new-coin-store-dialog,.coin-store-modal,'+
    '[data-testid="coin-store-modal"],[data-sentry-component="CoinStoreDialog"],[data-sentry-component="CoinStoreModal"]';
const dailyCard='.daily-bonus,[class*="progressive-daily" i],[class*="serial-daily-bonus" i],'+
    '.daily-bonus-box-wrap,[data-testid="new-daily-bonus"],[data-sentry-component="DailyBonusBox"]';
const inbox='[class*="inbox-panel" i],[class*="inbox-modal" i],[class*="header-inbox" i],'+
    '[data-sentry-component*="Inbox" i]';
const atPoint=el=>{
    const r=el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
};
const buttonOK=el=>visible(el) && !el.disabled && el.getAttribute('aria-disabled')!=='true' &&
    !el.form && !el.closest('form,a,[role="link"]') && !el.hasAttribute('formaction') &&
    (!el.hasAttribute('type') || el.type==='button');
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
    !['sportzino.com','www.sportzino.com'].includes(location.hostname) ||
    /\/(?:login|log-in|sign-?in|auth|connect|checkout|purchase|payment|deposit|cashier|redeem|play|game|sportsbook|verify|verification|blocked|accessdenied|captcha)(?:\/|$)/i.test(location.pathname))
    return {stage:'protected'};
const layers=query(document,dialogs).filter(visible);
const stopCopy=/\b(?:order summary|payment (?:method|details|processing)|confirm (?:your )?(?:payment|purchase|redemption|age|location)|billing information|verify (?:that you are human|your (?:identity|location|account|age))|(?:human|identity|age|security|location) verification|access denied|responsible (?:gaming|play)|reality check|self.exclusion|session (?:has )?expired|sign in to your account)\b/i;
const stops='#challenge-form,input[type="password"],input[autocomplete="one-time-code"],input[autocomplete^="cc-" i],'+
    'iframe[src*="challenges.cloudflare.com" i],iframe[src*="hcaptcha.com" i],iframe[src*="/recaptcha/api2/anchor" i],'+
    'iframe[title*="captcha" i],iframe[title*="security challenge" i],iframe[title*="payment" i],'+
    '[data-testid="checkout-modal"],[data-testid="payment-modal"],[data-testid="verification-modal"]';
if(query(document,stops).some(visible) || layers.some(el=>stopCopy.test(words(el).slice(0,3500))) ||
    /^(?:just a moment|access denied|403 forbidden|request blocked|security verification)\b/i.test(document.title) ||
    query(document,'h1,h2,[role="alert"]').some(el=>visible(el) && (stopCopy.test(words(el)) ||
        /^(?:sorry, you (?:have been|are) blocked|you are unable to access|please verify)/i.test(words(el)))))
    return {stage:'protected'};
if(act==='wallet-guard') return {stage:'wallet-safe'};
const inboxes=query(document,inbox).filter(el=>visible(el) && !el.matches('button,a,[role="button"]') &&
    el.getBoundingClientRect().height>100 &&
    (/\b(?:inbox|messages?|notifications?)\b/i.test(words(el).slice(0,500)) || el.matches('[class*="inbox-panel" i],[class*="inbox-modal" i]')));
const panels=[...new Set([...layers,...query(document,storeShell).filter(visible)])];
const storePath=/\/(?:coin[-_]?store|free[-_]?rewards)(?:\/|$)/i.test(location.pathname);
if(storePath) panels.push(...query(document,'main,[role="main"]').filter(visible));
const withDaily=new Set();
const stores=panels.filter(el=>{
    const copy=words(el).slice(0,2500);
    const knownShell=el.matches(storeShell);
    const headings=query(el,'h1,h2,h3,h4,[role="heading"],[class*="section-title" i]')
        .slice(0,80).filter(visible).map(words);
    const named=headings.some(line=>/^(?:coin store|(?:claim )?free rewards)$/i.test(line));
    // The Coin Store can open at its paid-pack landing section before the
    // Daily Bonus card mounts. These two exact headings identify that layout
    // only inside the established store shell, not a random marketing modal.
    const packages=headings.some(line=>/^special offers$/i.test(line)) &&
        headings.some(line=>/^store packages$/i.test(line));
    // Pack descriptions can push the free rewards lane past the text prefix,
    // and the store renders the banner/title as ordinary divs on some builds.
    const titles=query(el,rewardTitleNodes);
    const hasDailyTitle=titles.some(node=>titled(node,dailyTitle));
    const freeLane=titles.some(node=>titled(node,/^(?:claim )?free rewards[!.]?$/i));
    if(hasDailyTitle) withDaily.add(el);
    const daily=hasDailyTitle || query(el,dailyCard).some(visible) || /\b(?:progressive )?daily bonus\b/i.test(copy);
    return knownShell && (daily || named || packages || freeLane || /\bclaim free rewards\b/i.test(copy)) ||
        (named || freeLane) && (daily || /\bclaim free rewards\b/i.test(copy)) ||
        storePath && daily;
});
// Sportzino also renders offers in a custom portal with no dialog role.
const promoShell='[class*="promo-modal" i],[class*="promotion-modal" i],'+
    '[class*="offer-modal" i],[class*="offer-popup" i],[class*="promo-popup" i],'+
    '[data-testid*="offer-modal" i],[data-sentry-component*="OfferModal" i]';
const promoCopy=/\b(?:offers? ends? in|limited.time offer|promotional offer|promotion ends|special offer|welcome bonus|choose your wheel|flash sale|weekend offer|daily deals?|exclusive (?:offer|deal)|jackpot (?:event|is growing)|new games?(?: just)? dropped|new (?:slots|games?) (?:are here|available))\b/i;
const dealCopy=/\b(?:hall of fame|(?:we.ve got a )?great deal for you|exclusive (?:coin )?(?:offer|deal))\b/i;
const buyPack=/^buy\s*\$\s*[\d,.]+(?:\s*usd)?$/i;
const promoAction=/^(?:play(?: now)?|(?:browse|explore|view|see|discover) (?:games|slots|(?:the )?(?:offer|deal|promotion)s?)|(?:shop|get it|spin) now)\s*[▶►▸›»→>!.]?$/i;
const frenzyCopy=/\b(?:sportzino[-_ ]+frenzy|frenzy[-_ ]+jackpot|(?:the )?jackpot is growing|(?:our |the )?next big winner)\b/i;
const socialCTA=/^(?:connect (?:my |your )?(?:facebook )?account(?: now)?|(?:connect|link) (?:(?:to|with|your) )?facebook(?: account)?)(?:[!.])?$/i;
const socialCopy=/\b(?:want some extra coins|facebook|connect with (?:your )?(?:facebook )?account to get)\b/i;
const accountNow=/^connect account now[!.]?$/i;
const socialHeading=/\bwant some extra coins\b/i;
// Never use social marketing copy, CTA labels, amounts or notifications as a receipt.
const unrelatedReward=/\b(?:facebook|social connect|extra coins|connect (?:with|account)|link (?:your )?(?:account|facebook)|google grab|purchase|checkout|unclaimed|failed to claim)\b/i;
const assetCopy=el=>query(el,'img[alt],img[src],[role="img"][aria-label]').slice(0,20)
    .map(img=>[img.getAttribute('alt'),img.getAttribute('aria-label'),img.getAttribute('src')].join(' ')).join(' ');
const crossesStore=el=>stores.some(store=>el===store || el.contains(store));
const inStore=el=>crossesStore(el) || stores.some(store=>store.contains(el));
const portal=el=>{
    for(let n=el,depth=0;n && n!==document.body && depth<10;n=n.parentElement,depth++){
        if(n.matches(dialogs+','+promoShell) || getComputedStyle(n).position==='fixed') return true;
    }
    return false;
};
const boundary='header,nav,main,article,footer,[role="banner"]';
// Required notices can share marketing labels or artwork. Never infer a close
// action when a surface asks for consent, collects data or owns a security flow.
const requiredCopy=/\b(?:terms of (?:use|service)|terms and conditions (?:have changed|have been updated|agreement)|(?:accept|agree to|acknowledge) (?:the |our |these )?(?:updated )?(?:terms|privacy policy)|privacy preferences|cookie preferences|eligibility check|confirm you(?: are|.re) (?:over|at least)|verify your (?:email|phone)|two.factor|one.time (?:password|code)|enable location|set (?:a |your )?(?:deposit|time|play) limit)\b/i;
const requiredControl=/^(?:i agree|accept terms|confirm age|enable location|verify|continue to (?:payment|verification))\b/i;
const requiresUser=el=>stopCopy.test(words(el).slice(0,3500)) || requiredCopy.test(words(el).slice(0,3500)) ||
    query(el,'form,input,iframe,video,[contenteditable],'+controls).some(node=>visible(node) &&
        (node.matches('form,input,iframe,video,[contenteditable]') || labels(node).some(t=>requiredControl.test(t))));
const knownDaily=el=>el.matches(dailyCard) || query(el,dailyCard).some(visible) ||
    query(el,rewardTitleNodes).some(node=>titled(node,dailyTitle));
const promos=new Set(layers.filter(el=>!inStore(el) && !requiresUser(el) && !knownDaily(el) &&
    promoCopy.test(words(el).slice(0,2000))));
const socials=new Set();
const artworkPromos=new Set();
const promoFrames=new Map();
for(const cta of query(document,controls+',a').filter(el=>visible(el) && labels(el).some(t=>socialCTA.test(t))).slice(0,24)){
    for(let el=cta.parentElement,depth=0;el && el!==document.body && depth<8;el=el.parentElement,depth++){
        if(el.matches(boundary) || el.querySelector(boundary) || crossesStore(el)) break;
        const copy=words(el)+' '+assetCopy(el);
        if(copy.length>1600 || requiresUser(el)) break;
        const rect=el.getBoundingClientRect();
        // A Facebook icon inside the CTA isn't the popup boundary. Require
        // distinct offer copy outside the CTA and the card-sized panel.
        const outside=words(el).replace(words(cta),'');
        const offer=socialHeading.test(outside) ||
            /\bfacebook friendly\b/i.test(outside+' '+assetCopy(el)) ||
            socialCopy.test(copy) && /\b(?:extra coins|account to get|right away|free coins)\b/i.test(outside);
        if(offer && rect.width>=175 && rect.height>=105 && portal(el)){
            promos.add(el);
            socials.add(el);
            break;
        }
    }
}
for(const cta of query(document,controls+',a').filter(el=>visible(el) && labels(el).some(t=>buyPack.test(t))).slice(0,24)){
    for(let el=cta.parentElement,depth=0;el && el!==document.body && depth<7;el=el.parentElement,depth++){
        if(el.matches(boundary) || inStore(el)) break;
        const copy=words(el);
        if(copy.length>1600 || el.querySelector(boundary)) break;
        if(portal(el) && (dealCopy.test(copy+' '+assetCopy(el)) || promoCopy.test(copy)) &&
            !requiresUser(el) && !knownDaily(el)){
            promos.add(el);
            break;
        }
    }
}
// Frenzy artwork can contain all promotional copy, leaving only Play Now in
// the DOM. Require a separate fixed overlay and a substantial artwork card;
// a game tile, page header or Coin Store card with the same CTA is not enough.
const isBackdrop=el=>{
    const r=el.getBoundingClientRect();
    if(r.width<innerWidth*.8 || r.height<innerHeight*.8) return false;
    const s=getComputedStyle(el);
    return ['fixed','absolute'].includes(s.position) && s.pointerEvents!=='none' &&
        visible(el) && atPoint(el);
};
const overlayFrame=el=>{
    for(let n=el,depth=0;n && n!==document.body && depth<9;n=n.parentElement,depth++){
        if(n.matches(boundary) || n.querySelector(boundary) || crossesStore(n)) return null;
        if(isBackdrop(n)) return n;
    }
    return null;
};
const modalArtwork=(el,rect)=>[el,...query(el,'img,picture,[role="img"],div,span').slice(0,35)].some(node=>{
    if(!visible(node)) return false;
    const r=node.getBoundingClientRect();
    if(r.width<rect.width*.65 || r.height<rect.height*.55) return false;
    return node.matches('img[src],svg[role="img"]') || [null,'::before','::after'].some(pseudo=>
        /(?:^|,\s*)url\(/i.test(getComputedStyle(node,pseudo).backgroundImage));
});
for(const cta of query(document,controls+',a').filter(el=>visible(el) && labels(el).some(t=>promoAction.test(t))).slice(0,40)){
    const frame=overlayFrame(cta);
    const semanticLayer=cta.closest(dialogs);
    if((frame && requiresUser(frame)) || (semanticLayer && requiresUser(semanticLayer))) continue;
    if(!frame && !portal(cta)) continue;
    for(let el=cta.parentElement,depth=0;el && el!==frame && depth<8;el=el.parentElement,depth++){
        if(el.matches(boundary) || inStore(el) || el.querySelector(boundary)) break;
        const r=el.getBoundingClientRect(), copy=words(el), art=assetCopy(el);
        if(copy.length>900 || requiresUser(el) || knownDaily(el)) break;
        if(r.width<150 || r.height<150 || r.width>innerWidth*.92 || r.height>innerHeight*.98) continue;
        const named=frenzyCopy.test(copy+' '+art) || promoCopy.test(copy+' '+art);
        // For opaque image URLs the fallback is structural and waits for a
        // verified corner X in the same portal before it will dismiss anything.
        const imageOnly=promoAction.test(clean(copy.replace(/(?:^[×✕✖x✗⨯]\s+|\s+[×✕✖x✗⨯]$)/gi,''))) &&
            query(el,controls+',a').filter(node=>visible(node) && labels(node).some(t=>promoAction.test(t))).length===1;
        if(!named && (!frame || !imageOnly || !modalArtwork(el,r))) continue;
        promos.add(el);
        artworkPromos.add(el);
        if(frame) promoFrames.set(el,frame);
        break;
    }
}
const closeText=/^(?:close(?: (?:dialog|modal|offer|promotion|inbox|messages|popup))?|dismiss(?: (?:offer|inbox|popup))?|no thanks|not now|[×✕✖x✗⨯])$/i;
const closeMarker=/^(?:[\w]+[-_ ]|[\w]+(?=Close))*(?:close|dismiss)(?:[-_ ](?:btn|button|icon|modal|dialog|popup|offer)|Button|Icon|Btn)?$/i;
const closeIcon=btn=>{
    const svg=btn.querySelector('svg');
    if(!svg) return false;
    if(query(svg,'use').some(node=>/(?:^|[#_-])(?:xmark|close|dismiss|times)(?:$|[-_])/i.test(
        node.getAttribute('href') || node.getAttribute('xlink:href') || ''))) return true;
    const lines=query(svg,'line');
    const coords=lines.map(line=>['x1','y1','x2','y2'].map(attr=>Number(line.getAttribute(attr))));
    if(!coords.length){
        const path=query(svg,'path').map(el=>el.getAttribute('d')||'').join(' ');
        const parts=[...path.matchAll(/M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*(?:L\s*|[ ,]+)(-?[\d.]+)[ ,]+(-?[\d.]+)\s*/g)];
        if(parts.map(p=>p[0]).join('').trim()!==path.trim()) return false;
        coords.push(...parts.map(p=>p.slice(1).map(Number)));
    }
    if(coords.length!==2) return false;
    for(const tuple of coords) if(tuple[0]>tuple[2]) tuple.push(...tuple.splice(0,2));
    return coords.every(([x1,y1,x2,y2])=>Math.abs(x2-x1)>4 && Math.abs(y2-y1)>4) &&
        coords[0][0]===coords[1][0] && coords[0][2]===coords[1][2] &&
        coords[0][1]===coords[1][3] && coords[0][3]===coords[1][1];
};
// Some campaigns omit standard modal markup and rename their buttons and
// CSS. Infer an optional campaign from independent surface and content
// evidence, never from the existence of a Close button alone.
// The account offer sometimes paints its headline and coin amounts into
// artwork. Exact account CTA + standalone backdrop + card-sized art permits
// finding its own corner X, not dispatching the account CTA.
for(const cta of query(document,controls+',a').filter(el=>visible(el) && labels(el).some(t=>accountNow.test(t)))){
    const frame=overlayFrame(cta);
    if(!frame || requiresUser(frame) || knownDaily(frame)) continue;
    for(let el=cta.parentElement,depth=0;el && el!==frame && depth<8;el=el.parentElement,depth++){
        if(el.matches(boundary) || crossesStore(el) || requiresUser(el) || knownDaily(el)) break;
        const r=el.getBoundingClientRect();
        if(r.width<175 || r.height<150 || r.width>innerWidth*.94 || r.height>innerHeight*.98) continue;
        const actions=query(el,controls+',a').filter(visible);
        if(!actions.every(node=>node===cta || labels(node).some(t=>closeText.test(t)) ||
            closeIcon(node) || [...node.classList].some(t=>closeMarker.test(t)))) continue;
        if(!modalArtwork(el,r)) continue;
        promos.add(el);
        socials.add(el);
        promoFrames.set(el,frame);
        break;
    }
}
const inferredPromos=new Map();
const inferredScopes=new Set();
const semanticDismiss=/^(?:no thanks|maybe later|not now|remind me later|skip for now)[.!]?$/i;
const campaignOffer=/\b(?:limited[ -]time|this weekend only|for a limited time|ends? (?:tonight|soon|this weekend)|\d+(?:[.,]\d+)?\s*%\s*(?:off|extra|more)|(?:bonus|extra) (?:sweeps|gold) coins with (?:a |any )?(?:pack|package|purchase)|save \$\d|starter (?:deal|pack)|(?:anniversary|holiday|weekend) (?:sale|event|special))\b/i;
const campaignGames=/\b(?:featured (?:games|slots)|new (?:release|titles?)|game spotlight|discover (?:our |the )?(?:latest|new) games|(?:slots?|games?) (?:of the week|just landed)|coming to the lobby)\b/i;
const promoCta=/^(?:learn more|see (?:what.s new|the event|event details)|view (?:the )?(?:event|games|collection|specials|packages)|explore|show me(?: the offer)?|buy\s*\$[\d.,]+)[.!›→]?$/i;
const dailyContext=/\b(?:daily (?:login )?(?:bonus|reward|streak|check.in)|(?:claim|collect) today.s (?:bonus|reward|prize)|(?:current|your) (?:reward )?streak|next daily|unlocks? in|come back in|check in today|day\s*\d+\s*(?:of\s*\d+|reward))\b/i;
const strongerRequired=/\b(?:verification required|verify your identity|complete (?:verification|security check)|confirm your (?:date of birth|details)|age confirmation|geo.?location required|location permission|connection not secure|account (?:suspended|restricted|locked)|service not available|access restriction|consent required|self[ -]exclusion|reality check|session limit|reset your password)\b/i;
const independentLayer=el=>el.matches(dialogs) || getComputedStyle(el).position==='fixed';
const inferredOwner=el=>{
    for(let scope=el,depth=0;scope && scope!==document.body && depth<9;scope=scope.parentElement,depth++){
        if(scope.matches(boundary) || crossesStore(scope) || scope.querySelector(boundary)) break;
        if(independentLayer(scope) || isBackdrop(scope)) return scope;
    }
    return null;
};
const sensitiveOwners=new WeakMap();
const owningSurfaceIsSensitive=owner=>{
    if(sensitiveOwners.has(owner)) return sensitiveOwners.get(owner);
    for(let el=owner,depth=0;el && el!==document.body && depth<8;el=el.parentElement,depth++){
        if(el.matches(boundary) || crossesStore(el) || el.querySelector(boundary)) break;
        if(el!==owner && !independentLayer(el) && !isBackdrop(el)) continue;
        const copy=words(el).slice(0,5000);
        if(requiresUser(el) || strongerRequired.test(copy) || knownDaily(el) || dailyContext.test(copy)){
            sensitiveOwners.set(owner,true);
            return true;
        }
    }
    sensitiveOwners.set(owner,false);
    return false;
};
const optionalScopeSeeds=layers.concat(query(document,promoShell));
for(const node of query(document,controls+',a,[role="heading"],h1,h2,h3,h4').filter(visible).slice(0,260)){
    if(labels(node).some(t=>campaignOffer.test(t) || campaignGames.test(t) || semanticDismiss.test(t) || promoCta.test(t))){
        let el=node;
        for(let i=0;el && i<6 && el!==document.body;i++,el=el.parentElement){
            if(el.matches(boundary) || crossesStore(el)) break;
            if(!el.matches(controls+',a')) optionalScopeSeeds.push(el);
        }
    }
}
for(const scope of [...new Set(optionalScopeSeeds)]){
    if(!visible(scope) || crossesStore(scope) || scope.matches(boundary) || scope.querySelector(boundary)) continue;
    const owner=inferredOwner(scope);
    if(!owner || (inStore(scope) && !independentLayer(owner))) continue;
    const copy=words(scope);
    if(!copy || copy.length>1600 || owningSurfaceIsSensitive(owner)) continue;
    const rect=scope.getBoundingClientRect();
    if(isBackdrop(scope) || rect.width<150 || rect.height<90 || rect.width>innerWidth*.96) continue;
    const headings=query(scope,'h1,h2,h3,h4,[role="heading"]').filter(visible).map(words);
    const acts=query(scope,controls+',a').filter(visible).map(labels);
    const hasAction=acts.some(items=>items.some(t=>promoAction.test(t) || promoCta.test(t) || buyPack.test(t)));
    const hasDecline=acts.some(items=>items.some(t=>semanticDismiss.test(t)));
    const offer=campaignOffer.test(copy);
    const discovery=campaignGames.test(copy);
    const named=headings.some(line=>campaignOffer.test(line) || campaignGames.test(line) || promoCopy.test(line));
    const art=modalArtwork(scope,rect);
    if(!(offer || discovery || named) || !(hasAction || (named && art) || (named && hasDecline))) continue;
    // Two independent cues beyond the modal itself. A coupon or title in a
    // required notice, or an unrelated Learn More card, can't qualify alone.
    if(!named && !hasDecline && !(offer && discovery) && !art) continue;
    inferredPromos.set(scope,{owner, kind:discovery?'game-campaign':'optional-offer'});
}
// Keep the innermost coherent scope, so a backdrop wrapping multiple cards
// cannot donate its Close to an adjacent dialog.
for(const [scope, value] of inferredPromos){
    if([...inferredPromos.keys()].some(other=>other!==scope && scope.contains(other))) continue;
    promos.add(scope);
    inferredScopes.add(scope);
    promoFrames.set(scope,value.owner);
}
const closeControls=controls+',[tabindex],[aria-label],[title],[data-testid],[data-sentry-component],[class*="close" i]';
const unrelatedLayer=(btn,scope)=>layers.some(layer=>layer.contains(btn) && !layer.contains(scope));
const rankedClose=new Map();
for(const scope of [...promos,...inboxes]){
    if(requiresUser(scope) || knownDaily(scope)) continue;
    const ownerFrame=promoFrames.get(scope);
    const inferred=inferredScopes.has(scope);
    if(ownerFrame && (requiresUser(ownerFrame) || strongerRequired.test(words(ownerFrame).slice(0,5000)) ||
        knownDaily(ownerFrame) || (inferred && dailyContext.test(words(ownerFrame).slice(0,5000))))) continue;
    const surface=scope.getBoundingClientRect();
    for(let root=scope,depth=0;root && root!==document.body && depth<6;root=root.parentElement,depth++){
        if(depth && (inboxes.includes(scope) || root.matches(boundary) ||
            root.querySelector(boundary) || (!inferred && (socials.has(scope) ? inStore(root) && !stores.some(store=>store.contains(root) && store!==root) : inStore(root))) ||
            requiresUser(root) || (ownerFrame && !ownerFrame.contains(root)))) break;
        for(const hit of query(root,closeControls).slice(0,200)){
            const native=hit.closest(controls);
            const btn=native && root.contains(native) ? native : hit;
            if(!buttonOK(btn) || !atPoint(btn) || unrelatedLayer(btn,scope) ||
                /\b(?:buy|pay|confirm|purchase|continue|verify|accept|agree|submit|join|play|claim|collect)\b/i.test(labels(btn).join(' '))) continue;
            const iconLabel=btn.querySelector('svg title')?.textContent;
            const explicit=[...labels(btn),clean(iconLabel)].some(t=>closeText.test(t) || (inferred && semanticDismiss.test(t)));
            const marker=[btn.id,btn.getAttribute('data-testid'),btn.getAttribute('data-sentry-component'),...btn.classList]
                .some(t=>t && closeMarker.test(t));
            const icon=(socials.has(scope) || artworkPromos.has(scope) || inferred) && closeIcon(btn);
            if(!explicit && !marker && !icon) continue;
            const r=btn.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;
            const decline=inferred && labels(btn).some(t=>semanticDismiss.test(t));
            const corner=Math.min(Math.abs(x-surface.left),Math.abs(x-surface.right))<=56 &&
                y>=surface.top-170 && y<=surface.top+64 && r.width<=72 && r.height<=72;
            // A sibling X is accepted only near the verified card's top corner.
            // In a custom portal a non-button icon additionally needs a close marker.
            if(depth && !scope.contains(btn) && !corner) continue;
            if(depth && !scope.contains(btn) && [...promos,...inboxes].some(other=>other!==scope &&
                !other.contains(scope) && other.contains(btn))) continue;
            if((artworkPromos.has(scope) || inferred) && !corner && !decline && !(scope.contains(btn) && explicit && !icon)) continue;
            if(socials.has(scope) && !corner &&
               ![...labels(btn),clean(iconLabel)].some(t=>/^(?:not now|no thanks)$/i.test(t))) continue;
            if(!native && (!(marker || explicit || icon) || !corner || !portal(scope))) continue;
            const score=(socials.has(scope)?32:0)+(scope.contains(btn)?16:0)+(explicit?8:0)+(marker?4:0)+(native?2:0)+(corner?1:0);
            rankedClose.set(btn,Math.max(score,rankedClose.get(btn) || 0));
        }
        if(root===ownerFrame) break;
    }
}
const bestClose=Math.max(...rankedClose.values());
const closeChoices=[...rankedClose].filter(([,score])=>score===bestClose);
if(act==='dismiss') return closeChoices.length===1 ? closeChoices[0][0] : null;
if(act==="store" && (inboxes.length || promos.size || stores.length)) return null;
const path=location.pathname;
const closeCount=rankedClose.size;
if(promos.size){
    return {stage:'promo',kind:socials.size?'social-connect':artworkPromos.size?'artwork-offer':
        inferredScopes.size?inferredPromos.get(inferredScopes.values().next().value).kind:'offer',
        dismissal:closeChoices.length===1?'unique-close':closeChoices.length?'ambiguous-close':'no-reachable-close',
        closeCount,path};
}
if(inboxes.length) return {stage:'inbox',closeCount,path};
const covered=layers.some(layer=>!inStore(layer) && atPoint(layer)) ||
    query(document,'div,section,aside').some(el=>isBackdrop(el) && !inStore(el) && !el.querySelector(boundary));
const receiptSelector=dialogs+',[role="status"],[role="alert"],[class*="toast" i],[class*="notification" i],[class*="receipt" i]';
const dailyReceipt=/\b(?:daily (?:bonus|reward) (?:has been |was |is )?(?:successfully )?(?:claimed|collected)|successfully (?:claimed|collected) (?:your |the )?daily (?:bonus|reward))\b/i;
const coinReceipt=/\bcongratulations[!.,:]? (?:you(?: have|['’]ve)? (?:received|earned)) free (?:gc (?:and|\+) sc|sc (?:and|\+) gc|gc|sc)\b/i;
if(act==='receipts' || act==='teach-explicit-receipts'){
    const explicitOnly=act==='teach-explicit-receipts';
    const candidates=new Set(query(document,receiptSelector));
    const heading=/^congratulations[!.,:]?$/i;
    const receiptCTA=el=>query(el,controls).some(btn=>visible(btn) &&
        labels(btn).some(t=>/^start playing$/i.test(t)));
    // Some variants render the receipt in an unnamed portal. Anchor on its
    // visible heading and require a fixed overlay before looking for proof.
    for(const title of query(document,rewardTitleNodes).filter(node=>titled(node,heading)).slice(0,24)){
        for(let el=title.parentElement,depth=0;el && el!==document.body && depth<7;el=el.parentElement,depth++){
            if(el.matches(boundary) || el.querySelector(boundary) || crossesStore(el)) break;
            const copy=words(el);
            if(copy.length>800) break;
            if(coinReceipt.test(copy) && receiptCTA(el) && overlayFrame(el) && atPoint(el)){
                candidates.add(el);
                break;
            }
        }
    }
    const receipts=[...candidates].filter(el=>{
        if(!visible(el) || requiresUser(el) || (covered && !atPoint(el))) return false;
        const copy=words(el);
        const compact=copy && copy.length<=800 && (dailyReceipt.test(copy) || coinReceipt.test(copy)) &&
            !unrelatedReward.test(copy+' '+assetCopy(el)) && !stopCopy.test(copy) &&
            !/\b(?:already (?:claimed|collected)|not (?:claimed|collected)|unable to claim|try again)\b/i.test(copy);
        if(!compact) return false;
        if(explicitOnly) return atPoint(el) && dailyReceipt.test(copy) &&
            !/[$€£]|\b(?:price|payment|buy|spin|wager|bet|pending|will be|cannot|unsuccessful|error)\b/i.test(copy);
        // A generic all-currencies receipt needs its CTA as evidence; this
        // code only reads it and never clicks Start Playing.
        return dailyReceipt.test(copy) || receiptCTA(el);
    });
    const unique=receipts.filter(el=>!receipts.some(other=>other!==el && el.contains(other)));
    if(explicitOnly) return unique.length<=1 ? unique.map(()=> 'daily-receipt') : null;
    return [...new Set(unique.map(words))];
}
if(stores.length){
    // An unrelated overlay must not promote an underlying Coin Store to active.
    if(covered) return {stage:'overlay',kind:'unclassified-or-required',path};
    // Still fail closed on unrelated store surfaces, but don't let an inner
    // paid-packs panel outrank a store that contains the actual daily card.
    const inner=stores.find(store=>stores.every(other=>other.contains(store)));
    if(!inner) return {stage:'ambiguous',path};
    const dailyStores=stores.filter(store=>withDaily.has(store));
    const root=dailyStores.find(store=>dailyStores.every(other=>other.contains(store))) || inner;
    if(act==='root') return root;
    if(act==='daily-tab'){
        const candidates=query(root,'[role="tab"],[role="tablist"] button').filter(btn=>buttonOK(btn) && atPoint(btn) &&
            !btn.matches('[aria-selected="true"],[data-state="active"],.active') &&
            labels(btn).some(t=>/^(?:free rewards|claim free rewards|daily bonus|daily rewards)$/i.test(t)) &&
            !labels(btn).some(t=>/\b(?:purchase|checkout|payment|buy|spin|play|spin now)\b/i.test(t)));
        return candidates.length===1 ? candidates[0] : null;
    }
    if(act==='daily-scroll'){
        // A React store may lazily mount sections near its fold. Only scroll
        // the confirmed store (never the page or an identified paid card).
        const wrappers=[root,...query(root,'[class*="scroll" i],[class*="content" i],[role="tabpanel"],section,div').slice(0,180)];
        const areas=wrappers.filter(el=>{
            if(!visible(el) || !atPoint(el) || el.closest('[class*="package-card" i],[class*="offer-card" i]')) return false;
            const rect=el.getBoundingClientRect(), overflow=getComputedStyle(el).overflowY;
            return /^(?:auto|scroll)$/.test(overflow) && rect.width>=220 && rect.height>=140 &&
                el.scrollHeight-el.clientHeight-el.scrollTop>3;
        });
        const scroll=areas.find(el=>areas.every(other=>el.contains(other)));
        if(!scroll) return false;
        const old=scroll.scrollTop;
        scroll.scrollTop=Math.min(scroll.scrollHeight-scroll.clientHeight,old+Math.max(120,scroll.clientHeight*0.7));
        return scroll.scrollTop>old;
    }
    if(['daily','daily-target','daily-focus'].includes(act)){
        const collection=/^(?:collect|claim)(?: (?:your |the )?(?:(?:progressive|serial) )?(?:daily (?:login )?)?(?:bonus|reward|prize))?(?: now)?[!.]?$/i;
        const tile='.coin-store-free-rewards-row-item,.coin-store-free-rewards-card,'+
            '[class*="free-rewards-card" i],[data-sentry-component*="FreeRewardsCard" i],'+
            '.new-coin-store-reward-package,.coin-store-reward-package,[data-sentry-component="CoinStoreRewardPackage"],article';
        const dailyRow='.coin-store-serial-daily-bonus-button-row,'+
            '[data-testid="daily-bonus-actions"],[data-tid="daily-bonus-actions"]';
        const rowSelector=dailyRow+',[role="group"][aria-label]';
        const isDailyRow=node=>node.matches(dailyRow) || (node.matches('[role="group"]') &&
            /^(?:(?:progressive|serial) )?daily (?:login )?(?:bonus|reward) actions$/i.test(node.getAttribute('aria-label')||''));
        const nearestRow=node=>{
            for(let el=node.parentElement;el && el!==root;el=el.parentElement) if(isDailyRow(el)) return el;
            return null;
        };
        const dailyRowItem='.coin-store-serial-daily-bonus-button-row-item';
        // CoinStoreCollectButton and the CSS class can be shared with Facebook.
        // Only the verified DAILY action row and its owning card give them meaning.
        const storeCollect='button.coin-store-collect-button,button[data-sentry-component="CoinStoreCollectButton"]';
        const identity=el=>[el.id,el.getAttribute('class'),el.getAttribute('aria-label'),el.title,
            ...['data-testid','data-tid','data-sentry-component','data-action','href','data-href'].map(k=>el.getAttribute(k))].join(' ');
        const forbidden=/(?:facebook|social.?connect|social.?reward|fb[-_ ]friendly|google.?grab|oauth|checkout|purchase|buy now|extra coins|connect (?:with|account))/i;
        const named=el=>titled(el,dailyTitle);
        const localProof=el=>named(el) || query(el,rewardTitleNodes).some(named);
        const blocked=el=>forbidden.test(identity(el)+' '+words(el)+' '+assetCopy(el)) ||
            query(el,'img[src],use,a[href],[data-testid],[data-action]').some(n=>
                forbidden.test(identity(n)+' '+(n.getAttribute('src') || '')+' '+(n.getAttribute('xlink:href') || '')));
        const isSafe=el=>visible(el) && !blocked(el) && !unrelatedReward.test(words(el)+' '+assetCopy(el));
        const isCollect=el=>visible(el) && labels(el).some(t=>collection.test(t));
        const owned=(btn,card)=>{
            for(let n=btn;n && n!==card;n=n.parentElement){
                if(forbidden.test(identity(n)) || n.matches(dialogs) ||
                    n.matches(tile) && (!card.contains(n) || !localProof(n) || blocked(n))) return false;
            }
            const wrapper=btn.closest(tile);
            return !wrapper || !root.contains(wrapper) || !blocked(wrapper);
        };
        const rowOwners=new Map();
        const rows=query(root,rowSelector).filter(el=>visible(el) && isDailyRow(el));
        for(const row of rows){
            const card=row.closest(tile);
            if(!card || card===root || !root.contains(card) || !isSafe(card) ||
                !query(card,rewardTitleNodes).some(h=>named(h) && h.closest(tile)===card)) continue;
            if(!rowOwners.has(card)) rowOwners.set(card,[]);
            rowOwners.get(card).push(row);
        }
        const foundCards=new Set(rows.length ? rowOwners.keys() :
            query(root,dailyCard).filter(c=>isSafe(c) && localProof(c)));
        // As in Zula, anchor on the title and never climb past its own tile.
        // A partial daily tile must not borrow its neighbor's action.
        for(const heading of rows.length ? [] : query(root,rewardTitleNodes).filter(named)){
            for(let node=heading.parentElement,depth=0;node && node!==root && depth<7;node=node.parentElement,depth++){
                const copy=words(node);
                if(copy.length>800 || !isSafe(node) || query(node,tile).filter(visible).length>1) break;
                const own=query(node,controls).filter(b=>isCollect(b) && owned(b,node));
                if(own.length===1 || /\b(?:already (?:claimed|collected)|unavailable|next (?:daily )?(?:bonus|reward)|available in|come back tomorrow)\b/i.test(copy)){
                    foundCards.add(node);break;
                }
                if(own.length>1 || node.matches(tile)) break;
            }
        }
        // Prefer the innermost independently named card. An outer free-rewards
        // lane can contain a Facebook card with an identical Collect button.
        const bounded=[...foundCards].filter(c=>![...foundCards].some(other=>other!==c && c.contains(other) &&
            (query(other,controls).some(isCollect) || /\b(?:claimed|unavailable|available in|come back)\b/i.test(words(other)))));
        const buttons=[...new Set(bounded.flatMap(card=>{
            const ownedRows=rowOwners.get(card);
            if(!ownedRows) return query(card,controls).filter(b=>isCollect(b) && owned(b,card));
            if(ownedRows.length!==1) return [];
            const [row]=ownedRows;
            const scoped=query(row,'button').filter(b=>isCollect(b) && owned(b,card) &&
                nearestRow(b)===row && b.closest(tile)===card);
            const existing=scoped.filter(b=>b.matches(storeCollect) &&
                b.closest(dailyRowItem) && row.contains(b.closest(dailyRowItem)));
            // Preserve the deployed DOM path. If the CTA class or wrappers
            // move, take one native Collect only within this proven row, never
            // the next tile. A second plausible button makes either path ambiguous.
            return scoped.length===1 && existing.length===1 ? existing : scoped;
        }))];
        const enabled=buttons.filter(btn=>buttonOK(btn) && !btn.closest('[aria-busy="true"],:disabled,[disabled],[aria-disabled="true"],[data-disabled="true"],.disabled,.is-disabled') &&
            getComputedStyle(btn).pointerEvents!=='none');
        const cards=bounded;
        const busy=root.closest('[aria-busy="true"]') || cards.some(card=>card.closest('[aria-busy="true"]') ||
            query(card,'[aria-busy="true"]').some(visible));
        const button=!busy && cards.length===1 && enabled.length===1 && (!rows.length || buttons.length===1) ? enabled[0] : null;
        const focusTarget=cards.length===1 ? (buttons.length===1 ? buttons[0] : cards[0]) : null;
        // Use the native click's in-view center on a partially visible button.
        // A sibling or covering element is never a valid hit.
        const ready=button && (() => {
            const r=button.getClientRects()[0];
            const x1=Math.max(0,r.left), x2=Math.min(innerWidth,r.right);
            const y1=Math.max(0,r.top), y2=Math.min(innerHeight,r.bottom);
            return x2>x1 && y2>y1 && button.contains(
                document.elementFromPoint(Math.floor((x1+x2)/2),Math.floor((y1+y2)/2)));
        })();
        if(act==='daily-focus'){
            // Some stores only enable/hydrate the card after it enters the
            // scroll viewport. Scrolling a named card is safe even when its
            // control is pending or not yet mounted; it cannot trigger Claim.
            if(!focusTarget || ready || atPoint(focusTarget)) return false;
            const before=focusTarget.getBoundingClientRect();
            focusTarget.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
            const after=focusTarget.getBoundingClientRect();
            return Math.abs(after.top-before.top)>1 || Math.abs(after.left-before.left)>1;
        }
        if(act==='daily-target') return ready ? button : null;
        const empty=!cards.length && query(root,'[role="status"],h2,h3,p').some(el=>visible(el) &&
            /^(?:no (?:free rewards|daily (?:bonuses|rewards)) (?:available|at this time)|there are no (?:free|daily) rewards(?: available)?)[!.]?$/i.test(words(el)));
        return {dailyRootCount:cards.length,dailyText:cards.map(words).join(' | ').slice(0,500),
            collectCount:buttons.length,enabledCollectCount:enabled.length,disabledCollectCount:buttons.length-enabled.length,
            readyCollectCount:ready ? 1 : 0,
            busy:!!busy,empty,selection:rows.length ? 'serial-daily-row' : 'daily-title-scope'};
    }
    return {stage:'rewards',path};
}
const headers='header,nav,[role="banner"],[data-sentry-component="HeaderAuth"],[class*="header-auth" i],[class*="headerAuth" i]';
const anchor='[class*="header-auth-coin-store-button" i],button[data-testid="coin-store-entry"],'+
    '[data-sentry-component="HeaderCoinStoreButton"]';
const matches=query(document,anchor+','+headers).flatMap(el=>
    el.matches(anchor) ? [el] : query(el,controls+','+anchor).slice(0,100));
const ranked=new Map();
for(const hit of matches){
    const targeted=hit.closest(anchor) || hit;
    const inner=targeted.matches(controls) ? [] : query(targeted,controls).filter(visible);
    if(inner.length>1 || (!inner.length && !targeted.matches(controls) && targeted.querySelector('a,form'))) continue;
    const el=inner[0] || targeted;
    if(!buttonOK(el) || !atPoint(el) || el.closest(dialogs+',article,footer,[class*="inbox" i]') ||
        !labels(targeted).some(t=>/^(?:coin store|get coins|free coins|open coin store)$/i.test(t))) continue;
    if(!targeted.matches(anchor) && !targeted.closest(headers)) continue;
    ranked.set(el,targeted.matches(anchor) ? 2 : 1);
}
const top=Math.max(...ranked.values());
const choices=[...ranked].filter(([,score])=>score===top);
if(act==='store') return choices.length===1 && !layers.length && !covered ? choices[0][0] : null;
return {stage:layers.length || covered ? 'overlay' : choices.length===1 ? 'lobby' : choices.length ? 'ambiguous' : 'loading',
    storeCount:choices.length,kind:layers.length || covered?'unclassified-or-required':undefined,path};
"""
