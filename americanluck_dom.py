"""American Luck: return only unambiguous first-party controls for native clicks."""

AMERICANLUCK_DOM = r"""
const stage=arguments[0];
const all=(root,sel)=>Array.from(root.querySelectorAll(sel));
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const text=el=>clean(el.innerText);
const labels=el=>[text(el),el.title,el.getAttribute('aria-label'),el.tagName==='INPUT'?el.value:''].map(clean).filter(Boolean);
const rendered=el=>el.getClientRects().length && getComputedStyle(el).visibility==='visible' &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}));
const enabled=el=>rendered(el) && !el.closest(':disabled,[aria-disabled=true],[hidden],[inert],[aria-hidden=true],.disabled');
const reachable=el=>{
    if(!enabled(el)) return false;
    const r=el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
};
const provider=/google|gsi-material|g_id_signin|facebook|appleid|oauth|social.login|(?:^|\W)sso(?:\W|$)|passkey/i;
const social=el=>[el,...all(el,'*')].some(node=>
    provider.test([...node.attributes].map(a=>a.value).join(' ')) || provider.test(node.textContent));
const unique=items=>items.length===1 ? items[0] : null;
const exact=(el,re)=>labels(el).length>0 && labels(el).every(t=>re.test(t));
if(!['https://americanluck.com','https://www.americanluck.com'].includes(location.origin) ||
   /\/(?:checkout|payment|verify|verification|deposit|redeem|cashier|kyc|oauth|connect|game|play)(?:\/|$)/i.test(location.pathname))
    return {blocked:true};
const dialogs='dialog[open],[role=dialog],[aria-modal=true],[role=alertdialog],.rag-popup,.app-dialog,.modal,.popup,[class$="-popup"],[class$="-modal"],.free-coin-dialog';
const layers=all(document,dialogs).filter(rendered);
if(layers.some(el=>/\b(?:verify your|verification code|responsible gaming|self.exclusion|confirm purchase|payment details|security check)\b/i.test(text(el))) ||
   all(document,'input[autocomplete="one-time-code"],input[autocomplete^="cc-"]').some(rendered))
    return {blocked:true};
const passwords=all(document,'input[type=password]').filter(rendered);
if(stage==='form'){
    if(!/^\/login\/?$/i.test(location.pathname)) return null;
    const editable=el=>enabled(el) && !el.readOnly && !el.closest('[data-provider],[data-client_id]');
    const isEmail=el=>['email','text'].includes(el.type) && (
        el.type==='email' || /^(?:email(?:address)?|username)$/i.test(el.id) ||
        /^(?:email(?:[_-]?address)?|username)$/i.test(el.name) ||
        /(?:^|\s)(?:email|username)$/i.test(el.autocomplete) ||
        [el.placeholder,el.getAttribute('aria-label')].some(t=>/^e-?mail(?: address)?$/i.test(clean(t)))
    );
    const safeAction=url=> {
        const target=new URL(url,document.baseURI);
        return target.origin===location.origin && !target.username && !target.password && !provider.test(target.href) &&
            !/register|sign-up|signup|forgot|reset|authorize|connect|checkout|payment|verify|verification/i.test(target.href);
    };
    // Require a unique credential pair and a native submitter on the same form.
    const pairs=[];
    for(const form of document.forms){
        const inputs=[...form.elements].filter(el=>el.tagName==='INPUT' && rendered(el));
        const password=unique(inputs.filter(el=>el.type==='password'));
        if(!password || !editable(password) || /new-password/i.test(password.autocomplete)) continue;
        const email=unique(inputs.filter(el=>editable(el) && isEmail(el)));
        if(!email || form.target && form.target!=='_self' || !safeAction(form.action)) continue;
        pairs.push({form,email,password});
    }
    const pair=unique(pairs);
    if(!pair) return null;
    const {form,email,password}=pair;
    const submit=unique([...form.elements].filter(btn=>
        (btn.matches('button,input[type=submit]') && btn.type==='submit' ||
            form.matches('.login-v2__form') && btn.matches('button.login-v2__submit[type=button]')) &&
        rendered(btn) && !btn.closest('a,[data-provider],[data-client_id]') &&
        (!btn.formTarget || btn.formTarget==='_self') && safeAction(btn.getAttribute('formaction') || form.action) &&
        !social(btn) && exact(btn,/^(?:log\s*in|sign\s*in|continue with email)(?: with email| (?:log\s*in|sign\s*in))?$/i)));
    if(!submit) return null;
    return {email,password,submit,ready:reachable(submit)};
}
if(passwords.length || /^\/login\/?$/i.test(location.pathname)) return null;
const header=all(document,'header button,nav button,[role=banner] button,.app-header button,.header button')
    .filter(el=>rendered(el) && !el.closest('form,a,'+dialogs));
if(header.some(el=>labels(el).some(t=>/^(?:log\s*in|sign\s*(?:up|in)|register)$/i.test(t)))) return null;
const storeButton=unique(header.filter(el=>exact(el,/^(?:get coins|coin store)$/i) && !social(el)));
const stores=layers.filter(el=>el.matches('.free-coin-dialog') ||
    (/claim free rewards/i.test(text(el)) && el.querySelector('.free-reward-card')));
const store=stores.length>0;
const member=store || !!storeButton || (/^\/lobby(?:\/|$)/i.test(location.pathname) &&
    (header.some(btn=>exact(btn,/^(?:my account|sign out|log out)$/i)) ||
     layers.some(el=>/your daily bonus is ready|go to (?:the )?coin store/i.test(text(el)))));
if(stage==='signed-in') return member;
if(!member) return null;
if(stage==='collect'){
    const btn=arguments[1], card=btn.closest('.free-reward-card');
    return !!card && stores.some(el=>el.contains(card)) &&
        all(card,'.free-reward-card__title,h1,h2,h3,h4').some(el=>/^daily bonus$/i.test(text(el))) &&
        !btn.closest('form,a') && !social(btn) && !/google|connect with/i.test(text(card)) &&
        exact(btn,/^collect$/i) && reachable(btn);
}
const choices=new Set();
for(const layer of layers){
    if(layer.matches('.free-coin-dialog') || layer.querySelector('.free-reward-card')) continue;
    const copy=text(layer);
    const ready=/your daily bonus is ready|go to (?:the )?coin store|uncover and collect your reward/i.test(copy);
    const promo=/(?:connect|sign in|log in|continue) (?:with |your )?google|google rewards|google grab|special offer|limited.time offer|spin\s*storm challenge|welcome back offer|sale ends|prize pool breakdown/i.test(copy);
    if(!ready && !promo || /congratulations|already claimed|successfully claimed|cookie preferences/i.test(copy)) continue;
    const buttons=all(layer,'button,[role=button]').filter(el=>!el.closest('a,form') && reachable(el) && !social(el));
    const open=buttons.filter(el=>exact(el,/^(?:go to (?:the )?)?coin store$/i));
    if(ready && open.length===1 && !store){choices.add(open[0]);continue;}
    for(const btn of buttons){
        if(exact(btn,/^(?:[×✕✖x]|close|dismiss|no thanks|not now)(?: (?:popup|modal|dialog|offer))?$/i) ||
           (!labels(btn).length && btn.matches('.close,.close-button,.modal-close,[class*="__close"],[data-testid="close"]')))
            choices.add(btn);
    }
}
if(choices.size) return choices.size===1 ? {popup:[...choices][0]} : null;
if(store) return {store:true};
return storeButton && reachable(storeButton) ? {open:storeButton} : null;
"""
