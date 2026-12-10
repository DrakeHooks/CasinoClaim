"""Read-only timer observation for Scarlet Sands' Daily Blaze promotion."""

import re


DAILY_BLAZE_COUNTDOWN = r"""
if (location.protocol!=='https:' || (location.port && location.port!=='443') ||
    !['scarletsands.com','www.scarletsands.com'].includes(location.hostname) ||
    !/^\/(?:en(?:-[a-z]{2})?\/)?(?:promotions|daily-blaze)\/?$/i.test(location.pathname))
    return {state:'other'};
const clean=value=>String(value||'').replace(/\s+/g,' ').trim();
const query=(root,selector)=>[...root.querySelectorAll(selector)];
const visible=el=>el && el.getClientRects().length &&
    !el.closest('[hidden],[aria-hidden="true"],[inert]') &&
    el.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})!==false;
const copy=el=>clean(el.innerText);
const gate=/^(?:just a moment|access denied|403 forbidden|request blocked|security verification|please verify|you are unable to access|sorry, you have been blocked|checkout|order summary|payment (?:method|details)|identity verification|location verification)/i;
const gateControls='#challenge-form,input[type=password],input[autocomplete="one-time-code"],input[autocomplete^="cc-"],'+
    'iframe[title*="captcha" i],iframe[title*="security challenge" i],iframe[title*="payment" i],iframe[src*="challenges.cloudflare.com" i]';
if (gate.test(document.title) || query(document,gateControls).some(visible) ||
    query(document,'h1,h2,h3,[role="alert"],[role="dialog"]').slice(0,65).some(el=>visible(el) && gate.test(copy(el))))
    return {state:'protected'};
const exact='[data-tid="promo-daily-login-button"],[data-testid="promo-daily-login-button"]';
const cards='[data-tid="promo-daily-login-card"],[data-testid="promo-daily-login-card"],.card.daily-login,[data-promotion="daily-login"]';
const title=/^(?:the )?daily blaze$|^daily (?:login|reward|bonus)$/i;
const timer=/^(?:(?:next(?: reward)?|available(?: again)?|resets?) in)\s*[:–-]?\s*(\d{1,2}:[0-5]\d:[0-5]\d)$/i;
const labels=el=>[copy(el),clean(el.getAttribute('aria-label'))];
const valid=el=>visible(el) && !el.closest('footer,aside,nav,form,[role="alertdialog"]');
const found=new Map();
const observe=(el,rank)=>{
    if(!valid(el)) return;
    for(const label of labels(el)){
        const match=label.match(timer);
        if(match) found.set(match[1].padStart(8,'0'),Math.max(rank,found.get(match[1].padStart(8,'0'))||0));
    }
};
query(document,exact).slice(0,20).forEach(el=>observe(el,3));
const nodes=new Set(query(document,cards).filter(valid));
for(const h of query(document,'h1,h2,h3,h4,[role="heading"],[data-tid$="-title"]').filter(el=>valid(el) && title.test(copy(el))).slice(0,24)){
    for(let n=h.parentElement,i=0;n && n!==document.body && i<5;n=n.parentElement,i++){
        if(n.matches('main,header,section[role="main"],[role="main"]') || copy(n).length>650 ||
            query(n,'h1,h2,h3,h4,[role="heading"]').filter(visible).length>1) break;
        const hasTimer=query(n,'button,[role="button"],time,[role="timer"],[data-countdown]').some(el=>valid(el) && labels(el).some(t=>timer.test(t)));
        if(hasTimer){nodes.add(n);break;}
    }
}
for(const card of nodes){
    for(const el of query(card,'button,[role="button"],time,[role="timer"],[data-countdown],span,p').slice(0,70)){
        observe(el,card.matches(cards)?2:1);
    }
}
const rank=Math.max(0,...found.values());
const values=[...found].filter(([_,r])=>r===rank).map(([value])=>value);
return values.length===1 ? {state:'timer',value:values[0]} :
       values.length>1 ? {state:'conflict'} : {state:'empty'};
"""


def countdown_observation(driver):
    try:
        state = driver.execute_script(DAILY_BLAZE_COUNTDOWN)
    except Exception:
        return "empty", None
    if not isinstance(state, dict):
        return "empty", None
    value = state.get("value")
    if (state.get("state") == "timer" and isinstance(value, str)
            and re.fullmatch(r"[0-9]{2}:[0-5][0-9]:[0-5][0-9]", value) and value != "00:00:00"):
        return "timer", value
    return state.get("state"), None
