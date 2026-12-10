"""Read Sportzino's signed-in balance switcher without using the Coin Store."""

import time

from sportzino_rewards import REWARDS_DOM


# Reuse the first-party/protected-surface check. All amount and mode evidence
# then comes from a small signed-in header region, not store/body text.
WALLET_DOM = (
    "const safety = (function () {\n" + REWARDS_DOM + "\n}).call(null,'wallet-guard');\n"
    + r"""
if (safety?.stage !== 'wallet-safe') return {state:'protected'};
if (!/^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?(?:(?:lobby|slots|games|casino(?:\/(?:lobby|slots|games))?|coin[-_]?store|free[-_]?rewards)\/?)?$/i.test(location.pathname))
    return {state:'fallback'};
const normalize=value=>String(value||'').replace(/\s+/g,' ').trim();
const query=(root,selector)=>[...root.querySelectorAll(selector)];
const word=el=>normalize(el.innerText ?? el.textContent);
const visible=el=>{
    if(!el || !el.getClientRects().length || el.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    for(let node=el;node && node!==document.body;node=node.parentElement){
        const style=getComputedStyle(node);
        if(style.display==='none' || style.visibility!=='visible' || Number(style.opacity)===0) return false;
    }
    return true;
};
const privateArea='footer,article,form,a,[role="dialog"],[aria-modal="true"],[role="alertdialog"],dialog,'+
    '[class*="promo" i],[class*="package" i],[class*="jackpot" i],[class*="payment" i],[class*="checkout" i]';
const roots='header,nav,[role="banner"],[class*="header-auth" i],[data-sentry-component="HeaderAuth"],'+
    '[data-sentry-component="BalanceSwitcher"],[data-testid="balance-switcher"]';
const control='button,[role="button"],[role="switch"],[role="tab"],[role="radio"]';
const container='[class*="balance-switcher" i],[data-sentry-component*="BalanceSwitcher" i],'+
    '[role="tablist"],[role="radiogroup"],[data-testid*="currency-switch" i]';
const exactButton='button.balance-switcher-button,button[data-sentry-component="BalanceSwitcherButton"]';
const liveCounter='.balance-switcher-button-number-count-up';
const counters='[data-sentry-component="FitBalance"],'+
    '[data-testid="sc-wallet-balance"],[data-testid="balance-number"],[class~="textDecimals"],output';
const placeholder='[class*="placeholder" i],[data-placeholder="true"],[aria-busy="true"]';
const danger=/\b(?:buy|purchase|payment|deposit|checkout|redeem|cashier|withdraw|confirm|claim|collect|play|offer|promo|bonus|package)\b/i;
const texts=el=>[el.getAttribute('aria-label'),el.title,el.getAttribute('data-currency'),word(el)].map(normalize);
const modeText=input=>{
    const value=input.replace(/^(?:(?:switch to|show|view) )/i,'');
    if(/^(?:sc|sweep(?:s|stakes)?(?: coins?| cash| credits?))$/i.test(value)) return 'sc';
    if(/^(?:gc|gold(?:en)?(?: coins?))$/i.test(value)) return 'gc';
    return '';
};
const badgeKind=el=>{
    const labels=[...texts(el),...query(el,'img[alt],svg[aria-label],[role="img"][aria-label]').slice(0,12)
        .filter(visible).map(e=>normalize(e.getAttribute('alt') || e.getAttribute('aria-label')))];
    const values=new Set(labels.map(modeText).filter(Boolean));
    if(el.matches('button.balance-switcher-button-fc')) values.add('sc');
    if(el.matches('button.balance-switcher-button-gc')) values.add('gc');
    return values.size===1 ? [...values][0] : '';
};
const explicit=el=>{
    for(const attr of ['aria-selected','aria-pressed','aria-checked','data-selected']){
        const value=el.getAttribute(attr);
        if(value==='true' || value==='false') return value==='true';
    }
    if(el.matches('.active,.is-active,.selected,[data-state="active"],[data-state="checked"]')) return true;
    if(el.matches('.inactive,[data-state="inactive"],[data-state="unchecked"]')) return false;
    return null;
};
const selected=(el,group)=>{
    for(let node=el;node && node!==group;node=node.parentElement){
        const value=explicit(node);
        if(value!==null) return value;
    }
    // In the observed Sportzino header only the viewing currency button grows.
    if(el.matches(exactButton) && el.classList.contains('balance-switcher-button-can-grow')) return true;
    return null;
};
const number=raw=>{
    if(!/^(?:\d{1,9}|\d{1,3}(?:(?:,| )\d{3}){1,2})(?:\.\d{1,2})?$/.test(raw)) return null;
    const value=Number(raw.replace(/[, ]/g,''));
    return Number.isFinite(value) && value>=0 && value<=100000000 ? value : null;
};
const parsed=raw=>number(normalize(raw).replace(/(\d)\s*\.\s*(\d)/g,'$1.$2'));
const liveNumber=el=>{
    const seen=new Set();
    for(const n of query(el,liveCounter)){
        if(!visible(n) || n.closest(placeholder)) continue;
        const value=parsed(word(n));
        if(value!==null) {seen.add(value);continue;}
        const fragments=query(n,'span,output').filter(child=>visible(child) && !child.children.length &&
            !child.closest(placeholder)).map(child=>parsed(word(child))).filter(v=>v!==null);
        if(new Set(fragments).size>1) return {value:null,conflict:true};
    }
    return {value:seen.size===1?[...seen][0]:null,conflict:seen.size>1};
};
const markedNumber=el=>{
    // The active count-up is authoritative; the sizing placeholder may be
    // present with another value during React's animation.
    const live=liveNumber(el);
    if(live.conflict || live.value!==null) return live;
    if(query(el,liveCounter).length) return {value:null,conflict:false};
    const seen=new Set();
    const known=query(el,counters).slice(0,25);
    for(const n of known){
        if(!visible(n) || n.closest(placeholder)) continue;
        // Prefer the complete rendered counter, including split decimals.
        // When a wrapper also contains a width placeholder, read only its
        // visible numeric descendants instead of using combined text.
        const whole=n.querySelector(placeholder) ? null : parsed(word(n));
        if(whole!==null){
            seen.add(whole);
            continue;
        }
        for(const part of query(n,'span,output').slice(0,14)){
            if(!visible(part) || part.closest(placeholder) || part.querySelector(placeholder)) continue;
            const value=parsed(word(part));
            if(value!==null) seen.add(value);
        }
    }
    if(!seen.size && !known.length){
        // The containing control is already the uniquely selected SC wallet
        // in a trusted header. Recover a renamed number wrapper without using
        // another balance, a placeholder, or an arbitrary value on the page.
        for(const leaf of query(el,'span,output,div').slice(0,35)){
            if(leaf.children.length || !visible(leaf) || leaf.closest(placeholder)) continue;
            const value=parsed(word(leaf));
            if(value!==null) seen.add(value);
        }
        if(!seen.size && !el.querySelector(placeholder)){
            const compact=word(el).match(/^(?:SC|sweep(?:s|stakes)? coins?)\s*([\d,. ]+)$/i);
            const value=compact ? parsed(compact[1]) : null;
            if(value!==null) seen.add(value);
        }
    }
    return {value:seen.size===1 ? [...seen][0] : null,conflict:seen.size>1};
};
const isSafe=el=>visible(el) && !el.closest(privateArea) && !el.disabled &&
    !el.closest('[disabled],[aria-disabled="true"]') && !el.hasAttribute('formaction') &&
    !el.hasAttribute('data-href') && (!el.hasAttribute('type') || el.getAttribute('type')==='button') &&
    !danger.test(texts(el).join(' '));
const hit=el=>{
    const b=el.getBoundingClientRect();
    const front=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
    return !!front && el.contains(front) && getComputedStyle(el).pointerEvents!=='none';
};
const all=query(document,roots).slice(0,45).filter(el=>visible(el) && !el.closest(privateArea));
const signOut=/^(?:log in|login|sign in|sign up|register|join now)$/i;
const account=/^(?:coin store|inbox|my account|profile|account menu|logout|log out|sign out|open account)$/i;
if(all.some(root=>query(root,control+',a').slice(0,100).some(el=>visible(el) && texts(el).some(t=>signOut.test(t)))))
    return {state:'protected'};
const pairs=[], solitary=new Map(), nativeSC=new Map();
for(const root of all){
    const controls=query(root,control).slice(0,150).filter(isSafe);
    const signedIn=controls.some(el=>texts(el).some(t=>account.test(t))) ||
        query(root,'a').slice(0,50).some(el=>visible(el) && texts(el).some(t=>account.test(t)));
    const sweep=controls.filter(el=>badgeKind(el)==='sc');
    const gold=controls.filter(el=>badgeKind(el)==='gc');
    for(const sc of sweep){
        if(!sc.matches(exactButton) || !sc.querySelector(liveCounter) ||
            selected(sc,sc.parentElement)!==true ||
            gold.some(el=>selected(el,el.parentElement)===true)) continue;
        nativeSC.set(sc,liveNumber(sc));
    }
    for(const sc of sweep) for(const gc of gold){
        let group=sc.parentElement;
        for(let i=0;group && root.contains(group) && !group.contains(gc) && i<5;i++) group=group.parentElement;
        if(!group || !root.contains(group) || !group.contains(gc) || group.children.length>12 ||
            controls.filter(el=>group.contains(el) && badgeKind(el)).length!==2) continue;
        const exact=sc.matches(exactButton) && gc.matches(exactButton) && sc.querySelector('.balance-switcher-button-numbers');
        if(!exact && !group.matches(container) && !sc.closest(container)) continue;
        if(!exact && !signedIn) continue;
        const scActive=selected(sc,group), gcActive=selected(gc,group);
        if(pairs.some(p=>p.sc===sc && p.gc===gc)) continue;
        if(scActive===true && gcActive===true) return {state:'conflict'};
        const groupMode=modeText(normalize(group.getAttribute('data-active-currency')));
        const active=scActive===true && gcActive!==true ? 'sc' : gcActive===true && scActive!==true ? 'gc' : groupMode;
        if(!active || (groupMode && groupMode!==active) ||
            (active==='sc' && scActive===false) || (active==='gc' && gcActive===false)) continue;
        const details=active==='sc' ? markedNumber(sc) : {};
        pairs.push({sc,gc,active,...details});
    }
    // A compact responsive header can render only the selected button.
    if(signedIn && sweep.length===1 && !gold.length){
        const sc=sweep[0];
        if(sc.matches(exactButton) && sc.querySelector('.balance-switcher-button-numbers') &&
            selected(sc,sc.parentElement)===true) solitary.set(sc,markedNumber(sc));
    }
}
if(pairs.length>1 || nativeSC.size>1 || (!pairs.length && solitary.size>1)) return {state:'conflict'};
if(pairs.length===1){
    const row=pairs[0];
    if(row.conflict || nativeSC.size && !nativeSC.has(row.sc)) return {state:'conflict'};
    const button=row.active==='gc' ? row.sc : row.gc;
    // An overlaid or offscreen control can be observed but not changed.
    // Never use a generic toggle or click through an unknown dialog.
    const overlay=query(document,'[role="dialog"],[aria-modal="true"],dialog[open]').some(visible);
    return {state:'ready',active:row.active,amount:row.value ?? null,
        switchable:!overlay && hit(button) ? button : null};
}
if(nativeSC.size===1){
    const row=[...nativeSC.values()][0];
    return row.conflict ? {state:'conflict'} : {state:'ready',active:'sc',amount:row.value,switchable:null};
}
if(solitary.size===1){
    const row=[...solitary.values()][0];
    return row.conflict ? {state:'conflict'} : {state:'ready',active:'sc',amount:row.value, switchable:null};
}
return {state:'fallback'};
"""
)


