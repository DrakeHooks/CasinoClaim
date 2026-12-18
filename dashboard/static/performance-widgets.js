'use strict';

(() => {
  const key = 'casinoclaim.dashboard-prefs.v1';
  const defaults = Object.freeze({clock:'24', logLevel:'10', refresh:'standard'});
  const allowed = {clock:['24','12'], logLevel:['10','20','30','40','50'], refresh:['standard','quiet']};
  const clean = raw => Object.fromEntries(Object.keys(defaults).map(k =>
    [k, allowed[k].includes(raw?.[k]) ? raw[k] : defaults[k]]));
  function read(raw) {
    try { return clean(JSON.parse(raw)); } catch (_) { return {...defaults}; }
  }
  let prefs = {...defaults};
  try { prefs = read(localStorage.getItem(key)); } catch (_) { /* defaults when storage is blocked */ }
  window.CCDashboardPrefs = {get: () => ({...prefs})};
  function publish(next) {
    prefs = clean(next);
    document.dispatchEvent(new Event('cc:preferences'));
  }
  window.addEventListener('storage', e => {
    if ((e.key === key || e.key === null) && e.storageArea === window.localStorage) publish(read(e.newValue));
  });
  const preferences = document.querySelector('#dashboard-preferences');
  if (preferences) {
    const note = preferences.querySelector('[role="status"]');
    const inputs = [...preferences.querySelectorAll('select')];
    function reflect() {
      for (const input of inputs) input.value = prefs[input.name];
    }
    function save(next) {
      publish(next);
      try {
        localStorage.setItem(key, JSON.stringify(prefs));
        note.textContent = 'Saved in this browser.';
      } catch (_) { note.textContent = 'This browser blocked saving your preferences.'; }
    }
    document.addEventListener('cc:preferences', reflect);
    preferences.addEventListener('change', () => save(Object.fromEntries(inputs.map(x => [x.name, x.value]))));
    preferences.querySelector('button').addEventListener('click', () => save(defaults));
    reflect();
    preferences.hidden = false;
  }

  const board = document.querySelector('#workbench');
  if (!board || !document.querySelector('#system-performance-body')) return;

  const node = (tag, text = '', className = '') => {
    const element = document.createElement(tag);
    element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  const body = id => document.getElementById(id + '-body');
  const showing = id => !body(id).closest('[data-widget]').hidden;
  const finite = n => typeof n === 'number' && Number.isFinite(n) && n >= 0;
  const ratio = (numerator, denominator) => finite(numerator) && finite(denominator) && denominator > 0 ?
    Math.min(100, 100 * numerator / denominator) : null;
  const short = new Intl.NumberFormat(undefined, {maximumFractionDigits:1});
  const percent = n => finite(n) ? short.format(n) + '%' : '—';
  const diskUnits = ['B','KiB','MiB','GiB','TiB','PiB'];
  const bytes = n => {
    if (!finite(n)) return '—';
    const power = Math.min(diskUnits.length - 1, Math.max(0, Math.floor(Math.log2(n || 1) / 10)));
    return short.format(n / 1024 ** power) + ' ' + diskUnits[power];
  };
  const duration = seconds => {
    if (!finite(seconds)) return '—';
    const mins = Math.floor(seconds / 60);
    if (!mins) return '<1m';
    const days = Math.floor(mins / 1440), hours = Math.floor(mins / 60) % 24;
    return [days ? days + 'd' : '', hours ? hours + 'h' : '', mins % 60 + 'm'].filter(Boolean).join(' ');
  };
  const scope = s => ({cgroup:'Container', 'visible-kernel':'Visible kernel',
    'dashboard-state-filesystem':'Dashboard storage', unavailable:'Not reported'}[s] || 'Not reported');
  const clock = () => new Intl.DateTimeFormat(undefined, {
    hour:'numeric', minute:'2-digit', hourCycle:prefs.clock === '12' ? 'h12' : 'h23',
  });

  let sites = [], snapshot = null, lastFetch = -Infinity, request = null, error = false;
  let nextSignature, coverageSignature;
  function metric(label, value, detail, level) {
    const item = node('div','','perf-stat');
    item.append(node('dt', label), node('dd',value), node('small',detail));
    if (finite(level)) {
      const bar = node('progress');
      bar.max = 100;
      bar.value = Math.min(100,level);
      bar.setAttribute('aria-label',label + ' percentage');
      item.append(bar);
    }
    return item;
  }

  function renderPerformance() {
    if (!showing('system-performance')) return;
    const container = body('system-performance');
    if (!snapshot || snapshot.sampled_at == null) {
      container.replaceChildren(node('p',error ? 'System readings unavailable. Retrying while the dashboard is open.' : 'Collecting a system sample…','empty'));
      return;
    }
    const {cpu, memory, io, filesystem:disk} = snapshot;
    const storageAge = finite(disk?.sampled_at) && disk.sampled_at > 0 ? Math.max(0, Date.now() / 1000 - disk.sampled_at) : null;
    const storageStale = finite(storageAge) && storageAge > 45;
    const capacity = finite(cpu?.capacity_cores) && cpu.capacity_cores > 0 ?
      ' · ' + short.format(cpu.capacity_cores) + (cpu.capacity_cores === 1 ? ' core' : ' cores') : '';
    const grid = node('dl','','perf-grid');
    grid.append(
      metric('CPU', percent(cpu?.usage_percent),
        scope(cpu?.scope) + capacity + (!finite(cpu?.usage_percent) && cpu?.scope !== 'unavailable' ? ' · warming up' : ''), cpu?.usage_percent),
      metric('Memory', bytes(memory?.used_bytes),
        scope(memory?.scope) + (finite(memory?.limit_bytes) ? ' · of ' + bytes(memory.limit_bytes) :
          memory?.scope === 'cgroup' ? ' · no reported cap' : ''), ratio(memory?.used_bytes,memory?.limit_bytes)),
      metric('I/O pressure', percent(io?.some_avg10),
        scope(io?.scope) + (finite(io?.some_avg10) ? ' · 10s average' : '') +
        (finite(io?.full_avg10) ? ' · ' + percent(io.full_avg10) + ' full stall' : ''), io?.some_avg10),
      metric('Disk space', bytes(disk?.free_bytes),
        (finite(disk?.free_bytes) ? 'Free' + (finite(disk?.total_bytes) ? ' of ' + bytes(disk.total_bytes) : '') : scope(disk?.scope)) +
        (storageStale ? ' · stale' : ''), ratio(disk?.used_bytes,disk?.total_bytes)),
    );
    const stale = error || (finite(snapshot.sampled_at) && Date.now() / 1000 - snapshot.sampled_at > 65);
    container.replaceChildren(grid, node('p',
      'Dashboard uptime ' + duration(snapshot.dashboard_uptime_seconds) +
      (stale ? ' · last readings may be stale' : ''), 'optional-note'),
      node('p','Readings are from the bot’s environment, not necessarily the Proxmox host.','optional-note'));
  }

  async function refreshPerformance() {
    if (!showing('system-performance') || document.hidden || request) return;
    const warming = !error && (!snapshot || snapshot.sampled_at == null ||
      (snapshot.cpu.scope !== 'unavailable' && snapshot.cpu.usage_percent == null));
    const interval = warming ? 5000 : prefs.refresh === 'quiet' ? 30000 : 10000;
    if (performance.now() - lastFetch < interval) return;
    lastFetch = performance.now();
    const controller = new AbortController();
    request = controller;
    try {
      const response = await fetch('/api/performance', {credentials:'same-origin',cache:'no-store',
        referrerPolicy:'same-origin', signal:AbortSignal.any([controller.signal, AbortSignal.timeout(4500)])});
      if (!response.ok) throw new Error('unavailable');
      const data = await response.json();
      if (!data || (data.sampled_at !== null && !finite(data.sampled_at)) || !finite(data.dashboard_uptime_seconds) ||
          ![data.cpu, data.memory, data.io, data.filesystem].every(x => x && typeof x.scope === 'string')) {
        throw new Error('unsupported sample');
      }
      snapshot = data;
      error = false;
    } catch (_) {
      if (!controller.signal.aborted) error = true;
    } finally {
      request = null;
      renderPerformance();
    }
  }

  function recordedDeadline(raw) {
    const ms = typeof raw === 'number' ? (raw < 1e12 ? raw * 1000 : raw) : Date.parse(raw);
    return finite(ms) && ms <= 8.64e15 ? ms : null;
  }
  function countdown(ms, now) {
    const seconds = Math.max(0,Math.ceil((ms-now)/1000));
    return [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60]
      .map(x=>String(x).padStart(2,'0')).join(':');
  }
  function renderUnlocks(now) {
    if (!showing('next-claims')) return;
    const target = body('next-claims');
    const queue = sites.map(s=>({name:s.name,time:recordedDeadline(s.available_at)}))
      .filter(r=>r.time != null && r.time > now).sort((a,b)=>a.time-b.time).slice(0,5);
    const signature = JSON.stringify([queue,prefs.clock]);
    if (nextSignature !== signature) {
      nextSignature = signature;
      const list = node('ol','','optional-rows unlock-queue');
      const formatter = clock();
      const calendarDay = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'});
      for (const {name,time} of queue) {
        const item = node('li'), value = node('time','','optional-number');
        const date = new Date(time);
        value.dateTime = date.toISOString();
        value.dataset.unlockMs = time;
        value.title = calendarDay.format(date) + ', ' + formatter.format(date) + ' local time';
        item.append(node('span',name), value);
        list.append(item);
      }
      target.replaceChildren(queue.length ? list : node('p','No future countdowns recorded.','empty'),
        node('p','Based on recorded countdowns. Check the site for actual availability.','optional-note'));
    }
    for (const value of target.querySelectorAll('[data-unlock-ms]')) {
      const text = countdown(Number(value.dataset.unlockMs),now);
      if (value.textContent !== text) value.textContent = text;
    }
  }

  function readingStatus(site, now) {
    if (!finite(site.recorded_balance) || // Legacy FC data without denomination is not trusted.
        (site.id === 'fortunewheelz' && site.balance_unit !== 'FC')) return 'Missing';
    if (site.balance_source === 'manual') return 'Manual';
    if (site.balance_source !== 'auto' || !finite(site.balance_recorded_at) || !site.balance_recorded_at ||
        site.balance_recorded_at > now / 1000 + 300) return 'Undated';
    return now - site.balance_recorded_at * 1000 <= 36 * 3600000 ? 'Fresh' : 'Older';
  }
  function renderCoverage(now) {
    if (!showing('balance-coverage')) return;
    const target = body('balance-coverage');
    const groups = ['Fresh','Older','Missing','Manual','Undated'];
    const counts = Object.fromEntries(groups.map(group => [group,0]));
    const issues = [];
    for (const site of sites) {
      const label = readingStatus(site,now);
      counts[label]++;
      if (label !== 'Fresh') issues.push({name:site.name,label});
    }
    const signature = JSON.stringify([counts,issues]);
    if (coverageSignature === signature) return;
    coverageSignature = signature;
    if (!sites.length) {
      target.replaceChildren(node('p','Add sites to see scan coverage.','empty'));
      return;
    }
    const summary = node('dl','','coverage-summary');
    for (const group of groups) {
      const item = node('div');
      item.append(node('dt',group),node('dd',String(counts[group])));
      summary.append(item);
    }
    const list = node('ul','','optional-rows');
    const priorities = ['Missing','Older','Undated','Manual'];
    for (const {name,label} of issues.sort((a,b) => priorities.indexOf(a.label)-priorities.indexOf(b.label)).slice(0,6)) {
      const item = node('li');
      item.append(node('span',name),node('small',label));
      list.append(item);
    }
    target.replaceChildren(summary, node('p','Account balances only. Fresh means scanned in the past 36 hours.','optional-note'),
      issues.length ? list : node('p','All account balances have a recent scan.','optional-note'));
    if (issues.length > 6) target.append(node('p','Showing 6 of ' + issues.length + ' other readings.','optional-note'));
  }

  const feedSections = {'social-news':'news','public-freebies':'freebies'};
  let feeds = null, feedRequest = null, feedError = false, lastFeedFetch = -Infinity;
  const feedMarkupState = new Map();
  const feedsVisible = () => Object.keys(feedSections).some(showing);
  const publishedDate = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',year:'numeric'});
  function sourceLink(raw) {
    try {
      const url = new URL(raw);
      return url.protocol === 'https:' && !url.username && !url.password && !url.port ? url.href : null;
    } catch (_) { return null; }
  }
  function renderFeeds() {
    for (const [id, kind] of Object.entries(feedSections)) {
      if (!showing(id)) continue;
      const target = body(id);
      const signature = JSON.stringify([feeds,feedError]);
      if (feedMarkupState.get(id) === signature) continue;
      feedMarkupState.set(id,signature);
      const list = node('ul','','public-feed-list');
      const entries = Array.isArray(feeds?.[kind]) ? feeds[kind] : [];
      for (const entry of entries.slice(0,10)) {
        const url = sourceLink(entry?.url);
        if (!url || typeof entry.title !== 'string' || !entry.title.trim()) continue;
        const heading = node('a',entry.title,'public-feed-title');
        heading.href = url;
        heading.target = '_blank';
        heading.rel = 'noopener noreferrer';
        const source = typeof entry.source === 'string' ? entry.source : 'Public source';
        const date = finite(entry.published_at) && entry.published_at > 0 && entry.published_at <= 8.64e12 ?
          ' · ' + publishedDate.format(new Date(entry.published_at*1000)) : '';
        const item = node('li');
        const kindLabel = kind === 'freebies' ? ({
          guide:'Reward guide',announcement:'Offer post',
        }[entry.kind] || '') : '';
        item.append(heading,node('small',[kindLabel, source + date].filter(Boolean).join(' · ')));
        list.append(item);
      }
      const unavailable = Array.isArray(feeds?.sources) && feeds.sources.length > 0 &&
        feeds.sources.every(s=>s.state === 'unavailable');
      const stateText = feedError || (!list.children.length && unavailable) ? 'Feed temporarily unavailable.' :
        feeds?.refreshing || !feeds ? 'Checking public feeds…' :
        kind === 'news' ? 'No current headlines from the configured feeds.' : 'No matching public freebies found.';
      target.replaceChildren(list.children.length ? list : node('p',stateText,'empty'));
      if (!list.children.length && kind === 'news') {
        const report = node('a','Open The Sweeps Report ↗','public-feed-title');
        report.href = 'https://casimo.org/sweeps-report';
        report.target = '_blank';
        report.rel = 'noopener noreferrer';
        target.append(report);
      }
      if (list.children.length && (feedError || feeds.sources?.some(s=>s.state === 'stale')))
        target.append(node('p','Showing last available posts. One or more sources may be stale.','optional-note'));
      if (kind === 'freebies') target.append(node('p','Public posts only. Availability, expiry, and account eligibility are not verified.','optional-note'));
    }
  }
  async function refreshFeeds() {
    if (!feedsVisible() || document.hidden || feedRequest) return;
    const interval = feedError ? 60000 : !feeds || feeds.refreshing ? 12000 : 300000;
    if (performance.now() - lastFeedFetch < interval) return;
    lastFeedFetch = performance.now();
    const controller = new AbortController();
    feedRequest = controller;
    try {
      const response = await fetch('/api/public-feeds', {credentials:'same-origin',cache:'no-store',
        referrerPolicy:'same-origin',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(5000)])});
      if (!response.ok) throw new Error('Public feeds unavailable');
      const incoming = await response.json();
      if (!incoming || !Array.isArray(incoming.news) || !Array.isArray(incoming.freebies) ||
          !Array.isArray(incoming.sources)) throw new Error('Unrecognized feeds');
      feeds = incoming;
      feedError = false;
    } catch (_) {
      if (!controller.signal.aborted) feedError = true;
    } finally {
      feedRequest = null;
      if (!controller.signal.aborted) renderFeeds();
    }
  }

  const claimLabels = new Map([
    ['claimed','Claimed'], ['unavailable','Unavailable'], ['unverified','Unverified'],
  ]);
  const claimDate = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'});
  let claims, claimRequest, claimError = false, claimSignature, claimsLastFetch = -Infinity;
  function renderRecentClaims() {
    if (!showing('recent-claims')) return;
    const target = body('recent-claims'), signature = JSON.stringify([claims,claimError,prefs.clock]);
    if (claimSignature === signature) return;
    claimSignature = signature;
    const list = node('ol','','optional-rows recent-claim-rows');
    const formatter = clock();
    const dateTitle = new Intl.DateTimeFormat(undefined,{dateStyle:'long'});
    for (const {site,status,time} of claims || []) {
      const item = node('li'), pill = node('span',claimLabels.get(status),'recent-claim-status');
      pill.dataset.claimStatus = status;
      const date = new Date(time);
      const value = node('time',claimDate.format(date) + ', ' + formatter.format(date),'optional-number');
      value.dateTime = date.toISOString();
      value.title = dateTitle.format(date) + ', ' + formatter.format(date) + ' local time';
      item.append(node('span',site,'recent-claim-site'),pill,value);
      list.append(item);
    }
    target.replaceChildren(list.children.length ? list : node('p',
      claimError ? 'Claim history temporarily unavailable.' :
        !claims ? 'Loading claim history…' : 'No claim results recorded yet.','empty'));
    if (list.children.length && claimError) target.append(node('p','Showing the last available results.','optional-note'));
  }
  async function refreshRecentClaims() {
    if (!showing('recent-claims') || document.hidden || claimRequest) return;
    if (performance.now() - claimsLastFetch < (prefs.refresh === 'quiet' ? 45000 : 15000)) return;
    const controller = new AbortController();
    claimRequest = controller;
    claimsLastFetch = performance.now();
    try {
      const response = await fetch('/api/recent-claims', {credentials:'same-origin',cache:'no-store',
        referrerPolicy:'same-origin',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(4500)])});
      if (!response.ok) throw new Error('Claims unavailable');
      const result = await response.json();
      if (!Array.isArray(result?.entries)) throw new Error('Invalid claim history');
      claims = result.entries.flatMap(row => {
        if (!claimLabels.has(row?.status) || typeof row.site !== 'string' || !row.site.trim() ||
            typeof row.timestamp !== 'string' || row.timestamp.length > 40) return [];
        const time = Date.parse(row.timestamp);
        return Number.isFinite(time) ? [{site:row.site.trim(),status:row.status,time}] : [];
      }).sort((a,b)=>b.time-a.time).slice(0,30);
      claimError = false;
    } catch (_) {
      if (!controller.signal.aborted) claimError = true;
    } finally {
      claimRequest = null;
      if (!controller.signal.aborted) renderRecentClaims();
      else if (showing('recent-claims') && !document.hidden) void refreshRecentClaims();
    }
  }
  function pauseClaims() {
    claimRequest?.abort();
    claimsLastFetch = -Infinity;
  }

  function initLiveView() {
    const tile = board.querySelector('[data-widget="live-view"]');
    if (!tile) return () => {};
    const stage = tile.querySelector('.live-view-stage');
    const canvas = tile.querySelector('canvas');
    const placeholder = tile.querySelector('#live-view-placeholder');
    const status = tile.querySelector('#live-view-status');
    const button = tile.querySelector('#live-view-toggle');
    const context = canvas.getContext('2d', {alpha:false});
    const supported = !!context && typeof createImageBitmap === 'function' &&
      typeof IntersectionObserver === 'function' && typeof AbortSignal.any === 'function' &&
      typeof AbortSignal.timeout === 'function';
    let enabled = false, armed = false, inView = false, request, timeout, notice = '';
    // Never store a frame in browser storage, a URL, or rendered page markup.
    function clearFrame() {
      if (!canvas.hidden) {
        canvas.hidden = true;
        canvas.width = canvas.height = 1;
      }
      placeholder.hidden = false;
    }
    const mounted = () => tile.isConnected && !tile.hidden;
    const canRun = () => supported && enabled && armed && mounted() && inView && !document.hidden;
    function renderStatus(message) {
      if (message && status.textContent !== message) status.textContent = message;
      button.textContent = armed ? 'Pause preview' : 'Start preview';
      button.disabled = !enabled || !supported;
    }
    function stopPending() {
      clearTimeout(timeout);
      timeout = null;
      request?.abort();
      clearFrame();
    }
    function reconcile() {
      if (!mounted()) { armed = false; notice = ''; }
      if (!canRun()) {
        stopPending();
        renderStatus(!enabled ? 'Save the layout to enable preview.' : !supported ? 'Preview not supported in this browser.' :
          armed ? 'Waiting for the preview to be in view…' : notice || 'Paused');
      } else if (!request && !timeout) {
        renderStatus('Connecting…');
        void loadFrame();
      }
    }
    async function loadFrame() {
      timeout = null;
      if (!canRun() || request) return;
      const controller = new AbortController();
      request = controller;
      let delay = 1000, bitmap;
      try {
        const result = await fetch('/api/live-view/frame', {
          cache:'no-store', credentials:'same-origin', referrerPolicy:'same-origin', redirect:'error',
          headers:{'X-Dashboard-Request':'1'},
          signal:AbortSignal.any([controller.signal, AbortSignal.timeout(4000)]),
        });
        if ([401,403,404].includes(result.status)) {
          armed = false;
          notice = 'Preview unavailable. It may have been disabled.';
          clearFrame();
          renderStatus(notice);
          return;
        }
        if (!result.ok || result.headers.get('Content-Type')?.split(';')[0].toLowerCase() !== 'image/jpeg')
          throw new Error('Unavailable');
        const frame = await result.blob();
        if (!frame.size || frame.size > 2 * 1024 * 1024) throw new Error('Unsupported frame');
        if (!canRun() || controller.signal.aborted) return;
        bitmap = await createImageBitmap(frame);
        if (!canRun() || controller.signal.aborted) return;
        if (!bitmap.width || !bitmap.height || bitmap.width * bitmap.height > 12e6)
          throw new Error('Unsupported resolution');
        if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
          canvas.width = bitmap.width;
          canvas.height = bitmap.height;
        }
        context.drawImage(bitmap,0,0);
        canvas.hidden = false;
        placeholder.hidden = true;
        renderStatus('Live');
      } catch (_) {
        if (!controller.signal.aborted && canRun()) {
          clearFrame();
          delay = 3000;
          renderStatus('Waiting for the bot’s display…');
        }
      } finally {
        bitmap?.close();
        request = null;
        if (canRun()) timeout = setTimeout(loadFrame, controller.signal.aborted ? 100 : delay);
      }
    }
    if (supported) {
      const observer = new IntersectionObserver(([entry]) => {
        inView = entry.isIntersecting && entry.intersectionRatio >= 0.1;
        reconcile();
      }, {threshold:[0,0.1]});
      observer.observe(stage);
    }
    button.addEventListener('click', () => { if (!button.disabled) {
      armed = !armed; notice = ''; reconcile();
    }});
    document.addEventListener('visibilitychange', reconcile);
    window.addEventListener('pagehide', () => { armed = false; reconcile(); });
    board.addEventListener('cc:layout', reconcile);
    return value => {
      enabled = value === true;
      if (!enabled) { armed = false; notice = ''; }
      reconcile();
    };
  }
  const setLiveView = initLiveView();

  function paint() {
    if (document.hidden) return;
    const now = Date.now();
    renderUnlocks(now);
    renderCoverage(now);
    renderRecentClaims();
  }
  window.CCWidgets = {setLiveView, setSites(value) { sites = Array.isArray(value) ? value : []; paint(); }};
  board.addEventListener('cc:layout', () => {
    if (!showing('recent-claims')) pauseClaims();
    else void refreshRecentClaims();
    if (!showing('system-performance') && request) {
      request.abort();
      lastFetch = -Infinity;
    }
    if (!feedsVisible() && feedRequest) {
      feedRequest.abort();
      lastFeedFetch = -Infinity;
    }
    paint();
    renderFeeds();
    void refreshPerformance();
    void refreshFeeds();
  });
  document.addEventListener('cc:preferences', paint);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      pauseClaims();
      request?.abort();
      feedRequest?.abort();
      lastFetch = -Infinity;
      lastFeedFetch = -Infinity;
      return;
    }
    paint();
    void refreshPerformance();
    void refreshFeeds();
    void refreshRecentClaims();
  });
  setInterval(paint,1000);
  setInterval(refreshPerformance,5000);
  setInterval(refreshFeeds,5000);
  setInterval(refreshRecentClaims,5000);
})();
