"""Read-only observation of StormRush's Daily Charger unlock countdown."""

import re

from selenium.common.exceptions import WebDriverException


DAILY_CHARGER_COUNTDOWN = r"""
if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
    !['stormrush.com','www.stormrush.com'].includes(location.hostname) ||
    !/^\/(?:en(?:-[a-z]{2})?(?:\/|$))?(?:lobby|promotions|daily-charger|games)?\/?$/i.test(location.pathname))
    return null;
const clean=s=>String(s||'').replace(/\s+/g,' ').trim();
const shown=e=>e?.getClientRects().length && !e.closest('[hidden],[inert],[aria-hidden="true"]') &&
    e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})!==false &&
    getComputedStyle(e).visibility==='visible';
const items=(root,sel)=>[...root.querySelectorAll(sel)].filter(shown);
const label=e=>clean(e.innerText);
const gate=/^(?:just a moment|access denied|403 forbidden|request blocked|security verification|please verify|you are unable to access|sorry, you have been blocked|checkout|order summary|payment (?:method|details)|identity verification|location verification)/i;
if (gate.test(document.title) ||
    items(document,'#challenge-form,input[type="password"],input[autocomplete="one-time-code"],'+
      'input[autocomplete^="cc-"],iframe[src*="challenges.cloudflare.com" i],iframe[title*="captcha" i]').length ||
    items(document,'h1,h2,[role="alert"],[role="dialog"]').slice(0,50).some(e=>gate.test(label(e))))
    return null;

const title=/^daily charger(?:\s*\(\d+\s*\/\s*\d+\))?$/i;
const words=e=>[label(e),clean(e.getAttribute('aria-label'))];
const timer=(raw,modal)=>{
    const lead=modal?/^next prize in\s*[:–-]?\s*/i:/^next (?:prize )?in\s*[:–-]?\s*/i;
    if(!lead.test(raw)) return null;
    const duration=raw.replace(lead,'').replace(/\s+/g,'');
    const hms=duration.match(/^(?:(\d{1,2})h)?(?:(\d{1,2})m)?(?:(\d{1,2})s)?$/i) ||
        duration.match(/^(\d{1,2}):([0-5]\d):([0-5]\d)$/);
    if(!hms) return null;
    const [h,m,s]=hms.slice(1).map(v=>Number(v||0));
    if(!h&&!m&&!s || h>24 || m>59 || s>59 || h===24&&(m||s)) return null;
    return [h,m,s].map(v=>String(v).padStart(2,'0')).join(':');
};
const modalBox='dialog[open],[role="dialog"],[aria-modal="true"],.modal,.popup';
const back='[data-tid="dailyRewards_modal_play_back"],[data-testid="dailyRewards_modal_play_back"]';
const footer='.foot-rewards';
const exactCard='[data-tid="promotion-card-dailyrewards-btn"],[data-testid="promotion-card-dailyrewards-btn"]';
const roots=new Set();
for(const e of items(document,back).slice(0,12)){
    const scope=e.closest(footer) || e.parentElement;
    if(shown(scope)) roots.add(scope);
}
for(const e of items(document,'h1,h2,h3,h4,[role="heading"],.title').slice(0,60)){
    if(!words(e).some(v=>title.test(v))) continue;
    const scope=e.closest(modalBox);
    if(shown(scope) && items(scope,'button,[role="button"]').some(b=>
        /^(?:back to the game|collect(?: now)?|claim(?: now)?)$/i.test(label(b)))) roots.add(scope);
}
const probes='[role="timer"],time,[data-countdown],.timer,div,span,p';
const exact=document.evaluate(arguments[0],document,null,XPathResult.FIRST_ORDERED_NODE_TYPE,null).singleNodeValue;
// Allow the supplied path to recover a renamed wrapper, but only if the
// nearby surface still identifies itself as Daily Charger.
if(shown(exact)) {
    for(let e=exact,i=0;e && !e.matches('main,body,header,nav') && i<6;e=e.parentElement,i++){
        if(label(e).length>2000 || e.querySelector('main,header,nav')) break;
        if(items(e,'h1,h2,h3,h4,[role="heading"],span,p,div').slice(0,75)
              .some(h=>words(h).some(v=>title.test(v))) &&
           items(e,'button,[role="button"]').some(b=>/^back to the game$/i.test(label(b)))){
            roots.add(e);break;
        }
    }
}
const observe=(node,values,modal)=>{
    if(shown(node)) for(const s of words(node)){
        const value=timer(s,modal);
        if(value) values.add(value);
    }
};
const modalValues=new Set();
for(const scope of roots){
    if(exact && scope.contains(exact)) observe(exact,modalValues,true);
    for(const node of items(scope,probes).slice(0,180)){
        observe(node,modalValues,true);
        // Label and time are sometimes separate siblings in the footer row.
        if(/^next prize in\s*:?$/i.test(label(node)) && shown(node.parentElement) && scope.contains(node.parentElement))
            observe(node.parentElement,modalValues,true);
    }
}
if(modalValues.size) return modalValues.size===1?[...modalValues][0]:null;

const cardValues=new Set();
const disabled=e=>e.matches(':disabled,[aria-disabled="true"],.disabled');
for(const e of items(document,exactCard)) if(!e.closest(modalBox) && disabled(e)) observe(e,cardValues,false);
if(!cardValues.size && /(?:^|\/)promotions\/?$/i.test(location.pathname)) {
    for(const h of items(document,'main h2,main h3,main h4,main [role="heading"],main .title').slice(0,65)){
        if(h.closest(modalBox) || !words(h).some(v=>title.test(v))) continue;
        for(let e=h.parentElement,i=0;e && !e.matches('main,body') && i<5;e=e.parentElement,i++){
            const buttons=items(e,'button,[role="button"]');
            if(buttons.length>1 || label(e).length>400) break;
            if(buttons.length===1){
                if(disabled(buttons[0])) observe(buttons[0],cardValues,false);
                break;
            }
        }
    }
}
return cardValues.size===1?[...cardValues][0]:null;
"""


def read_daily_charger_countdown(driver, xpath):
    try:
        value = driver.execute_script(DAILY_CHARGER_COUNTDOWN, xpath)
    except WebDriverException:
        return None
    if isinstance(value, str) and re.fullmatch(r"(?:[01][0-9]|2[0-4]):[0-5][0-9]:[0-5][0-9]", value):
        return value if "00:00:00" < value <= "24:00:00" else None
    return None
