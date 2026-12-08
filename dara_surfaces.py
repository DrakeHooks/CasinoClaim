"""Read-only first-party evidence for Dara account, daily rewards and wallet."""

from datetime import datetime, timezone
import re


DARA_DOM = r"""
const mode=arguments[1] || 'flow';
const normal=s=>String(s||'').replace(/\s+/g,' ').trim();
const text=e=>normal(e?.innerText);
const name=e=>normal(e.getAttribute('aria-label') || text(e) || e.title);
const get=(r,s)=>[...r.querySelectorAll(s)];
const shown=e=>!!e && !!e.getClientRects().length &&
    !e.closest('[hidden],[inert],[aria-hidden="true"]') &&
    getComputedStyle(e).visibility==='visible' &&
    e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})!==false;
const all=(r,s)=>get(r,s).filter(shown);
const enabled=e=>!e.closest(':disabled,[aria-disabled="true"],[aria-busy="true"]');
const point=e=>{
    const b=e.getBoundingClientRect(), x=Math.max(0,b.left), y=Math.max(0,b.top);
    const w=Math.min(innerWidth,b.right)-x, h=Math.min(innerHeight,b.bottom)-y;
    return w>0 && h>0 ? [x+w/2,y+h/2] : null;
};
const hit=e=>{const p=point(e);return !!p && e.contains(document.elementFromPoint(...p));};
const pick=rows=>{
    const top=Math.max(...rows.map(r=>r[1]));
    const best=[...new Set(rows.filter(r=>r[1]===top).map(r=>r[0]))];
    return best.length===1?best[0]:null;
};
const localPath=url=>url.replace(/^\/(?:en|zh|my|vn|th|id|mm)(?=\/|$)/i,'').replace(/\/+$/,'') || '/';
const path=localPath(location.pathname);
const loginPath=/^\/(?:login|log-in|sign-in)$/i.test(path);
if(location.protocol!=='https:' || (location.port && location.port!=='443') ||
    !['daracasino.com','www.daracasino.com'].includes(location.hostname) ||
    (!loginPath && !/^\/(?:lobby(?:gc)?(?:\/[a-z0-9_-]+)?|rewards?|daily[-_](?:bonus|rewards?)|promotions?)?$/i.test(path)))
    return {stage:'off-route'};
const popupCSS='dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"],.modal,.popup,.popup-wrap,'+
    '[data-testid$="-modal"],[data-testid$="-popup"],[data-testid*="lucky-wheel" i]';
const panels=all(document,popupCSS).slice(0,65);
const guard=/(?:^(?:just a moment|access denied|403 forbidden|request blocked|attention required)\b|\b(?:please verify (?:that )?you are human|security (?:check|verification)|access (?:blocked|denied)|captcha|(?:age|location|identity|account|email|phone) verification|verify (?:your )?(?:age|identity|location|email|phone|account)|(?:please |you must )?(?:enable|allow) (?:geolocation|location access)|(?:confirm|select) your (?:location|state|age|identity)|one[- ]time (?:password|code)|verification code|reality check|self.exclusion|responsible (?:gaming|play|gameplay)|updated terms|agree to (?:our|the) terms|confirm (?:your )?(?:purchase|redemption)|order summary|checkout|payment (?:method|details))\b)/i;
const privateInput='input[type="file"],input[autocomplete="one-time-code"],input[autocomplete^="cc-" i],'+
    'input[name="cardNumber" i],iframe[title*="captcha" i],iframe[title*="challenge" i],iframe[title*="payment" i],'+
    'iframe[src*="challenges.cloudflare.com" i],#challenge-form';
if(guard.test(document.title) || all(document,privateInput).length ||
    [...panels,...all(document,'h1,h2,[role="alert"]')].some(e=>guard.test((name(e)+' '+text(e)).slice(0,3000))))
    return {stage:'protected'};
const actionCSS='button,[role="button"],input[type="submit"],a[href]';
const controls=all(document,actionCSS).filter(enabled);
const toolbar='header,[role="banner"],nav,[data-testid="top-bar"],[class*="top-bar" i],[class*="site-header" i],.header-content,.header-top';
const loginLabel=/^(?:log\s?in|sign\s?in)$/i;
const leavesSite=e=>e.tagName==='A' && (e.origin!==location.origin || e.target==='_blank');
const guest=controls.filter(e=>!e.closest(popupCSS+',form') &&
    (e.matches('button.btn-login.top') || e.closest(toolbar) && loginLabel.test(name(e))));
const entry=pick(guest.filter(e=>!leavesSite(e) && hit(e)).map(e=>[e,e.matches('button.btn-login.top')?5:3]));
const passwords=all(document,'input[type="password"]').filter(e=>enabled(e) && !e.readOnly && e.autocomplete!=='new-password');
const forms=[];
for(const password of passwords){
    let scope=password.form || password.closest(".login-box,"+popupCSS);
    if(!scope && loginPath) scope=password.closest('main,[role="main"]');
    if(!scope || scope.getAttribute('action') && new URL(scope.getAttribute('action'),location.href).origin!==location.origin) continue;
    const identity=all(scope,'input[type="email"],input[autocomplete="username"],input[autocomplete="email"],'+
        'input[name="username" i],input[name="email" i]').filter(e=>enabled(e)&&!e.readOnly);
    if(identity.length!==1 || !hit(identity[0]) || !hit(password) || /\b(?:register|create account|reset password)\b/i.test(name(scope).slice(0,400)) &&
        !/\b(?:log\s?in|sign\s?in)\b/i.test(name(scope))) continue;
    const submit=pick(all(scope,'button,input[type="submit"],[role="button"]').filter(e=>
        (loginLabel.test(name(e)) || (e.matches('button.btn-login:not(.top)') && !name(e))))
        .map(e=>[e,e.matches('button.btn-login:not(.top)')?5:3]));
    if(submit) forms.push({email:identity[0],password,submit});
}
if(passwords.length || loginPath || (guest.length && mode==='wallet')) {
    return {stage:'login',form:forms.length===1?forms[0]:null,entry};
}
const dailyTitle=/^(?:your )?(?:daily(?: login)? (?:bonus|reward|prize|(?:(?:free|lucky) )?(?:spin|wheel))|login reward|daily reward wheel)!?$/i;
const dailyMarker='[data-testid="daily-bonus"],[data-testid="daily-reward"],[data-testid="daily-spin"],'+
    '[class*="daily-wheel" i],[class*="daily-bonus" i],[class*="daily-reward" i]';
const isDaily=e=>e.matches(dailyMarker) || dailyTitle.test(normal(e.getAttribute('aria-label'))) ||
    all(e,'h1,h2,h3,h4,[role="heading"],.title,[data-testid*="title"]').slice(0,22).some(h=>dailyTitle.test(text(h))) ||
    all(e,'img[alt]').slice(0,18).some(img=>dailyTitle.test(normal(img.alt)));
const dailyScopes=new Set(all(document,dailyMarker).slice(0,40));
for(const layer of panels) if(isDaily(layer)) dailyScopes.add(layer);
const headingNodes=all(document,'h1,h2,h3,h4,[role="heading"],.title,[data-testid*="title"]').slice(0,90);
for(const h of headingNodes.filter(h=>dailyTitle.test(text(h)))){
    for(let p=h.parentElement,i=0;p && p!==document.body && i<6;p=p.parentElement,i++){
        if(p.matches('main,header,nav,footer') || text(p).length>1200) break;
        if(p.matches(popupCSS) || p.querySelector('.btn-rotate,[role="timer"],[class*="countdown" i]') ||
            all(p,actionCSS).some(e=>/^(?:collect|claim|free spin|spin now)$/i.test(name(e)))){dailyScopes.add(p);break;}
    }
}
const paidRoot=e=>e.matches(".daily-wheel.pay") || !!e.querySelector(".btn-buy");
const needSpend=/\b(?:purchase (?:required|to)|buy (?:more|now|coins|spins)|(?:costs?|spend|bet|wager)\s*(?:is\s*)?\d|(?:spin )?cost per spin|(?:bet|wager) (?:required|amount)|insufficient (?:funds|coins|balance)|spin for \d+\s*(?:sc|gc)|premium spin|paid spin|deposit to|welcome (?:offer|bonus))\b|\$\s*\d/i;
const freeCopy=/\b(?:free (?:daily )?(?:spin|reward)|daily (?:login )?(?:bonus|reward|prize)|login reward|no purchase necessary)\b/i;
const inDaily=e=>[...dailyScopes].find(root=>root.contains(e) && !needSpend.test(text(root).slice(0,1500)));
const visiblePanels=panels.filter(hit).filter(e=>!panels.some(n=>e!==n&&e.contains(n)&&hit(n)));
const foreground=visiblePanels.length===1?visiblePanels[0]:null;
const anotherPopup=visiblePanels.length>1 || (panels.length>0 && !foreground) ||
    (foreground && !isDaily(foreground) && ![...dailyScopes].some(s=>foreground.contains(s)));
const headers=all(document,toolbar).filter(e=>!e.closest('article,main,footer,form,'+popupCSS));
const currency=/^(?:sc|special coins?|sweeps(?:takes)? coins?)$/i;
const valueRule=/^(?:sc\s*)?((?:\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{1,2})?)(?:\s*sc)?$/i;
const amountRows={balance:[],redeemable:[]};
for(const root of headers){
    // Current public frontend: paired GC/SC header switches, with the
    // amount populated for the selected currency only. No offer totals.
    for(const slot of all(root,'.header-switch .header-coin,.header-coin').slice(0,12)){
        if(slot.closest(popupCSS+',form,article')) continue;
        const icon=all(slot,'img[alt]').find(img=>/^SC(?:-select| coin)?$/i.test(normal(img.alt)));
        const rows=all(slot,'.coin-amount').map(e=>valueRule.exec(text(e))).filter(Boolean);
        if(icon && rows.length===1) amountRows.balance.push([Number(rows[0][1].replace(/,/g,'')),6]);
    }
    for(const row of all(root,'.assets-popup .assets-item').slice(0,12)){
        if(!all(row,'h3,h4,[role="heading"]').some(h=>/^redeemable balance$/i.test(text(h)))) continue;
        const amount=all(row,'.scoin').filter(e=>all(e,'img[alt]').some(img=>/^SC(?: coin)?$/i.test(normal(img.alt))));
        const m=amount.length===1 && valueRule.exec(text(amount[0]));
        if(m) amountRows.redeemable.push([Number(m[1].replace(/,/g,'')),6]);
    }
    const scopes=all(root,'[aria-label],[data-currency],[data-testid*="balance" i],[class*="balance" i],'+
        '[class*="wallet" i],button,[role="button"],output').slice(0,150);
    for(const scope of scopes){
        if(scope.closest(popupCSS+',form,article')) continue;
        const label=name(scope);
        const tagged=currency.test(normal(scope.getAttribute('data-currency')));
        const leaf=all(scope,'img[alt],svg[aria-label],[role="img"][aria-label]').slice(0,8)
            .some(i=>currency.test(normal(i.alt || i.getAttribute('aria-label'))));
        const explicit=/\b(?:special coins?|sc|sweeps(?:takes)? coins?)\s*(?:balance|wallet)\b/i.test(label) ||
            /\b(?:balance|wallet)\s*(?:in\s*)?(?:special coins?|sc|sweeps(?:takes)? coins?)\b/i.test(label);
        const typed=/^(?:[a-z-]*sc-balance|special-coins-balance)$/i.test(scope.getAttribute('data-testid')||'');
        if(!(tagged||leaf||explicit||typed) ||
            /\b(?:bonus|reward|minimum|suggested|prize|offer|purchase|deposit)\b|\$/i.test(label)) continue;
        const raw=text(scope).replace(/^(?:(?:redeemable|total|current)\s+)?(?:(?:special|sweeps(?:takes)?) coins?|sc)?\s*(?:balance|wallet)\s*:?\s*/i,'')
            .replace(/^(?:special coins?|sweeps(?:takes)? coins?)\s*/i,'');
        const m=valueRule.exec(raw);
        if(!m) continue;
        const value=Number(m[1].replace(/,/g,''));
        if(!Number.isFinite(value) || value<0 || value>100000000) continue;
        const kind=/\b(?:redeemable|available to redeem|available for redemption)\b/i.test(label) ? 'redeemable' : 'balance';
        amountRows[kind].push([value,tagged||typed?4:explicit?3:2]);
    }
}
const amounts={}, conflicts=[];
for(const [key,rows] of Object.entries(amountRows)){
    rows.splice(0,rows.length,...rows.filter(([v])=>Number.isFinite(v) && v>=0 && v<=100000000));
    const max=Math.max(...rows.map(r=>r[1]));
    const best=[...new Set(rows.filter(r=>r[1]===max).map(r=>r[0]))];
    if(best.length===1) amounts[key]=best[0];
    else if(best.length>1) conflicts.push(key);
}
const member=headers.some(root=>all(root,actionCSS+', [data-testid="account-menu"],[data-testid="profile-menu"]')
    .some(e=>/^(?:(?:my |open )?(?:account|profile|account menu|user menu|wallet)|log\s?out|sign\s?out)$/i.test(name(e)) ||
        e.matches('[data-testid="account-menu"],[data-testid="profile-menu"]')));
const signed=!guest.length && (member || Object.keys(amounts).length>0 ||
    [...dailyScopes].some(e=>e.matches(popupCSS) && isDaily(e) && all(e,'.btn-rotate,button,[role="timer"]').length>0));
if(mode==='wallet'){
    const receiptOnly=foreground?.matches('.award-popup') &&
        all(foreground,'.award-title').some(e=>/^daily bonus$/i.test(text(e)));
    if(anotherPopup && !receiptOnly) return {stage:'overlay'};
    const closeReceipt=receiptOnly && amounts.balance===undefined ? pick(
        all(foreground,'button.btn-cancel').filter(e=>enabled(e) && hit(e) && /^close$/i.test(name(e))).map(e=>[e,4])) : null;
    const switchRows=[];
    if(!panels.length && amounts.balance===undefined && !conflicts.length){
        for(const root of headers){
            for(const e of all(root,'.header-switch .header-coin:not(.focus) img[alt="SC"]').slice(0,8)){
                const bar=e.closest('.header-switch');
                if(hit(e) && all(bar,'.header-coin.focus img[alt]').some(i=>/^GC(?:-select)?$/i.test(i.alt)))
                    switchRows.push([e,4]);
            }
        }
    }
    const toggle=pick(switchRows);
    return signed || toggle || closeReceipt ? {stage:'ready',values:amounts,conflicts,toggle,closeReceipt} : {stage:'guest'};
}
if(anotherPopup){
    const promotion=foreground && /\b(?:limited.time offer|special offer|announcement|what.s new|promotion|welcome (?:offer|bonus)|new offer)\b/i
        .test((name(foreground)+' '+text(foreground)).slice(0,1500));
    const close=promotion ? pick(all(foreground,actionCSS+',.modal-close,.popup-close,[data-testid="close-button"]')
        .filter(e=>enabled(e)&&hit(e)&&!e.closest('a,form')).flatMap(e=>{
            const t=name(e);
            return /^(?:close|dismiss)(?: (?:offer|dialog|modal|popup))?$/i.test(t)?[[e,4]]:
                /^[×✕✖x]$/i.test(t)?[[e,3]]:!t && e.matches('.modal-close,.popup-close,[data-testid="close-button"]')?[[e,2]]:[];
        })) : null;
    // A fresh explicit daily reward receipt can replace the wheel itself.
    const dailyAward=foreground && foreground.matches('.award-popup') &&
        all(foreground,'.award-title').some(e=>/^daily bonus$/i.test(text(e))) &&
        all(foreground,'.award-content img[alt],.award-content img[src*="coin_" i]').length>0;
    const receipt=dailyAward || foreground && /\b(?:daily (?:bonus|reward|prize) (?:was |has been )?(?:successfully )?(?:collected|claimed)|(?:collected|claimed) your daily (?:bonus|reward|prize))\b/i
        .test(text(foreground).slice(0,500)) && !/\b(?:already|not|failed|could not)\b/i.test(text(foreground));
    return {stage:'overlay',signed,close,receipts:receipt?[text(foreground).slice(0,500)]:[]};
}
if(!signed) return {stage:guest.length?'guest':'loading',entry};
const ranked=[], openers=[], timers=[], receipts=[];
const scopes=[...dailyScopes].filter(e=>!paidRoot(e) && !needSpend.test(text(e).slice(0,1500)) && (!foreground || foreground.contains(e)));
const collect=/^(?:collect|claim)(?: (?:now|(?:your )?(?:daily )?(?:prize|bonus|reward)))?!?$/i;
const rotate=/^(?:spin|free spin|spin now|spin for free|spin the wheel|spin & win)!?$/i;
const timerIntro=/^(?:next (?:daily (?:bonus|reward|spin)|reward|spin) in|available (?:again )?in|resets? in|try again in|come back in|next in)\b/i;
const current=e=>foreground ? foreground.contains(e) : !e.closest(popupCSS) || !!inDaily(e);
let ended=false,hasAction=false;
for(const root of scopes){
    const body=text(root).slice(0,1200);
    const names=all(root,actionCSS);
    const active=names.filter(e=>enabled(e) && (collect.test(name(e)) || rotate.test(name(e))));
    hasAction ||= active.length>0;
    ended ||= !active.length && /\b(?:already (?:collected|claimed)|claimed today|collected today|come back tomorrow|daily (?:bonus|reward) (?:is )?unavailable)\b/i.test(body);
    for(const e of names){
        if(!enabled(e) || !hit(e) || e.matches('a[href]') || e.closest('form') || !current(e)) continue;
        if(collect.test(name(e))) ranked.push([e,8]);
        if((rotate.test(name(e)) || (e.matches('.btn-rotate') && !name(e))) &&
            (freeCopy.test(name(e)+" "+body) ||
                (root.matches('.daily-wheel:not(.pay)') && e.matches('button.btn-rotate') &&
                 all(root,'.popup-header').some(h=>/\beach day to collect free coins\b/i.test(text(h)))) || root.matches('[data-testid="daily-bonus"],[data-testid="daily-reward"]')) && !needSpend.test(name(e))) ranked.push([e, e.matches('.btn-rotate')?6:5]);
    }
    for(const e of all(root,'[role="timer"],time,[data-testid*="countdown" i],[class*="countdown" i],span,p,output').slice(0,105)){
        const t=text(e);
        const nearby=text(e.parentElement);
        if(t.length>100 || !(timerIntro.test(t)||timerIntro.test(nearby)||e.getAttribute('role')==='timer')) continue;
        if(!/\b(?:ends in|offer|sale)\b/i.test(t+' '+nearby.slice(0,120))) {
            const end=e.tagName==='TIME' ? e.getAttribute('datetime') : null;
            timers.push({text:t,end,rank:timerIntro.test(t)?4:3});
        }
    }
    if(!active.length && /\b(?:congratulations|you (?:won|received)|(?:daily (?:bonus|reward|prize)) (?:was |has been )?(?:claimed|collected))\b/i.test(body)
        && !/\b(?:already|not |failed|could not|spin to win)\b/i.test(body)) receipts.push(body);
}
// Some layouts move the next-daily notice to the account header or lobby.
if(!foreground) for(const e of all(document,'header [role="timer"],main [role="timer"],header time,main time,'+
    'header [class*="countdown" i],main [class*="countdown" i]').slice(0,65)){
    const t=text(e), surrounding=text(e.parentElement);
    const explicit=/^next daily (?:bonus|reward|spin) in\b/i;
    if(explicit.test(t) || explicit.test(surrounding) && surrounding.length<=110)
        timers.push({text:t,end:e.tagName==='TIME'?e.getAttribute('datetime'):null,rank:2});
}
for(const e of all(document,'[role="status"],[role="alert"],[class*="toast" i]').slice(0,30)){
    const t=text(e);
    if(/\b(?:daily (?:bonus|reward|prize) (?:was |has been )?(?:successfully )?(?:collected|claimed)|(?:collected|claimed) your daily (?:bonus|reward|prize))\b/i.test(t) &&
        !/\b(?:already|not|failed)\b/i.test(t)) receipts.push(t.slice(0,500));
}
if(!foreground && !scopes.length) for(const e of controls){
    if(!hit(e) || !dailyTitle.test(name(e)) || leavesSite(e) || e.closest('form,footer') ||
        (e.tagName==='A' && !/^\/(?:daily[-_](?:bonus|reward)|rewards?|promotions?)\/?$/i.test(localPath(new URL(e.href).pathname)))) continue;
    openers.push([e,3]);
}
return {stage:'ready',signed,collect:pick(ranked),opener:pick(openers),ended,hasAction,
    daily:scopes.length>0,receipts:[...new Set(receipts)],timers};
"""


