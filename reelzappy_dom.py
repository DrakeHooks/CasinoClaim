"""Bounded first-party DOM observations for Reel Zappy."""
REELZAPPY_DOM = r"""
const stage=arguments[0];
const all=(root,sel)=>Array.from(root.querySelectorAll(sel));
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const text=el=>clean(el.innerText);
const labels=el=>[el.getAttribute('aria-label'),el.title,text(el)].map(clean).filter(Boolean);
const visible=el=>!!el && el.getClientRects().length && !el.closest('[hidden],[inert],[aria-hidden="true"]') &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true})) &&
    getComputedStyle(el).visibility==='visible';
const enabled=el=>visible(el) && !el.closest(':disabled,[disabled],[aria-disabled="true"],[data-disabled="true"],.is-disabled,.disabled') &&
    getComputedStyle(el).pointerEvents!=='none';
const provider=/\b(?:google|facebook|apple|oauth|sso|passkey|magic link|send (?:me )?(?:a |an )?(?:log[ -]?in|sign[ -]?in)? ?link|connect account)\b/i;
const danger=/\b(?:payment details|order summary|verify your (?:age|location|identity|account)|verification code|responsible (?:gaming|play)|self.exclusion|confirm (?:purchase|age)|terms (?:have changed|of use have changed))\b/i;
const dialogs='dialog[open],[role="dialog"],[aria-modal="true"],[role="alertdialog"],.app-dialog,.modal,.popup,.promo-modal,.challenge-modal,[class$="-dialog"],.coin-store-dialog,.coin-store-modal';
const sensitive='iframe[title*="captcha" i],iframe[src*="challenges.cloudflare.com" i],iframe[title*="security challenge" i],#challenge-form,input[autocomplete="one-time-code"],input[autocomplete^="cc-"]';
if (!['https://reelzappy.com','https://www.reelzappy.com'].includes(location.origin) ||
    /\/(?:captcha|verification|verify|kyc|checkout|cashier|deposit|payment|redeem|play|game)(?:\/|$)/i.test(location.pathname))
    return {blocked:'protected or unexpected page'};
const layers=all(document,dialogs).filter(visible);
if (all(document,sensitive).some(visible) || layers.some(el=>danger.test(text(el).slice(0,1500)) ||
    all(el,'h1,h2,h3,[role=heading]').some(h=>visible(h) && /^(?:checkout|payment|verify|security check)$/i.test(text(h)))))
    return {blocked:'verification or protected dialog'};
const signIn=/^\/(?:login|sign-in|signin)\/?$/i.test(location.pathname);
if (stage==='login'){
    if(!signIn) return null;
    const candidates=[];
    const loginCopy=/^(?:log\s*in|sign\s*in)(?:[ _]+(?:log\s*in|sign\s*in))*$/i;
    for(const form of document.forms){
        if(!visible(form) || form.target && form.target!=='_self') continue;
        const inputs=[...form.elements].filter(el=>el.tagName==='INPUT' && visible(el));
        const emails=inputs.filter(el=>el.type==='email' || (el.type==='text' && el.autocomplete==='username'));
        const passwords=inputs.filter(el=>el.type==='password' && el.autocomplete!=='new-password');
        if(emails.length!==1 || passwords.length!==1 || !enabled(emails[0]) || !enabled(passwords[0]) ||
            emails[0].readOnly || passwords[0].readOnly) continue;
        for(const btn of [...form.elements].filter(el=>el.tagName==='BUTTON' && el.type==='submit' && visible(el))){
            if(btn.formTarget && btn.formTarget!=='_self') continue;
            let action;
            try{action=new URL(btn.getAttribute('formaction') || form.action || location.href, document.baseURI);}catch(_){continue;}
            const identity=[btn.id,btn.className,btn.getAttribute('data-provider'),btn.getAttribute('data-testid'),...labels(btn)].join(' ');
            if(action.origin!==location.origin || provider.test(action.pathname+action.search+action.hash) ||
                /\/(?:register|signup|sign-up|forgot|reset|verify|checkout|payment)(?:\/|$)/i.test(action.pathname) ||
                provider.test(identity) || ![...labels(btn),
                    ...all(btn,'.rz-btn__label').filter(visible).map(text)].some(label=>loginCopy.test(label))) continue;
            candidates.push({email:emails[0],password:passwords[0],submit:btn,ready:enabled(btn)});
        }
    }
    return candidates.length===1 ? candidates[0] : null;
}
if(signIn || all(document,'input[type=password]').some(visible))
    return stage==='signed-in' ? null : {blocked:'the login page is visible'};
const controls='button,[role=button]';
const named=el=>all(el,'h1,h2,h3,h4,[role=heading],[class*="title" i],[aria-label]').some(n=>
    visible(n) && !n.closest(controls+',a') &&
    labels(n).some(t=>/^(?:coin store|claim free rewards|free rewards)$/i.test(t)));
const stores=layers.concat(all(document,'.coin-store,[data-testid="coin-store"],[data-sentry-component="CoinStoreDialog"]'))
    .filter((el,i,items)=>items.indexOf(el)===i && visible(el) &&
       (named(el) || el.matches('.coin-store-dialog,.coin-store-modal,[data-testid="coin-store"],[data-sentry-component="CoinStoreDialog"]')));
const root=stores.find(el=>stores.every(other=>el.contains(other)));
// A modal can make the underlying member header inert or aria-hidden.
// Read its rendered evidence separately from click eligibility.
const rendered=el=>el.getClientRects().length>0 && getComputedStyle(el).visibility==='visible' &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}));
const headers='header,nav,.header,[role=banner],.app-header,.rz-header,[class*="header-auth" i],[data-sentry-component="HeaderAuth"]';
const headerControls=all(document,'button,[role=button],a').filter(el=>
    (el.matches('button.coin-store-button') || el.closest(headers)) && !el.closest(dialogs+',form') && rendered(el));
const storeButton=headerControls.filter(btn=>!btn.closest('a') && (btn.matches('button.coin-store-button') ||
    labels(btn).some(t=>/^(?:coin store|get coins)$/i.test(t))));
const guest=headerControls.some(el=>labels(el).some(l=>/^(?:log[ -]?in|sign[ -]?in|register|sign[ -]?up)$/i.test(l)));
const wallet=storeButton.some(btn=>{
    const bar=btn.closest(headers) || btn.parentElement;
    if(bar===document.body || bar.querySelector(dialogs)) return false;
    const copy=text(bar);
    return copy.length<500 && /\b(?:GC|SC)\s*[\d,.]+\b|\b[\d,.]+\s*(?:GC|SC)\b/i.test(copy);
});
const authenticated=!guest && (wallet || /^\/lobby(?:\/|$)/i.test(location.pathname) ||
    headerControls.some(el=>labels(el).some(l=>/^(?:my account|log out|sign out)$/i.test(l))));
if(stage==='signed-in') return authenticated && (!!root || storeButton.length===1);
if(!authenticated) return {blocked:'a signed-in lobby could not be verified'};
const reachable=btn=>{
    if(!enabled(btn)) return false;
    const r=btn.getBoundingClientRect();
    return btn.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
};
if(stage==='dismiss'){
    const optional=/\b(?:special offer|limited.time offer|welcome back offer|sale ends|not now|no thanks|extra coins|connect (?:with|your) (?:google|facebook)|promotion ends|spin\s*storm challenge)\b/i;
    const choices=new Set();
    for(const layer of layers){
        const copy=text(layer);
        if(stores.some(store=>layer.contains(store) || store.contains(layer)) || danger.test(copy) ||
            /\b(?:daily (?:login )?(?:bonus|rewards?)|congratulations|successfully claimed|verification|checkout|cookies?|privacy|security check)\b/i.test(copy)) continue;
        if(!optional.test(copy) && !layer.querySelector('button.retarget-close') &&
            !(/prize pool breakdown/i.test(copy) && /how to participate/i.test(copy))) continue;
        for(const btn of all(layer,controls)){
            if(btn.closest('form,a') || !reachable(btn)) continue;
            const names=labels(btn);
            const known=btn.matches('.app-dialog__close-button,.retarget-close,.modal-close,.close-button,[class*="__close-button"],[data-testid="close"]');
            if((known || names.length) && names.every(t=>/^(?:[×✕✖x]|close|dismiss|no thanks|not now)(?: (?:offer|dialog|popup|modal|challenge))?$/i.test(t)))
                choices.add(btn);
        }
    }
    return choices.size===1 ? [...choices][0] : null;
}
if(stage==='store') return !stores.length && storeButton.length===1 && reachable(storeButton[0]) ? storeButton[0] : null;
const social=/\b(?:facebook|google grab|social (?:connect|reward)|extra coins|connect (?:with|account)|purchase|checkout)\b/i;
if(stage==='receipts'){
    return layers.filter(el=>{
        const t=text(el);
        return t.length<=700 && !social.test(t) && !danger.test(t) && !/\b(?:already|unable|failed|not claimed)\b/i.test(t) &&
            (/\bdaily (?:login )?(?:bonus|reward) (?:(?:was|has been) )?(?:successfully )?(?:claimed|collected)\b/i.test(t) ||
            (/\bcongratulations\b/i.test(t) && /\b(?:received|awarded)\b/i.test(t) &&
            /\b(?:free|reward|bonus)\b/i.test(t) && /\b(?:GC|SC|coins)\b/i.test(t) &&
            all(el,controls).some(btn=>visible(btn) && labels(btn).some(l=>/^start playing$/i.test(l)))));
    }).map(text);
}
if(!root) return stage==='daily' ? {} : null;
const knownCard='.daily-bonus,.daily-bonus-card,.daily-bonus-container,.free-reward-card,[data-testid="daily-bonus-card"],[data-sentry-component="DailyBonusCard"]';
const daily=/^(?:(?:progressive|serial) )?daily (?:login )?(?:bonus|rewards?)[!.]?$/i;
const title=el=>visible(el) && !el.closest(controls+',a') && labels(el).some(t=>daily.test(t));
const safe=el=>visible(el) && !social.test([text(el),el.className,el.getAttribute('aria-label'),
    ...all(el,'img[alt],img[src],use').map(a=>[a.getAttribute('alt'),a.getAttribute('src'),a.getAttribute('href')].join(' '))].join(' '));
const collect=btn=>visible(btn) && !btn.closest('form,a') &&
    labels(btn).some(l=>/^(?:collect|claim)(?: (?:your )?(?:(?:progressive )?daily )?(?:bonus|reward))?(?: now)?$/i.test(l));
const lock=/\b(?:(?:already|successfully) (?:claimed|collected)|(?:bonus|reward) (?:has been |is |was )?(?:claimed|collected)|come back tomorrow)\b/i;
const timer=/(?:available (?:again )?in|next (?:daily )?(?:bonus|reward) in|next in|unlocks? in|come back in|ready in)\s*[:\-]?\s*((?:\d{1,2}:\d{2}:\d{2})|(?:\d{1,2}\s*(?:h(?:ours?)?|m(?:in(?:utes?)?)?|s(?:ec(?:onds?)?)?)\b\s*){1,3})/i;
const cards=new Set(all(root,knownCard).filter(el=>safe(el) && (all(el,'h1,h2,h3,h4,[role=heading],span,div,[aria-label]').some(title) ||
    all(el,'button.daily-bonus-collect-button').some(collect))));
for(const heading of all(root,'h1,h2,h3,h4,[role=heading],span,div,[aria-label]').filter(title)){
    for(let el=heading.parentElement,d=0;el && el!==root && d<7;el=el.parentElement,d++){
        if(!safe(el) || text(el).length>650 || all(el,knownCard).filter(visible).length>1) break;
        const owned=all(el,'button').filter(collect);
        if(owned.length===1 || lock.test(text(el)) || timer.test(text(el))){cards.add(el);break;}
        if(owned.length>1 || el.matches(knownCard+',article,[data-testid*="reward-card" i]')) break;
    }
}
// Permit the contributed exact selector inside a proven Coin Store only when
// its bounded local wrapper supplies independent daily evidence via its class
// or heading. Never choose an unscoped COLLECT or a social/purchase button.
for(const button of all(root,'button.daily-bonus-collect-button').filter(collect)){
    const card=button.closest(knownCard);
    if(card && root.contains(card) && card!==root && safe(card)) cards.add(card);
}
const unique=[...cards].filter(el=>![...cards].some(other=>el!==other && el.contains(other)));
if(unique.length!==1) return stage==='daily' ? {} : null;
const card=unique[0];
const btns=all(card,'button').filter(collect);
const ready=btns.length===1 && enabled(btns[0]) && !card.closest('[aria-busy="true"]') ? btns[0] : null;
if(stage==='focus'){
    (ready||card).scrollIntoView({block:'center',inline:'nearest'});
    return true;
}
if(stage==='collect'){
    if(!ready) return null;
    const r=ready.getBoundingClientRect();
    return ready.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)) ? ready : null;
}
const value=timer.exec(text(card));
return {daily:true,enabled:!!ready,locked:!ready && (lock.test(text(card)) || !!value),
    timer:!ready && value ? clean(value[1]) : null};
"""
