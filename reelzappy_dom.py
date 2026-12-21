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
const dialogs='dialog[open],[role="dialog"],[aria-modal="true"],[role="alertdialog"],.app-dialog,.dialog-modal,.rag-popup,.modal,.popup,.promo-modal,.challenge-modal,[class$="-dialog"],.coin-store-dialog,.coin-store-modal';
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
if(all(document,'input[type=password]').some(visible))
    return stage==='signed-in' ? null : {blocked:'the login page is visible'};
const controls='button,[role=button]';
// The lobby reminder advertises the reward but is not the store or a receipt.
const noticeCopy=copy=>/\b(?:your )?daily (?:login )?(?:bonus|reward) is ready\b/i.test(copy) &&
    /\b(?:go to (?:the )?coins? store|uncover and collect your reward)\b/i.test(copy);
const notice=el=>noticeCopy(text(el)) &&
    !/\b(?:claimed|collected|congratulations|received|awarded|already|unavailable)\b/i.test(text(el)) &&
    !all(el,controls+',a').some(btn=>visible(btn) && labels(btn).some(t=>/^(?:claim|collect|buy|purchase|pay)\b/i.test(t)));
// Some builds render the entire store in a custom portal with plain text
// labels. Match a bounded common ancestor, never the whole document.
const titleNodes='h1,h2,h3,h4,h5,h6,[role=heading],div,span,p,strong,b,small,label,[aria-label],[class*="title" i]';
const heading=(el,pattern)=>!el.closest(controls+',a') && (el.textContent||'').length<180 &&
    labels(el).some(t=>pattern.test(t)) && visible(el);
const freeTitle=/^(?:claim\s*)?free\s*rewards[!.]?$/i;
const storeTitle=/^coins?\s*store(?:\s*[ⓘi])?$/i;
const daily=/^(?:(?:progressive|serial)\s*)?daily\s*(?:login\s*)?(?:bonus|rewards?)[!.]?$/i;
const storeShell='.free-coin-dialog,.new-coin-store-dialog,.coin-store-dialog,.coin-store-modal,'+
    '.coin-store-content,.coin-store,.new-coin-store,[data-testid="coin-store"],'+
    '[data-sentry-component="CoinStoreDialog"],[data-sentry-component="CoinStoreModal"]';
const storePage=/^\/(?:lobby\/)?(?:get-coins|coins?-store|store)\/?$/i.test(location.pathname);
const named=(el,pattern)=>all(el,titleNodes).some(n=>heading(n,pattern));
const stores=[...new Set([...layers,...all(document,storeShell)])].filter(el=>
    visible(el) && !notice(el) && (el.matches(storeShell) || named(el,storeTitle) || named(el,freeTitle)));
