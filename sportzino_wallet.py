"""Read an explicitly identified SC/GC switcher in a signed-in lobby header."""

import time

from sportzino_rewards import REWARDS_DOM


# Reuse the first-party/protected-surface check. All amount and mode evidence
# then comes from a small signed-in header region, not store/body text.
_SWITCHER_CONTEXT = r"""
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
"""

_SWITCHER_DOM = r"""
const privateArea='footer,article,form,a,[role="dialog"],[aria-modal="true"],[role="alertdialog"],dialog,'+
    '[class*="promo" i],[class*="package" i],[class*="jackpot" i],[class*="payment" i],[class*="checkout" i]';
const roots='header,nav,[role="banner"],[class*="header-auth" i],[data-sentry-component="HeaderAuth"]'+
    (reelZappy ? ',[class*="header" i],[data-testid="top-bar"],[data-sentry-component*="Header" i]' : ',[data-sentry-component="BalanceSwitcher"],[data-testid="balance-switcher"]');
const control='button,[role="button"],[role="switch"],[role="tab"],[role="radio"]';
const container='[class*="balance-switcher" i],[data-sentry-component*="BalanceSwitcher" i],'+
    '[role="tablist"],[role="radiogroup"],[data-testid*="currency-switch" i]'+
    (reelZappy ? ',[class*="currency-switch" i],[class*="currency-toggle" i],[class*="coin-switch" i],[data-testid*="currency-toggle" i],[data-testid*="coin-switch" i]' : '');
const exactButton='button.balance-switcher-button,button.balance-switcher-button-fc,button.balance-switcher-button-gc,'+
    '[role="button"].balance-switcher-button,[data-sentry-component="BalanceSwitcherButton"]';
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
    const labels=[...texts(el),...query(el,'img[alt],svg[aria-label],[role="img"][aria-label],[data-currency],svg title').slice(0,12)
        .filter(visible).map(e=>normalize(e.getAttribute('alt') || e.getAttribute('aria-label') || e.getAttribute('data-currency') || e.textContent))];
    const values=new Set(labels.map(modeText).filter(Boolean));
    if(el.matches('.balance-switcher-button-fc')) values.add('sc');
    if(el.matches('.balance-switcher-button-gc')) values.add('gc');
    const t=word(el).match(/^(SC|GC)(?:\s+|(?=\d))[\d,. ]+$/i);
    if(t) values.add(t[1].toLowerCase());
    if(reelZappy && el.matches('.balance-switcher-button-sc')) values.add('sc');
    if(el.matches(exactButton) || (reelZappy && el.closest(container))){
        for(const node of query(el,'svg use,img[src]').filter(visible).slice(0,10)){
            const ref=node.getAttribute('href') || node.getAttribute('xlink:href') || node.getAttribute('src') || '';
            const asset=ref.split(/[\\/#]/).pop().split('?')[0];
            const tag=asset.match(/^(?:(?:icon|coin|currency)[-_])?(sc|gc)(?:[-_](?:coin|mobile|desktop|small|large|icon))?(?:\.(?:svg|png|webp))?$/i);
            if(tag) values.add(tag[1].toLowerCase());
        }
    }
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
const stage=rewardView('observe');
if(stage?.kind==='social-connect'){
    const dismiss=rewardView('dismiss');
    // The wallet may be the first observer after a late promo mounts.
    return {state:'social-overlay',dismiss:dismiss?.nodeType===1 ? dismiss : null};
}
// React can render the switcher in a separate portal rather than under nav.
// Discover native wrappers from both currency controls; never trust a loose
// count-up elsewhere on the page, which might be a social reward or jackpot.
if(!reelZappy && (stage?.stage==='lobby' || stage?.stage==='rewards')){
    for(const sc of query(document,exactButton).filter(el=>isSafe(el) && badgeKind(el)==='sc').slice(0,12)){
        let group=sc.parentElement;
        for(let i=0;group && i<4;i++,group=group.parentElement){
            if(group.matches('body,main,article,footer,[role="main"]') || group.closest(privateArea)) break;
            if(group.getBoundingClientRect().height<=150 && query(group,exactButton).some(el=>
                isSafe(el) && badgeKind(el)==='gc')){
                if(!all.some(root=>root.contains(group))) all.push(group);
                break;
            }
        }
    }
}
const signOut=/^(?:log in|login|sign in|sign up|register|join now)$/i;
const account=/^(?:coin store|inbox|my account|profile|account menu|logout|log out|sign out|open account)$/i;
if(all.some(root=>query(root,control+',a').slice(0,100).some(el=>visible(el) && texts(el).some(t=>signOut.test(t)))))
    return {state:'protected'};
// Reel Zappy has one binary switch, a readout and a separate purchase button.
// Never select by button index. The toggle label names BOTH currencies.
if(reelZappy){
    const overlays=dialogsForWallet();
    const native='.rz-currency-switch,[data-sentry-component="RzCurrencySwitch"]';
    const candidates=new Set(query(document,native+',[role="group"][aria-label="Wallet" i]'));
    // A renamed outer wrapper can still be identified from its amount and switch.
    for(const field of query(document,'.rz-currency-switch__amount').filter(visible)){
        const parent=field.closest('button')?.parentElement;
        if(parent && !field.closest(native) && parent.querySelector('.rz-currency-switch__toggle'))
            candidates.add(parent);
    }
    const groups=[...candidates].filter(g=>visible(g) && g.closest(roots) &&
        (g.matches(native) || g.querySelector('button[role="switch"],.rz-currency-switch__toggle')) &&
        !g.closest(privateArea+',.app-dialog,.free-reward-card') && g.getBoundingClientRect().top<160);
    if(groups.length>1) return {state:'conflict'};
    if(groups.length===1){
        const g=groups[0];
        const toggles=query(g,'.rz-currency-switch__toggle,button[role="switch"]').filter(visible);
        const balances=query(g,'button').filter(b=>visible(b) &&
            (b.matches('.rz-currency-switch__balance,button[aria-label$=" balance" i]') ||
             b.querySelector('.rz-currency-switch__amount')));
        if(toggles.length>1 || balances.length>1) return {state:'conflict'};
        const toggle=toggles[0], balance=balances[0];
        if(!balance || balance===toggle || balance.closest('form,a') || danger.test(texts(balance).join(' ')))
            return {state:'fallback'};
        const modes=new Set();
        const add=raw=>{
            const value=modeText(normalize(raw));
            if(value) modes.add(value);
        };
        if(g.matches('.rz-currency-switch--sc')) modes.add('sc');
        if(g.matches('.rz-currency-switch--gc')) modes.add('gc');
        add(normalize(balance.getAttribute('aria-label')).replace(/ balance$/i,''));
        add(balance.getAttribute('data-currency'));
        for(const code of query(balance,'.rz-currency-switch__code,[data-text]').filter(visible)){
            add(code.getAttribute('data-text'));
            add(word(code));
        }
        const full=word(balance).match(/^(SC|GC)\s*([\d,. ]+)$/i);
        if(full) add(full[1]);
        // Ignore intermediate React frames until the readout and switch agree.
        if(modes.size!==1) return {state:'fallback'};
        const active=[...modes][0];
        const checked=toggle?.getAttribute('aria-checked');
        const label=normalize(toggle?.getAttribute('aria-label'));
        const hint=label.split(/[.,]?\s*switch to\s+/i);
        const current=modeText(hint[0]), next=modeText(hint[1] || '');
        if((checked==='true' && active!=='sc') || (checked==='false' && active!=='gc') ||
            (current && current!==active) || next===active) return {state:'fallback'};
        const safeToggle=toggle && toggle.matches('button') && toggle!==balance &&
            !toggle.matches('.rz-currency-switch__add') && !toggle.form && isSafe(toggle) &&
            !/\b(?:get|add|shop|store|connect|subscribe)\b/i.test(texts(toggle).join(' ')) &&
            (toggle.matches('.rz-currency-switch__toggle') || (current && next)) &&
            (checked==='true' || checked==='false' || (current && next));
        if(overlays && active==='gc') return {state:'fallback',switchable:null,overlay:true};
        const switchable=!overlays && safeToggle && hit(toggle) ? toggle : null;
        let amount=null;
        if(active==='sc' && !balance.closest(placeholder)){
            const counters=query(balance,'.rz-currency-switch__amount').filter(n=>visible(n) && !n.closest(placeholder));
            const values=new Set();
            for(const n of counters){
                if(n.querySelector(placeholder)) continue;
                const value=parsed(word(n));
                if(value!==null) values.add(value);
                else {
                    const leaves=query(n,'span,output').filter(part=>visible(part) && !part.children.length);
                    if(leaves.length===1 && parsed(word(leaves[0]))!==null) values.add(parsed(word(leaves[0])));
                }
            }
            if(!counters.length && !balance.querySelector(placeholder+',.rz-currency-switch__amount')){
                // Renamed wrapper: require a single numeric total inside the balance button.
                const value=parsed(full ? full[2] : word(balance));
                if(value!==null) values.add(value);
            }
            if(values.size>1) return {state:'conflict'};
            amount=[...values][0] ?? null;
        }
        return {state:'ready',active,amount,switchable,overlay:overlays};
    }
    if(overlays) return {state:'fallback',switchable:null,overlay:true};
}
// Reel Zappy can put the live label and total beside both currency tabs.
// Require an explicit matching unit in a compact wallet, outside either tab.
const sharedDisplay=(group,sc,gc)=>{
    const values=new Map();
    for(const node of query(group,'span,div,output,strong').slice(0,60)){
        if(!visible(node) || sc.contains(node) || gc.contains(node) || node.contains(sc) || node.contains(gc) || node.closest(placeholder) ||
            node.querySelector(placeholder) || node.closest(privateArea)) continue;
        const m=word(node).match(/^(SC|GC)\s*([\d,. ]+)$/i);
        const amount=m && parsed(m[2]);
        if(amount!==null) values.set(m[1].toLowerCase()+':'+amount,{mode:m[1].toLowerCase(),amount});
    }
    return values.size>1 ? {conflict:true} : [...values.values()][0] || {};
};
const pairs=[], solitary=new Map(), nativeSC=new Map(), labelledSC=new Set();
for(const root of all){
    if(reelZappy && root.getBoundingClientRect().top>160) continue;
    const controls=query(root,control).slice(0,150).filter(isSafe);
    const signedIn=controls.some(el=>texts(el).some(t=>account.test(t))) ||
        query(root,'a').slice(0,50).some(el=>visible(el) && texts(el).some(t=>account.test(t))) ||
        (reelZappy && query(root,'button.coin-store-button,button,[role="button"],.coin-store-button,a').some(el=>
            visible(el) && !el.closest('form,dialog,[role="dialog"],.app-dialog') &&
            (el.matches('button.coin-store-button') || texts(el).some(t=>/^get\s*coins$/i.test(t)))));
    if(reelZappy && !signedIn) continue;
    const sweep=controls.filter(el=>badgeKind(el)==='sc');
    const gold=controls.filter(el=>badgeKind(el)==='gc');
    if(reelZappy && !gold.length && !sweep.length){
        // Read-only layout with an explicit unit and no currency tabs.
        for(const field of query(root,'[data-testid="sc-wallet-balance"],[class*="wallet" i],[class*="balance" i],output').slice(0,40)){
            if(!visible(field) || field.closest(privateArea+',.app-dialog,.free-reward-card,'+placeholder) ||
                field.querySelector(placeholder) || field.getBoundingClientRect().height>100) continue;
            const m=word(field).match(/^SC\s*([\d,. ]+)$/i);
            if(m && parsed(m[1])!==null) labelledSC.add(parsed(m[1]));
        }
    }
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
        const exact=sc.matches(exactButton) && gc.matches(exactButton);
        // On the lobby screenshot GC can be expanded while SC is only an
        // icon (no number subtree at all). The native pair still proves
        // that SC is a display switch, not a claim or purchase control.
        if(!exact && !group.matches(container) && !sc.closest(container)) continue;
        if(!exact && !signedIn) continue;
        const scActive=selected(sc,group), gcActive=selected(gc,group);
        if(pairs.some(p=>p.sc===sc && p.gc===gc)) continue;
        if(scActive===true && gcActive===true) return {state:'conflict'};
        const groupMode=modeText(normalize(group.getAttribute('data-active-currency')));
        // Some responsive headers omit selected state but only render the
        // expanded side's counter. A placeholder or plain badge is not live.
        const scLive=exact ? liveNumber(sc) : {};
        const gcExpanded=exact && query(gc,liveCounter).some(n=>visible(n) && !n.closest(placeholder) &&
            /^\d[\d,. ]*$/.test(word(n)));
        const scExpanded=scLive.value!=null || scLive.conflict;
        const inferred=exact && scExpanded!==gcExpanded ? (scExpanded ? 'sc' : 'gc') : '';
        // Some headers put the numeric readout immediately outside the tab list.
        const walletScope=reelZappy && group.closest('[class*="wallet" i],[class*="balance-switcher" i],[data-testid="balance-switcher"]');
        const panel=walletScope && root.contains(walletScope) && walletScope.getBoundingClientRect().height<=150
            ? walletScope : group;
        const display=reelZappy && (panel!==group || group.matches(container)) ? sharedDisplay(panel,sc,gc) : {};
        if(display.conflict) return {state:'conflict'};
        const active=scActive===true && gcActive!==true ? 'sc' : gcActive===true && scActive!==true ? 'gc' : groupMode || inferred || display.mode;
        if(!active || (groupMode && groupMode!==active) ||
            (active==='sc' && scActive===false) || (active==='gc' && gcActive===false)) continue;
        const details=active==='sc' ? markedNumber(sc) : {};
        if(display.mode && display.mode!==active) continue;
        if(active==='sc' && display.mode==='sc'){
            if(details.value!=null && details.value!==display.amount) return {state:'conflict'};
            details.value=display.amount;
        }
        pairs.push({sc,gc,active,...details});
    }
    // A compact responsive header can render only the selected button.
    if(signedIn && sweep.length===1 && !gold.length){
        const sc=sweep[0];
        const recognized=(sc.matches(exactButton) && sc.querySelector('.balance-switcher-button-numbers')) ||
            (reelZappy && sc.closest(container));
        if(recognized && selected(sc,sc.parentElement)===true) solitary.set(sc,markedNumber(sc));
    }
}
if(labelledSC.size>1) return {state:'conflict'};
if(labelledSC.size===1 && !pairs.length && !nativeSC.size && !solitary.size)
    return {state:'ready',active:'sc',amount:[...labelledSC][0],switchable:null};
if(pairs.length>1 || nativeSC.size>1 || (!pairs.length && solitary.size>1)) return {state:'conflict'};
if(pairs.length===1){
    const row=pairs[0];
    if(row.conflict || nativeSC.size && !nativeSC.has(row.sc)) return {state:'conflict'};
    const button=row.active==='gc' ? row.sc : row.gc;
    // An overlaid or offscreen control can be observed but not changed.
    // Never use a generic toggle or click through an unknown dialog.
    const overlay=stage?.stage==='promo' || stage?.stage==='inbox' ||
        query(document,'[role="dialog"],[aria-modal="true"],dialog[open]'+
            (reelZappy ? ',.app-dialog,[class*="retarget" i],[class*="popup-overlay" i],[class*="promo-modal" i]' : '')).some(visible);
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

WALLET_DOM = (
    "const reelZappy=false; const rewardView=(function () {\n" + REWARDS_DOM
    + "\n});\nif(rewardView('wallet-guard')?.stage!=='wallet-safe') return {state:'protected'};\n"
    + _SWITCHER_CONTEXT + _SWITCHER_DOM
)

# Do not run Sportzino's rewards navigation or popup actions on its sister
# site. Read only a verified Reel Zappy header and the ordinary SC/GC switcher.
_REELZAPPY_GUARD = r"""
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
    !['reelzappy.com','www.reelzappy.com'].includes(location.hostname) ||
    /\/(?:login|log-in|sign-?in|register|sign-?up|auth|checkout|payment|deposit|cashier|redeem|verify|verification|blocked|accessdenied|captcha)(?:\/|$)/i.test(location.pathname))
    return {state:'protected'};