def read_sportzino_wallet(driver, *, allow_display_switch=False, pause=time.sleep):
    """Return a stable header SC total, never a placeholder, price, or GC."""

    def observe():
        try:
            payload = driver.execute_script(WALLET_DOM)
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    last = None
    streak = 0
    switched = False
    try:
        for attempt in range(8):
            if attempt:
                pause(0.22)
            reading = observe()
            state = reading.get("state")
            if state in {"protected", "conflict"}:
                return None, state
            if (state == "ready" and reading.get("active") == "gc" and
                    allow_display_switch and not switched and reading.get("switchable") is not None):
                try:
                    reading["switchable"].click()
                except Exception:
                    return None, "fallback"
                switched = True
                continue
            value = reading.get("amount")
            if (state != "ready" or reading.get("active") != "sc" or
                    isinstance(value, bool) or not isinstance(value, (int, float)) or
                    not 0 <= value <= 100000000):
                last, streak = None, 0
                continue
            streak = streak + 1 if value == last else 1
            last = value
            if streak >= (3 if switched else 2):
                return value, "ready"
        return None, "fallback"
    finally:
        if switched:
            reading = observe()
            if reading.get("state") == "ready" and reading.get("active") == "sc" and reading.get("switchable") is not None:
                try:
                    reading["switchable"].click()
                except Exception:
                    pass
