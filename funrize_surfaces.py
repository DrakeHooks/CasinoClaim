"""Read-only Funrize candidates for the Login Reward, wallet and popup layers."""

import re


FUNRIZE_SURFACE = r"""
const req=arguments[1] || arguments[0];
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const text=e=>clean(e?.innerText);
const name=e=>clean(e?.getAttribute('aria-label') || e?.title || text(e));
const query=(root,s)=>[...root.querySelectorAll(s)];
const rendered=e=>!!e && !!e.getClientRects().length && !e.closest('[hidden]') &&
    e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})!==false &&
    getComputedStyle(e).visibility==='visible';
const visible=e=>rendered(e) && !e.closest('[inert],[aria-hidden="true"]');
const all=(root,s)=>query(root,s).filter(visible);
const path=location.pathname.replace(/^\/en(?:-[a-z]{2})?(?=\/|$)/i,'').replace(/\/+$/, '').toLowerCase() || '/';
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
   !['funrize.com','www.funrize.com'].includes(location.hostname)) return {state:'protected'};
const loginRoute=/^\/(?:login|log-in|sign-in)$/.test(path);
const rewardPage=['/','/promotions','/lobby','/games','/casino','/reward','/rewards','/bonus','/bonuses','/daily-rewards'].includes(path);
if (!loginRoute && !rewardPage) {
    const safeWalletRoute=req==='wallet' &&
        /^\/(?:rewards?|bonuses|lobby|games|casino)(?:\/[a-z0-9_-]+)?$/i.test(path);
    if(!safeWalletRoute) return {state:'protected'};
}
const clicks='button,[role="button"]';
const popupSel='dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"],.modal,.popup,'+
    '[data-testid$="-modal"],[data-testid$="-popup"],[data-modal],[data-popup],'+
    '[class*="promo-modal" i],[class*="offer-popup" i],[class*="notification-popup" i]';
const promo=/\b(?:flash[\s_-]+sale|promotion|special offer|limited.time offer|exclusive (?:offer|deal)|welcome (?:offer|bonus)|great deal|announcement|what.s new|notifications?|try (?:our|the) new|new (?:offer|promotion))\b/i;
const promoCopy=e=>[name(e),text(e),...all(e,'img[alt]').slice(0,12).map(img=>img.alt)].join(' ').slice(0,2400);
const title=/^(?:daily (?:login |sign.in )?(?:rewards?|prizes?|bonuses)|login rewards?|daily login|daily (?:check[ -]?in|streak)(?: rewards?)?|(?:today[’']s|your daily) (?:login )?(?:reward|bonus))(?:\s+available daily)?(?:\s*[!:.])?$/i;
const next=/^(?:next (?:login )?(?:reward )?in|available (?:again )?in|try again in)(?=\b|\d)/i;
const popupUnlock=/^(?:(?:next (?:daily )?(?:reward|bonus) )?unlocks?|unlocking) in(?=\b|\d)/i;
const expiry=/^(?:vanish(?:es)?|expires?) in(?=\b|\d)|^claim within(?=\b|\d)/i;
const dailyTerminal=/^(?:already (?:claimed|collected)|(?:your )?(?:daily |login )?reward (?:was |has been )?(?:claimed|collected)|claimed today|collected today)[.!]?$/i;
const dailyState=e=>query(e,'span,p,div,button,small,[role="status"]').slice(0,150)
    .some(n=>{
        if(!visible(n) || !(dailyTerminal.test(clean(n.textContent)) ||
            dailyTerminal.test(clean(n.getAttribute('aria-label'))))) return false;
        // Status in a historical streak tile can never confirm today's claim.
        for(let p=n.parentElement,i=0;p && p!==e && i<5;p=p.parentElement,i++){
            const copy=text(p);
            if(copy.length<=130 && /\bday\s+\d{1,2}\b/i.test(copy) && !/\btoday\b/i.test(copy)) return false;
            if(copy.length>130 || /\bday\s+\d{1,2}\b.*\bday\s+\d{1,2}\b/i.test(copy)) break;
        }
        return true;
    });
const unsafePromo=/\b(?:terms(?: of (?:use|service))?|privacy policy|account (?:warning|notice)|responsible gaming|self.exclusion)\b/i;
const todayLabel=/^today(?:[.!:]|\s+day\s+\d{1,2})?$/i;
const backToGame=/^back to (?:the )?game[!.]?$/i;
const freeDaily=/\blog\s*in daily\b.{0,65}\b(?:guaranteed free rewards?|free daily rewards?)\b/i;
const collectLabel=/^(?:collect(?: now| (?:your )?(?:daily )?(?:reward|bonus))?|claim (?:your )?(?:daily )?(?:reward|bonus))[!.]?$/i;
const openLabel=/^(?:claim now|claim(?: your| the)? (?:daily |login )?(?:reward|bonus)|(?:view|open) (?:daily |login )?(?:rewards?|bonus))[!.]?$/i;
const headingMatches=e=>[e.textContent,text(e),name(e),[...e.children].map(text).join(" ")]
    .some(copy=>title.test(clean(copy)));
const dailyHeadings=root=>query(root,'h1,h2,h3,h4,[role="heading"],p,span,div')
    .filter(visible).filter(headingMatches).slice(0,35);
const dailyButton='button[data-tid="promo-daily-login"],button[data-testid="promo-daily-login"]';
const actionSelector='button,[role="button"]';
const explicitDaily=/^(?:claim|collect|receive|get|open|view)\s+(?:(?:my|your|the|free)\s+)*(?:daily(?:\s+(?:login|sign[ -]?in|check[ -]?in))?|login|today['’]s)\s+(?:rewards?|bonuses|bonus|prizes?)[!.]?$/i;
const genericDaily=/^(?:(?:claim|collect|receive)(?: (?:now|(?:my|your|the) reward|reward))?|get (?:my |your |the )?reward)[!.]?$/i;
const negativeAction=/\b(?:buy|purchase|deposit|checkout|subscribe|connect|link|verify|spins?|wager|play|packages?)\b|[$€£]/i;
const actionLabels=e=>[e.getAttribute('aria-label'), ...clean(e.getAttribute('aria-labelledby')).split(' ')
    .map(id=>document.getElementById(id)?.textContent),e.title,text(e)].map(clean).filter(Boolean);
const actionId=e=>[e.getAttribute('data-testid'),e.getAttribute('data-tid'),e.getAttribute('data-action'),e.id]
    .map(v=>clean(v).replace(/([a-z])([A-Z])/g,'$1-$2').replace(/[_ ]+/g,'-').toLowerCase());
const dailyId=e=>actionId(e).some(id=>/^(?:(?:promo|reward|rewards)-)?(?:daily-(?:login|sign-in|check-in|reward|bonus|prize)|login-reward)(?:-(?:claim|collect|open|button|cta)){0,3}$/.test(id));
const baseActionScore=(e,stage)=>{
    const labels=actionLabels(e);
    if(labels.some(t=>negativeAction.test(t))) return 0;
    if(labels.some(t=>explicitDaily.test(t) && (stage==='open' || !/^(?:view|open)\b/i.test(t)))) return 6;
    if(stage==='open' && labels.some(t=>openLabel.test(t))) return 4;
    if(stage==='collect' && labels.some(t=>collectLabel.test(t))) return 4;
    if(labels.some(t=>genericDaily.test(t))) return 2;
    return dailyId(e) && labels.length===0 &&
        actionId(e).some(id=>id.split('-').includes(stage==='open'?'claim':'collect')) ? 2 : 0;
};
const modalCollect=e=>baseActionScore(e,'collect')>0;
const dailyArt=e=>all(e,'img[alt],img[src],svg[aria-label]').slice(0,26).some(img=>
    /(?:daily[ _-]*(?:(?:login|sign[ _-]*in)[ _-]*)?(?:rewards?|prizes?|bonuses)|daily[ _-]*login)/i.test(
        clean([img.alt,img.getAttribute('src'),img.getAttribute('aria-label')].join(' '))));
const hasToday=e=>query(e,'span,p,div,small,[aria-label]').filter(n=>
    todayLabel.test(clean(n.textContent)) || todayLabel.test(clean(n.getAttribute('aria-label')))).some(visible);
const panelCopy=e=>{
    const copy=text(e).slice(0,2400);
    // Artwork or styling can remove the Daily Rewards title from the DOM.
    // The guaranteed-free copy + current day + distinct Day N tiles still identify it.
    const numbered=new Set([...copy.matchAll(/\bday\s+(\d{1,2})(?=\D|$)/ig)].map(m=>m[1]));
    if (numbered.size<2) {
        for (const item of query(e,'span,small,p,div,[aria-label]').slice(0,160)){
            const label=clean(item.getAttribute('aria-label') || item.textContent);
            const match=label.match(/^day\s+(\d{1,2})$/i);
            if(match && visible(item)) numbered.add(match[1]);
        }
    }
    const dailyTag=freeDaily.test(copy) || all(e,'[aria-label],p,span,div').slice(0,160)
        .some(n=>freeDaily.test(name(n)));
    if(dailyTag && numbered.size>=3 && all(e,clicks+',a').some(b=>backToGame.test(name(b)))) return true;
    return dailyTag && (/\btoday\b/i.test(copy) || hasToday(e)) &&
        (numbered.size>=2 || dailyArt(e) || dailyHeadings(e).length>0);
};
const modalShapes=new Set();
const custom=[];
const commercial=/\b(?:exclusive package|buy coins|purchase required|paid (?:offer|package))\b/i;
const purchaseAction=/^(?:(?:buy|purchase)(?:$| (?:now|coins|(?:[\w ]{1,20} )?pack(?:age)?|\$[\d,.]+))|get (?:this |the )?offer|subscribe now)[!.]?$/i;
const purchaseOffer=e=>all(e,clicks).some(b=>purchaseAction.test(name(b))) &&
    /\b(?:coin (?:pack|bundle)|packages?|buy coins|deposit bonus|purchase offer|bundle)\b/i.test(promoCopy(e));
const starts=[...dailyHeadings(document),
    ...query(document,actionSelector).filter(e=>visible(e) && modalCollect(e)).slice(0,32),
    ...all(document,'p,span,div,[aria-label]').filter(e=>name(e).length<=120 &&
        freeDaily.test(name(e))).slice(0,20)];
for(const anchor of starts){
    for(let e=anchor.parentElement,i=0;e && e!==document.body && i<12;e=e.parentElement,i++){
        if(e.matches('header,main,nav,footer') || e.querySelector('header,main,nav,footer')) break;
        const popupTimer=/\bunlocks? in(?=\b|\d)/i.test(text(e).slice(0,2400));
        if (!all(e,actionSelector).some(modalCollect) && !/\bclaimed\b/i.test(text(e).slice(0,2400)) &&
            !popupTimer) continue;
        let floating=!!e.closest(popupSel);
        for(let a=e,k=0;!floating && a && a!==document.body && k<9;a=a.parentElement,k++){
            if(a.matches('header,main,nav,footer')) break;
            const style=getComputedStyle(a);
            if(style.position==='fixed' || !a.closest('main') && style.position==='absolute' && Number(style.zIndex)>0) floating=true;
        }
        if(floating && !purchaseOffer(e) && !commercial.test(text(e)) && (panelCopy(e) ||
            dailyHeadings(e).length && (hasToday(e) || dailyArt(e) ||
                popupTimer && (freeDaily.test(text(e)) || /\bday\s+\d{1,2}\b/i.test(text(e))) ||
                all(e,actionSelector).filter(modalCollect).length===1))){
            custom.push(e);break;
        }
    }
}
// Portaled overlays may lose all class/ARIA markers. Require a floating layer
// plus an explicit action and evidence of what the layer actually contains.
for(const button of all(document,clicks).filter(e=>purchaseAction.test(name(e))).slice(0,24)){
    for(let e=button.parentElement,i=0;e && e!==document.body && i<9;e=e.parentElement,i++){
        if(e.matches('header,main,nav,footer') || e.querySelector('header,main,nav,footer')) break;
        const style=getComputedStyle(e);
        if((style.position==='fixed' || style.position==='absolute' && Number(style.zIndex)>0) &&
           (promo.test(promoCopy(e)) || purchaseOffer(e))){
            custom.push(e);
            modalShapes.add(e);
            break;
        }
    }
}
// Flash Sale can use artwork for its heading and bare prices for the CTAs.
const flashSale=e=>/\bflash[\s_-]*sale\b/i.test(promoCopy(e)) ||
    all(e,'[class*="flash-sale" i],[data-tid*="flash-sale" i],[data-testid*="flash-sale" i],img[src]')
        .slice(0,24).some(n=>/flash[\s_-]*sale/i.test(
            [n.className,n.getAttribute('data-tid'),n.getAttribute('data-testid'),n.getAttribute('src')].join(' ')));
const flashMarker='[class*="flash-sale" i],[data-tid*="flash-sale" i],[data-testid*="flash-sale" i]';
const markedFlash=e=>flashSale(e) || e.matches(flashMarker);
const priceControl=e=>/^\$\s*\d{1,4}(?:[.,]\d{2})?$/.test(name(e));
const flashCloseMarker='.close,.close-btn,.close-icon,[class*="close-button" i],'+
    '[data-testid$="-close"],[data-tid$="-close"]';
const closeGlyph=/^[×✕✖x⨯]$/i;
const closeLabel=/^(?:close|dismiss)(?: (?:dialog|modal|popup|offer|promotion|notifications?|announcement|flash sale))?$/i;
// BigBux is an ad for a box that costs Entries, not the free Login Reward.
// Trust its known marker or corroborating product copy plus a priced Unbox CTA.
const boxPromoMarker='#BigBuxPromo,[data-testid="bigbux-promo"],[data-tid="bigbux-promo"]';
const boxCloseMarker='button[name="close" i],button.close,[data-action="dismiss"],[data-action="close"]';
const unboxPrice=/^unbox from\s*(?:[\p{Sc}E]\s*|(?:entries|sweeps coins?)\s*)?\d[\d,.]*(?:\s*(?:entries|sc))?[!.]?$/iu;
const boxPurchase=e=>actionLabels(e).some(t=>unboxPrice.test(t)) ||
    /bigbux[_-]promo|LazyOModalBigBuxInfo/i.test([e.getAttribute('aria-action-name'),e.getAttribute('aria-action-value')].join(' '));
const mysteryOffer=e=>{
    const copy=promoCopy(e);
    return all(e,clicks).some(boxPurchase) &&
        (e.matches(boxPromoMarker) || !!e.closest(boxPromoMarker) ||
            /\b(?:mystery|bigbux|funrize) boxes?\b/i.test(copy) &&
            (/\bunbox (?:real )?prizes?\b/i.test(copy) || /\b(?:a )?prize in every box\b/i.test(copy)));
};
for(const button of all(document,clicks).filter(boxPurchase).slice(0,12)){
    for(let e=button.parentElement,i=0;e && e!==document.body && i<9;e=e.parentElement,i++){
        if(e.matches('main,header,nav,footer,form') || e.querySelector('main,header,nav,footer,form')) break;
        if(!mysteryOffer(e) || !all(e,clicks+','+boxCloseMarker).some(n=>
            !boxPurchase(n) && (n.matches(boxCloseMarker) || closeGlyph.test(name(n)) || closeLabel.test(name(n))))) continue;
        const style=getComputedStyle(e);
        if(e.matches(popupSel) || e.closest(boxPromoMarker) || style.position==='fixed' ||
            style.position==='absolute' && Number(style.zIndex)>0){
            custom.push(e);break;
        }
    }
}
const flashPanel=e=>{
    const prices=all(e,clicks).filter(priceControl).length;
    return prices>=2 && (markedFlash(e) || prices>=3 &&
        /\bfinish(?:es)? in\s*\d/i.test(text(e)));
};
for(const button of all(document,clicks).filter(priceControl).slice(0,30)){
    for(let e=button.parentElement,i=0;e && e!==document.body && i<11;e=e.parentElement,i++){
        if(e.matches('header,main,nav,footer') || e.querySelector('header,main,nav,footer')) break;
        if(!flashPanel(e)) continue;
        if(e.matches(popupSel)) break; // Use the standard dialog and its scoped close control.
        let floating=false;
        for(let a=e,k=0;a && a!==document.body && k<9;a=a.parentElement,k++){
            if(a.matches('header,main,nav,footer')) break;
            const style=getComputedStyle(a);
            if(style.position==='fixed' || style.position==='absolute' && Number(style.zIndex)>0){
                floating=true;break;
            }
        }
        if(floating && !e.closest(popupSel) && all(e,clicks+','+flashCloseMarker).some(n=>
            n.matches(flashCloseMarker) || closeGlyph.test(name(n)) || closeLabel.test(name(n)))){
            custom.push(e);break;
        }
    }
}
const surfaces=[...new Set([...all(document,popupSel),...custom])].slice(0,50);
const sentry='input[autocomplete="one-time-code"],input[autocomplete^="cc-" i],'+
    'input[type="file"],iframe[title*="captcha" i],iframe[title*="challenge" i],iframe[title*="payment" i],'+
    'iframe[src*="challenges.cloudflare.com" i],#challenge-form';
const restricted=/\b(?:access denied|you have been blocked|verify (?:that )?you are human|captcha|security (?:check|verification)|(?:age|identity|location|account|phone|email) verification|verify (?:your )?(?:identity|account|age|location|email|phone)|verification (?:code|required)|confirm (?:your )?(?:age|identity|location)|(?:allow|enable) (?:location access|location services|geolocation)|responsible (?:gaming|play)|self.exclusion|reality check|updated terms|session (?:has )?expired|order summary|payment (?:method|details)|billing address|confirm (?:your )?(?:purchase|redemption)|checkout)\b/i;
const passive=['wallet','page','modal','streak','evidence'].includes(req);
const safetyShown = e => passive ? rendered(e) : visible(e);
const safetyPanels = passive ? [...new Set([...surfaces,...query(document,popupSel).filter(rendered)])].slice(0,50) : surfaces;
if (query(document,sentry).some(safetyShown) ||
    /^(?:just a moment|attention required|access denied|request blocked|security verification)/i.test(document.title) ||
    all(document,'h1,h2,[role="alert"]').slice(0,50).some(e=>restricted.test(text(e).slice(0,350))) ||
    safetyPanels.some(e=>restricted.test((name(e)+' '+text(e)).slice(0,2300))) ||
    passive && (query(document,'[data-testid*="checkout" i]:not(button,a,[role="button"]),[data-testid*="verification" i],input[name="cardNumber" i]').some(rendered) ||
        /^\s*(?:please verify|checking your browser|performing security verification|sorry, you have been blocked|you are unable to access)\b/i.test(text(document.body).slice(0,230)))) return {state:'protected'};
// Screenshot eligibility does not depend on how the reward control was classified.
if(req==='evidence') return {state:'safe'};
if(loginRoute || query(document,'input[type="password"]').some(safetyShown) ||
    req!=='wallet' && all(document,'header button,header a,[role="banner"] button,.top-fixed button').some(e=>
        /^(?:log ?in|sign in)$/i.test(name(e)))) return {state:'login'};
// Read the weekly streak cards independently of the claim/promotion classifier.
// The title can be artwork and a locked week does not have a "Today" marker.
if(req==='streak'){
    const dayRx=/^day\s*([1-7])$/i;
    const tagRx=/^log\s*in daily\b.{0,65}\b(?:guaranteed free rewards?|free daily rewards?)\b/i;
    const unlockRx=/^unlocks?\s+in\s*:?\s*/i;
    const clockRx=/^(?:\d{1,2}\s*:\s*[0-5]?\d\s*:\s*[0-5]?\d|\d{1,2}\s*h(?:ours?)?\s*[0-5]?\d\s*m(?:in(?:ute)?s?)?\s*[0-5]?\d\s*s(?:ec(?:ond)?s?)?)$/i;
    const copy=e=>[text(e),clean(e.getAttribute('aria-label'))];
    const leaves=(root,rx)=>query(root,'span,div,p,small,strong,b,em,output,time,label,[aria-label]')
        .filter(e=>visible(e) && copy(e).some(t=>t.length<=120 && rx.test(t)));
    const shown=e=>{
        const b=e.getBoundingClientRect();
        if(!b.width || !b.height) return false;
        const top=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);
        if(!top) return false;
        if(e.contains(top)) return true;
        // Decorative labels and digit spans can be pointer-transparent even
        // while their tile is visibly on top. Only accept the local painted
        // owner, never a covering sibling or an outer overlay.
        if(getComputedStyle(e).pointerEvents!=='none') return false;
        let owner=e.parentElement;
        for(let i=0;owner && i<4 && !owner.matches('body,main,header,nav,footer,'+popupSel);i++,owner=owner.parentElement){
            if(getComputedStyle(owner).pointerEvents==='none') continue;
            return top===owner;
        }
        return top===owner && owner?.matches(popupSel);

    };
    const hits=[];
    for(const tag of leaves(document,tagRx).filter(e=>text(e).length<=120 && shown(e)).slice(0,16)){
        for(let panel=tag.parentElement,depth=0;panel && panel!==document.body && depth<12;panel=panel.parentElement,depth++){
            if(panel.matches('main,header,nav,footer') || panel.querySelector('main,header,nav,footer')) break;
            const back=all(panel,'button,a,[role="button"],span,div')
                .some(e=>copy(e).some(t=>backToGame.test(t)) && shown(e));
            if(!back) continue;
            // A visible active collect control outweighs a future tile's clock.
            if(all(panel,'button,a,[role="button"]').some(e=>
                !e.closest(':disabled,[aria-disabled="true"],.disabled') &&
                (modalCollect(e) || openLabel.test(name(e)) || /^claim$/i.test(name(e))))) break;
            const days=new Map();
            for(const node of leaves(panel,dayRx).filter(shown)){
                const day=Number(copy(node).map(t=>dayRx.exec(t)).find(Boolean)?.[1]);
                if(!days.has(day)) days.set(day,[]);
                days.get(day).push(node);
            }
            if(days.size<3) break;
            const priorClaimed=day=>{
                for(const node of days.get(day)||[]){
                    for(let e=node.parentElement,i=0;e && e!==panel && i<6;e=e.parentElement,i++){
                        if([...days].some(([n,labels])=>n!==day && labels.some(label=>e.contains(label)))) break;
                        if(leaves(e,/^claimed[!.]?$/i).some(shown)) return true;
                    }
                }
                return false;
            };
            const tileTimers=[];
            for(const [day,nodes] of days){
                if(days.has(day-1) && !priorClaimed(day-1)) continue;
                if(day>1 && !days.has(day-1)) continue;
                for(const node of nodes){
                    for(let tile=node.parentElement,i=0;tile && tile!==panel && i<7;tile=tile.parentElement,i++){
                        if([...days].some(([n,labels])=>n!==day && labels.some(label=>tile.contains(label)))) break;
                        const clocks=new Set();
                        for(const label of leaves(tile,unlockRx).filter(shown)){
                            for(let line=label,j=0;line && tile.contains(line) && j<5;line=line.parentElement,j++){
                                // Read a full timer, including when digits and units are separate spans.
                                const parts=[...line.childNodes].map(n=>n.nodeType===3?n.textContent:
                                    visible(n)?text(n):'').filter(Boolean);
                                const chunks=[...copy(line),clean(parts.join(' ')),clean(parts.join(''))];
                                if(line===label.parentElement){
                                    const after=[];
                                    for(let n=label.nextElementSibling;n && after.length<9;n=n.nextElementSibling){
                                        if(!visible(n)) continue;
                                        const t=text(n);
                                        if(unlockRx.test(t)) break;
                                        if(t) after.push(t);
                                    }
                                    for(let k=1;k<=after.length;k++){
                                        chunks.push('Unlocks in '+after.slice(0,k).join(''));
                                    }
                                }
                                for(const chunk of chunks){
                                    if(!unlockRx.test(chunk)) continue;
                                    const value=chunk.replace(unlockRx,'').replace(/\s+/g,'');
                                    if(clockRx.test(value)) clocks.add(value);
                                }
                                if(clocks.size) break;
                            }
                        }
                        if(clocks.size){
                            for(const value of clocks) tileTimers.push({day,text:value,rank:20});
                            break;
                        }
                    }
                }
            }
            hits.push(...tileTimers);
            break;
        }
    }
    // The post-reward view can share its shell with a sales footer. Read
    // the reward countdown, not timers or actions in the sales footer.
    if(!hits.length){
        const tomorrow=/^to claim tomorrow['’]s (?:secret )?(?:daily )?reward[.!]?$/i;
        const comeBack=/^come back in\s*:?\s*/i;
        const values=new Set();
        const titleRx=/^your (?:daily )?reward[!.]?$/i;
        const scanSel='span,div,p,small,strong,output,time,label,h1,h2,h3,h4,[role="heading"],[aria-label]';
        const matching=(root,rx)=>all(root,scanSel).filter(n=>copy(n).some(t=>t.length<=120 && rx.test(t)) && shown(n));
        for(const footer of matching(document,tomorrow).slice(0,20)){
            for(let e=footer.parentElement,i=0;e && e!==document.body && i<9;e=e.parentElement,i++){
                if(e.matches('main,header,nav,footer') || e.querySelector('main,header,nav')) break;
                const heads=matching(e,titleRx);
                if(!heads.length) continue;
                // The daily claim flow still takes precedence if actionable.
                if(all(e,actionSelector).some(n=>shown(n) &&
                    !n.closest(':disabled,[aria-disabled="true"],.disabled') &&
                    (modalCollect(n) || openLabel.test(name(n))))) break;
                for(const tick of matching(e,comeBack).slice(0,25)){
                    if(tick.closest('button,a,[role="button"]') ||
                        !(tick.compareDocumentPosition(footer)&Node.DOCUMENT_POSITION_FOLLOWING) && !tick.contains(footer)) continue;
                    const variants=copy(tick);
                    let tail='';
                    for(let sib=tick.nextElementSibling,k=0;sib && k<8;sib=sib.nextElementSibling,k++){
                        if(sib.contains(footer) || !shown(sib) || comeBack.test(text(sib))) break;
                        tail+=text(sib);
                        variants.push(text(tick)+' '+tail);
                    }
                    for(const variant of variants){
                        const raw=variant.replace(comeBack,'').replace(/\s*to claim tomorrow['’]s (?:secret )?(?:daily )?reward[.!]?$/i,'').replace(/\s+/g,'');
                        if(comeBack.test(variant) && clockRx.test(raw)) values.add(raw);
                    }
                }
                break;
            }
        }
        if(values.size) return {state:'locked',source:'tomorrow',timers:[...values].map(text=>({rank:20,text}))};
    }
    const days=new Set(hits.map(x=>x.day));
    return days.size===1 ? {state:'locked',timers:hits} : {state:'missing'};
}
const samples=e=>{
    const b=e.getBoundingClientRect(), x=Math.max(b.left,0), y=Math.max(b.top,0);
    const w=Math.min(b.right,innerWidth)-x, h=Math.min(b.bottom,innerHeight)-y;
    return w>0 && h>0?[[.5,.5],[.2,.2],[.8,.2],[.2,.8],[.8,.8]].map(([a,b])=>[x+a*w,y+b*h]):[];
};
const hit=e=>{
    const pt=samples(e)[0];
    return !!pt && e.contains(document.elementFromPoint(...pt));
};
const enabled=e=>!e.closest(':disabled,[aria-disabled="true"],[aria-busy="true"],.disabled');
const dailySelector='.daily-login-prize,.card-dailyLogin,[data-tid="daily-login-reward"],'+
    '[data-testid="daily-login-reward"],[data-testid="daily-login-card"],[data-testid="daily-login-modal"],'+
    '[data-testid="daily-reward"],[class*="daily-login-modal" i]';
const dailyImage=e=>all(e,'img').slice(0,16).some(img=>/daily[-_]?login/i.test((img.alt||'')+' '+(img.getAttribute('src')||'')));
const heading=e=>all(e,'h1,h2,h3,h4,[role="heading"],.title').slice(0,20).some(h=>title.test(text(h)));
const foreignPromo=/\b(?:scratch mania|adventure map|invite friends|spin (?:&|and) win|funrize races|bingo lotto)\b/i;
const isDaily=e=>!foreignPromo.test(text(e).slice(0,1300)) && !commercial.test(text(e)) && !purchaseOffer(e) && !mysteryOffer(e) &&
    (e.matches(dailySelector) || title.test(clean(e.getAttribute('aria-label'))) || heading(e) ||
     dailyHeadings(e).length>0 || dailyImage(e) || panelCopy(e));
const promoHeading=e=>[clean(e.getAttribute('aria-label')), ...all(e,'h1,h2,h3,h4,[role="heading"],.title')
    .slice(0,12).map(name)].some(t=>promo.test(t));
const safePromo=e=>!unsafePromo.test(promoCopy(e)) && !panelCopy(e) &&
    (promoHeading(e) || purchaseOffer(e) || flashPanel(e) || mysteryOffer(e) ||
        (promo.test(promoCopy(e)) && all(e,clicks).some(b=>purchaseAction.test(name(b)) ||
            /^(?:learn more|find out more|view offer|see offer|join now)[!.]?$/i.test(name(b)))));

const receipt=/^(?:(?:you(?: have|['’]ve)? (?:successfully )?(?:claimed|collected|received)|successfully (?:claimed|collected)) (?:your |the )?daily (?:login )?(?:bonuses?|rewards?|prizes?)|(?:your )?daily (?:login )?(?:bonuses?|rewards?|prizes?)(?: was| were| (?:has|have) been)? (?:successfully )?(?:claimed|collected)(?: successfully)?)[!.]?$/i;
const knownPublicPanel=e=>isDaily(e) || safePromo(e) ||
    all(e,'h1,h2,h3,[role="heading"],[role="status"]').some(h=>receipt.test(text(h))) ||
    /\b(?:cookie (?:consent|preferences|settings)|we use cookies)\b/i.test(promoCopy(e));
const layers=safetyPanels.filter(e=>samples(e).length);
const harmlessOverlay=layers.length>0 && layers.every(knownPublicPanel);
if(req==='wallet'){
    const top='header,[role="banner"],.top-fixed,[data-testid="top-bar"],[class*="site-header" i]';
    const walletScope='.balance-tabs,.balance-tab,.sweeps-stakes,[class*="wallet" i],[data-testid*="balance" i],[data-currency]';
    const walletRoot=top+',.balance-tabs';
    const exactSelector='[data-tid="entries-coins"],[data-testid="entries-coins"]';
    const marker=exactSelector+',[data-currency="sc" i],[data-currency="entries" i],[aria-label],[role="status"],output';
    const entries=/^(?:entries|sweeps(?:takes)?(?: coins?)?|sc)$/i;
    const semantics=/^(?:sweepstakes|sweeps|sc|entries)(?: (?:coins?|entries))? (?:balance|wallet)$/i;
    const amount=/^(?:(?:SC|entries)\s+)?((?:\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{1,2})?)(?:\s+(?:SC|entries))?$/i;
    const forbidden='article,footer,form,'+popupSel+', [class*="promo-card" i],[data-testid*="offer-card" i]';
    const shell='.top-fixed,[data-testid="top-bar"],[class*="site-header" i]';
    // A header in the SPA's main wrapper is valid when it has a dedicated site chrome marker.
    // An arbitrary card's own <header> is not a wallet, even with an identical amount marker.
    const inChrome=e=>!e.closest(forbidden) && (!e.closest('main') || !!e.closest(shell));
    const canShow=e=>visible(e) || (harmlessOverlay && rendered(e));
    const headers=query(document,walletRoot).filter(e=>canShow(e) && inChrome(e));
    const guest=headers.some(root=>query(root,'a,button,[role="button"]').some(e=>rendered(e) &&
        /^(?:log in|login|sign in|sign up)$/i.test(name(e))));
    if(guest) return {state:'no-session'};

    const values=[];
    let saw=false;
    const add=(e,rank)=>{
        let raw=amount.exec(text(e));
        if(!raw){
            // A formatting wrapper may split the number across child spans.
            const joined=[...e.children].filter(canShow).map(text).join('').trim();
            if(joined) raw=amount.exec(joined);
        }
        if(!raw) return;
        const value=Number(raw[1].replace(/,/g,''));
        if(Number.isFinite(value) && value>=0 && value<=100000000) values.push({value,rank});
    };
    const validIcon=i=>canShow(i) && entries.test(clean(i.alt || i.getAttribute('aria-label')));
    const icon=e=>query(e,'img[alt],svg[aria-label]').slice(0,8).some(validIcon);
    const reached=e=>!layers.length || harmlessOverlay || hit(e);

    // The exact rendered marker from the user's header takes precedence.
    // Find it directly, not by walking a capped list of generic header controls.
    for(const e of query(document,exactSelector).slice(0,40)){
        if(!canShow(e) || !inChrome(e) || !reached(e)) continue;
        const area=e.closest(walletRoot);
        const nearby=e.closest('.sweeps-stakes,.balance-tab,.balance-tabs') || e.parentElement;
        if((!area || !headers.includes(area)) && !(nearby && icon(nearby))) continue;
        if(!area && !e.closest('.top-fixed,.balance-tabs,.balance-tab,.sweeps-stakes')) continue;
        saw=true;
        add(e,5);
    }
    for(const root of headers){
        for(const e of query(root,marker).filter(canShow).slice(0,180)){
            const scope=e.closest(walletScope) || e.parentElement;
            if(!scope || !root.contains(scope) || !inChrome(e) || !reached(e)) continue;
            const explicit=entries.test(clean(e.getAttribute('data-currency'))) ||
                semantics.test(clean(e.getAttribute('aria-label')||e.title));
            if(!explicit) continue;
            saw=true;
            add(e,3);
        }
        for(const tab of query(root,'.sweeps-stakes,.balance-tab,[role="tab"],[data-currency]').filter(canShow).slice(0,50)){
            if(!inChrome(tab) || !reached(tab)) continue;
            if(!entries.test(clean(tab.getAttribute('data-currency'))) && !icon(tab)) continue;
            saw=true;
            add(tab,2);
        }
        // If class names change, a visible Entries icon and its adjacent amount
        // still establish currency. Stop before a parent that includes both counters.
        for(const img of query(root,'img[alt],svg[aria-label]').filter(validIcon).slice(0,24)){
            for(let e=img.parentElement,i=0;e && e!==root && i<3;e=e.parentElement,i++){
                if(!inChrome(e) || !reached(e) ||
                   e.querySelectorAll('img[alt],svg[aria-label]').length!==1 ||
                   /\b(?:buy|play|collect|add|get|gold|gc)\b/i.test(text(e))) break;
                const length=values.length;
                add(e,2);
                if(values.length!==length){saw=true;break;}
            }
        }
    }
    if (!values.length && layers.length && !harmlessOverlay) return {state:'overlay'};
    const best=Math.max(...values.map(row=>row.rank));
    const selected=[...new Set(values.filter(row=>row.rank===best).map(row=>row.value))];
    return {state:'ready', saw, conflict:selected.length>1, value:selected.length===1?selected[0]:null};
}
const activeLayer=e=>hit(e) || ((custom.includes(e) || modalShapes.has(e)) && (
    samples(e).some(pt=>e.contains(document.elementFromPoint(...pt))) ||
    all(e,actionSelector).some(b=>hit(b))));
const activeLayers=surfaces.filter(activeLayer);
const onTop=activeLayers.filter(e=>!activeLayers.some(n=>n!==e && e.contains(n)));
let popup=onTop.length===1?onTop[0]:null;
// A portal may put the actionable footer in its own .popup or .modal wrapper.
// Recover the parent daily dialog only if it owns the same action and does not
// introduce another action, a commercial offer, or a separate active overlay.
if(popup && !isDaily(popup) && !safePromo(popup)){
    const inner=all(popup,actionSelector).filter(modalCollect);
    if(inner.length===1){
        const parent=activeLayers.filter(e=>e!==popup && e.contains(popup) && isDaily(e) &&
            !safePromo(e) && all(e,actionSelector).filter(modalCollect).length===1)
            .reduce((best,e)=>!best || best.contains(e)?e:best,null);
        if(parent) popup=parent;
    }
}
const unrecognized=onTop.length>1 || !popup && surfaces.length>0;
const inDailyView=e=>visible(e) || (req==='page' && harmlessOverlay && rendered(e));
const dailyView=(root,selector)=>query(root,selector).filter(inDailyView);
const roots=new Map();
const timerSelector='.promo-timer,.promo.timer,[role="timer"],time,[data-testid*="countdown" i],'+
    '[data-tid*="countdown" i],.date-text,[class*="countdown" i]';
if(req==='modal' && popup && isDaily(popup)) roots.set(popup,8);
if(req==='modal' && popup && !isDaily(popup) && !safePromo(popup)){
    // A nested timer-only footer can be a separate portal in the daily dialog.
    const parent=activeLayers.filter(e=>e!==popup && e.contains(popup) && isDaily(e) &&
        (popupUnlock.test(name(popup)) ||
         all(popup,'span,small,p,div,output,strong,label,time,[aria-label]').some(n=>popupUnlock.test(name(n)))))
        .reduce((best,e)=>!best || best.contains(e)?e:best,null);
    if(parent) roots.set(parent,8);
}
if(['page','open','claim'].includes(req) && path==='/promotions'){
    const inCard=e=>!e.matches('main,header,nav,footer,form') && !e.closest(popupSel) &&
        !e.querySelector('main,header,nav,footer,form') && !foreignPromo.test(text(e)) &&
        !commercial.test(text(e)) && text(e).length<=700;
    const cardEvidence=e=>dailyView(e,clicks).some(b=>baseActionScore(b,'open')>0) ||
        !!e.querySelector(timerSelector) || /\b(?:today.s reward|available daily|available (?:again )?in|next (?:reward )?in|try again in)\b/i.test(text(e)) ||
        dailyState(e);
    const anchors=dailyView(document,'main h1,main h2,main h3,main h4,main [role="heading"],main .title,main span,main p,main div')
        .filter(headingMatches).slice(0,35);
    for(const root of dailyView(document,dailySelector).filter(inCard)) roots.set(root,8);
    for(const h of anchors){
        // Keep heading and timer hints out of unrelated neighboring promo cards.
        for(let e=h.parentElement,i=0;e && e!==document.body && i<8;e=e.parentElement,i++){
            if(!inCard(e)) break;
            if(cardEvidence(e)){if(!roots.has(e)) roots.set(e,5);break;}
        }
        // The first ancestor with a timer may be a header inside the card;
        // continue only as far as a uniquely scoped daily action.
        for(let e=h.parentElement,i=0;e && e!==document.body && i<8;e=e.parentElement,i++){
            if(!inCard(e)) break;
            const actions=dailyView(e,actionSelector).filter(b=>baseActionScore(b,'open')>0 ||
                !enabled(b) && (next.test(name(b)) || next.test(text(b))));
            if(actions.length>1) break;
            if(actions.length===1){if(!roots.has(e)) roots.set(e,5);break;}
        }
    }
}
const clickable=e=>enabled(e) && hit(e) && getComputedStyle(e).pointerEvents!=='none';
const invalidAction=e=>!!e.closest('form,a') || ['reset','submit'].includes(e.getAttribute('type'));
const dailyButtons=new Map();
const cardBoundary='article,section,[role="region"],[data-tid*="card" i],[data-testid*="card" i]';
const outsideReward=e=>foreignPromo.test(text(e)) || commercial.test(text(e)) ||
    /\b(?:purchase (?:necessary|required)|with (?:a |any )?purchase|deposit (?:match|bonus|required)|paid offer|free spins)\b/i.test(text(e));
const scorePage=(b)=>{
    const purpose=baseActionScore(b,'open');
    if(!purpose || invalidAction(b) || b.closest(popupSel)) return 0;
    const boundary=b.closest(cardBoundary);
    if(boundary && outsideReward(boundary)) return 0;
    if(b.matches(dailyButton) && purpose>=4) return 30;
    let scopeRank=0, local=0;
    for(const [root,rank] of roots){
        // Never treat a sibling card's CTA as belonging to a nearby heading.
        if(root.contains(b) && (!boundary || boundary.contains(root)) && !outsideReward(root))
            scopeRank=Math.max(scopeRank,rank);
    }
    for(let e=b.parentElement,i=0;e && i<8 && !e.matches('main,header,nav,footer,body');e=e.parentElement,i++){
        if(outsideReward(e) || e.querySelector('main,header,nav,footer') || text(e).length>700) break;
        const actions=all(e,actionSelector).filter(n=>baseActionScore(n,'open')>0);
        if(actions.length>1) break;
        const copy=text(e);
        const context=dailyHeadings(e).length>0 || dailyArt(e) || e.matches(dailySelector);
        const corroboration=/\b(?:today[’']s reward|available daily|log in daily|Vanish in)\b/i.test(copy) ||
            all(e,timerSelector).some(t=>expiry.test(text(t)) || next.test(text(t)));
        if(context || corroboration) local=Math.max(local, (context?5:0)+(corroboration?3:0));
        if(e===boundary) break;
    }
    // Generic Claim/Collect needs nearby evidence. Changed IDs or purpose
    // labels can corroborate that evidence but never override unsafe copy.
    if(!scopeRank && local<5 && !(dailyId(b) && purpose>=4) && !(purpose===6 && local>=3)) return 0;
    if(purpose===2 && !dailyId(b) && local<8) return 0;
    return purpose+Math.max(scopeRank,local)+(dailyId(b)?5:0);
};
const identified=['page','open','claim'].includes(req) && path==='/promotions' ?
    dailyView(document,dailyButton).filter(b=>b.closest('main') && !b.closest(popupSel) && !invalidAction(b)) : [];
if(['page','open','claim'].includes(req) && path==='/promotions'){
    for(const b of dailyView(document,'main button,main [role="button"]')){
        const score=scorePage(b);
        if(score) dailyButtons.set(b,score);
    }
}
const options=[...dailyButtons].filter(([b])=>enabled(b) && getComputedStyle(b).pointerEvents!=='none');
const bestOpen=Math.max(...options.map(([,r])=>r));
const choices=options.filter(([,rank])=>rank===bestOpen);
const lockedControls=new Set(identified.filter(b=>!enabled(b) && (next.test(name(b)) || next.test(text(b)))));
for(const root of roots.keys()){
    for(const b of dailyView(root,actionSelector)){
        if(!enabled(b) && (next.test(name(b)) || next.test(text(b)))) lockedControls.add(b);
    }
}
if(req==='open'){
    if(popup || unrecognized || path!=='/promotions') return {state:'overlay'};
    if(choices.length===1){
        const [element]=choices[0];
        return {state:clickable(element)?'open':samples(element).length?'occluded':'scroll',element,candidates:options.length,confidence:bestOpen};
    }
    if(choices.length>1) return {state:'ambiguous',candidates:options.length};
    // The original layout opened the modal by clicking the named card itself.
    // Accept that path only on a uniquely identified daily card, and never use
    // it around a disabled button or when the card contains a separate action.
    const legacy=[...roots.keys()].filter(e=>e.matches('.daily-login-prize') &&
        !e.closest('form,a') && isDaily(e) && (heading(e) || dailyHeadings(e).length>0) &&
        !e.querySelector(clicks+',a,input') && enabled(e) &&
        (/^button$/i.test(e.getAttribute('role') || '') || getComputedStyle(e).cursor==='pointer'));
    if(legacy.length===1){
        const [element]=legacy;
        return {state:clickable(element)?'open':samples(element).length?'occluded':'scroll',element};
    }
    const locked=[...roots.keys()].some(e=>dailyState(e) || next.test(text(e)) ||
        dailyView(e,timerSelector+',button').some(n=>next.test(text(n)) || [...n.children].some(c=>next.test(text(c)))));
    return {state:locked?'locked':roots.size?'pending':'idle'};
}
if(req==='claim'){
    if(!rewardPage || unrecognized) return {state:'overlay'};
    // Verifiable feedback is an explicit daily receipt, not “Claimed” on an older tile.
    const notices='[role="status"],[role="alert"],[data-testid*="toast" i],[class*="toast" i],'+
        'h1,h2,h3,[role="heading"]';
    const claims=[];
    const notProof=/\b(?:not (?:claimed|collected)|could not|failed|try again|purchase|already (?:claimed|collected))\b/i;
    for(const el of all(document,notices+(popup?','+popupSel:'')).slice(0,80)){
        if(!hit(el)) continue;
        const copy=text(el);
        if(copy.length>700 || notProof.test(copy) || foreignPromo.test(copy)) continue;
        const pieces=[copy,...all(el,'p,span,strong,small,[role="status"]').slice(0,24).map(text)];
        for(const piece of pieces){
            const t=piece.replace(/^(?:congratulations|success)[!,.:]?\s+/i,'');
            if(receipt.test(t)) claims.push(t);
            else if(popup && isDaily(popup) && popup.contains(el) && !all(popup,actionSelector).some(b=>modalCollect(b) && enabled(b)) &&
                    /^(?:(?:your )?reward (?:was |has been )?(?:successfully )?(?:claimed|collected) successfully|you (?:have )?(?:successfully )?(?:claimed|collected) your reward)[!.]?$/i.test(t)){
                claims.push('daily:'+t.toLowerCase().replace(/[.!]+$/,''));
            }
        }
    }
    const receipts=[...new Set(claims)].slice(0,12);
    const pageClaimed=!popup && [...roots.keys()].some(e=>dailyState(e)) &&
        ![...dailyButtons.keys()].some(enabled);
    if(!popup || !isDaily(popup)) return {state:popup?'overlay':pageClaimed?'claimed':'idle',receipts};
    const terminal=/^(?:claimed|collected|received|already (?:claimed|collected|received))[.!]?$/i;
    let todayClaimed=false;
    for(const label of all(popup,'span,p,div,[aria-label]').filter(e=>
            todayLabel.test(text(e)) || todayLabel.test(clean(e.getAttribute('aria-label')))).slice(0,20)){
        for(let tile=label,i=0;tile && tile!==popup && i<4;tile=tile.parentElement,i++){
            const block=text(tile);
            // Stops before the reward track where earlier Day N tiles show "Claimed".
            if(block.length>140 || /\bday\s+\d{1,2}\b/i.test(block.replace(/today\s+day\s+\d{1,2}/ig,'')) || tile.querySelector('button')) break;
            const status=all(tile,'span,p,div,small,[role="status"],[aria-label]').some(e=>
                terminal.test(text(e)) || terminal.test(clean(e.getAttribute('aria-label'))));
            if(status || /^(?:today[ :—-]*)?(?:already )?(?:claimed|collected|received)[.!]?$/i.test(block)){
                todayClaimed=true;
                break;
            }
        }
    }
    const buttons=all(popup,actionSelector).filter(b=>modalCollect(b) && !invalidAction(b));
    const active=buttons.filter(b=>enabled(b) && getComputedStyle(b).pointerEvents!=='none')
        .map(element=>({element,rank:baseActionScore(element,'collect')+(dailyId(element)?3:0)}));
    const best=Math.max(...active.map(r=>r.rank));
    const winners=active.filter(r=>r.rank===best);
    const candidate=winners.length===1?winners[0].element:null;
    const control=candidate && (clickable(candidate)?'collect':!samples(candidate).length?'collect-scroll':'pending');
    const state=(todayClaimed || !active.length && dailyState(popup))?'claimed':
        candidate?control:winners.length?'ambiguous':'pending';
    return {state,receipts,candidates:buttons.length,confidence:candidate?best:null,element:['collect','collect-scroll'].includes(state)?candidate:null};
}
if(req==='popup'){
    if(unrecognized) return {state:'overlay'};
    if(!popup) return {state:'clear'};
    if(isDaily(popup)) return {state:'daily'};
    if(!safePromo(popup))
        return {state:'overlay'};
    // Artwork-only close icons can be wrapped by a span/div in Flash Sale.
    // Accept a small, hit-tested close marker only inside that recognized panel.
    const flashClose=flashPanel(popup)?','+flashCloseMarker:'';
    const iconClose=','+boxCloseMarker;
    const closers=all(popup,clicks+',.modal-close,.popup-close,[data-testid="close-button"],[data-tid="close-button"],[data-dismiss="modal"],[data-bs-dismiss="modal"]'+flashClose+iconClose)
        .filter(e=>enabled(e) && hit(e) && !boxPurchase(e) && !e.closest('form,a') &&
            !['submit','reset'].includes(e.getAttribute('type'))).map(element=>{
            const t=name(element);
            const explicit=closeLabel.test(t);
            const cross=closeGlyph.test(t);
            const marker=!t && element.matches('.modal-close,.popup-close,[data-testid="close-button"],[data-tid="close-button"],[data-dismiss="modal"],[data-bs-dismiss="modal"]');
            const box=element.getBoundingClientRect();
            const flashIcon=!t && flashClose && box.width<=64 && box.height<=64 &&
                element.matches(flashClose.slice(1));
            const scopedIcon=!t && box.width<=64 && box.height<=64 && element.matches(boxCloseMarker);
            return {element,rank:explicit?5:cross?4:marker||flashIcon||scopedIcon?3:/^(?:no,? thanks|not now|maybe later)$/i.test(t)?1:0};
        }).filter(row=>row.rank);
    const best=Math.max(...closers.map(row=>row.rank));
    const top=closers.filter(row=>row.rank===best &&
        !closers.some(other=>other!==row && other.rank===best && other.element.contains(row.element)));
    return {state:'promotion',element:top.length===1?top[0].element:null};
}
if(req==='modal' && (unrecognized || popup && !roots.size)) return {state:'overlay'};
if(req!=='modal' && (unrecognized || popup && !isDaily(popup)) && !harmlessOverlay)
    return {state:'overlay'};
const timers=[];
for(const [root,rank] of roots){
    const localKind=value=>expiry.test(value)?'expiry':
        next.test(value) || req==='modal' && popupUnlock.test(value)?'unlock':null;
    if(req==='modal'){
        // The Daily Rewards grid can render “Unlocks in:” and H/M/S as
        // siblings, or split every unit into a separate styled node.
        const selector='span,small,p,div,output,strong,label,button,time,[role="timer"],[aria-label]';
        const pieces=e=>clean([...e.childNodes].map(n=>
            n.nodeType===3?n.textContent:inDailyView(n)?text(n):'').join(' '));
        const unlockText=e=>[text(e),name(e),pieces(e)];
        const remainingTime=/^(?:\d{1,2}\s*:\s*\d{1,2}(?:\s*:\s*\d{1,2})?|(?:\d{1,2}\s*[a-z]+\s*){1,4})$/i;
        const found=new Set();
        for(const label of dailyView(root,selector).filter(e=>unlockText(e).some(t=>popupUnlock.test(t))).slice(0,100)){
            for(let e=label,depth=0;e && (root===e || root.contains(e)) && depth<4;e=e.parentElement,depth++){
                const group=text(e);
                if(group.length>125 || foreignPromo.test(group) || commercial.test(group) ||
                   /\b(?:ends in|expires? in|finish(?:es)? in|vanish(?:es)? in|countdown sale)\b/i.test(group)) break;
                const full=unlockText(e).filter(t=>popupUnlock.test(t) &&
                    remainingTime.test(t.replace(popupUnlock,'').replace(/^\s*:\s*/, '').trim()));
                if(!full.length && e===label.parentElement){
                    // Handle a standalone label next to a timer or several digit groups.
                    const tail=[...e.children].slice([...e.children].indexOf(label)+1).filter(inDailyView);
                    const timeNodes=tail.filter(n=>text(n)).map(n=>text(n));
                    const separated=tail.filter(n=>text(n)).map(pieces);
                    for(const value of [timeNodes.join(' '),separated.join(' ')]){
                        if(remainingTime.test(value)) full.push('Unlocks in '+value);
                    }
                }
                if(full.length){
                    for(const value of full) found.add(value);
                    break;
                }
            }
        }
        for(const value of found) timers.push({text:value,rank:rank+10,kind:'unlock',popupUnlock:true});
    }
    const isVanish=value=>/^vanish(?:es)? in(?=\b|\d)/i.test(value);
    for(const e of dailyView(root,timerSelector).slice(0,60)){
        const t=text(e);
        if(!t || t.length>92) continue;
        const parent=e.parentElement;
        const nearest=e.closest('.promo-timer,.promo.timer') || e.closest('[role="timer"],[class*="countdown" i]') || parent;
        const scoped=root.contains(nearest)?nearest:e;
        const separated=clean([...scoped.childNodes]
            .map(n=>n.nodeType===3?n.textContent:inDailyView(n)?text(n):'').join(' '));
        const label=localKind(t) || localKind(text(scoped)) || localKind(separated) ||
            [...scoped.children].map(text).map(localKind).find(Boolean);
        const whole=text(scoped);
        const rollover=label==="expiry" && [t,whole,separated,...[...scoped.children].map(text)].some(isVanish);
        if(!label && (!e.matches('[role="timer"],time') || /\b(?:ends|starts?) in\b/i.test(whole))) continue;
        const kind=label || 'unlock';
        const strength=e.matches('.date-text')?6:localKind(t)?4:2;
        const variants=[t,clean([...e.children].map(text).join(' '))];
        if(localKind(whole)) variants.push(whole);
        if(localKind(separated)) variants.push(separated);
        for(const raw of new Set(variants)){
            if(raw && raw.length<=92) timers.push({text:raw,rank:rank+strength,kind,rollover});
        }
    }
    for(const e of dailyView(root,'div,span,p,output,button').slice(0,160)){
        const t=text(e), kind=localKind(t);
        if(kind && t.length<=92) timers.push({text:t,rank,kind,rollover:isVanish(t)});
    }
}
return {state:'ready',timers,card: req!=='page' ? null :
    choices.length===1 && !lockedControls.size ? 'open' :
    !options.length && lockedControls.size===1 ? 'locked' : null};
"""


