"""Read a visible next-availability timer, not another Cashoomo promotion's clock."""

DAILY_COUNTDOWN_JS = r"""
const readDailyCountdown=(roots,activeRoot)=>{
    const next=/^(?:(?:next (?:daily |login )?(?:bonus|reward|claim)(?: available)?|(?:daily |login )(?:bonus|reward)(?: available)?|(?:available|claimable|ready|unlocks?)(?: again)?|come back|try again|next)\s*in|(?:pr[oó]xim[oa] (?:bono|recompensa)(?: diari[oa])?|disponible (?:de nuevo )?|vuelve|se desbloquea)\s*en)\s*[:–—-]?\s*/i;
    const onlyNext=s=>{const match=s.match(next);return !!match && !s.slice(match[0].length).trim();};
    const excluded=/\b(?:daily quest|enchanted vault|christmas countdown|boost rewards?|flash sale|promo ends|ends? in|time left|time remaining|claim before|claim by|expires?|expiration|expira|termina en|caduca)\b/i;
    const widget='.widget__daily-reward,[data-testid="daily-reward"],[data-testid="daily-bonus"]';
    const timer='[role="timer"],time,[data-testid*="countdown" i],[data-tid*="countdown" i],[class*="countdown" i],[class*="timer" i]';
    const here=activeRoot && shown(activeRoot)?[activeRoot]:[...new Set(roots||[])]
        .filter(e=>shown(e) && e.matches(widget));
    const normalize=s=>{
        s=clean(s).replace(/^[:–—-]\s*/, '').trim();
        const clock=s.match(/^(\d{1,2})\s*:\s*(\d{2})\s*:\s*(\d{2})$/);
        let d=0,h=0,m=0,sec=0;
        if(clock) [,h,m,sec]=clock.map(Number);
        else {
            const parts=s.match(/^(?:(\d{1,2})\s*(?:days?|d[ií]as?|d)\s*)?(?:(\d{1,2})\s*(?:hours?|horas?|hrs?|h)\s*)?(?:(\d{1,2})\s*(?:minutes?|minutos?|mins?|m)\s*)?(?:(\d{1,2})\s*(?:seconds?|segundos?|secs?|segs?|s))?$/i);
            if(!parts || !parts.slice(1).some(Boolean)) return null;
            [,d,h,m,sec]=parts.map(n=>Number(n||0));
        }
        const hours=24*d+h;
        if(hours>48 || m>59 || sec>59 || !(hours||m||sec)) return null;
        return [hours,m,sec].map(n=>String(n).padStart(2,'0')).join(':');
    };
    // innerText can include text from an aria-hidden or opacity-zero child.
    // Rebuild only when such a subtree is present; ordinary digits keep their
    // actual spacing and punctuation.
    const renderedText=e=>{
        if(!e) return '';
        const chunks=[];
        let hidden=false;
        const walk=node=>{
            for(const child of node.childNodes){
                if(child.nodeType===3) chunks.push(child.textContent);
                else if(child.nodeType===1){
                    if(shown(child)) walk(child);
                    else hidden=true;
                }
            }
        };
        walk(e);
        return hidden ? clean(chunks.join(' ')) : text(e);
    };
    // Inline/flex children can join the label to the first digit without a
    // literal space. Keep direct text nodes and add separators between parts.
    const segmented=e=>clean([...(e?.childNodes||[])].map(n=>
        n.nodeType===3?n.textContent:shown(n)?renderedText(n):'').join(' '));
    const selected=new Set();
    for(const root of here){
        const qualified=node=>{
            for(let a=node;a && a!==root;a=a.parentElement){
                const label=clean(a.getAttribute('aria-label')||'');
                const copy=text(a);
                if(excluded.test(label) || (copy.length<=160 && excluded.test(copy)) ||
                   a.matches('[class*="quest" i],[class*="vault" i],[class*="boost" i],[data-testid*="quest" i],[data-testid*="vault" i],[data-testid*="boost" i]'))
                    return false;
            }
            return true;
        };
        const consume=s=>{
            if(!s || s.length>120 || !next.test(s)) return;
            const value=normalize(s.replace(next,''));
            if(value) selected.add(value);
        };
        // The root itself can be a known lobby widget containing direct text.
        for(const value of [renderedText(root),segmented(root)]) if(!excluded.test(value)) consume(value);
        const elements=q(root,'div,span,p,small,strong,button,label,output,time,[role="timer"]').slice(0,240).filter(shown);
        for(const e of elements){
            if(!qualified(e)) continue;
            const readable=[renderedText(e),segmented(e)];
            for(const s of readable) consume(s);
            const numeric=readable.map(normalize).filter(Boolean);
            if(!numeric.length) continue;
            // Do not mistake one token in a split timer for a second clock.
            const whole = [renderedText(e.parentElement), segmented(e.parentElement)]
                .map(s=>normalize(s.replace(next,''))).filter(Boolean);
            if(whole.some(clock=>!numeric.includes(clock))) continue;
            const label=clean(e.getAttribute('aria-label'));
            const related=e.getAttribute('aria-labelledby');
            const sibling=e.previousElementSibling;
            const parentLabel=clean(e.parentElement?.getAttribute('aria-label'));
            const linked=related ? related.split(/\s+/).map(id=>document.getElementById(id))
                .filter(n=>n && shown(n) && root.contains(n)).map(text).join(' ') : '';
            const named=[label,parentLabel,linked,shown(sibling)?text(sibling):''];
            const parent=e.parentElement;
            const scope=parent === root ? clean([...root.childNodes]
                .filter(n=>n.nodeType===3).map(n=>n.textContent).join(' ')) : text(parent);
            if(named.some(onlyNext) || (activeRoot && e.matches(timer) &&
                !excluded.test(scope) && !named.some(n=>excluded.test(n)))){
                for(const clock of numeric) selected.add(clock);
            }
        }
    }
    return selected.size===1?[...selected][0]:null;
};
"""