const rewardView=()=>null;
const reelZappy=true;
const dialogsForWallet=()=>query(document,'[role="dialog"],[role="alertdialog"],[aria-modal="true"],dialog[open],'+
    '.app-dialog,.dialog-modal,.rag-popup,.modal,.popup,.daily-bonus-popup,.daily-bonus-modal,.challenge-modal,'+
    '.coin-store-modal,.coin-store-dialog,[class*="retarget" i],[class*="popup-overlay" i],[class*="promo-modal" i]').some(el=>{
        if(!visible(el)) return false;
        // Leave a non-modal cookie banner alone. The toggle still has to pass hit testing.
        const banner=el.getAttribute('aria-modal')!=='true' && !el.matches('dialog[open]') &&
            /\b(?:we value your privacy|cookie preferences|we use cookies)\b/i.test(word(el)) &&
            /\b(?:manage cookies|accept all|reject all)\b/i.test(word(el));
        return !banner;
    });
"""
_REELZAPPY_PAGE_GUARD = r"""
const protectedSurface='input[type="password"],input[autocomplete="one-time-code"],input[autocomplete^="cc-" i],'+
    '#challenge-form,iframe[title*="verify" i],iframe[title*="captcha" i],iframe[title*="challenge" i],'+
    'iframe[src*="challenges.cloudflare.com" i],iframe[src*="hcaptcha.com" i],iframe[src*="/recaptcha/api2/anchor" i],'+
    '[data-testid="checkout-modal"],[data-testid="payment-modal"]';
