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
const cardSel='.mission-item-container,[data-testid="mission-card"],[data-testid="daily-reward-card"]';
const titleSel='.mission-item-title,[data-testid="mission-title"],h2,h3,[role="heading"]';
const timerSel='.mission-item-status,[data-testid="mission-status"],[role="timer"],time';
const mutex=/\b(?:purchase|deposit|wager|free spins|scratch|tournament|special offer)\b/i;
const label=/^(?:daily (?:login )?bonus|daily (?:login )?reward)(?:\s*\(?(?:sc|sweeps(?:takes)? coins?)\)?)?[!.]?$/i;
const timerPattern=/^(?:available|next(?: (?:bonus|reward))?) in\s*:?\s*(\d{1,2})\s*:\s*([0-5]\d)\s*:\s*([0-5]\d)[.!]?$/i;
const currencyHint=/\b(?:sc|sweeps(?:takes)?[ _-]*coins?)\b/i;
let xpath=null;
try {xpath=document.evaluate(arguments[0],document,null,XPathResult.FIRST_ORDERED_NODE_TYPE,null).singleNodeValue;}
catch (_) { /* A positional XPath is only corroboration. */ }
const rows=[];
for(const card of find(document,cardSel)){
    const title=find(card,titleSel).map(copy).find(t=>label.test(t));
    if(!title || mutex.test(copy(card))) continue;
    const clocks=find(card,timerSel).map(e=>{
        const value=timerPattern.exec(copy(e)||clean(e.getAttribute('aria-label')));
        return value && {e,seconds:Number(value[1])*3600+Number(value[2])*60+Number(value[3])};
    }).filter(x=>x && x.seconds<=48*3600);
    const times=[...new Set(clocks.map(x=>x.seconds))];
    if(times.length!==1) continue;
    const namedSC=currencyHint.test(title) ||
        [card.getAttribute('data-currency'),card.getAttribute('aria-label'),...find(card,'img,svg,[data-currency]').map(e=>
            [e.getAttribute('alt'),e.getAttribute('aria-label'),e.getAttribute('data-currency'),
             e.getAttribute('src')].map(v=>clean(v).replace(/_/g,'-')).join(' '))].some(v=>currencyHint.test(v||''));
    const claim=find(card,'button,[role="button"],a,[class*="claim" i],[data-testid*="claim" i]').some(el=>
        !el.closest(':disabled,[aria-disabled="true"],.disabled') &&
        /^(?:claim|collect)(?: (?:reward|bonus|now))?(?=\b|$)/i.test(clean(el.getAttribute('aria-label')||copy(el))) &&
        getComputedStyle(el).pointerEvents!=='none');
    const knownShape=clocks.some(x=>x.e.matches('.mission-item-status.completed')) &&
        find(card,'.mission-progress').length>0 &&
        find(card,'.mission-item-description').some(e=>/^log in and unlock your daily bonus[!.]?/i.test(copy(e)));
    rows.push({card,title,seconds:times[0],namedSC,claim,knownShape,
        atXPath:clocks.some(x=>x.e===xpath)});
}
const explicit=rows.filter(r=>r.namedSC);
let chosen=explicit.length===1?explicit[0]:null;
if(explicit.length>1) return null;
if(!chosen){
    // Screenshot layout: three Daily Bonus cards, two have older Claim Reward
    // buttons, and the completed SC card has the progress bar instead. Trust
    // the supplied XPath only when the surrounding cards confirm this layout;
    // otherwise require the same named three-card grouping.
    const layout=rows.filter(row=>{
        if(!row.knownShape || row.claim) return false;
        const group=row.card.closest('.home-overview-box')?.parentElement?.parentElement;
        const others=rows.filter(other=>other!==row && group?.contains(other.card));
        return others.length===2 && others.every(other=>other.claim && Math.abs(other.seconds-row.seconds)<=2) &&
            (row.atXPath || /^daily bonus$/i.test(row.title) &&
                others.some(other=>/^daily login bonus$/i.test(other.title)));
    });
    if(layout.length===1) chosen=layout[0];
}
if(chosen) return {seconds:chosen.seconds,locked:!chosen.claim};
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