if(!stores.length){
    const pages=all(document,'main,[role=main]').filter(visible);
    for(const page of pages){
        if((storePage || named(page,storeTitle)) &&
            page.querySelector('.daily-bonus-collect-button,.daily-bonus-card,.free-reward-card,[data-sentry-component="DailyBonusCard"]'))
            stores.push(page);
    }
}
if(!stores.length){
    const sections=all(document,titleNodes).filter(el=>heading(el,freeTitle));
    for(const section of sections){
        for(let scope=section.parentElement,d=0;scope && scope!==document.body && d<14;scope=scope.parentElement,d++){
            if(scope.matches('html,body,form') || scope.querySelector('input[type=password]')) break;
            const copy=text(scope);
            const packs=/\bspecial\s*offers\b/i.test(copy) && /\b(?:purchase\s*store\s*packs|store\s*packages)\b/i.test(copy);
            if(!packs && !storePage && !named(scope,storeTitle)) continue;
            if(!notice(scope) && visible(scope) && !stores.includes(scope)) stores.push(scope);
            break;
        }
    }
}
// Prefer the panel that actually owns the free-rewards section over a
// separate, concurrently rendered packages panel.
const rewardStores=stores.length>1 ? stores.filter(el=>named(el,freeTitle) || named(el,daily)) : [];
const panels=rewardStores.length ? rewardStores : stores;
const root=panels.find(el=>panels.every(other=>el.contains(other)));
// A portal can mark the entire lobby inert until the campaign is closed.
// Read rendered member evidence, but only click enabled, unobscured targets.
const rendered=el=>el.getClientRects().length>0 && getComputedStyle(el).visibility==='visible' &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}));
const reachable=btn=>{
    if(!enabled(btn)) return false;
    const r=btn.getBoundingClientRect();
    return btn.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
};
const headers='header,nav,[role=banner],[class*="header" i],[data-sentry-component*="Header" i]';
const topBar=el=>{
    const r=el.getBoundingClientRect();
    return r.top>=0 && r.top<Math.min(160,innerHeight*.25) && r.height<160;
};
const getCoins=/^get\s*coins(?:\s*get\s*coins)?$/i;
const storeLabel=/^coins?\s*store$/i;
const triggers=controls+',a,.coin-store-button,[class*="get-coins" i],[data-testid*="get-coins" i]';
const candidates=all(document,triggers+',[class*="btn" i],[class*="button" i],[aria-label],[tabindex]');
// Some skins render the store label in a plain span with a clickable wrapper.
if(stage==='store' || stage==='signed-in' || signIn){
    for(const node of all(document,'header span,nav span,[role=banner] span,[class*="header" i] span')){
        if(getCoins.test(text(node)) && getComputedStyle(node).cursor==='pointer') candidates.push(node);
    }
}
const headerControls=candidates.filter(el=>rendered(el) && !el.closest(dialogs+',form') && (el.closest(headers) || topBar(el)));
const guest=headerControls.some(el=>labels(el).some(l=>/^(?:log[ -]?in|sign[ -]?in|register|sign[ -]?up)$/i.test(l)));
const storeScores=new Map();
for(const seed of candidates){
    const el=seed.closest(controls+',a') || seed.closest(triggers) || seed;
    if(storeScores.has(el) || !rendered(el) || el.closest(dialogs+',form,.free-reward-card,[class*="promo-popup"]') ||
        el.form || el.hasAttribute('formaction') || stores.some(store=>store.contains(el))) continue;
    const names=labels(el);
    const exact=names.some(t=>getCoins.test(t));
    const known=el.matches('.coin-store-button,[data-testid="get-coins"]');
    const header=!!el.closest(headers);
    if(!exact && !known && !(header && names.some(t=>storeLabel.test(t)))) continue;
    if(names.some(t=>/\b(?:proceed|buy|purchase|play|claim|collect|deposit|connect|checkout|pay)\b|[$€£]/i.test(t))) continue;
    if(el.matches('a')){
        let link;
        try{link=new URL(el.href || location.href,location.href);}catch(_){continue;}
        if(link.origin!==location.origin || !/^\/(?:lobby\/?|(?:coins?-)?store\/?|get-coins\/?|)$/i.test(link.pathname)) continue;
    }
    storeScores.set(el,(exact?32:0)+(header?16:0)+(topBar(el)?8:0)+(known?4:0)+(el.matches(controls)?2:0));
}
const storeButton=[...storeScores.keys()];
const walletCopy=/\b(?:GC|SC)\s*\d[\d,.]*|\b\d[\d,.]*\s*(?:GC|SC)\b/i;
const wallet=all(document,headers+',[class*="wallet" i],[class*="balance" i],[class*="currency" i],[data-testid*="balance" i]')
    .some(bar=>rendered(bar) && !bar.closest(dialogs+',form') && topBar(bar) &&
        text(bar).length<600 && walletCopy.test(text(bar))) ||
    storeButton.some(btn=>{
        for(let bar=btn.parentElement,d=0;bar && bar!==document.body && d<5;d++,bar=bar.parentElement){
            if(!topBar(bar) || text(bar).length>600) break;
            if(walletCopy.test(text(bar))) return true;
        }
        return false;
    });