def normalize_funrize_timer(value, *, kind="unlock"):
    """Parse only a complete, positive daily timer, never arbitrary body copy."""
    if not isinstance(value, str):
        return None
    value = re.sub(r"^(?:(?:next (?:login )?(?:reward )?in|available (?:again )?in|try again in|come back in|"
                   r"(?:(?:next (?:daily )?(?:reward|bonus) )?unlocks?|unlocking) in)\s*:?)\s*",
                   "", " ".join(value.split()), flags=re.I)
    if kind == "expiry":
        value = re.sub(r"^(?:vanish(?:es)? in|expires? in|claim within)\s*:?\s*", "", value, flags=re.I)
    clock = re.fullmatch(r"(\d{1,2})\s*:\s*(\d{1,2})(?:\s*:\s*(\d{1,2}))?", value)
    if clock:
        days, hours, minutes, seconds = 0, *(int(n or 0) for n in clock.groups())
    else:
        tokens = re.fullmatch(r"(?:(\d{1,2})\s*d(?:ays?)?\s*)?(?:(\d{1,2})\s*h(?:ours?)?\s*)?"
                              r"(?:(\d{1,2})\s*m(?:in(?:ute)?s?)?\s*)?(?:(\d{1,2})\s*s(?:ec(?:ond)?s?)?)?",
                              value, re.I)
        if not tokens:
            return None
        days, hours, minutes, seconds = (int(n or 0) for n in tokens.groups())
    total_hours = days * 24 + hours
    if minutes >= 60 or seconds >= 60 or total_hours > 48 or not (total_hours or minutes or seconds):
        return None
    return f"{total_hours:02d}:{minutes:02d}:{seconds:02d}"


def pick_funrize_timer(rows, *, kind="unlock"):
    if not isinstance(rows, list):
        return None
    values = [(row["rank"], value) for row in rows[:140] if isinstance(row, dict)
              and row.get("kind", "unlock") == kind and type(row.get("rank")) is int
              and (value := normalize_funrize_timer(row.get("text"), kind=kind))]
    if not values:
        return None
    top = max(rank for rank, _ in values)
    best = {value for rank, value in values if rank == top}
    return best.pop() if len(best) == 1 else None


def pick_funrize_vanish_timer(rows):
    """Expose the daily Vanish in badge as a rollover without treating it as claim proof."""
    if not isinstance(rows, list):
        return None
    return pick_funrize_timer([
        row for row in rows[:140] if isinstance(row, dict) and
        (row.get("rollover") is True or isinstance(row.get("text"), str) and
         re.match(r"^vanish(?:es)? in(?=\b|\d)", " ".join(row["text"].split()), re.I))
    ], kind="expiry")