const requiredText=/\b(?:verify (?:that )?you are human|verify your (?:identity|location|age|account)|order summary|payment (?:method|details)|responsible (?:play|gaming)|self.exclusion|reality check|access denied|(?:identity|location|age|account|security) verification|sorry, you (?:have been|are) blocked|session (?:has )?expired)\b/i;
if(/^(?:just a moment|access denied|403 forbidden|security verification|request blocked)\b/i.test(document.title) ||
    query(document,protectedSurface).some(visible) ||
    query(document,'h1,h2,[role="alert"],[role="dialog"],[aria-modal="true"],dialog[open],.app-dialog,.modal,.popup,[role="alertdialog"]').some(
        el=>visible(el) && requiredText.test(word(el).slice(0,2000)))) return {state:'protected'};
"""

REELZAPPY_WALLET_DOM = _REELZAPPY_GUARD + _SWITCHER_CONTEXT + _REELZAPPY_PAGE_GUARD + _SWITCHER_DOM


def read_sportzino_wallet(driver, *, allow_display_switch=False, pause=time.sleep):
    """Return a stable header SC total, never a placeholder, price, or GC."""
    return _read_switcher_wallet(driver, WALLET_DOM, allow_display_switch=allow_display_switch, pause=pause)


def read_reelzappy_wallet(driver, *, allow_display_switch=False, pause=time.sleep):
    """Read the visible Reel Zappy header using its own origin and access guard."""
    return _read_switcher_wallet(driver, REELZAPPY_WALLET_DOM, allow_display_switch=allow_display_switch, pause=pause)


def _read_switcher_wallet(driver, script, *, allow_display_switch, pause):
    def observe():
        try:
            payload = driver.execute_script(script)
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    def clear_promotion():
        # Reuse the claim adapter's scoped X detection. No CTA, store or consent clicks.
        nonlocal dismissals
        if not allow_display_switch or dismissals >= 5:
            return False
        from reelzappy_dom import REELZAPPY_DOM
        try:
            close = driver.execute_script(REELZAPPY_DOM, "dismiss")
            if not callable(getattr(close, "click", None)):
                return False
            dismissals += 1
            close.click()
            return True
        except Exception:
            return False

    last = None
    streak = 0
    switched = False
    dismissals = 0
    try:
        reel = script is REELZAPPY_WALLET_DOM
        for attempt in range(24 if reel else 15):
            if attempt:
                pause(0.22)
            reading = observe()
            state = reading.get("state")
            if state in {"protected", "conflict"}:
                return None, state
            if reel and state == "fallback" and reading.get("overlay"):
                last, streak = None, 0
                if clear_promotion():
                    pause(0.18)
                elif not allow_display_switch or attempt >= 5:
                    return None, "fallback"
                continue
            if state == "social-overlay":
                if not allow_display_switch:
                    return None, state
                last, streak = None, 0
                if allow_display_switch and dismissals < 3 and reading.get("dismiss") is not None:
                    try:
                        reading["dismiss"].click()
                        dismissals += 1
                    except Exception:
                        dismissals = 3
                continue
            if (state == "ready" and reading.get("active") == "gc" and
                    allow_display_switch and not switched and reading.get("switchable") is not None):
                try:
                    reading["switchable"].click()
                except Exception:
                    return None, "fallback"
                switched = True
                last, streak = None, 0
                continue
            value = reading.get("amount")
            if (state != "ready" or reading.get("active") != "sc" or
                    isinstance(value, bool) or not isinstance(value, (int, float)) or
                    not 0 <= value <= 100000000):
                last, streak = None, 0
                continue
            streak = streak + 1 if value == last else 1
            last = value
            # Require a full run of stable SC samples. Time spent handling a
            # popup or waiting for the GC label to change cannot count.
            required = (5 if reel else 3) if switched else 2
            if streak >= required:
                return value, "ready"
        return None, "social-overlay" if state == "social-overlay" else "fallback"
    finally:
        if switched:
            # Reacquire a freshly rendered toggle after each overlay. A binary
            # switch must never be clicked twice when the first click is delayed.
            for attempt in range(6 if reel else 1):
                if attempt:
                    pause(0.22)
                reading = observe()
                if reading.get("state") in {"protected", "conflict"} or reading.get("active") == "gc":
                    break
                if reel and reading.get("overlay"):
                    clear_promotion()
                    continue
                if reading.get("state") == "ready" and reading.get("active") == "sc" and reading.get("switchable") is not None:
                    try:
                        reading["switchable"].click()
                    except Exception:
                        pass
                    break
