'use strict';

/* Presentation only. Sources and authorization remain with the dashboard. */
(() => {
  const svgNS = 'http://www.w3.org/2000/svg';
  const ink = 'var(--theme-ink,#26352d)';
  const secondary = 'var(--theme-muted,#738376)';
  const grid = 'var(--theme-line,#dbe3d9)';
  const palette = ['var(--theme-chart-1,#365e49)','var(--theme-chart-2,#508369)','var(--theme-chart-3,#699778)','var(--theme-chart-4,#87af8b)','var(--theme-chart-5,#a1bf9e)','var(--theme-chart-6,#557a60)','var(--theme-chart-7,#759480)','var(--theme-chart-8,#aebfac)'];
  const currency = new Intl.NumberFormat(undefined, {minimumFractionDigits:2, maximumFractionDigits:6});
  const short = new Intl.NumberFormat(undefined, {notation:'compact', maximumFractionDigits:2});
  const dayLabel = new Intl.DateTimeFormat(undefined, {month:'short',day:'numeric',timeZone:'UTC'});
  let unique = 0;

  const amount = n => currency.format(n) + ' SC';
  const valid = n => typeof n === 'number' && Number.isFinite(n) && n >= 0;
  const scale = (v, fallback=0) => Number.isFinite(v) ? v : fallback;
  function el(tag, attrs={}, ...children) {
    const node = document.createElement(tag);
    for (const [k,v] of Object.entries(attrs)) if (v != null) node.setAttribute(k, v);
    node.append(...children.filter(c => c != null));
    return node;
  }
  function svg(tag, attrs={}, ...children) {
    const node = document.createElementNS(svgNS, tag);
    for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    node.append(...children);
    return node;
  }
  const text = (str, attrs) => svg('text',attrs,str);
  const header = (label, value, detail) => el('div',{class:'viz-heading'},
    el('div',{class:'viz-eyebrow'},label),el('strong',{class:'viz-headline'},value),
    detail ? el('div',{class:'viz-caption'},detail) : null);
  const blank = (label,detail) => el('div',{class:'viz-empty'},el('strong',{},label),el('p',{},detail));
  const formatDay = value => {
    const ms = Date.parse(value + 'T00:00:00Z');
    return Number.isFinite(ms) ? dayLabel.format(ms) : value;
  };
  const swatch = fill => svg('svg',{'aria-hidden':'true',width:11,height:11,viewBox:'0 0 11 11'},
    svg('rect',{x:1,y:1,width:9,height:9,rx:2,fill}));
  function safeLink(raw) {
    try {
      const url = new URL(raw);
      return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
    } catch (_) { return null; }
  }

  function donut(data, {kind='balance'}={}) {
    const rows = (Array.isArray(data) ? data : []).filter(r=>r && valid(r.value))
      .slice().sort((a,b)=>b.value-a.value || String(a.name).localeCompare(b.name));
    const total = rows.reduce((sum,row)=>sum+row.value,0);
    const root = el('div',{class:'viz viz-donut'});
    const subject = kind === 'redeemable' ? 'Redeemable balance' : 'Account balance';
    const totalLabel = kind === 'redeemable' ? 'Redeemable SC' : 'Account SC';
    if(!rows.length) {
      root.append(blank('No ' + subject.toLowerCase() + ' recorded','Record balances to see the share held at each site.'));
      return root;
    }

    const chart = svg('svg',{viewBox:'0 0 224 224',class:'viz-donut-svg','aria-hidden':'true'});
    const defs = svg('defs');
    chart.append(defs);
    const r=82, len=2*Math.PI*r, prefix='cc-donut-'+(++unique)+'-';
    chart.append(svg('circle',{cx:112,cy:112,r,fill:'none',stroke:'var(--theme-line,#e6ede3)','stroke-width':24}));
    const pieces = [];
    let progress=0;
    for (const [i,row] of rows.entries()) {
      if(!total || row.value<=0) {pieces.push(null);continue;}
      const width=row.value/total*len, gap=rows.filter(entry=>entry.value>0).length===1 ? 0 : Math.min(3.75,width*.23);
      const gradient = svg('linearGradient',{id:prefix+i,x1:'0%',y1:'100%',x2:'100%',y2:'0%'},
        svg('stop',{offset:'0%','stop-color':palette[i%palette.length]}),
        svg('stop',{offset:'100%','stop-color':palette[i%palette.length],'stop-opacity':.79}));
      defs.append(gradient);
      const piece=svg('circle',{cx:112,cy:112,r,fill:'none',stroke:'url(#'+prefix+i+')','stroke-width':24,
        'stroke-dasharray':(width-gap)+' '+len,'stroke-dashoffset':-progress,transform:'rotate(-90 112 112)'});
      progress+=width;pieces.push(piece);chart.append(piece);
    }

    const selectedName=el('span',{class:'viz-ring-label'},totalLabel);
    const selectedValue=el('strong',{class:'viz-ring-value'});
    function renderValue(value) {
      const exact = currency.format(value);
      const label = exact.length <= 11 ? exact : short.format(value);
      selectedValue.textContent = label;
      selectedValue.classList.toggle('is-compact',label.length > 8);
    }
    renderValue(total);
    const selectedDetail=el('span',{class:'viz-ring-detail'},String(rows.length)+(rows.length===1?' site':' sites'));
    const stage=el('div',{class:'viz-ring'},chart,el('div',{class:'viz-ring-caption','aria-hidden':'true'},selectedName,selectedValue,selectedDetail));
    const saved=el('p',{class:'visually-hidden'},subject+' totals '+amount(total)+' across '+rows.length+' '+(rows.length===1?'site.':'sites.'));
    const legend=el('ul',{class:'viz-legend','aria-label':subject+' by site'});
    let pinned=-1, hovering=-1, focused=-1;
    const options=[];
    function update() {
      const index=focused>=0 ? focused : hovering>=0 ? hovering : pinned;
      const row=rows[index];
      selectedName.textContent=row ? row.name : totalLabel;
      renderValue(row ? row.value : total);
      selectedDetail.textContent=row ? (total>0 ? (row.value/total*100).toFixed(1)+'% of total' : '0% of total') :
        rows.length+(rows.length===1?' site':' sites');
      pieces.forEach((piece,i)=>{if(piece)piece.setAttribute('opacity',index===-1||i===index?'1':'.26');});
      options.forEach((option,i)=>{option.setAttribute('aria-pressed',String(i===pinned));option.classList.toggle('is-active',index===i);});
    }
    rows.forEach((row,index)=>{
      const option=el('button',{type:'button',class:'viz-legend-button','aria-pressed':'false'},
        swatch(palette[index%palette.length]),
        el('span',{class:'viz-series-name'},row.name,row.overridden ? el('small',{class:'viz-override'},'Override') : null),
        el('strong',{class:'viz-series-value'},amount(row.value)));
      option.addEventListener('pointerenter',()=>{hovering=index;update();});
      option.addEventListener('pointerleave',()=>{hovering=-1;update();});
      option.addEventListener('focus',()=>{focused=index;update();});
      option.addEventListener('blur',()=>{focused=-1;update();});
      option.addEventListener('click',()=>{pinned=pinned===index?-1:index;update();});
      options.push(option);
      legend.append(el('li',{},option));
    });
    root.append(saved,stage,legend);
    return root;
  }

  function trend(records) {
    const rows=(Array.isArray(records) ? records : []).filter(r => r && /^\d{4}-\d\d-\d\d$/.test(r.date))
      .slice().sort((a,b)=>a.date.localeCompare(b.date)).slice(-30);
    const all=rows.flatMap(r=>[r.total_balance,r.total_redeemable]).filter(valid);
    const root=el('div',{class:'viz viz-trend'});
    if(!all.length) {
      root.append(blank('No recorded balance history','Record balances on any supported date to start the trend.'));
      return root;
    }
    const top=Math.max(1,...all);
    const step=niceStep(top/4);
    const maximum=Math.ceil(top/step)*step;
    const left=55,right=543,upper=17,lower=151;
    const x=i=>left+(right-left)*(rows.length===1?.5:i/(rows.length-1));
    const y=value=>lower-(lower-upper)*value/maximum;
    const chart=svg('svg',{class:'viz-trend-svg',viewBox:'0 0 564 181',role:'img','aria-label':'Recorded account and redeemable balances, in sweep coins'});
    const prefix='cc-trend-'+(++unique);
    chart.append(svg('defs',{},svg('linearGradient',{id:prefix,x1:'0%',x2:'0%',y1:'0%',y2:'100%'},
      svg('stop',{offset:'0%','stop-color':'var(--theme-accent,#4f8a67)','stop-opacity':.23}),
      svg('stop',{offset:'100%','stop-color':'var(--theme-alternate,#b5d3b0)','stop-opacity':.04}))));
    const ticks=Math.round(maximum/step);
    for(let i=0;i<=ticks;i++){
      const v=i*step, yy=y(v);
      chart.append(svg('line',{x1:left,x2:right,y1:yy,y2:yy,stroke:grid,'stroke-width':1}),
        text(short.format(v),{x:left-7,y:yy+3,'text-anchor':'end',fill:secondary,'font-size':10}));
    }
    const xMarks=[0,Math.floor((rows.length-1)/2),rows.length-1].filter((i,p,a)=>a.indexOf(i)===p);
    xMarks.forEach((i,p) => chart.append(text(formatDay(rows[i].date),{x:x(i),y:173,
      'text-anchor':xMarks.length===1?'middle':p===0?'start':p===xMarks.length-1?'end':'middle',fill:secondary,'font-size':11})));

    const profiles=[
      {key:'total_balance',label:'Account balance',color:'var(--theme-accent,#3c7655)',gradient:true},
      {key:'total_redeemable',label:'Redeemable',color:'var(--theme-alternate,#829482)',gradient:false},
    ];
    for (const series of profiles) {
      let group=[];
      const flush=()=>{
        if(!group.length)return;
        const [first,last]=[group[0],group.at(-1)];
        const points=group.map(([xx,yy])=>xx+','+yy).join(' ');
        if(series.gradient && group.length>1) chart.append(svg('polygon',{points:first[0]+','+lower+' '+points+' '+last[0]+','+lower,
          fill:'url(#'+prefix+')'}));
        if(group.length>1) chart.append(svg('polyline',{points,fill:'none',stroke:series.color,'stroke-width':2.2,
          'stroke-linecap':'round','stroke-linejoin':'round','stroke-dasharray':series.gradient?'none':'5 4'}));
        group.forEach(([xx,yy])=>chart.append(svg('circle',{cx:xx,cy:yy,r:group.length===1?4:2.25,fill:series.color,stroke:'var(--theme-paper,#fff)','stroke-width':1})));
        group=[];
      };
      rows.forEach((row,i)=>{if(valid(row[series.key]))group.push([x(i),y(row[series.key])]);else flush();});
      flush();
    }
    const inspect=el('div',{class:'viz-trend-detail'});
    headerInto(inspect,rows.at(-1),profiles);
    const guide=svg('line',{x1:x(rows.length-1),x2:x(rows.length-1),y1:upper,y2:lower,stroke:'var(--theme-line,#929d91)','stroke-dasharray':'4 3','stroke-width':1});
    chart.append(guide);
    const control=el('select',{class:'viz-day-select','aria-label':'Inspect a recorded day'},
      ...rows.map((row,i)=>el('option',{value:i},formatDay(row.date))));
    control.selectedIndex=rows.length-1;
    control.addEventListener('change',()=>show(Number(control.value)));
    function show(i) {
      if(!rows[i])return;
      guide.setAttribute('x1',x(i));guide.setAttribute('x2',x(i));
      headerInto(inspect,rows[i],profiles);control.value=String(i);
    }
    chart.addEventListener('pointerdown',event=>{
      const rect=chart.getBoundingClientRect();
      if(!rect.width)return;
      const relative=(event.clientX-rect.left)/rect.width*564;
      show(Math.max(0,Math.min(rows.length-1,Math.round((relative-left)/(right-left)*(rows.length-1)))));
    });
    root.append(chart,el('div',{class:'viz-trend-controls'},inspect,control));
    return root;
  }

  function niceStep(value) {
    const power=10**Math.floor(Math.log10(value||1));
    const part=value/power;
    return (part<=1?1:part<=2?2:part<=5?5:10)*power;
  }
  function headerInto(node,row,series) {
    node.replaceChildren(...series.map(s=>el('span',{class:'viz-trend-value'},swatch(s.color),
      el('span',{class:'viz-series-name'},s.label),
      el('strong',{class:'viz-series-value'},valid(row[s.key])?amount(row[s.key]):'Not recorded'))));
  }
  function countdown(ms,now) {
    const total=Math.max(0,Math.ceil((ms-now)/1000));
    return [Math.floor(total/3600),Math.floor(total/60)%60,total%60].map(n=>String(n).padStart(2,'0')).join(':');
  }
  function unlock(timers, now=Date.now()) {
    now=scale(now,Date.now());
    const hour=3600000;
    const list=(Array.isArray(timers)?timers:[]).filter(row=>row?.site?.name && Number.isFinite(row.time) &&
      row.time>=now && row.time<now+24*hour).slice().sort((a,b)=>a.time-b.time);
    const root=el('div',{class:'viz viz-unlock'});
    if(!list.length) {
      root.append(blank('No unlocks in the next 24 hours','A countdown appears once the bot has recorded a timer for that site.'));
      return root;
    }
    const bins=Array.from({length:6},()=>[]);
    list.forEach(row=>bins[Math.min(5,Math.floor((row.time-now)/(4*hour)))].push(row));
    const peak=Math.max(1,...bins.map(bin=>bin.length));
    let selected=-1;
    const bars=el('div',{class:'viz-bins',role:'group','aria-label':'Filter upcoming unlocks by four-hour window'});
    const caption=el('p',{class:'viz-caption'});
    const soon=el('ol',{class:'viz-soonest','aria-label':'Soonest recorded unlocks'});
    const reset=el('button',{class:'viz-reset',type:'button'},'Show all');
    const filterHeading=el('div',{class:'viz-unlock-heading'},caption,reset);
    const buttons=bins.map((bin,i)=>{
      const label=i*4+'–'+(i+1)*4+'h';
      const height=bin.length?Math.max(5,bin.length/peak*49):3;
      const graph=svg('svg',{viewBox:'0 0 52 55','aria-hidden':'true'},
        svg('rect',{x:9,y:0,width:34,height:54,rx:5,fill:'var(--theme-line,#e8eee5)'}),
        svg('rect',{x:9,y:54-height,width:34,height,rx:5,fill:bin.length?palette[i%palette.length]:'var(--theme-accent-soft,#ced9cb)'}));
      const b=el('button',{class:'viz-bin-button',type:'button','aria-label':label+': '+bin.length+' unlocks','aria-pressed':'false'},
        el('span',{class:'viz-bin-count'},String(bin.length)),graph,el('span',{class:'viz-bin-label'},label));
      b.addEventListener('click',()=>{selected=selected===i?-1:i;update();});
      bars.append(b);return b;
    });
    reset.addEventListener('click',()=>{selected=-1;update();});
    function update() {
      const next=selected>=0 ? bins[selected] : list;
      filterHeading.hidden=selected<0;
      caption.textContent=selected<0 ? '' : selected*4+'–'+(selected+1)*4+' hours · '+next.length+' recorded';
      buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(selected===i)));
      soon.replaceChildren(...next.slice(0,6).map(row=>{
        const href=safeLink(row.site.url);
        return el('li',{},href ? el('a',{href,target:'_blank',rel:'noopener noreferrer'},row.site.name) : el('span',{},row.site.name),
          el('time',{class:'viz-clock timer','data-deadline':row.time,datetime:new Date(row.time).toISOString()},countdown(row.time,Date.now())));
      }));
      if(!next.length)soon.append(el('li',{class:'viz-caption'},'No unlocks in this window.'));
    }
    update();
    root.append(header('Recorded unlocks',String(list.length),null),bars,filterHeading,soon);
    return root;
  }

  const usd = new Intl.NumberFormat(undefined, {style:'currency',currency:'USD'});
  const dollars = cents => usd.format(cents / 100);

  function projection(daily, today, now) {
    const ledgerLink = () => el('a',{href:'/redemptions'},'Redemptions');
    const elapsed = daily.slice(0,today);
    if (!elapsed.some(Number.isFinite)) {
      return el('p',{class:'projection-empty'},'No cleared entries this month. Log payouts and costs in ',ledgerLink(),' to see a projection.');
    }
    let net = 0;
    const actual = [0,...elapsed.map(cents => net += Number.isFinite(cents) ? cents : 0)];
    const estimate = Math.round(net * daily.length / today) || 0;
    const lastDay = today === daily.length;
    const min = Math.min(0,estimate,...actual);
    const max = Math.max(0,estimate,...actual);
    const scaleMin = max === min ? -1 : min;
    const scaleMax = max === min ? 1 : max;
    const x = day => 6 + day / daily.length * 408;
    const y = value => 100 - (value - scaleMin) / (scaleMax - scaleMin) * 78;
    const coord = (day,value) => x(day).toFixed(2) + ' ' + y(value).toFixed(2);
    const actualPath = actual.map((value,day) => (day ? 'L' : 'M') + coord(day,value)).join(' ');
    const label = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'});
    const start = label.format(new Date(now.getFullYear(),now.getMonth(),1));
    const end = label.format(new Date(now.getFullYear(),now.getMonth(),daily.length));
    const todayLabel = label.format(now);
    const stat = (label,value) => el('div',{class:'projection-stat' + (value<0?' loss':'')},
      el('small',{},label),el('strong',{},dollars(value)));
    const dotPath = 'M' + coord(today,net) + ' l0 .001';
    const tint = net < 0 ? 'var(--theme-negative,#8b3e32)' : 'var(--theme-positive,#326750)';
    const gradient = 'projection-fill-' + (++unique);
    const plot = svg('svg',{class:'projection-line',viewBox:'0 0 420 112',preserveAspectRatio:'none',
      role:'img','aria-label':'Solid line: cleared net cashflow. Today, ' + todayLabel + ': ' + dollars(net) +
        (lastDay ? '.' : '. Dashed projection for ' + end + ': ' + dollars(estimate) + '.'),
    });
    plot.append(
      svg('defs',{},svg('linearGradient',{id:gradient,x1:0,x2:0,y1:0,y2:1},
        svg('stop',{offset:0,'stop-color':tint,'stop-opacity':.15}),
        svg('stop',{offset:1,'stop-color':tint,'stop-opacity':.04}))),
      ...[22,61,100].map(row=>svg('line',{x1:6,x2:414,y1:row,y2:row,stroke:'var(--theme-line,#edf1eb)'})),
      svg('path',{d:actualPath+' L'+coord(today,0)+' L'+coord(0,0)+' Z',fill:'url(#'+gradient+')'}),
      svg('line',{x1:6,x2:414,y1:y(0),y2:y(0),stroke:'var(--theme-line,#cbd8cd)','stroke-dasharray':'2 4'}),
      svg('line',{x1:x(today),x2:x(today),y1:12,y2:108,stroke:'var(--theme-line,#c2d3c7)','stroke-dasharray':'2 3'}),
      svg('path',{d:actualPath,fill:'none',stroke:tint,'stroke-width':2,'stroke-linecap':'round','stroke-linejoin':'round'})
    );
    if (!lastDay) {
      plot.append(svg('path',{d:'M'+coord(today,net)+' L'+coord(daily.length,estimate),
        fill:'none',stroke:tint,'stroke-opacity':.76,'stroke-width':1.6,'stroke-linecap':'round','stroke-dasharray':'4 5'}));
    }
    plot.append(
      svg('path',{d:dotPath,stroke:'var(--theme-paper,#fff)','stroke-width':13,'stroke-linecap':'round'}),
      svg('path',{class:'projection-today',d:dotPath,stroke:tint,'stroke-width':8,'stroke-linecap':'round'},
        svg('title',{},'Today · '+todayLabel+' · '+dollars(net)))
    );
    return el('div',{class:'projection-body'},
      el('div',{class:'projection-summary'},stat(lastDay?'Month total':'Projected month-end',estimate),
        stat('Today · '+todayLabel,net)),
      plot,
      el('div',{class:'projection-axis','aria-hidden':'true'},el('span',{},start),
        !lastDay ? el('span',{class:'projection-key'},el('i',{}),'Projected') : null,el('span',{},end)),
      el('p',{class:'projection-note'},lastDay ? 'Cleared net cashflow from ' : 'Estimate extends your cleared daily net average from ',
        ledgerLink(),'. Pending entries and SC balances are excluded.'));
  }

  window.CCVisuals=Object.freeze({donut,trend,unlock,projection});
})();
