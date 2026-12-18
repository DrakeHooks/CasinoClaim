"""Inspect only Cashoomo's own daily reward surfaces. Returns read-only evidence."""

from cashoomo_countdown import DAILY_COUNTDOWN_JS

DAILY_REWARD_VIEW = r"""
const blocked={state:'blocked'};
const path=location.pathname.replace(/^\/(?:en|es)(?:-[a-z]{2})?(?=\/|$)/i,'').replace(/\/+$/,'')||'/';
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
   !['cashoomo.com','www.cashoomo.com'].includes(location.hostname) ||
   !['/','/main','/login','/sign-in'].includes(path)) return blocked;
const q=(root,s)=>[...root.querySelectorAll(s)];
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const text=e=>clean(e?.innerText);
const shown=e=>e && e.getClientRects().length && !e.closest('[hidden],[inert],[aria-hidden="true"]') &&
    getComputedStyle(e).visibility==='visible' && e.checkVisibility?.({checkOpacity:true})!==false;
const safe=e=>shown(e) && !e.closest('[disabled],[aria-disabled="true"],[aria-busy="true"],form,a') &&
    getComputedStyle(e).pointerEvents!=='none' && !e.disabled &&
    !e.closest('[data-disabled="true"],fieldset:disabled,.is-disabled');
const hit=e=>{
    const b=e.getBoundingClientRect();
    return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
};
const reward=/^(?:(?:daily|daily login) (?:reward|bonus)|(?:bono|recompensa) diari[oa])(?:[!:])?$/i;
const claim=/^(?:(?:claim|collect)(?: (?:your |the )?(?:daily )?(?:reward|bonus))?|(?:reclama(?:r)?|recoge(?:r)?)(?: (?:tu |el |la )?(?:bono|recompensa)(?: diari[oa])?)?)[.!]?$/i;
const unavailable=/^(?:already (?:claimed|collected)|(?:claimed|collected) today|(?:daily (?:bonus|reward) )?(?:already )?(?:claimed|collected)|come back tomorrow|(?:ya )?(?:reclamad[oa]|recogid[oa])(?: hoy)?|vuelve mañana)[.!]?$/i;
const receipt=/^(?:(?:you(?: have|['’]ve)? |successfully )?(?:claimed|collected) (?:your |the )?daily (?:bonus|reward)|(?:your )?daily (?:bonus|reward)(?: has been| was)? (?:claimed|collected)(?: successfully)?|(?:bono|recompensa) diari[oa] reclam(o|ad[oa])(?: con éxito)?)[.!]?$/i;
const paid=/\b(?:boost(?:ed)? rewards?|boost your|x\s*3 boost|make (?:a |any )?purchase|buy coins|shop now|purchase to|claim (?:pack|deal|offer)|free spins|play now|lucky wheel|daily quest|enchanted vault|christmas countdown)\b/i;
const sensitive=/\b(?:verify (?:your|that you)|security verification|captcha|access denied|identity verification|(?:place|confirm) (?:a |your )?(?:bet|wager|purchase)|checkout|payment details|complete purchase|card number|responsible gaming|reality check|session (?:has )?expired|confirm your age|accept the updated terms|identity check)\b/i;
const dialog='dialog[open],[role="dialog"],[aria-modal="true"],.modal-daily-bonus,.modal-daily-bonus-claim';
const panels=q(document,dialog).filter(shown);
if(q(document,'#challenge-form,input[autocomplete="one-time-code"],input[autocomplete^="cc-"],iframe[title*="captcha" i],iframe[src*="challenges.cloudflare.com" i]').some(shown) ||
   /^(?:just a moment|access denied|security verification)/i.test(document.title) ||
   panels.some(e=>sensitive.test(text(e)))) return blocked;
if(path==='/login'||path==='/sign-in'||q(document,'input[type=password]').some(shown)) return {state:'login'};
const receipts=[...new Set(q(document,'[role="status"],[role="alert"],[class*="toast" i],h1,h2,h3')
    .filter(shown).map(text).filter(t=>receipt.test(t)))].slice(0,8);
const control='button,[role="button"],[class*="modal-daily-bonus-claim__button"]';
const titleNodes='h1,h2,h3,h4,[role="heading"],[class*="title" i],strong,p,div,span,[aria-label]';
const labels=e=>[e.getAttribute('aria-label'),e.getAttribute('title'),text(e)].map(clean).filter(Boolean);
const scopeBoundary='html,body,main,header,footer,nav,[role="main"]';
const named=e=>q(e,titleNodes).some(h=>shown(h) && !h.closest(control+',a') &&
    labels(h).some(label=>reward.test(label)));
const calendarDays=e=>new Set(q(e,'span,div,p,strong,b,small,li,button,[aria-label]').filter(shown)
    .map(h=>labels(h).find(label=>/^(?:day|día)\s*[1-7]$/i.test(label)))
    .filter(Boolean).map(label=>label.slice(-1))).size;
const knownClass=e=>e.matches('.modal-daily-bonus,.modal-daily-bonus-claim');
const paidAction=e=>labels(e).some(label=>paid.test(label) || /\b(?:buy|pay|wager|bet|purchase|spin)\b/i.test(label)) ||
    e.hasAttribute('formaction') || e.hasAttribute('download') || e.getAttribute('type') === 'submit' ||
    Boolean(e.closest('[class*="boost-reward" i],[data-testid*="boost-reward" i],[data-event_name*="purchase" i]'));
const isClaim=e=>!paidAction(e) && labels(e).some(label=>claim.test(label));
const popupContext=e=>{
    for(let n=e, depth=0;n && !n.matches(scopeBoundary) && depth<8;n=n.parentElement){
        if(n.matches(dialog) || getComputedStyle(n).position==='fixed') return n;
    }
    return null;
};
const structural=[];
let protectedRewardPanel=false;
for(const button of q(document,control).filter(e=>shown(e) && isClaim(e)).slice(0,60)){
    for(let root=button.parentElement,depth=0;root && !root.matches(scopeBoundary) && depth<9;root=root.parentElement,depth++){
        if(!shown(root) || root.querySelector(scopeBoundary) || text(root).length>1500) break;
        const owner=popupContext(root);
        // (1) an active custom overlay, (2) its Daily Reward heading, and
        // (3) a multi-day calendar. Neither the layout nor a class is assumed.
        if(owner && named(root) && calendarDays(root)>=3){
            if(sensitive.test(text(owner))) protectedRewardPanel=true;
            else structural.push(root);
            break;
        }
    }
}
// The popup can render in a nameless portal with the claim button replaced
// by a lock or a timer. The title + calendar also establishes these panels.
for(const h of q(document,titleNodes).filter(n=>shown(n) && !n.closest(control+',a') &&
    labels(n).some(t=>reward.test(t))).slice(0,20)){
    for(let root=h.parentElement,depth=0;root && !root.matches(scopeBoundary) && depth<8;root=root.parentElement,depth++){
        if(root.querySelector(scopeBoundary) || text(root).length>1500) break;
        const owner=popupContext(root);
        if(owner && calendarDays(root)>=3){
            if(sensitive.test(text(owner))) protectedRewardPanel=true;
            else structural.push(root);
            break;
        }
    }
}
if(protectedRewardPanel) return blocked;
const inCalendarTile=e=>{
    for(let n=e.parentElement,i=0;n && !n.matches(scopeBoundary) && i<5;n=n.parentElement,i++){
        if(n.matches(dialog) || n===popupContext(n) || calendarDays(n)>1) return false;
        if(q(n,'span,div,strong,b,p,small,button,[aria-label]').some(child=>shown(child) &&
            labels(child).some(label=>/^(?:day|día)\s*[1-7]$/i.test(label)))) return true;
    }
    return false;
};
const roots=[...new Set([...panels.filter(e=>knownClass(e) || named(e)),...structural])]
    .filter(e=>!sensitive.test(text(popupContext(e) || e)));
const exact=q(document,'[class*="modal-daily-bonus-claim__button"]').filter(e=>
    shown(e) && e.closest('.modal-daily-bonus,.modal-daily-bonus-claim') && !sensitive.test(text(e.closest(dialog))));
const scoped=[...new Set(roots.flatMap(e=>q(e,control)).concat(exact))];
const ready=scoped.filter(e=>safe(e) && isClaim(e) && !inCalendarTile(e));
const candidates=ready.filter(hit);
const distinct=candidates.filter(e=>!candidates.some(n=>n!==e && n.contains(e)));
const activeRoot=distinct.length===1 ?
    roots.filter(r=>r.contains(distinct[0])).find(r=>!roots.some(other=>other!==r && r.contains(other) && other.contains(distinct[0]))) :
    roots.find(r=>!roots.some(other=>other!==r && !r.contains(other) && !other.contains(r))) || null;
const widgetSelector='.widget__daily-reward,[data-testid="daily-reward"],[data-testid="daily-bonus"]';
""" + DAILY_COUNTDOWN_JS + r"""
const countdown=activeRoot && hit(activeRoot) ? readDailyCountdown([], activeRoot) :
    (!roots.length && !panels.length ? readDailyCountdown(q(document,widgetSelector).filter(hit), null) : null);
const evidence={receipts, dailyPanel:Boolean(roots.length), countdown};
if(distinct.length===1) return {...evidence,state:'claim',element:distinct[0]};
if(distinct.length>1) return {...evidence,state:'ambiguous'};
const terminal=roots.flatMap(e=>q(e,'button,[role="status"],[class*="status" i],[class*="message" i],[class*="title" i],p'))
    .filter(n=>shown(n) && !inCalendarTile(n) && !n.closest('[class*="streak" i],[class*="history" i],[class*="day-tile" i]'))
    .map(n=>({label:text(n),action:n.matches(control)}));
const attemptProof=terminal.some(({label})=>receipt.test(label) ||
    /^(?:(?:daily (?:bonus|reward) )?(?:already )?(?:claimed|collected) today|(?:your |the )?daily (?:bonus|reward)(?: is| was| has been)? already (?:claimed|collected))[.!]?$/i.test(label));
const explicitLocked=terminal.some(({label,action})=>receipt.test(label) || unavailable.test(label) &&
    (action && /^(?:claimed|collected|already )/i.test(label) ||
     /^(?:already |claimed today|collected today|daily |come back|ya |vuelve )/i.test(label)) ||
    /^(?:(?:daily (?:reward|bonus) )?(?:is )?(?:not available(?: yet)?|unavailable)(?: today)?|(?:daily (?:reward|bonus) )?available tomorrow)[.!]?$/i.test(label));
if(explicitLocked || (activeRoot && countdown && !ready.length))
    return {...evidence,state:'unavailable',claimConfirmed:attemptProof};
if(roots.length||exact.length) return {...evidence,state:'pending'};
if(panels.length) return {...evidence,state:'overlay'};
const widgets=q(document,widgetSelector+','+control)
    .filter(e=>safe(e) && hit(e) && !paidAction(e) &&
        (e.matches(widgetSelector)||labels(e).some(label=>reward.test(label))||
         q(e,'span,strong,[aria-label]').some(n=>shown(n) && labels(n).some(label=>reward.test(label)))));
const usable=widgets.filter(e=>!widgets.some(n=>n!==e && n.contains(e)));
if(usable.length===1) return {...evidence,state:'widget',element:usable[0]};
if(!usable.length && countdown) return {...evidence,state:'unavailable',claimConfirmed:false};
return {...evidence,state:usable.length?'ambiguous':'pending'};
"""