const member=wallet || /^\/lobby(?:\/|$)/i.test(location.pathname) ||
    headerControls.some(el=>labels(el).some(l=>/^(?:my account|log out|sign out)$/i.test(l)));
const authenticated=!guest && (member || !!root);
if(signIn && !(wallet && storeButton.length && authenticated))
    return stage==='signed-in' ? null : {blocked:'the login page is visible'};
const social=/\b(?:facebook|google|social (?:connect|reward)|extra coins|connect (?:with|account)|purchase|checkout|buy now)\b/i;
// Match one visible receipt, never combine a store card and an unrelated toast.
// Compare stable identifiers across Collect so animated numbers cannot renew a receipt.
const receiptKey=(el, explicitOnly=false)=>{
    const t=text(el);
    if(!visible(el) || t.length>700 || !/\bdaily\s*(?:login\s*)?(?:bonus|rewards?)\b/i.test(t) ||
        social.test(t) || danger.test(t) || noticeCopy(t) ||
        /\b(?:already|unable|failed|error|pending|not|unsuccessful|try again|will be|could be|can be|is ready|connect|sign up|deposit)\b/i.test(t) ||
        all(el,controls+',a').some(b=>visible(b) && labels(b).some(l=>/^(?:collect|claim|proceed|buy|connect)\b/i.test(l)))) return '';
    const explicit=/\bdaily (?:login )?(?:bonus|reward) (?:(?:was|has been) )?(?:successfully )?(?:claimed|collected)\b/i.test(t);
    if (explicitOnly) {
        const r=el.getBoundingClientRect();
        const x1=Math.max(0,r.left), x2=Math.min(innerWidth,r.right);
        const y1=Math.max(0,r.top), y2=Math.min(innerHeight,r.bottom);
        const hit=x2>x1 && y2>y1 && document.elementFromPoint((x1+x2)/2,(y1+y2)/2);
        return explicit && hit && el.contains(hit) && !/[$€£]|\b(?:price|payment|buy|spin|wager|bet)\b/i.test(t)
            ? 'daily-receipt' : '';
    }
    const congrats=/\bcongrat(?:ulations|s)\b/i.test(t);
    const credited=/\b(?:added|credited) to (?:your |the )?(?:account |wallet )?(?:balance|wallet|account)\b/i.test(t);
    const tomorrow=/\b(?:return|come back) tomorrow\b/i.test(t);
    const awarded=/\b(?:received|awarded|collected|claimed)\b/i.test(t);
    const play=all(el,controls+',a').some(b=>visible(b) && labels(b).some(l=>/^start playing[!.]?$/i.test(l)));
    const success=explicit || (credited && (congrats || tomorrow)) || (congrats && (tomorrow || (awarded && play)));
    return success ? 'daily-receipt' : '';
};
const receiptShells=dialogs+',[role="status"],[role="alert"],.daily-bonus-popup,.daily-bonus-modal,[class*="modal" i],[class*="popup" i],[data-sentry-component*="Modal"]';
if(stage==='receipts' || stage==='teach-explicit-receipts'){
    if(!authenticated) return {blocked:'a signed-in lobby could not be verified'};
    const scopes=new Set(all(document,receiptShells));
    for(const node of all(document,titleNodes)){
        if(!heading(node,/^congrat(?:ulations|s)[!.]*$/i)) continue;
        for(let el=node.parentElement,d=0;el && el!==document.body && d<7;el=el.parentElement,d++){
            if(el.matches('main,nav,header,footer,[role=main]')) break;
            if(['fixed','absolute'].includes(getComputedStyle(el).position)) scopes.add(el);
        }
    }
    if(stage==='teach-explicit-receipts'){
        const matches=[...scopes].filter(el=>receiptKey(el,true));
        const unique=matches.filter(el=>!matches.some(other=>el!==other && el.contains(other)));
        return unique.length<=1 ? unique.map(()=> 'daily-receipt') : null;
    }
    return [...new Set([...scopes].map(el=>receiptKey(el)).filter(Boolean))];
}
// Scan during the lobby wait as well as after opening the store. A promotion
// is evidence for a dismissal only, never proof of login or a claim.
const closingReceipt=stage==='close-receipt';
if(stage==='dismiss' || closingReceipt){
    if(guest || (closingReceipt && !authenticated)) return null;
    const closeIcon=btn=>{
        const svg=btn.matches('svg') ? btn : btn.querySelector('svg');
        if(!svg) return false;
        if(all(svg,'use').some(node=>/(?:^|[#_-])(?:xmark|close|dismiss|times)(?:$|[-_])/i.test(
            node.getAttribute('href') || node.getAttribute('xlink:href') || ''))) return true;
        // A filled X may be a single polygon rather than two strokes.
        const shapes=all(svg,'path,polygon');
        if(shapes.length===1 && shapes[0].isPointInFill && svg.createSVGPoint){
            const shape=shapes[0], b=shape.getBBox(), pt=svg.createSVGPoint();
            const ink=(x,y)=>{
                pt.x=b.x+x*b.width; pt.y=b.y+y*b.height;
                return shape.isPointInFill(pt);
            };
            if(b.width>0 && Math.abs(b.width/b.height-1)<.2 && ink(.5,.5) &&
                [.2,.8].every(t=>ink(t,t) && ink(t,1-t) && !ink(t,.5) && !ink(.5,t))) return true;
        }
        const lines=all(svg,'line');
        const coords=lines.map(line=>['x1','y1','x2','y2'].map(attr=>Number(line.getAttribute(attr))));
        if(!coords.length){
            const path=all(svg,'path').map(el=>el.getAttribute('d')||'').join(' ');
            const parts=[...path.matchAll(/M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*(?:L\s*|[ ,]+)(-?[\d.]+)[ ,]+(-?[\d.]+)\s*/g)];
            if(parts.map(p=>p[0]).join('').trim()!==path.trim()) return false;
            coords.push(...parts.map(p=>p.slice(1).map(Number)));
        }
        if(coords.length!==2) return false;
        for(const tuple of coords) if(tuple[0]>tuple[2]) tuple.push(...tuple.splice(0,2));
        return coords.every(([x1,y1,x2,y2])=>Math.abs(x2-x1)>4 && Math.abs(y2-y1)>4) &&
            coords[0][0]===coords[1][0] && coords[0][2]===coords[1][2] &&
            coords[0][1]===coords[1][3] && coords[0][3]===coords[1][1];
    };
    const optional=/\b(?:special offer|limited.time (?:offer|deal)|welcome (?:back )?(?:offer|bonus)|sale ends|flash sale|exclusive (?:offer|deal)|extra coins|connect (?:with|your) (?:google|facebook)|promotion ends|spin\s*storm\s*challenge|tournament|new games?|prize pool breakdown|leaderboard challenge|daily deals?)\b/i;
    const protectedCopy=/\b(?:congratulations|successfully claimed|verification|checkout|cookies?|privacy|security check|self.exclusion|terms and conditions|confirm payment|account locked|sign in|log in)\b/i;
    const action=/^(?:play(?: now)?|spin now|learn more|shop now|view (?:offer|games|event)|explore games|join now|see details)[!›→]?$/i;
    const closeText=/^(?:[×✕✖x✗⨯]|close|dismiss|no thanks|not now|maybe later)(?: (?:offer|dialog|popup|modal|challenge|promotion|daily bonus(?: popup| reminder)?))?$/i;
    const shells=dialogs+',.daily-bonus-popup,.daily-bonus-modal,[class*="bonus-notice"],[class*="promo-modal"],[class*="promo-popup"],[class*="challenge-popup"],[data-sentry-component*="Modal"]';
    const boundary='body,html,main,nav,footer,[role=main],[role=banner]';
    const choices=new Map();
    const hits=all(document,controls+',[class*="close" i],[aria-label*="close" i],[data-testid*="close" i],[tabindex],svg,[class*="dismiss" i],[data-testid*="dismiss" i]');
    for(const btn of new Set(hits.map(hit=>hit.closest(controls) || hit))){
        if(btn.closest('form,a,[role=link]') || btn.form || btn.hasAttribute('formaction') || !visible(btn)) continue;
        const names=labels(btn);
        if(!names.every(t=>closeText.test(t))) continue;
        if(btn.closest('[role=menuitem]')) continue;
        const marker=[btn.id,btn.getAttribute('data-testid'),btn.getAttribute('data-sentry-component'),...btn.classList]
            .some(t=>t && /(?:^|[-_]|[a-z](?=Close))(?:close|dismiss|xmark)(?:$|[-_]|button|btn|icon)/i.test(t));
        const icon=!names.length && !marker && closeIcon(btn);
        if(!(names.length || marker || icon) || !reachable(btn)) continue;
        const r=btn.getBoundingClientRect();
        for(let scope=btn.parentElement,d=0;scope && d<8;scope=scope.parentElement,d++){
            if(scope.matches(boundary) || scope.querySelector('main,nav,[role=main],input[type=password],.free-reward-card') ||
                stores.some(store=>scope.contains(store) || store===scope)) break;
            const box=scope.getBoundingClientRect();
            if(box.width<140 || box.height<100) continue;
            const copy=text(scope);
            if(closingReceipt){
                if(!scope.closest(receiptShells) && !['fixed','absolute'].includes(getComputedStyle(scope).position)) continue;
                if(receiptKey(scope) && !scope.querySelector('input,form') &&
                    r.width<=76 && r.height<=76 && Math.abs(r.top-box.top)<85 &&
                    Math.abs(box.right-r.right)<75) choices.set(btn,1);
                if(choices.has(btn)) break;
                continue;
            }
            if(copy.length>6000 || danger.test(copy) || protectedCopy.test(copy)) break;
            const portal=scope.closest(shells) || getComputedStyle(scope).position==='fixed' ||
                (scope.parentElement && getComputedStyle(scope.parentElement).position==='fixed') ||
                scope.closest('[class*="overlay" i],[class*="backdrop" i],[class*="portal" i]');
            const reminder=notice(scope);
            if(!portal && !(reminder && getComputedStyle(scope).position==='absolute')) continue;
            if(!reminder && scope.querySelector('.daily-bonus-card')) break;
            if(!reminder && (/\bdaily (?:login )?(?:bonus|rewards?)\b/i.test(copy) ||
                scope.closest('.daily-bonus,.free-reward-card,.daily-bonus-card'))) break;
            if(reminder && names.some(t=>/^(?:not now|maybe later|no thanks)$/i.test(t))) break;
            const art=all(scope,'img,[role=img]').slice(0,8).map(img=>
                [img.alt,img.getAttribute('aria-label'),img.getAttribute('src')].join(' ')).join(' ').replace(/[-_]/g,' ');
            const cta=all(scope,controls+',a').some(el=>el!==btn && visible(el) && labels(el).some(t=>action.test(t)));
            const artwork=art.trim() || all(scope,'img,picture,canvas').some(el=>el.getBoundingClientRect().width>120);
            const promo=optional.test(copy+' '+art) || (cta && (artwork || /\b(?:offer|challenge|prize pool|promotion|event|sale)\b/i.test(copy))) ||
                btn.matches('.retarget-close');
            if(!promo && !reminder) continue;
            if(layers.some(other=>other!==scope && scope.contains(other) && !other.contains(btn))) break;
            const corner=r.width<=76 && r.height<=76 && Math.abs(r.top-box.top)<85 &&
                Math.min(Math.abs(box.right-r.right),Math.abs(r.left-box.left))<75;
            if(!corner && (icon || !btn.matches(controls))) continue;
            const rank=(reminder?16:0)+(corner?8:0)+(names.length?4:0)+(marker?2:0)+(icon?1:0);
            choices.set(btn,rank);
            break;
        }
    }
    const ranked=[...choices].sort((a,b)=>b[1]-a[1]);
    return ranked.length && (!ranked[1] || ranked[0][1]>ranked[1][1]) ? ranked[0][0] : null;
}
if(stage==='signed-in') return authenticated && (!!root || wallet || storeButton.length>0);
if(!authenticated) return {blocked:'a signed-in lobby could not be verified'};
if(stage==='store'){
    if(stores.length || layers.some(notice)) return null;
    const targets=storeButton.filter(el=>reachable(el) && !storeButton.some(parent=>parent!==el && parent.contains(el) && reachable(parent))).sort((a,b)=>storeScores.get(b)-storeScores.get(a));
    return targets.length && (!targets[1] || storeScores.get(targets[0])>storeScores.get(targets[1])) ? targets[0] : null;
}
if(layers.some(notice)) return stage==='daily' ? {notice:true} : null;
if(!root) return stage==='daily' ? {store:stores.length>0} : null;
if(stage==='rewards-focus'){
    const sections=all(root,titleNodes).filter(node=>heading(node,freeTitle));
    const section=sections.find(node=>sections.every(other=>other.contains(node)));
    if(!section) return false;
    section.scrollIntoView({block:'center',inline:'nearest'});
    return true;
}
const dailyShell='[data-testid="new-daily-bonus"],[data-sentry-component="DailyBonusBox"],.daily-bonus-box-wrap,'+
    '.daily-bonus,.daily-bonus-card,.daily-bonus-container,[data-testid="daily-bonus-card"],[data-sentry-component="DailyBonusCard"]';
const tile=dailyShell+',.free-reward-card,.coin-store-free-rewards-row-item,.coin-store-free-rewards-card,'+
    '.new-coin-store-reward-package,.coin-store-reward-package,[data-sentry-component="CoinStoreRewardPackage"],'+
    '[data-sentry-component*="FreeRewardsCard" i],[data-testid*="reward-card" i],article';
const dailyRow='.coin-store-serial-daily-bonus-button-row,[data-testid="daily-bonus-actions"],[data-tid="daily-bonus-actions"]';
const actions=controls+',input[type=button],.coin-store-collect-button,.daily-bonus-collect-button,'+
    '[data-sentry-component="CoinStoreCollectButton"],[tabindex]';
const metadata=el=>['id','class','title','aria-label','alt','src','href','xlink:href','data-testid','data-tid',
    'data-sentry-component','data-action','data-provider','data-href','data-icon','data-reward-type'].map(key=>el.getAttribute(key)||'').join(' ');
const excluded=/facebook|google|instagram|discord|telegram|twitter|tiktok|youtube|oauth|social|friend.invite|referral|(?:^|[^a-z])fb(?:[^a-z]|$)|connect(?:ion)?|link (?:your |an )?account|extra.coins|checkout|purchase|deposit|buy.now|payment|[$€£]/i;
const unsafe=el=>excluded.test(metadata(el)) || social.test(text(el)) || excluded.test(text(el)) ||
    danger.test(text(el)) || noticeCopy(text(el));
const safeCard=el=>visible(el) && !unsafe(el) &&
    !all(el,'*').some(node=>excluded.test(metadata(node)));
const claimLabel=/^(?:collect|claim)(?: (?:your |the )?(?:(?:progressive|serial) )?(?:daily (?:login )?)?(?:bonus|reward|prize))?(?: now)?[!.]?$/i;
const isCollect=btn=>{
    if(!visible(btn) || btn.closest('form,a,[role=link]') || btn.form || btn.hasAttribute('formaction') || unsafe(btn)) return false;
    const names=labels(btn);
    if(btn.matches('input[type=button]')) names.push(clean(btn.value));
    return names.some(t=>claimLabel.test(t)) &&
        !names.some(t=>/\b(?:buy|pay|proceed|play|see more|details|subscribe|unlock|redeem)\b/i.test(t));
};
const buttons=el=>[...new Set(all(el,actions).map(n=>n.closest(controls) || n))].filter(n=>el.contains(n) && isCollect(n));
const lock=/\b(?:(?:already|successfully) (?:claimed|collected)|(?:bonus|reward) (?:has been |is |was )?(?:claimed|collected)|come back tomorrow)\b/i;
const timer=/(?:available (?:again )?in|next (?:daily )?(?:bonus|reward) in|next in|unlocks? in|come back in|ready in)\s*[:\-]?\s*((?:\d{1,2}:\d{2}:\d{2})|(?:\d{1,2}\s*(?:h(?:ours?)?|m(?:in(?:utes?)?)?|s(?:ec(?:onds?)?)?)\b\s*){1,3})/i;
if(stage==='teach-free-surface'){
    const titles=all(root,titleNodes).filter(n=>heading(n,daily));
    if(titles.length!==1) return false;
    const card=titles[0].closest(dailyShell) || titles[0].closest('article,[role=region]');
    return !!card && card!==root && root.contains(card) && safeCard(card) &&
        !card.closest('[aria-busy="true"]') && !lock.test(text(card)) && !timer.test(text(card));
}
// Walk outwards from each daily heading, stopping at its own card. Never
// borrow a Collect from another reward, even if it uses the same CSS class.
const cards=new Set();
const dailyTitles=all(root,titleNodes).filter(n=>heading(n,daily));
for(const headingNode of dailyTitles){
    for(let el=headingNode.parentElement,d=0;el && el!==root && d<10;el=el.parentElement,d++){
        if(text(el).length>720 || el.matches('main,nav,form') || !safeCard(el)) break;
        if(all(el,tile).some(child=>visible(child) && !child.contains(headingNode))) break;
        const owned=buttons(el);
        if(owned.length || lock.test(text(el)) || timer.test(text(el))){
            cards.add(el);
            break;
        }
        if(el.matches(tile)) break;
    }
}
// Preserve the contributed selector only with independent daily evidence.
for(const el of all(root,dailyShell+','+dailyRow)){
    if(!visible(el) || !safeCard(el) || text(el).length>720) continue;
    const owner=el.parentElement?.closest(tile);
    if(owner && root.contains(owner) && owner!==root && !safeCard(owner)) continue;
    const local=buttons(el);
    const marked=named(el,daily) && (local.length || lock.test(text(el)) || timer.test(text(el)));
    const streak=/\bday\s*\d+\b/i.test(text(el)) && local.some(btn=>
        btn.matches('.daily-bonus-collect-button') || el.matches(dailyRow));
    if(marked || streak) cards.add(el);
}
const unique=[...cards].filter(el=>![...cards].some(other=>el!==other && el.contains(other)));
if(unique.length!==1) return stage==='daily' ? {store:true,cards:unique.length} : null;
const card=unique[0];
const candidatesByButton=new Map();
for(const btn of buttons(card)){
    let owned=true;
    for(let n=btn;n && n!==root;n=n.parentElement){
        if(excluded.test(metadata(n)) || (n.matches(tile) && !safeCard(n)) ||
            (n.matches(tile) && card.contains(n) && n!==card && !named(n,daily))){owned=false;break;}
    }
    if(!owned) continue;
    const score=(btn.matches('.daily-bonus-collect-button')?2:0)+(btn.closest(dailyRow)?1:0);
    candidatesByButton.set(btn,score);
}
const ranked=[...candidatesByButton].sort((a,b)=>b[1]-a[1]);
// Label wording alone cannot break a tie between unrelated controls.
const best=ranked.length===1 || (ranked.length>1 && ranked[0][1]>ranked[1][1])
    ? ranked[0][0] : null;
const value=timer.exec(text(card));
const ready=!lock.test(text(card)) && !value && best && enabled(best) && !card.closest('[aria-busy="true"]') ? best : null;
if(stage==='focus'){
    (ready||card).scrollIntoView({block:'center',inline:'nearest'});
    return true;
}
if(stage==='collect'){
    if(!ready) return null;
    return reachable(ready) ? ready : null;
}
return {store:true,daily:true,candidates:ranked.length,enabled:!!ready,locked:!ready && (lock.test(text(card)) || !!value),
    timer:!ready && value ? clean(value[1]) : null};
"""
