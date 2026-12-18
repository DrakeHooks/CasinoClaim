"""Inspect only Cashoomo's own daily reward surfaces. Returns read-only evidence."""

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
    getComputedStyle(e).pointerEvents!=='none';
const hit=e=>{
    const b=e.getBoundingClientRect();
    return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
};
const reward=/^(?:(?:daily|daily login) (?:reward|bonus)|(?:bono|recompensa) diari[oa])(?:[!:])?$/i;
const claim=/^(?:(?:claim|collect)(?: (?:your |the )?(?:daily )?(?:reward|bonus))?|(?:reclama(?:r)?|recoge(?:r)?)(?: (?:tu |el |la )?(?:bono|recompensa)(?: diari[oa])?)?)[.!]?$/i;
const unavailable=/^(?:already (?:claimed|collected)|(?:claimed|collected) today|(?:daily (?:bonus|reward) )?(?:already )?(?:claimed|collected)|come back tomorrow|(?:ya )?(?:reclamad[oa]|recogid[oa])(?: hoy)?|vuelve mañana)[.!]?$/i;
const receipt=/^(?:(?:you(?: have|['’]ve)? |successfully )?(?:claimed|collected) (?:your |the )?daily (?:bonus|reward)|(?:your )?daily (?:bonus|reward)(?: has been| was)? (?:claimed|collected)(?: successfully)?|(?:bono|recompensa) diari[oa] reclam(o|ad[oa])(?: con éxito)?)[.!]?$/i;
const sensitive=/\b(?:verify (?:your|that you)|security verification|captcha|access denied|identity verification|(?:place|confirm) (?:a |your )?(?:bet|wager|purchase)|checkout|payment details|complete purchase|card number)\b/i;
const dialog='dialog[open],[role="dialog"],[aria-modal="true"],.modal-daily-bonus,.modal-daily-bonus-claim';
const panels=q(document,dialog).filter(shown);
if(q(document,'#challenge-form,input[autocomplete="one-time-code"],input[autocomplete^="cc-"],iframe[title*="captcha" i],iframe[src*="challenges.cloudflare.com" i]').some(shown) ||
   /^(?:just a moment|access denied|security verification)/i.test(document.title) ||
   panels.some(e=>sensitive.test(text(e)))) return blocked;
if(path==='/login'||path==='/sign-in'||q(document,'input[type=password]').some(shown)) return {state:'login'};
const receipts=[...new Set(q(document,'[role="status"],[role="alert"],[class*="toast" i],h1,h2,h3')
    .filter(shown).map(text).filter(t=>receipt.test(t)))].slice(0,8);
const control='button,[role="button"],.modal-daily-bonus-claim__button,[class*="modal-daily-bonus-claim__button"]';
const known=e=>e.matches('.modal-daily-bonus,.modal-daily-bonus-claim') ||
    q(e,'h1,h2,h3,[role="heading"],[class*="title" i]').some(h=>shown(h) && reward.test(text(h)));
const actionText=e=>clean(e.getAttribute('aria-label')) || text(e);
const exact=q(document,'[class*="modal-daily-bonus-claim__button"]').filter(shown);
const roots=[...new Set([...panels.filter(known),...exact.map(b=>b.closest(dialog)).filter(Boolean)])];
const scoped=roots.flatMap(e=>q(e,control)).concat(exact);
const candidates=[...new Set(scoped)].filter(e=>safe(e) && hit(e) &&
    !sensitive.test(text(e.closest(dialog))) && claim.test(actionText(e)));
const distinct=candidates.filter(e=>!candidates.some(n=>n!==e && e.contains(n)));
if(distinct.length===1) return {state:'claim',element:distinct[0],receipts};
if(distinct.length>1) return {state:'ambiguous',receipts};
const terminal=roots.some(e=>{
    const terminalNodes=q(e,'button,[role="status"],[class*="status" i],[class*="message" i],[class*="title" i],p')
        .filter(n=>shown(n) && !n.closest('[class*="streak" i],[class*="history" i],[class*="day-tile" i]'));
    return terminalNodes.some(n=>{
        const label=text(n);
        // Bare “Claimed” on a streak tile isn't proof for today's offer.
        return receipt.test(label) || unavailable.test(label) && (
            n.matches('[class*="modal-daily-bonus-claim__button"]') ||
            /^(?:already |claimed today|collected today|daily |come back|ya |vuelve )/i.test(label));
    });
});
if(terminal) return {state:'unavailable',receipts};
if(roots.length||exact.length) return {state:'pending',receipts};
if(panels.length) return {state:'overlay',receipts};
const widgets=q(document,'.widget__daily-reward,[data-testid="daily-reward"],button,[role="button"]')
    .filter(e=> safe(e) && hit(e) &&
        (e.matches('.widget__daily-reward,[data-testid="daily-reward"]')||reward.test(actionText(e))));
const usable=widgets.filter(e=>!widgets.some(n=>n!==e && e.contains(n)));
if(usable.length===1) return {state:'widget',element:usable[0],receipts};
return {state:usable.length?'ambiguous':'pending',receipts};
"""
