'use strict';

const byId = id => document.getElementById(id);
const types = {redemption:'Redemption', purchase:'Purchase', fee:'Fee', refund:'Refund'};
const fmt = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const monthFmt = new Intl.DateTimeFormat('en-US',{month:'short',year:'numeric',timeZone:'UTC'});
const dayFmt = new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeZone:'UTC'});
const usd = amount => fmt.format(amount / 100);
const signed = e => ((e.kind === 'purchase' || e.kind === 'fee') ? -1 : 1) * e.amount_cents;
const typeColor = cents => cents > 0 ? 'ledger-positive' : cents < 0 ? 'ledger-negative' : '';
let ledger = null, busy = false;
const filters = ['site','month','kind','status'];

function el(tag, attrs={}, ...children) {
  const node=document.createElement(tag);
  for(const [key,value] of Object.entries(attrs)) {
    if(key.startsWith('on')) node.addEventListener(key.slice(2),value);
    else if(value !== null && value !== undefined && value !== false) node.setAttribute(key,value===true?'':value);
  }
  node.append(...children.flat(Infinity).filter(x=>x!==null && x!==undefined));
  return node;
}
function svg(tag, attrs={}) {
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  Object.entries(attrs).forEach(([key,value])=>node.setAttribute(key,value));
  return node;
}
const option = (value,name) => el('option',{value},name);
const command = (label,callback,attrs={}) => el('button',{type:'button',onclick:callback,...attrs},label);
const siteName = name => name || 'Unknown site';
const monthLabel = key => monthFmt.format(new Date(key+'-01T00:00:00Z'));
const dateLabel = day => dayFmt.format(new Date(day+'T00:00:00Z'));
const today = () => { const date=new Date(); return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,10); };

