"""Read-only, first-party Sportzino rewards navigation evidence."""

REWARDS_DOM = r"""
const act=arguments[0];
const visible=el=>{
    if(!el || !el.getClientRects().length || el.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    const s=getComputedStyle(el);
    return s.visibility==='visible' && s.display!=='none' && Number(s.opacity)>0;
};
const query=(root,sel)=>[...root.querySelectorAll(sel)];
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const words=el=>clean(el.innerText);
const labels=el=>[el.getAttribute('aria-label'),el.title,words(el)].map(clean).filter(Boolean);
const controls='button,[role="button"]';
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
    !el.closest('form,a') && !el.hasAttribute('formaction') &&
    (!el.hasAttribute('type') || el.type==='button');
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
    !['sportzino.com','www.sportzino.com'].includes(location.hostname) ||
    /\/(?:login|log-in|sign-?in|auth|connect|checkout|purchase|payment|deposit|cashier|redeem|play|game|sportsbook|verify|verification|blocked|accessdenied|captcha)(?:\/|$)/i.test(location.pathname))
    return {stage:'protected'};
const layers=query(document,dialogs).filter(visible);
const stopCopy=/\b(?:order summary|payment (?:method|details|processing)|confirm (?:your )?(?:payment|purchase|redemption)|billing information|verify (?:that you are human|your (?:identity|location|account|age))|(?:human|identity|age|security|location) verification|access denied|responsible (?:gaming|play)|reality check|self.exclusion|session (?:has )?expired|sign in to your account)\b/i;
const stops='#challenge-form,input[type="password"],input[autocomplete="one-time-code"],input[autocomplete^="cc-" i],'+
    'iframe[src*="challenges.cloudflare.com" i],iframe[src*="hcaptcha.com" i],iframe[src*="/recaptcha/api2/anchor" i],'+
    'iframe[title*="captcha" i],iframe[title*="security challenge" i],iframe[title*="payment" i],'+
    '[data-testid="checkout-modal"],[data-testid="payment-modal"],[data-testid="verification-modal"]';
if(query(document,stops).some(visible) || layers.some(el=>stopCopy.test(words(el).slice(0,3500))) ||
    /^(?:just a moment|access denied|403 forbidden|request blocked|security verification)\b/i.test(document.title) ||
    query(document,'h1,h2,[role="alert"]').some(el=>visible(el) && (stopCopy.test(words(el)) ||
        /^(?:sorry, you (?:have been|are) blocked|you are unable to access|please verify)/i.test(words(el)))))
    return {stage:'protected'};
const inboxes=query(document,inbox).filter(el=>visible(el) && !el.matches('button,a,[role="button"]') &&
    el.getBoundingClientRect().height>100 &&
    (/\b(?:inbox|messages?|notifications?)\b/i.test(words(el).slice(0,500)) || el.matches('[class*="inbox-panel" i],[class*="inbox-modal" i]')));
const panels=[...new Set([...layers,...query(document,storeShell).filter(visible)])];
const stores=panels.filter(el=>{
    const copy=words(el).slice(0,2500);
    return el.matches(dailyCard) || query(el,dailyCard).some(visible) || /\bclaim free rewards\b/i.test(copy) ||
        (el.matches(storeShell) && (labels(el).some(t=>/^(?:coin store|free rewards)$/i.test(t)) ||
            query(el,'h1,h2,h3,[role="heading"]').some(h=>visible(h) && /^(?:coin store|free rewards)$/i.test(words(h))))) ||
        (/\b(?:progressive )?daily bonus\b/i.test(copy) &&
            query(el,controls).some(btn=>visible(btn) && labels(btn).some(t=>/^(?:claim|collect)(?: (?:daily )?(?:bonus|reward))?$/i.test(t))));
});
const promoCopy=/\b(?:offers? ends? in|limited.time offer|promotional offer|promotion ends|special offer|welcome bonus|choose your wheel)\b/i;
const promos=layers.filter(el=>!stores.some(store=>el===store || store.contains(el) || el.contains(store)) &&
    promoCopy.test(words(el).slice(0,2000)));
const dismissible=[...new Set([...promos,...inboxes])];
if(act==='dismiss'){
    const close=[...new Set(dismissible.flatMap(el=>query(el,controls)))].filter(btn=>buttonOK(btn) && atPoint(btn) &&
        labels(btn).some(t=>/^(?:close(?: (?:dialog|modal|offer|promotion|inbox|messages))?|dismiss(?: (?:offer|inbox))?|×|✕|✖|x)$/i.test(t)));
    return close.length===1 ? close[0] : null;
}
if(act==="store" && (inboxes.length || promos.length || stores.length)) return null;
if(inboxes.length) return {stage:'inbox'};
if(promos.length) return {stage:'promo'};
if(stores.length) return {stage:'rewards'};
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
if(act==='store') return choices.length===1 && !layers.length ? choices[0][0] : null;
return {stage:layers.length ? 'overlay' : choices.length===1 ? 'lobby' : choices.length ? 'ambiguous' : 'loading'};
"""
