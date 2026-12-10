"""Read the daily SC unlock from the already-open Your Riches panel."""

from dataclasses import dataclass
import time


ROLLING_RICHES_COUNTDOWN = r"""
if(location.protocol!=='https:' || !['rollingriches.com','www.rollingriches.com'].includes(location.hostname)) return null;
const clean=value=>(value||'').replace(/\s+/g,' ').trim();
const copy=e=>clean(e?.innerText);
const visible=e=>!!e?.getClientRects().length && !e.closest('[hidden],[aria-hidden="true"],[inert]') &&
    getComputedStyle(e).visibility==='visible' &&
    e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true})!==false;
const find=(e,sel)=>[...e.querySelectorAll(sel)].filter(visible);
const cardSel='.mission-item-container,[data-testid="mission-card"],[data-testid="daily-reward-card"],[data-currency],article,[role="listitem"]';
const titleSel='.mission-item-title,[data-testid="mission-title"],h2,h3,h4,[role="heading"]';
const timerSel='.mission-item-status,[data-testid="mission-status"],[role="timer"],time';
const label=/^daily (?:login )?(?:bonus|reward)(?:\s*\(?(?:sc|sweeps(?:takes)? coins?)\)?)?[!.]?$/i;
const timerPattern=/^(?:available|unlocks?|next(?: (?:bonus|reward))?)\s+in\s*:?\s*(\d{1,2})\s*:\s*([0-5]\d)\s*:\s*([0-5]\d)[.!]?$/i;
const currencyHint=/\b(?:sc|sweeps(?:takes)?[ _-]*coins?)\b/i;
const claimPattern=/^(?:claim|collect)(?: (?:reward|bonus|now))?\b/i;
const secondsOf=value=>{
    const m=timerPattern.exec(value);
    if(!m) return null;
    const seconds=Number(m[1])*3600+Number(m[2])*60+Number(m[3]);
    return seconds<=48*3600?seconds:null;
};
const attrCopy=(e,key)=>clean(e.getAttribute(key));
let xpath=null;
try {xpath=document.evaluate(arguments[0],document,null,XPathResult.FIRST_ORDERED_NODE_TYPE,null).singleNodeValue;}
catch (_) { /* A positional XPath is only corroboration. */ }
const cards=new Map();
function add(card,clock,seconds){
    if(!card || !visible(card)) return;
    if(!cards.has(card)) cards.set(card,[]);
    cards.get(card).push({clock,seconds});
}
const clocks=new Set(find(document,timerSel));
if(visible(xpath)) clocks.add(xpath);
// Exact visible timer copy also works when the status class has changed or
// "Available in" is separate from the time digits in the same container.
for(const el of document.querySelectorAll('div,span,p,strong,small,[aria-label]')){
    const raw=el.textContent;
    if(el.childElementCount<=8 && raw.length<100 &&
        (secondsOf(attrCopy(el,'aria-label'))!==null ||
         /^(?:available|unlocks?|next)/i.test(clean(raw)) &&
         (secondsOf(clean(raw))!==null || secondsOf(copy(el))!==null)) && visible(el)) clocks.add(el);
}
for(const clock of clocks) {
    const seconds=secondsOf(copy(clock)||attrCopy(clock,'aria-label'));
    if(seconds===null) continue;
    const knownCard=clock.closest(cardSel);
    if(knownCard && knownCard!==clock && find(knownCard,titleSel).some(e=>label.test(copy(e)))) {
        add(knownCard,clock,seconds);
        continue;
    }
    // Use the nearest ancestor with exactly one daily title, not the page or
    // an entire panel. This handles moved/rebuilt cards with no stable classes.
    let parent=clock.parentElement;
    for(let depth=0;parent && parent!==document.body && depth<5;depth++,parent=parent.parentElement){
        const titles=find(parent,titleSel).filter(e=>label.test(copy(e)));
        if(titles.length>1) break;
        if(titles.length===1){add(parent,clock,seconds);break;}
    }
}

const rows=[];
for(const [card,readings] of cards){
    const title=find(card,titleSel).map(copy).find(t=>label.test(t));
    if(!title) continue;
    const times=[...new Set(readings.map(x=>x.seconds))];
    if(times.length!==1) continue;
    const evidence=[title,attrCopy(card,'data-currency'),attrCopy(card,'aria-label'),
        ...find(card,'img,svg,[data-currency],use').flatMap(e=>
            ['alt','aria-label','data-currency','src','href'].map(k=>attrCopy(e,k)))];
    const namedSC=evidence.some(v=>currencyHint.test(v.replace(/_/g,'-')));
    const controls=find(card,'button,[role="button"],a,[class*="claim" i],[data-testid*="claim" i]')
        .filter(el=>claimPattern.test(attrCopy(el,'aria-label')||copy(el)));
    const claim=controls.some(el=>!el.closest(':disabled,[aria-disabled="true"],.disabled') &&
        getComputedStyle(el).pointerEvents!=='none');
    const progress=find(card,'.mission-progress,[role="progressbar"],progress').length>0;
    const completed=readings.some(x=>x.clock.matches('.mission-item-status.completed'));
    const knownShape=completed && progress &&
        find(card,'.mission-item-description').some(e=>/^log in and unlock your daily bonus[!.]?/i.test(copy(e)));
    rows.push({card,title,seconds:times[0],namedSC,claim,knownShape,
        atXPath:readings.some(x=>x.clock===xpath)});
}
const explicit=rows.filter(r=>r.namedSC);
if(explicit.length===1) return {seconds:explicit[0].seconds,locked:!explicit[0].claim};
if(explicit.length>1) return null;
const related=row=>{
    let group=row.card.parentElement;
    for(let depth=0;group && group!==document.body && depth<5;depth++,group=group.parentElement){
        const siblings=rows.filter(other=>other!==row && group.contains(other.card));
        if(siblings.length===2) return siblings;
        if(siblings.length>2) break;
    }
    return [];
};
// On Your Riches the SC card sometimes has only an unlabeled coin image.
// Its sibling points and GC cards show legacy Claim Reward buttons; all
// three share the same next unlock. Use that timer without inferring a locked
// claim from layout alone unless the original completed SC signature agrees.
const layout=rows.filter(row=>{
    if(row.claim || !/^daily bonus$/i.test(row.title)) return false;
    const others=related(row);
    return others.length===2 && others.every(other=>other.claim && Math.abs(other.seconds-row.seconds)<=2) &&
        (row.knownShape && row.atXPath || others.some(other=>/^daily login bonus$/i.test(other.title)));
});
if(layout.length===1) return {seconds:layout[0].seconds,locked:layout[0].knownShape};
return null;
"""


@dataclass(frozen=True)
class RichesCountdown:
    seconds: int
    locked: bool
    observed_at: float

    def remaining(self):
        seconds = self.seconds - max(0, int(time.monotonic() - self.observed_at))
        if seconds <= 0:
            return None
        hours, rest = divmod(seconds, 3600)
        minutes, seconds = divmod(rest, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
