'use strict';

const $ = id => document.getElementById(id);
const currency = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
let state, mutating = false, dragged = null, noticeTimeout, siteDrag = null, ignoreSiteClickUntil = 0;
const chartLabels = { balance: 'Account balance by site', redeemable: 'Redeemable balance by site', trend: 'Recorded balance history', countdowns: 'Unlocks in the next 24h' };
const defaultLayout = [{ id: 'account-split', type: 'balance', zone: 'top', pinned: false }, { id: 'balance-trend', type: 'trend', zone: 'main', pinned: false }, { id: 'unlock-window', type: 'countdowns', zone: 'bottom', pinned: false }];
const shades = ['#254c3d', '#759381', '#a6b6a7', '#45524a', '#c5ccb9', '#597761', '#9c9b84', '#697971', '#d7d8c7'];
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
  return el('article', { class: 'metric' }, el('div', { class: 'eyebrow' }, label), el('div', { class: 'value' }, units(value)), el('div', { class: 'hint' }, hint));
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
    return el('span', { class: 'balance-reading', title: name + (data.overridden ? ' · Manual override' : '') },
      el('span', { class: 'small' }, name),
      el('strong', {}, units(data.value)),
      data.overridden ? el('i', { class: 'override' }, 'Override') : null);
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
  const tracker = el('p', { class: 'dialog-hint' }, 'A recorded balance is kept in daily history. Leave a value blank when it’s unknown.');
  const opts = { type: 'number', step: '0.01', min: '0', inputmode: 'decimal' };
  const balance = field('balance', 'Account balance (SC)', opts);
  const redeemable = field('redeemable', 'Redeemable balance (SC)', opts);
  const sync = () => {
    const record = modes.value === 'record';
    balance.lastElementChild.value = (record ? site.recorded_balance : site.balance_override) ?? '';
    redeemable.lastElementChild.value = (record ? site.recorded_redeemable : site.redeemable_override) ?? '';
    tracker.textContent = record ? 'A recorded balance is kept in daily history. Leave a value blank when it’s unknown.' :
      'An override affects current totals and pie charts without rewriting recorded history. Leave an override blank to clear it.';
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
const zoneOf = item => item.zone || 'main';

function changeChart(id, change) {
  const layout = clone(currentLayout());
  const index = layout.findIndex(c => c.id === id);
  if (index < 0) return;
  const chart = layout[index];
  if (change === 'remove') layout.splice(index, 1);
  else if (change === 'pin') chart.pinned = !chart.pinned;
  else if (change === 'overrides') chart.include_overrides = !chart.include_overrides;
  else if (['up', 'down'].includes(change)) {
    const inZone = layout.filter(c => zoneOf(c) === zoneOf(chart) && !!c.pinned === !!chart.pinned);
    const neighbor = inZone[inZone.findIndex(c => c.id === id) + (change === 'up' ? -1 : 1)];
    if (!neighbor) return;
    const target = layout.indexOf(neighbor);
    [layout[index], layout[target]] = [layout[target], layout[index]];
  } else chart.zone = change;
  return writeLayout(layout);
}
function dropChart(target) {
  if (!dragged || dragged === target.id) return;
  const layout = clone(currentLayout());
  const from = layout.findIndex(c => c.id === dragged);
  if (from < 0) return;
  const [chart] = layout.splice(from, 1);
  const targetIndex = layout.findIndex(c => c.id === target.id);
  if (targetIndex < 0) return;
  chart.zone = zoneOf(target);
  layout.splice(targetIndex, 0, chart);
  dragged = null;
  return writeLayout(layout);
}
function addChart() {
  const choices = el('select', { name: 'type', required: true }, Object.entries(chartLabels).map(([k, v]) => option(k, v)));
  dialogForm('Add chart', 'Choose a chart to add to this dashboard. Move it to another section or pin it to the front of its section.',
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
function svgText(parent, text, options) {
  const node = svg('text', options);
  node.textContent = text;
  parent.append(node);
}
function splitChart(kind, includeOverrides) {
  const data = (state.sites || []).map(site => ({
    name: site.name, ...(includeOverrides ? effective(site, kind) : {
      value: kind === 'balance' ? site.recorded_balance : site.recorded_redeemable, overridden: false,
    }),
  })).filter(s => finite(s.value)).sort((a, b) => b.value - a.value);
  const total = sumKnown(data.map(row => row.value));
  if (total == null) return el('p', { class: 'empty' }, 'No ' + (kind === 'balance' ? 'account' : 'redeemable') + ' balances recorded yet.');
  const pie = svg('svg', { viewBox: '0 0 180 180', class: 'pie', role: 'img', 'aria-label': kind === 'balance' ? 'Account balance distribution' : 'Redeemable balance distribution' });
  const r = 71; const length = 2 * Math.PI * r;
  pie.append(svg('circle', { cx: 90, cy: 90, r, fill: 'none', stroke: '#dededa', 'stroke-width': 22 }));
  let offset = 0;
  if (total > 0) {
    for (const [index, row] of data.entries()) {
      if (!row.value) continue;
      const segment = row.value / total * length;
      const gap = row.value < total ? Math.min(3, segment * .35) : 0;
      pie.append(svg('circle', {
        cx: 90, cy: 90, r, fill: 'none', stroke: shades[index % shades.length], 'stroke-width': 22,
        'stroke-dasharray': Math.max(0, segment - gap) + ' ' + (length + gap),
        'stroke-dashoffset': -offset, transform: 'rotate(-90 90 90)',
      }));
      offset += segment;
    }
  }
  svgText(pie, new Intl.NumberFormat(undefined, { notation: total >= 10000 ? 'compact' : 'standard', maximumFractionDigits: 2 }).format(total),
    { x: 90, y: 90, 'text-anchor': 'middle', fill: '#191919', 'font-size': 25, 'font-weight': 700 });
  svgText(pie, 'TOTAL SC', { x: 90, y: 107, 'text-anchor': 'middle', fill: '#626262', 'font-size': 9, 'letter-spacing': 2 });
  const legend = el('ul', { class: 'legend' }, data.map((row, i) => {
    const dot = svg('svg', { class: 'legend-dot', viewBox: '0 0 8 8', 'aria-hidden': 'true' });
    dot.append(svg('rect', { width: 8, height: 8, fill: shades[i % shades.length] }));
    return el('li', {}, dot, el('span', { class: 'label', title: row.overridden ? 'Manual override' : 'Recorded balance' }, row.name), el('strong', {}, units(row.value)));
  }));
  return el('div', { class: 'chart-area' }, pie, legend);
}
function trendChart() {
  const history = [...(state.history || [])].sort((a, b) => String(a.date).localeCompare(String(b.date))).slice(-30);
  const known = history.flatMap(row => [row.total_balance, row.total_redeemable]).filter(finite);
  if (!known.length) return el('p', { class: 'empty' }, 'Record balances to start a daily history. Overrides don’t change past snapshots.');
  const chart = svg('svg', { viewBox: '0 0 380 184', class: 'trend', role: 'img', 'aria-label': 'Daily recorded account and redeemable balances' });
  const end = 371, left = 63, bottom = 153, top = 16;
  const max = Math.max(1, ...known);
  const xp = index => left + (end - left) * (history.length === 1 ? .5 : index / (history.length - 1));
  const yp = value => bottom - (bottom - top) * value / max;
  for (const fraction of [0, .5, 1]) {
    const y = yp(max * fraction);
    chart.append(svg('line', { x1: left, x2: end, y1: y, y2: y, stroke: '#d6d6cf' }));
    svgText(chart, new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(max * fraction),
      { x: left - 8, y: y + 4, fill: '#626262', 'font-size': 11, 'text-anchor': 'end' });
  }
  for (const [key, color, dash] of [['total_balance', '#1a1a1a', 'none'], ['total_redeemable', '#777', '4 3']]) {
    let group = [];
    function flush() {
      if (!group.length) return;
      chart.append(svg('polyline', { points: group.join(' '), fill: 'none', stroke: color, 'stroke-width': 2, 'stroke-dasharray': dash }));
      for (const point of group) {
        const [x,y] = point.split(',');
        chart.append(svg('circle', { cx: x, cy: y, r: 2.5, fill: color }));
      }
      group = [];
    }
    history.forEach((entry, i) => finite(entry[key]) ? group.push(xp(i) + ',' + yp(entry[key])) : flush());
    flush();
  }
  svgText(chart, String(history[0].date), { x: left, y: 177, fill: '#626262', 'font-size': 10 });
  if (history.length > 1)
    svgText(chart, String(history.at(-1).date), { x: end, y: 177, fill: '#626262', 'font-size': 10, 'text-anchor': 'end' });
  return el('div', {}, chart, el('div', { class: 'chart-key' }, el('span', {}, 'Recorded account balance'), el('span', { class: 'redeem-key' }, 'Recorded redeemable balance')));
}
function pinIcon() {
  const icon = svg('svg', {viewBox:'0 0 20 20', 'aria-hidden':'true', width:13, height:13});
  icon.append(svg('path', {d:'M7 3.5h6l-1 4 2.5 3v1H5.5v-1l2.5-3-1-4Z', stroke:'currentColor',
    'stroke-linejoin':'round', class:'pin-head'}),
    svg('path', {d:'M10 11.5v5', stroke:'currentColor', 'stroke-linecap':'round', fill:'none'}));
  return icon;
}
function unlockChart() {
  const wrap = el('div', {class:'unlock-body', 'data-unlock-chart':''});
  const now = Date.now();
  const hour = 3600000;
  const timers = (state.sites || []).filter(s => finite(s.available_at)).map(site => ({
    site, time:site.available_at < 1e12 ? site.available_at * 1000 : site.available_at,
  })).filter(r => r.time > now && r.time <= now + 24*hour).sort((a,b) => a.time - b.time);
  if (!timers.length) {
    wrap.append(el('p', {class:'empty'}, 'No recorded unlocks in the next 24 hours.'));
    return wrap;
  }
  const counts = Array(6).fill(0);
  for (const record of timers) counts[Math.min(5, Math.floor((record.time-now)/(4*hour)))]++;
  const chart = svg('svg', {viewBox:'0 0 240 111', class:'unlock-bars', role:'img',
    'aria-label':counts.map((count,i)=>`${i*4} to ${(i+1)*4} hours: ${count} unlocks`).join(', ')});
  const high = Math.max(1,...counts);
  chart.append(svg('line', {x1:8,y1:81,x2:232,y2:81,stroke:'#c7cfc6'}));
  counts.forEach((count,i) => {
    const x = 13+i*37, height = count ? 61*count/high : 1;
    chart.append(svg('rect', {x,y:80-height,width:25,height,fill:count?'#638973':'#dce2da',rx:1}));
    if (count) svgText(chart, count, {x:x+12.5,y:76-height,'text-anchor':'middle', class:'unlock-label'});
    svgText(chart, (i*4) + 'h', {x:x+12.5,y:98,'text-anchor':'middle', class:'unlock-label'});
  });
  const exact = el('ul', {class:'unlock-next','aria-label':'Soonest recorded unlocks'},
    timers.slice(0,4).map(({site,time}) => el('li',{},
      safeURL(site.url) ? ext(site.name,site.url,'row-title') : el('span',{class:'row-title'},site.name),
      el('span',{class:'timer','data-deadline':time},formatCountdown(time)))));
  wrap.append(chart, el('p',{class:'small unlock-summary'},
    timers.length + (timers.length===1?' recorded unlock':' recorded unlocks') + ' · 4-hour groups'), exact);
  return wrap;
}

function chartCard(item, i, siblingCount) {
  const movement = el('select', { 'aria-label': 'Move ' + chartLabels[item.type] + ' to another section' },
    option('top', 'Balances'), option('main', 'API'), option('bottom', 'Timing'));
  movement.value = zoneOf(item);
  movement.addEventListener('change', () => changeChart(item.id, movement.value));
  const grip = el('span', { class: 'small handle', draggable: true, title: 'Drag chart; keyboard users can use the buttons below',
    ondragstart: event => { dragged = item.id; event.dataTransfer.setData('text/plain', item.id); event.dataTransfer.effectAllowed = 'move'; },
    ondragend: () => { dragged = null; },
  }, 'Drag to move');
  return el('article', { class: 'chart-card',
    ondragover: event => { if (dragged && dragged !== item.id) { event.preventDefault(); event.currentTarget.classList.add('dragover'); } },
    ondragleave: event => event.currentTarget.classList.remove('dragover'),
    ondrop: event => { event.preventDefault(); event.currentTarget.classList.remove('dragover'); dropChart(item); },
  }, el('header', {},
    el('div', {}, el('div', { class: 'eyebrow' }, item.type === 'countdowns' ? 'RECORDED TIMERS' : 'SC BALANCES'), title(chartLabels[item.type])),
    grip),
    item.type === 'countdowns' ? unlockChart() : item.type === 'trend' ? trendChart() : splitChart(item.type, item.include_overrides === true),
    ['balance','redeemable'].includes(item.type) ? el('label', { class: 'chart-source' }, el('input', { type: 'checkbox',
      checked: item.include_overrides === true, onchange: () => changeChart(item.id, 'overrides') }), 'Include manual overrides') : null,
    el('div', { class: 'chart-controls' }, movement,
      el('div', { class: 'card-actions' },
        button('↑', () => changeChart(item.id, 'up'), { 'aria-label': 'Move chart up', disabled: i === 0 }),
        button('↓', () => changeChart(item.id, 'down'), { 'aria-label': 'Move chart down', disabled: i === siblingCount - 1 }),
        button(pinIcon(), () => changeChart(item.id, 'pin'), { class:'pin-button', 'aria-label':item.pinned ? 'Unpin chart' : 'Pin chart', title:item.pinned ? 'Unpin' : 'Pin', 'aria-pressed':item.pinned ? 'true' : 'false' }),
        button('Remove', () => changeChart(item.id, 'remove'), { 'aria-label': 'Remove chart ' + chartLabels[item.type] }))));
}
function renderCharts() {
  const layout = currentLayout().filter(c => chartLabels[c.type]);
  for (const zone of ['top', 'main', 'bottom']) {
    const relevant = layout.filter(c => zoneOf(c) === zone).sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned));
    const cards = relevant.map(c => {
      const group = relevant.filter(i => !!i.pinned === !!c.pinned);
      return chartCard(c, group.indexOf(c), group.length);
    });
    if (!cards.length && zone === 'main' && !layout.length) cards.push(el('p', { class: 'empty' }, 'No charts yet. Add a balance split or history chart.'));
    setNode('chart-' + zone, cards);
  }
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

const board = $('console');
const sectionLinks = [...document.querySelectorAll('.section-nav a')];
const panes = [...board.querySelectorAll('.pane')];
const choosePanel = id => {
  for (const link of sectionLinks) {
    if (link.hash === '#' + id) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
};
choosePanel('balances');
for (const link of sectionLinks) {
  link.addEventListener('click', event => {
    const pane = $(link.hash.slice(1));
    if (!pane) return;
    event.preventDefault();
    pane.focus({ preventScroll: true });
    choosePanel(pane.id);
    if (board.scrollWidth > board.clientWidth + 5) {
      const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth';
      board.scrollTo({left: pane.offsetLeft, behavior});
    }
  });
}
board.addEventListener('scroll', event => {
  if (event.target !== board || board.scrollWidth <= board.clientWidth + 5) return;
  const closest = panes.reduce((best, pane) =>
    Math.abs(pane.offsetLeft - board.scrollLeft) < Math.abs(best.offsetLeft - board.scrollLeft) ? pane : best);
  choosePanel(closest.id);
}, { passive: true });
$('config-form').addEventListener('submit', submitConfig);
$('config-details').addEventListener('toggle', () => {
  if (!state || !$('config-details').open) return;
  const next = JSON.stringify(state.config);
  if (render.config !== next) { renderConfig(); render.config = next; }
});
$('dialog').addEventListener('close', () => { $('dialog-content').replaceChildren(); });

let refreshing = false;
async function refresh() {
  if (refreshing || mutating || siteDrag || activeDialog() || document.hidden) return;
  refreshing = true;
  try {
    const before = state;
    const next = await request('/api/state');
    if (mutating || siteDrag || state !== before || activeDialog()) return;
    state = next;
    render(!before);
  } catch (error) {
    if (!state) setNode('site-list', el('p', { class: 'empty' }, 'Couldn’t load the dashboard. Check your connection and reload.'));
    setNotice(error.message, true);
  } finally { refreshing = false; }
}

greeting();
refresh();
setInterval(refresh, 12000);
setInterval(tick, 1000);
setInterval(() => {
  if (!state || dragged || siteDrag || activeDialog() || document.hidden) return;
  for (const box of document.querySelectorAll('[data-unlock-chart]')) box.replaceWith(unlockChart());
  tick();
}, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { greeting(); tick(); refresh(); } });