def _duration(value):
    text = re.sub(r"^(?:next (?:daily (?:bonus|reward|spin)|reward|spin) in|available (?:again )?in|resets? in|try again in|come back in|next in)\s*:?[ ]*",
                  "", " ".join(value.split()), flags=re.I)
    clock = re.fullmatch(r"(\d{1,2})\s*:\s*(\d{1,2})(?:\s*:\s*(\d{1,2}))?", text)
    if clock:
        if clock.group(3) is None:
            return None  # A bare two-part clock does not identify hours vs minutes.
        hours, minutes, seconds = map(int, clock.groups())
    else:
        unit = re.fullmatch(r"(?:(\d{1,2})\s*h(?:ours?)?\s*)?(?:(\d{1,2})\s*m(?:in(?:ute)?s?)?\s*)?(?:(\d{1,2})\s*s(?:ec(?:ond)?s?)?)?", text, re.I)
        if not unit or not any(unit.groups()):
            return None
        hours, minutes, seconds = (int(n or 0) for n in unit.groups())
    if hours > 48 or minutes > 59 or seconds > 59:
        return None
    return hours*3600+minutes*60+seconds


def pick_dara_countdown(timers, *, now=None):
    """Use candidates from the daily panel only; never synthesize a reset."""
    if not isinstance(timers, list):
        return None
    now = now or datetime.now(timezone.utc)
    candidates = []
    for row in timers[:160]:
        if not isinstance(row, dict) or type(row.get("rank")) is not int:
            continue
        display = row.get("text")
        seconds = _duration(display) if isinstance(display, str) else None
        if seconds is None and isinstance(row.get("end"), str):
            try:
                expiry = datetime.fromisoformat(row["end"].replace("Z", "+00:00"))
                if expiry.tzinfo is not None:
                    seconds = int((expiry-now).total_seconds())
            except (ValueError, OverflowError):
                pass
        if seconds is not None and 0 < seconds <= 48*3600:
            candidates.append((row["rank"], seconds))
    best = max((rank for rank, _ in candidates), default=0)
    same_rank = {seconds for rank, seconds in candidates if rank == best}
    if len(same_rank) != 1:
        return None
    hours, rest = divmod(same_rank.pop(), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