async function request(data) {
  const r=await fetch('/api/redemptions',{
    cache:'no-store',credentials:'same-origin',referrerPolicy:'same-origin',
    ...(data ? {method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},body:JSON.stringify(data)} : {}),
  });
  const body=await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(body.error || 'Could not load or save the ledger.');
  return body;
}
function announce(text,error=false) {
  const node=byId('ledger-notice');
  node.textContent=text;node.hidden=false;node.classList.toggle('error',error);
}
const $dialog = () => byId('entry-dialog');
const dialogError = text => {const n=byId('entry-error'); n.hidden=false;n.textContent=text;};
async function mutate(payload, success) {
  if(busy) return;
  busy=true;
  const form=$dialog().querySelector('form');
  const submit=form?.querySelector('[type="submit"]');
  if(submit) submit.disabled=true;
  try {
    ledger=await request(payload);
    if($dialog().open) $dialog().close();
    render();
    announce(success);
  } catch(error) {
    if($dialog().open) dialogError(error.message);else announce(error.message,true);
  } finally {busy=false;if(submit)submit.disabled=false;}
}
function refreshOptions(id, data) {
  const box=byId('filter-'+id), previous=box.value;
  box.replaceChildren(option('',id==='site'?'All casinos':'All months'),...data.map(([key,name])=>option(key,name)));
  if(data.some(([key])=>key===previous))box.value=previous;
}
function withFilters(entries, {status=true,month=true}={}) {
  const f=Object.fromEntries(filters.map(k=>[k,byId('filter-'+k).value]));
  return entries.filter(e=>(!f.site||e.site===f.site) && (!f.kind||e.kind===f.kind) &&
    (!status||!f.status||e.status===f.status) && (!month||!f.month||e.date.startsWith(f.month)));
}
function tile(title,value,caption,classes='') {
  return el('article',{class:'ledger-tile'},
    el('p',{class:'ledger-summary-label'},title),
    el('p',{class:('ledger-summary-number '+classes).trim()},usd(value)),
    el('p',{class:'ledger-summary-note'},caption));
}
function renderTotals() {
  const scoped=withFilters(ledger.entries,{status:false});
  let proceeds=0,cost=0,pending=0,count=0;
  for(const e of scoped) {
    const value=signed(e);
    if(e.status==='pending') {pending+=e.amount_cents;continue;}
    count++;
    if(value>=0)proceeds+=value;else cost-=value;
  }
  const net=proceeds-cost;
  byId('ledger-totals').replaceChildren(
    tile('Realized cashflow',net,count ? count+' cleared entr'+(count===1?'y':'ies')+' · profit / loss' : 'No cleared entries',typeColor(net)),
    tile('Money received',proceeds,'Cleared redemptions and refunds'),
    tile('Money paid',cost,'Cleared purchases and fees'),
    tile('Pending volume',pending,'In and out combined · excluded from net'));
}
function renderTrend() {
  const monthly=new Map();
  for(const e of withFilters(ledger.entries,{status:false}).filter(e=>e.status==='cleared')){
    const month=e.date.slice(0,7); monthly.set(month,(monthly.get(month)||0)+signed(e));
  }
  const range=[...monthly.keys()].sort().slice(-12);
  byId('trend-scope').textContent=range.length+' recorded month'+(range.length===1?'':'s')+' · cleared USD';
  if(!range.length) {
    byId('ledger-chart').replaceChildren(el('p',{class:'ledger-empty'},'No cleared entries match the selected casino, month or type.'));
    return;
  }
  const peak=Math.max(1,...range.map(m=>Math.abs(monthly.get(m))));
  const chart=el('div',{class:'month-grid',role:'list','aria-label':'Monthly realized cashflow'},
    range.map(month=>{
      const value=monthly.get(month), height=value===0?1:Math.max(1,Math.abs(value)*37/peak);
      const bar=svg('svg',{viewBox:'0 0 74 82','aria-hidden':'true'});
      bar.append(svg('line',{x1:0,x2:74,y1:41,y2:41,stroke:'var(--theme-line,#bcbbb0)'}));
      bar.append(svg('rect',{x:18,y:value>0?41-height:41,width:38,height,fill:value>0?'var(--theme-positive,#287454)':value<0?'var(--theme-negative,#8b3e32)':'var(--theme-muted,#99998f)'}));
      return el('div',{class:'month',role:'listitem'},
        bar,el('b',{class:typeColor(value)},usd(value)),el('span',{},monthLabel(month)));
    }));
  byId('ledger-chart').replaceChildren(chart,el('p',{class:'trend-guide'},'Above the line: positive cashflow. Below: negative. Months without cleared entries aren’t shown.'));
}
function renderEntries() {
  const visible=withFilters(ledger.entries).sort((a,b)=>b.date.localeCompare(a.date));
  byId('entry-count').textContent=visible.length+' of '+ledger.entries.length+' entr'+(ledger.entries.length===1?'y':'ies');
  if(!visible.length){
    byId('ledger-table').replaceChildren(el('p',{class:'ledger-empty'},ledger.entries.length?'No entries match the filters.':'Nothing recorded yet. Add a redemption, purchase, fee, or refund to get started.'));
    return;
  }
  const cols=['Date','Casino','Type','Status','Amount','Actions'];
  const rows=visible.map(e=>el('tr',{},
    el('td',{class:'date','data-label':'Date'},el('time',{datetime:e.date},dateLabel(e.date))),
    el('td',{},el('strong',{},siteName(e.site)),e.note?el('span',{class:'entry-note'},e.note):null),
    el('td',{'data-label':'Type'},types[e.kind]||e.kind),
    el('td',{'data-label':'Status'},el('span',{class:'status-chip'},e.status==='pending'?'Pending':'Cleared')),
    el('td',{class:'entry-value '+typeColor(signed(e)),'data-label':'USD'},usd(signed(e))),
    el('td',{class:'row-actions'},command('Edit',()=>entryForm(e),{class:'quiet-button','aria-label':'Edit '+siteName(e.site)+' '+types[e.kind]}),
      command('Remove',()=>removeForm(e),{class:'quiet-button','aria-label':'Remove '+siteName(e.site)+' '+types[e.kind]}))));
  byId('ledger-table').replaceChildren(el('table',{class:'ledger-table'},
    el('thead',{},el('tr',{},cols.map(c=>el('th',{scope:'col'},c)))),el('tbody',{},rows)));
}
function render() {
  const siteItems=new Map(ledger.sites.map(s=>[s.name,s.name]));
  for(const entry of ledger.entries) if(!siteItems.has(entry.site))siteItems.set(entry.site,siteName(entry.site));
  refreshOptions('site',[...siteItems.entries()].sort((a,b)=>a[1].localeCompare(b[1])));
  refreshOptions('month',[...new Set(ledger.entries.map(e=>e.date.slice(0,7)))].sort().reverse().map(m=>[m,monthLabel(m)]));
  byId('entry-add').disabled=false;
  renderFiltered();
}
function renderFiltered(){renderTotals();renderTrend();renderEntries();}
function getSelect(name,choices,selected) {
  const node=el('select',{name,required:true},choices.map(([key,label])=>option(key,label)));
  if(selected!==undefined)node.value=selected;
  return node;
}
const labeled = (name,field,full=false)=>el('label',{class:full?'full':null},name,field);
function modal(title,hint,fields,action,onSubmit) {
  const form=el('form',{class:'entry-form',onsubmit:event=>{event.preventDefault();onSubmit(new FormData(form));}},
    el('h2',{id:'entry-dialog-title'},title),el('p',{},hint),fields,
    el('p',{id:'entry-error',class:'entry-error',role:'alert',hidden:true}),
    el('div',{class:'entry-buttons'},command('Cancel',()=>$dialog().close()),el('button',{class:'primary',type:'submit'},action)));
  byId('entry-dialog-content').replaceChildren(form);$dialog().showModal();
}
function entryForm(existing) {
  const names=[...new Set([...ledger.sites.map(s=>s.name), ...ledger.entries.map(e=>siteName(e.site))])]
    .sort((a,b)=>a.localeCompare(b));
  const siteField=el('div',{},el('input',{name:'site',list:'ledger-suggestions',maxlength:100,
    type:'text',required:true,placeholder:'Choose or enter a casino',value:existing?siteName(existing.site):''}),
    el('datalist',{id:'ledger-suggestions'},names.map(name=>option(name,name))));
  const fields=el('div',{class:'entry-grid'},
    labeled('Casino',siteField,true),
    labeled('Type',getSelect('kind',Object.entries(types),existing?.kind)),
    labeled('Date',el('input',{name:'date',type:'date',required:true,value:existing?.date||today()})),
    labeled('Amount (USD)',el('input',{name:'amount',type:'text',inputmode:'decimal',maxlength:15,placeholder:'0.00',required:true,value:existing?(existing.amount_cents/100).toFixed(2):''})),
    labeled('Status',getSelect('status',[['cleared','Cleared'],['pending','Pending']],existing?.status)),
    labeled('Note (optional)',el('textarea',{name:'note',maxlength:300,rows:3},existing?.note||''),true));
  modal(existing?'Edit entry':'Add entry','Use a positive USD amount. Purchases and fees are subtracted automatically. Pending entries stay out of realized cashflow.',fields,
    existing?'Save entry':'Add entry',data=>{
      const amount=data.get('amount').trim();
      if(!/^\d+(?:\.\d{1,2})?$/.test(amount)||Number(amount)<=0) return dialogError('Enter a positive USD amount with no more than two decimal places.');
      mutate({action:existing?'update':'add',...(existing?{id:existing.id}:{}),site:data.get('site').trim(),kind:data.get('kind'),date:data.get('date'),amount,
        status:data.get('status'),note:data.get('note').trim()},existing?'Entry updated.':'Entry added.');
    });
}
function removeForm(entry) {
  modal('Remove entry',siteName(entry.site)+' · '+types[entry.kind]+' · '+usd(entry.amount_cents)+'. This removes it from your ledger and updates the totals.',null,
    'Remove entry',()=>mutate({action:'remove',id:entry.id},'Entry removed.'));
}
byId('entry-add').addEventListener('click',()=>{if(ledger)entryForm();});
byId('filter-reset').addEventListener('click',()=>{filters.forEach(k=>byId('filter-'+k).value='');if(ledger)renderFiltered();});
filters.forEach(k=>byId('filter-'+k).addEventListener('change',()=>{if(ledger)renderFiltered();}));
$dialog().addEventListener('close',()=>byId('entry-dialog-content').replaceChildren());
request().then(data=>{ledger=data;render();}).catch(error=>{
  byId('ledger-table').replaceChildren(el('p',{class:'ledger-empty'},'The ledger is unavailable. Reload to try again.'));
  announce(error.message,true);
});


const layoutEditor = new CCWorkbench('redemptions');
fetch('/api/state', {credentials:'same-origin', cache:'no-store'})
  .then(async response => {
    if (!response.ok) throw new Error('Could not load your layout.');
    return response.json();
  })
  .then(data => layoutEditor.sync(data.workspace))
  .catch(error => layoutEditor.announce(error.message));
