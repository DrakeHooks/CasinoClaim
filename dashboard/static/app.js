'use strict';

const $ = id => document.getElementById(id);
const currency = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
let state, mutating = false, noticeTimeout, siteDrag = null, ignoreSiteClickUntil = 0;
const splitViews = new Map();
const chartLabels = { balance: 'Account balance by site', redeemable: 'Redeemable balance by site', trend: 'Recorded balance history', countdowns: 'Unlocks in the next 24h' };
const defaultLayout = [{ id: 'account-split', type: 'balance', zone: 'top', pinned: false }, { id: 'balance-trend', type: 'trend', zone: 'main', pinned: false }, { id: 'unlock-window', type: 'countdowns', zone: 'bottom', pinned: false }];
const units = n => n == null ? '—' : currency.format(n) + ' SC';
const labelize = s => s.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const finite = n => typeof n === 'number' && Number.isFinite(n);
const clone = x => JSON.parse(JSON.stringify(x));
const activeDialog = () => $('dialog').open;

function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, '');
    else if (value != null && value !== false) node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) if (child != null) node.append(child);
  return node;
}
const button = (text, action, attrs) => el('button', { type: 'button', onclick: action, ...attrs }, text);
const title = (text, level = 'h3') => el(level, {}, text);
function setNode(id, node) { $(id).replaceChildren(...(Array.isArray(node) ? node : [node])); }
function setNotice(msg, error = false) {
  clearTimeout(noticeTimeout);
  const notice = $('notice');
  notice.textContent = msg;
  notice.classList.toggle('error', error);
  notice.hidden = false;
  if (!error) noticeTimeout = setTimeout(() => { notice.hidden = true; }, 4200);
}
function safeURL(value) {
  try {
    const u = new URL(value);
    if (u.protocol === 'https:' && !u.username && !u.password) return u.href;
  } catch (_) { /* invalid URL */ }
  return null;
}
function ext(label, url, cls) {
  return el('a', { href: safeURL(url), target: '_blank', rel: 'noopener noreferrer', class: cls }, label);
}
async function request(path, body) {
  const response = await fetch(path, {
    credentials: 'same-origin',
    referrerPolicy: 'same-origin',
    cache: 'no-store',
    ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Dashboard-Request': '1' }, body: JSON.stringify(body) } : {}),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'The dashboard could not complete this request.');
  return data;
}
async function save(path, body, message, { dialog = false } = {}) {
  if (mutating) return false;
  mutating = true;
  try {
    state = await request(path, body);
    if (dialog && activeDialog()) $('dialog').close();
    render(true);
    if (message) setNotice(message);
    return true;
  } catch (error) {
    if (dialog && activeDialog()) {
      const box = $('dialog-error');
      box.hidden = false; box.textContent = error.message;
    } else setNotice(error.message, true);
    return false;
  } finally { mutating = false; }
}
function greeting() {
  const now = new Date();
  const h = now.getHours();
  const time = h >= 5 && h < 12 ? 'morning' : h >= 12 && h < 17 ? 'afternoon' : h >= 17 && h < 22 ? 'evening' : 'night';
  $('greeting').textContent = 'Good ' + time + ', ' + (state?.name || 'User');
  $('dateline').textContent = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric' }).format(now);
}
function updateStatus() {
  const connected = !!state.discord?.connected;
  const lamp = $('discord-light');
  lamp.classList.toggle('online', connected);
  lamp.title = connected ? 'Discord connected' : 'Discord disconnected';
  lamp.setAttribute('aria-label', lamp.title);
  const invite = safeURL(state.discord?.invite);
  $('discord-link').href = invite || 'https://discord.com/developers/applications';
  $('discord-link').title = 'Discord';
  const controlState = state.bot?.state || 'unknown';
  $('bot-state').textContent = labelize(controlState);
  for (const btn of $('controls').querySelectorAll('button')) {
    btn.disabled = !connected || controlState === 'unknown' ||
      (btn.dataset.control === 'start' && controlState === 'running') ||
      (btn.dataset.control === 'pause' && controlState !== 'running') ||
      (btn.dataset.control === 'stop' && controlState === 'stopped');
  }
}
const effective = (site, key) => {
  const override = key === 'balance' ? site.balance_override : site.redeemable_override;
  const recorded = key === 'balance' ? site.recorded_balance : site.recorded_redeemable;
  return { value: finite(override) ? override : (finite(recorded) ? recorded : null), overridden: finite(override) };
};
function sumKnown(values) {
  const known = values.filter(finite);
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
}
function metric(label, value, hint) {
  return el('article', { class: 'metric' }, el('div', { class: 'eyebrow' }, label), el('div', { class: 'value' }, value == null ? '—' : [currency.format(value), ' ', el('span', {class:'unit'}, 'SC')]), el('div', { class: 'hint' }, hint));
}
function renderMetrics() {
  const sites = state.sites || [];
  const total = sites.map(s => effective(s, 'balance').value), redeem = sites.map(s => effective(s, 'redeemable').value);
  const dates = (state.history || []).map(x => x.total_balance).filter(finite);
  const balanceOverrides = sites.filter(x => finite(x.balance_override)).length;
  const redeemableOverrides = sites.filter(x => finite(x.redeemable_override)).length;
  setNode('metrics', [
    metric('Total account balance', sumKnown(total), total.filter(finite).length + ' of ' + sites.length + ' sites with a balance' + (balanceOverrides ? ' · ' + balanceOverrides + ' overridden' : '')),
    metric('Redeemable balance', sumKnown(redeem), redeem.filter(finite).length + ' of ' + sites.length + ' sites with a redeemable balance' + (redeemableOverrides ? ' · ' + redeemableOverrides + ' overridden' : '')),
    metric('Daily average balance', dates.length ? sumKnown(dates) / dates.length : null, dates.length ? 'Across ' + dates.length + ' recorded balance day' + (dates.length === 1 ? '' : 's') : 'No recorded balance history yet'),
  ]);
}
function formatCountdown(raw) {
  const ms = typeof raw === 'number' ? (raw < 1e12 ? raw * 1000 : raw) : Date.parse(raw);
  if (!Number.isFinite(ms)) return '—';
  const seconds = Math.max(0, Math.ceil((ms - Date.now()) / 1000));
  if (!seconds) return 'Check availability';
  const last = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
  return last.map(n => String(n).padStart(2, '0')).join(':');
}
function tick() {
  for (const node of document.querySelectorAll('[data-deadline]')) {
    const raw = node.dataset.deadline;
    node.textContent = formatCountdown(/^\d+$/.test(raw) ? Number(raw) : raw);
  }
}
function renderSites() {
  const sites = state.sites || [];
  const filter = $('site-filter').value.trim().toLowerCase();
  const shown = sites.map((site, i) => ({site, i}))
    .filter(({site}) => !filter || site.name.toLowerCase().includes(filter));
  $('open-all').disabled = !lobbySites(false).length;
  $('open-manual').disabled = !lobbySites(true).length;
  if (!shown.length) {
    const empty = filter ? 'No matching sites.' : 'No sites yet. Add a site from the API panel.';
    for (const id of ['site-list', 'balance-list'])
      setNode(id, el('p', { class: 'empty' }, empty));
    return;
  }
  const mode = site => site.id.startsWith('custom-') ? 'Custom' :
    ({command: 'Command only', tracker: 'Tracker only', legacy: 'Legacy'})[site.mode] ||
    (isAutomated(site) ? 'Scheduled' : 'Not scheduled');
  const row = (...children) => el('li', { class: 'data-row' }, children);
  const directory = shown.map(({site}) => {
    const lobby = safeURL(site.url) ? ext(site.name, site.url, 'row-title') : el('span', { class: 'row-title' }, site.name);
    const credential = site.credential_key ?
      button(site.credentials_configured ? 'Saved' : 'Set', () => editCredentials(site), {
        class: 'quiet-button credential-cell', 'aria-label': 'Credentials for ' + site.name,
      }) : el('span', {class: 'quiet credential-cell', 'aria-label': 'No managed credentials'}, '—');
    const tile = row(
      el('div', { class: 'row-name' }, lobby, el('p', { class: 'small', title: site.note || null }, mode(site))),
      el('span', { class: 'row-time' }, site.available_at == null ?
        el('span', { class: 'quiet', 'aria-label': 'No countdown recorded' }, '—') :
        el('span', { class: 'timer', 'data-deadline': site.available_at, title: 'Last recorded site countdown' }, formatCountdown(site.available_at))),
      credential,
      el('div', { class: 'row-tools' },
        siteHandle(site),
        button('×', () => removeSite(site), { class: 'quiet-button remove-site', 'aria-label': 'Remove ' + site.name, title: 'Remove site' })));
    tile.dataset.siteId = site.id;
    return tile;
  });
  const amount = (site, key, name) => {
    const data = effective(site, key);
    const at = site[key + '_recorded_at'];
    const source = site[key + '_source'];
    const date = finite(at) && at > 0 ? new Date(at * 1000) : null;
    const note = date && Number.isFinite(date.getTime()) && (source === 'auto' || source === 'manual')
      ? (source === 'auto' ? 'Auto' : 'Manual') + ' · ' +
        new Intl.DateTimeFormat(undefined, {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}).format(date)
      : '';
    return el('span', { class: 'balance-reading', title: name + (data.overridden ? ' · Manual override' : note ? ' · ' + note : '') },
      el('span', { class: 'small' }, name),
      el('strong', {}, units(data.value)),
      data.overridden ? el('i', { class: 'override' }, 'Override') :
        note && finite(data.value) ? el('time', { class: 'balance-source', datetime: date.toISOString() }, note) : null);
  };
  const balances = shown.map(({site}) => row(
    el('span', { class: 'row-title' }, site.name),
    el('div', { class: 'balance-readings' }, amount(site, 'balance', 'Account'), amount(site, 'redeemable', 'Redeemable')),
    button('Edit', () => editBalance(site), { class: 'quiet-button', 'aria-label': 'Balances for ' + site.name })));
  setNode('site-list', el('ul', { 'aria-label': 'Casino sites', class: 'api-rows' }, directory));
  setNode('balance-list', el('ul', { 'aria-label': 'Casino balances', class: 'balance-rows' }, balances));
}

function dialogForm(heading, hint, fields, submitText, submit) {
  const dialog = $('dialog');
  const form = el('form', { class: 'dialog-inner', onsubmit: async event => {
    event.preventDefault();
    const submitButton = form.querySelector('[type="submit"]');
    submitButton.disabled = true;
    try { await submit(new FormData(form)); }
    finally { submitButton.disabled = false; }
  } },
  el('header', { class: 'dialog-header' }, title(heading, 'h2'), button('×', () => dialog.close(), { 'aria-label': 'Close dialog' })),
  hint ? el('p', { class: 'dialog-hint' }, hint) : null, el('div', { class: 'dialog-fields' }, fields),
  el('p', { id: 'dialog-error', class: 'dialog-error', role: 'alert', hidden: true }),
  el('footer', { class: 'dialog-actions' }, button('Cancel', () => dialog.close()), el('button', { type: 'submit', class: 'primary' }, submitText)));
  form.querySelector('h2').id = 'dialog-title';
  setNode('dialog-content', form);
  dialog.showModal();
}
function field(name, label, attrs = {}, hint) {
  return el('label', { class: 'field' }, label, el('input', { name, ...attrs }), hint ? el('small', {}, hint) : null);
}
function selectField(label, control) { return el('label', { class: 'field' }, label, control); }
function option(value, label) { return el('option', { value }, label); }
const dialogError = message => { $('dialog-error').textContent = message; $('dialog-error').hidden = false; };

function addSite() {
  const existing = new Set((state.sites || []).map(s => s.id));
  const available = (state.catalog || []).filter(c => !existing.has(c.id));
  const choices = el('select', { name: 'choice' }, option('', 'Choose a supported site…'), available.map(c => option(c.id, c.name + (!safeURL(c.url) ? ' (no verified lobby)' : ''))), option('custom', 'Custom site'));
  const custom = el('div', { class: 'dialog-fields', hidden: true },
    field('name', 'Site name', { maxlength: 80 }), field('url', 'Lobby URL', { type: 'url', placeholder: 'https://example.com/lobby' }));
  choices.required = true;
  choices.addEventListener('change', () => {
    custom.hidden = choices.value !== 'custom';
    for (const input of custom.querySelectorAll('input')) input.required = !custom.hidden;
  });
  dialogForm('Add site', 'Choose a supported casino or add a custom HTTPS lobby. Custom entries are tracked here, not scheduled by the bot.',
    [selectField('Casino', choices), custom], 'Add site', data => {
      if (data.get('choice') === 'custom') {
        if (!data.get('name')?.trim() || !safeURL(data.get('url'))) return dialogError('Enter a site name and an HTTPS lobby URL without embedded credentials.');
        return save('/api/sites', { action: 'add', name: data.get('name').trim(), url: data.get('url').trim() }, 'Site added.', { dialog: true });
      }
      return save('/api/sites', { action: 'add', id: data.get('choice') }, 'Site added.', { dialog: true });
    });
}
function removeSite(site) {
  dialogForm('Remove site', 'Remove ' + site.name + ' from the dashboard? This does not delete its credentials or change the bot schedule.', [], 'Remove site',
    () => save('/api/sites', { action: 'remove', id: site.id }, 'Site removed.', { dialog: true }));
}
function isAutomated(site) {
  const schedule = state.config?.casinos?.find(entry => entry.key === site.id);
  return schedule ? schedule.enabled !== false : site.mode === 'auto';
}
function lobbySites(manualOnly) {
  return (state?.sites || []).filter(site => safeURL(site.url) && (!manualOnly || !isAutomated(site)));
}
function focusSite(id) {
  [...document.querySelectorAll('.site-grip')].find(handle => handle.dataset.siteId === id)?.focus({preventScroll: true});
}
async function relocateSite(id, direction) {
  if (await save('/api/sites', { action: 'move', id, direction })) focusSite(id);
}
async function moveSiteNextTo(id, target, where) {
  const ids = state.sites.map(site => site.id);
  const from = ids.indexOf(id);
  if (from < 0 || id === target) return;
  ids.splice(from, 1);
  const index = ids.indexOf(target);
  if (index < 0) return;
  ids.splice(index + (where === 'after' ? 1 : 0), 0, id);
  if (await save('/api/sites', { action: 'reorder', ids }, null, { dialog: activeDialog() })) focusSite(id);
}
function moveSiteDialog(site) {
  const others = state.sites.filter(item => item.id !== site.id);
  if (!others.length) return;
  const place = el('select', {name:'where'}, option('before','Before'), option('after','After'));
  const target = el('select', {name:'target'}, others.map(item => option(item.id,item.name)));
  dialogForm('Move ' + site.name, '', [selectField('Place it', place), selectField('Site', target)], 'Move',
    values => moveSiteNextTo(site.id, values.get('target'), values.get('where')));
}
function showSiteDrop() {
  if (!siteDrag?.active) return;
  const {x,y, id, scroller} = siteDrag;
  const box = scroller.getBoundingClientRect();
  if (y >= box.top && y <= box.bottom) {
    if (y - box.top < 28) scroller.scrollTop -= 7;
    if (box.bottom - y < 28) scroller.scrollTop += 7;
  }
  const tiles = [...document.querySelectorAll('.api-rows .data-row')];
  const hit = document.elementFromPoint(x,y)?.closest('.api-rows .data-row');
  for (const tile of tiles) tile.classList.remove('drop-before','drop-after');
  siteDrag.target = null;
  if (hit && hit.dataset.siteId !== id) {
    const rect = hit.getBoundingClientRect();
    siteDrag.target = hit.dataset.siteId;
    siteDrag.where = y >= rect.top + rect.height/2 ? 'after' : 'before';
    hit.classList.add('drop-' + siteDrag.where);
  }
  siteDrag.frame = requestAnimationFrame(showSiteDrop);
}
function finishSiteDrag(event, commit) {
  if (!siteDrag || siteDrag.pointer !== event.pointerId) return;
  const {active, frame, id, target, where, handle} = siteDrag;
  siteDrag = null;
  cancelAnimationFrame(frame);
  handle.closest('.data-row')?.classList.remove('site-dragging');
  for (const row of document.querySelectorAll('.drop-before, .drop-after')) row.classList.remove('drop-before','drop-after');
  if (!active) return;
  ignoreSiteClickUntil = performance.now() + 400;
  if (commit && target) moveSiteNextTo(id, target, where);
}
function siteHandle(site) {
  const grip = svg('svg', {viewBox:'0 0 16 16', 'aria-hidden':'true', width:13, height:13});
  for (const x of [6,10]) for (const y of [4,8,12]) grip.append(svg('circle', {cx:x,cy:y,r:1,fill:'currentColor'}));
  return button(grip, () => { if (performance.now() > ignoreSiteClickUntil) moveSiteDialog(site); }, {
    class:'quiet-button site-grip', 'data-site-id':site.id, 'aria-label':'Reorder ' + site.name,
    title:'Drag to reorder; press Enter for options', draggable:false,
    onkeydown:event => {
      if (!['ArrowUp','ArrowDown'].includes(event.key)) return;
      event.preventDefault();
      relocateSite(site.id,event.key==='ArrowUp'?'up':'down');
    },
    onpointerdown:event => {
      if (event.button !== 0 || mutating || siteDrag) return;
      const handle = event.currentTarget;
      handle.setPointerCapture(event.pointerId);
      siteDrag = {id:site.id,pointer:event.pointerId,startY:event.clientY,x:event.clientX,y:event.clientY,
        handle,scroller:handle.closest('.pane-body'),active:false,frame:0};
    },
    onpointermove:event => {
      if (!siteDrag || siteDrag.pointer !== event.pointerId) return;
      siteDrag.x = event.clientX;
      siteDrag.y = event.clientY;
      if (!siteDrag.active && Math.abs(event.clientY-siteDrag.startY) > 5) {
        siteDrag.active = true;
        siteDrag.handle.closest('.data-row').classList.add('site-dragging');
        showSiteDrop();
      }
    },
    onpointerup:event => finishSiteDrag(event,true),
    onpointercancel:event => finishSiteDrag(event,false),
    onlostpointercapture:event => finishSiteDrag(event,false),
  });
}
function editCredentials(site) {
  const custom = site.id.startsWith('custom-');
  const scope = custom ? 'Stored for reference only; the bot never submits credentials for a custom site.' : 'Stored in the bot’s .env file. Follow the server setup notes to reload saved credentials.';
  const fields = [
    field('username', 'Username or email', { required: true, autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' }),
    field('password', 'Password', { type: 'password', required: true, autocomplete: 'new-password' }),
  ];
  if (site.credentials_configured) {
    fields.push(el('details', { class: 'clear-credentials' }, el('summary', {}, 'Clear stored credentials'),
      el('p', { class: 'small' }, 'Remove this site’s credential values from the .env file.'),
      button('Confirm clear', () => save('/api/credentials', { id: site.id, action: 'clear' }, 'Credentials cleared.', { dialog: true }))));
  }
  dialogForm(site.name + ' credentials', scope + ' Existing passwords aren’t sent back to your browser.',
    fields, 'Save credentials', data => save('/api/credentials', { id: site.id, username: data.get('username'), password: data.get('password') }, 'Credentials saved to .env.', { dialog: true }));
}
function editBalance(site) {
  const modes = el('select', { name: 'action' }, option('record', 'Record balance'), option('override', 'Manual override'));
  const tracker = el('p', { class: 'dialog-hint' }, 'A recorded balance is kept in daily history. A verified automatic reading can replace it. Leave a value blank to clear it.');
  const opts = { type: 'number', step: '0.01', min: '0', inputmode: 'decimal' };
  const balance = field('balance', 'Account balance (SC)', opts);
  const redeemable = field('redeemable', 'Redeemable balance (SC)', opts);
  const sync = () => {
    const record = modes.value === 'record';
    balance.lastElementChild.value = (record ? site.recorded_balance : site.balance_override) ?? '';
    redeemable.lastElementChild.value = (record ? site.recorded_redeemable : site.redeemable_override) ?? '';
    tracker.textContent = record ? 'A recorded balance is kept in daily history. A verified automatic reading can replace it. Leave a value blank to clear it.' :
      'An override stays in place after automatic reads. It affects current totals without rewriting history. Leave it blank to clear it.';
  };
  modes.addEventListener('change', sync);
  sync();
  dialogForm(site.name + ' balances', '', [selectField('Update type', modes), balance, redeemable, tracker], 'Save balances',
    data => save('/api/balance', { id: site.id, action: data.get('action'), balance: data.get('balance') === '' ? null : Number(data.get('balance')), redeemable: data.get('redeemable') === '' ? null : Number(data.get('redeemable')) }, 'Balances saved.', { dialog: true }));
}
function openAll(manualOnly = false) {
  $('lobby-options').open = false;
  const links = lobbySites(manualOnly);
  const blocked = [];
  for (const site of links) {
    const opened = window.open('about:blank', '_blank');
    if (!opened) { blocked.push(site); continue; }
    try { opened.opener = null; opened.location.replace(safeURL(site.url)); }
    catch (_) { opened.close(); blocked.push(site); }
  }
  $('popup-fallback').hidden = !blocked.length;
  if (blocked.length) setNode('popup-fallback', [
    el('strong', {}, 'Your browser blocked some tabs.'), ' Open the remaining lobbies below or allow pop-ups for this dashboard.',
    el('ul', {}, blocked.map(s => el('li', {}, ext(s.name, s.url))))]);
}

const currentLayout = () => Array.isArray(state.layout) ? state.layout : defaultLayout;
const writeLayout = layout => save('/api/layout', { layout });

function changeChart(id, change) {
  const layout = clone(currentLayout());
  const index = layout.findIndex(c => c.id === id);
  if (index < 0) return;
  const chart = layout[index];
  if (change === 'remove') layout.splice(index, 1);
  else if (change === 'pin') chart.pinned = !chart.pinned;
  else if (change === 'overrides') chart.include_overrides = !chart.include_overrides;
  else return;
  return writeLayout(layout);
}
function addChart() {
  const choices = el('select', { name: 'type', required: true }, Object.entries(chartLabels).map(([k, v]) => option(k, v)));
  dialogForm('Add chart', 'Add it to the dashboard, then use Edit layout to place and size it.',
    [selectField('Chart type', choices)], 'Add chart', data => {
      const id = 'chart-' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
      return save('/api/layout', { layout: [...currentLayout(), { id, type: data.get('type'), zone: 'main', pinned: false }] }, 'Chart added.', { dialog: true });
    });
}
function svg(tag, attrs = {}) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  return element;
}
function splitChart(kind, includeOverrides) {
  const data = (state.sites || []).map(site => ({
    name: site.name, ...(includeOverrides ? effective(site, kind) : {
      value: kind === 'balance' ? site.recorded_balance : site.recorded_redeemable, overridden: false,
    }),
  }));
  return CCVisuals.donut(data,{kind});
}
function trendChart() { return CCVisuals.trend(state.history || []); }
function unlockChart() {
  const timers = (state.sites || []).filter(site=>finite(site.available_at)).map(site=>({
    site,time:site.available_at<1e12?site.available_at*1000:site.available_at,
  }));
  return el('div',{'data-unlock-chart':''},CCVisuals.unlock(timers,Date.now()));
}

function pinIcon() {
  const icon = svg('svg', {viewBox:'0 0 20 20', 'aria-hidden':'true', width:13, height:13});
  icon.append(svg('path', {d:'M7 3.5h6l-1 4 2.5 3v1H5.5v-1l2.5-3-1-4Z', stroke:'currentColor',
    'stroke-linejoin':'round', class:'pin-head'}),
    svg('path', {d:'M10 11.5v5', stroke:'currentColor', 'stroke-linecap':'round', fill:'none'}));
  return icon;
}
function chartCard(item, i, first) {
  const primaryBalance = item.type==='balance' && first.balance===item.id;
  const primaryTimer = item.type==='countdowns' && first.countdowns===item.id;
  const rank=primaryBalance?2:primaryTimer?5:10+i;
  let body;
  if (item.type==='balance') {
    const views=el('div',{class:'chart-views',role:'group','aria-label':'Balance measure'});
    const plot=el('div',{class:'distribution-plot'});
    const choices=[['balance','Account SC'],['redeemable','Redeemable SC']];
    function selectView(kind) {
      splitViews.set(item.id,kind);
      for (const control of views.querySelectorAll('button'))
        control.setAttribute('aria-pressed',String(control.dataset.balanceView===kind));
      plot.replaceChildren(splitChart(kind,item.include_overrides===true));
    }
    for (const [value,label] of choices) views.append(button(label,()=>selectView(value),
      {'data-balance-view':value,'aria-pressed':'false'}));
    selectView(splitViews.get(item.id)||'balance');
    body=el('div',{class:'distribution'},views,plot);
  } else {
    body=item.type==='countdowns'?unlockChart():item.type==='trend'?trendChart():splitChart('redeemable',item.include_overrides===true);
  }
  const pin=button(pinIcon(),()=>changeChart(item.id,'pin'),{class:'pin-button chart-button',
    'aria-label':item.pinned?'Unpin chart':'Pin chart',title:item.pinned?'Unpin chart to move or resize it':'Pin chart in this position',
    'aria-pressed':String(!!item.pinned)});
  const remove=button('×',()=>changeChart(item.id,'remove'),{class:'chart-button',
    'aria-label':'Remove '+chartLabels[item.type],title:'Remove chart'});
  return el('section',{class:'widget widget-chart', 'data-chart':'1','data-widget':'chart:'+item.id,
    'data-label':chartLabels[item.type], 'data-rank':rank, 'data-width':5,
    'data-height':primaryBalance?3:4,'data-locked':String(!!item.pinned)},
    el('div',{class:'widget-heading'},title(item.type==='balance'?'Balance distribution':chartLabels[item.type],'h2'),el('div',{class:'chart-actions'},pin,remove)),
    el('div',{class:'widget-scroll'},body,
      ['balance','redeemable'].includes(item.type)?el('label',{class:'chart-source'},
        el('input',{type:'checkbox', checked:item.include_overrides===true,
          onchange:()=>changeChart(item.id,'overrides')}),'Include manual overrides'):null));
}
function renderCharts() {
  const list=currentLayout().filter(item=>chartLabels[item.type]);
  const first=Object.fromEntries(['balance','countdowns'].map(kind=>
    [kind,list.find(item=>item.type===kind)?.id]));
  const board=$('workbench');
  for (const tile of board.querySelectorAll(':scope > [data-chart]')) tile.remove();
  board.append(...list.map((item,index)=>chartCard(item,index,first)));
}

const configGroups = {
  bot: 'Bot preferences',
  autoauth: 'Automatic authentication',
  autodataclear: 'Browser data cleanup',
};
const secretConfig = key => /(?:password|secret|token|api[_-]?key|credential|private[_-]?key)/i.test(key);
function renderConfig() {
  const config = state.config;
  if (!config || !Object.keys(config).length) {
    setNode('config-form', el('p', { class: 'empty' }, 'The bot configuration isn’t available yet.'));
    return;
  }
  const fieldsets = [];
  for (const [section, label] of Object.entries(configGroups)) {
    const collection = Object.entries(config[section] || {}).filter(([key, value]) =>
      !secretConfig(key) && (typeof value === 'boolean' || typeof value === 'string' || finite(value) ||
      (Array.isArray(value) && value.every(x => x == null || ['string','number','boolean'].includes(typeof x)))));
    if (!collection.length) continue;
    const fields = collection.map(([key, value]) => {
      const name = section + ':' + key;
      const label = labelize(key);
      if (typeof value === 'boolean') return el('label', { class: 'field checkbox' }, el('input', { type: 'checkbox', name, checked: value }), label);
      if (finite(value)) return field(name, label, { type: 'number', step: section === 'bot' ? '1' : 'any',
        min: key === 'loop_stagger_seconds' ? 0 : 1, max: section === 'bot' ? 86400 : 525600, value, required: true });
      if (Array.isArray(value)) return selectField(label, el('textarea', { name, rows: 3 }, JSON.stringify(value)));
      return field(name, label, { type: 'text', value });
    });
    fieldsets.push(el('fieldset', {}, el('legend', {}, label), el('div', { class: 'config-grid' }, fields)));
  }
  if (Array.isArray(config.casinos) && config.casinos.length) {
    const rows = config.casinos.map(item => el('div', { class: 'casino-config' },
      el('label', { class: 'field checkbox' }, el('input', { type: 'checkbox', name: 'enabled:' + item.key, checked: !!item.enabled }), item.display_name || item.key),
      field('interval:' + item.key, 'Check every (minutes)', { type: 'number', min: 0.000001, max: 525600, step: 'any', value: item.interval_minutes ?? 1440, required: true })));
    fieldsets.push(el('fieldset', {}, el('legend', {}, 'Casino schedule'), rows));
  }
  setNode('config-form', [
    ...fieldsets,
    !fieldsets.length ? el('p', { class: 'empty' }, 'No editable settings were found.') : null,
    el('div', { class: 'dialog-actions' }, el('button', { class: 'primary', type: 'submit', disabled: !fieldsets.length }, 'Save settings')),
  ].filter(Boolean));
}
async function submitConfig(event) {
  event.preventDefault();
  const controls = event.currentTarget.elements;
  // Store patches only for displayed keys. The backend preserves other TOML.
  const config = {};
  try {
    for (const section of Object.keys(configGroups)) {
      const group = config[section] = {};
      for (const [key, current] of Object.entries(state.config?.[section] || {})) {
        const input = controls.namedItem(section + ':' + key);
        if (!input) continue;
        if (typeof current === 'boolean') group[key] = input.checked;
        else if (finite(current)) group[key] = input.valueAsNumber;
        else if (Array.isArray(current)) {
          let collection;
          try { collection = JSON.parse(input.value); } catch (_) { throw new Error(labelize(key) + ' must be an array, e.g. ["a", "b"].'); }
          if (!Array.isArray(collection) || collection.some(x => x == null || !['number','string','boolean'].includes(typeof x)))
            throw new Error(labelize(key) + ' must contain only strings, numbers or yes/no values.');
          group[key] = collection;
        } else group[key] = input.value;
      }
    }
    config.casinos = (state.config?.casinos || []).map(item => ({
      key: item.key, display_name: item.display_name,
      enabled: controls.namedItem('enabled:' + item.key)?.checked ?? item.enabled,
      interval_minutes: controls.namedItem('interval:' + item.key)?.valueAsNumber ?? item.interval_minutes,
    }));
    await save('/api/config', { config }, 'Settings saved to TOML.');
  } catch (error) { setNotice(error.message, true); }
}
function render(full = false) {
  greeting();
  updateStatus();
  const nextSites = JSON.stringify(state.sites || []);
  const nextHistory = JSON.stringify(state.history || []);
  const nextLayout = JSON.stringify(state.layout);
  const nextConfig = JSON.stringify(state.config);
  if (full || render.sites !== nextSites + nextConfig) {
    renderSites(); render.sites = nextSites + nextConfig;
  }
  if (full || render.balance !== nextSites + nextHistory) {
    renderMetrics(); render.balance = nextSites + nextHistory;
  }
  if (full || render.charts !== nextSites + nextHistory + nextLayout) {
    renderCharts(); render.charts = nextSites + nextHistory + nextLayout;
  }
  if (full || (render.config !== nextConfig && !$('config-details').open)) {
    renderConfig(); render.config = nextConfig;
  }
  $('add-site').disabled = false;
  $('add-chart').disabled = false;
  workbench.sync(state.workspace);
  tick();
}
$('add-site').disabled = true;
$('add-chart').disabled = true;
$('open-all').disabled = true;
$('open-manual').disabled = true;
$('controls').querySelectorAll('button').forEach(btn => {
  btn.disabled = true;
  btn.addEventListener('click', () => { if (state) save('/api/control', { action: btn.dataset.control }, 'Bot control request sent.'); });
});
$('add-site').addEventListener('click', addSite);
$('add-chart').addEventListener('click', addChart);
$('open-all').addEventListener('click', () => openAll(false));
$('open-manual').addEventListener('click', () => openAll(true));
document.addEventListener('pointerdown', event => {
  const options = $('lobby-options');
  if (options.open && !options.contains(event.target)) options.open = false;
});
$('lobby-options').addEventListener('keydown', event => {
  if (event.key === 'Escape') { $('lobby-options').open = false; $('lobby-options').querySelector('summary').focus(); }
});
$('site-filter').addEventListener('input', () => { if (state) { renderSites(); tick(); } });

const workbench = new CCWorkbench('home',{
  onSaved:data=>{ if(state) state.workspace=data.workspace; },
});
$('config-form').addEventListener('submit', submitConfig);
$('config-details').addEventListener('toggle', () => {
  if (!state || !$('config-details').open) return;
  const next = JSON.stringify(state.config);
  if (render.config !== next) { renderConfig(); render.config = next; }
});
$('dialog').addEventListener('close', () => { $('dialog-content').replaceChildren(); });

let loadingProjection = false, projectionDate = '', projectionKey = '';
async function refreshProjection() {
  if (loadingProjection || document.hidden) return;
  loadingProjection = true;
  const now = new Date();
  const month = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0');
  const day = now.getDate();
  const date = month + '-' + day;
  $('projection-month').textContent = new Intl.DateTimeFormat(undefined, {month:'short',year:'numeric'}).format(now) + ' · USD';
  try {
    const data = await request('/api/projection?month=' + month);
    const key = JSON.stringify([data, day]);
    if (key !== projectionKey || date !== projectionDate) {
      setNode('monthly-projection', CCVisuals.projection(data.net_cents_by_day, day, now));
      projectionKey = key;
      projectionDate = date;
    }
  } catch (_) {
    // Retain data from this day's last successful read during a transient error.
    if (projectionDate !== date) {
      setNode('monthly-projection', el('p', {class:'projection-empty'}, 'Couldn’t load the projection. The dashboard will retry.'));
      projectionKey = '';
    }
  } finally { loadingProjection = false; }
}

let refreshing = false;
async function refresh() {
  if (refreshing || mutating || siteDrag || workbench.editing || activeDialog() || document.hidden) return;
  refreshing = true;
  try {
    const before = state;
    const next = await request('/api/state');
    if (mutating || siteDrag || workbench.editing || state !== before || activeDialog()) return;
    state = next;
    render(!before);
  } catch (error) {
    if (!window.CCUpdater?.restarting()) {
      if (!state) setNode('site-list', el('p', { class: 'empty' }, 'Couldn’t load the dashboard. Check your connection and reload.'));
      setNotice(error.message, true);
    }
  } finally { refreshing = false; }
}

greeting();
refresh();
refreshProjection();
setInterval(refresh, 12000);
setInterval(refreshProjection, 30000);
setInterval(tick, 1000);
setInterval(() => {
  if (!state || siteDrag || workbench.editing || activeDialog() || document.hidden) return;
  for (const box of document.querySelectorAll('[data-unlock-chart]')) {
    const selected=[...box.querySelectorAll('.viz-bin-button')].findIndex(button=>button.getAttribute('aria-pressed')==='true');
    const chart=unlockChart();
    box.replaceWith(chart);
    if (selected>=0) chart.querySelectorAll('.viz-bin-button')[selected]?.click();
  }
  tick();
}, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { greeting(); tick(); refresh(); refreshProjection(); } });
