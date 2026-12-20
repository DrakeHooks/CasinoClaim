// Optional Chromium smoke test (no Discord, Docker, or casino accounts):
// NODE_PATH=/path/to/node_modules node --test tests/test_dashboard_workbench_ui.cjs
// Requires puppeteer-core plus @sparticuz/chromium, or CHROMIUM with an executable.
'use strict';

const assert = require('node:assert/strict');
const {createServer} = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const {test} = require('node:test');
const puppeteer = require('puppeteer-core');

const staticPath = path.resolve(__dirname, '../dashboard/static');
const initial = {
  name: 'Fixture',
  bot: {state: 'running'}, discord: {connected: true},
  sites: [
    {id: 'yaycasino', name: 'Yay Casino', recorded_balance: 2.19, recorded_redeemable: 0.19, balance_source: 'auto', redeemable_source: 'auto'},
    {id: 'zula', name: 'Zula Casino', recorded_balance: 4},
    {id: 'fortunecoins', name: 'Fortune Wins', recorded_balance: 2, recorded_redeemable: 1.2},
    {id: 'fortunewheelz', name: 'Fortune Wheelz', recorded_balance: 200, recorded_redeemable: 125,
      balance_unit:'FC', redeemable_unit:'FC'},
  ],
  history: [],
  redemption_summary: {pending_cents: 12345, cleared_cents: 9010, net_cents: -1395},
  config: {
    bot: {loop_stagger_seconds: 30, per_casino_timeout_seconds: 500, main_tick_sleep_seconds: 5},
    autoauth: {enabled: false, interval_minutes: 720, run_on_start: false},
    autodataclear: {enabled: false, interval_minutes: 0.12345678901234567, run_on_start: false},
    casinos: [{key: 'yaycasino', display_name: 'Yay Casino', enabled: true, interval_minutes: 1440}],
  },
  layout: [],
  workspace: {home: [
    {id: 'sites', width: 6, height: 4},
    {id: 'config', width: 6, height: 4},
    {id: 'balances', width: 12, height: 3},
  ]},
};
const log = (id, level, message) => ({id, level, message, timestamp: '2026-01-01T12:00:00Z', source: 'Scheduler'});
const sampleJpeg = Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAJABADAREAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFgEBAQEAAAAAAAAAAAAAAAAAAAYI/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AqCCYaAAAf//Z', 'base64');
const attack = '<img src="/must-not-load" onerror="window.injected=1">';

test('dashboard live activity, migrated layout, restart, search and Settings', async () => {
  const state = structuredClone(initial);
  const mutations = [];
  let framePolls = 0;
  const installedFonts = new Set();
  const fontGets = [];
  const catalogFonts = require('../dashboard/font_catalog.json').map(([id,name,category,weight])=>({id,name,category,weight}));
  const nowSeconds = Math.floor(Date.now()/1000);
  state.sites[0].available_at = nowSeconds + 3600;
  state.sites.push({id:'funrize', name:'Funrize', reward_expires_at:nowSeconds + 7200});
  state.sites[0].balance_recorded_at = nowSeconds - 600;
  state.sites[1].available_at = nowSeconds + 1800;
  state.sites[1].balance_source = 'auto';
  state.sites[1].balance_recorded_at = nowSeconds - 48*3600;
  let performancePolls = 0, feedPolls = 0, claimPolls = 0;
  let claimEntries = [
    {id:'a',site_id:'yaycasino',site:'Yay Casino',status:'claimed',timestamp:'2026-12-18T03:00:00Z'},
    {id:'b',site_id:'zula',site:'Zula Casino',status:'unavailable',timestamp:'2026-12-18T02:00:00Z'},
    {id:'c',site_id:'fixture',site:attack,status:'unverified',timestamp:'2026-12-18T01:00:00Z'},
    {id:'d',site_id:'fixture',site:'Invalid result',status:'invalid',timestamp:'2026-12-18T01:00:00Z'},
  ];
  let rows = [log(1, 'INFO', 'Bot ready'), log(2, 'WARNING', attack)];
  let stream = 'first';
  const seenPolls = [];
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const route = url.pathname;
    const json = (data, code = 200) => {
      res.writeHead(code, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'});
      res.end(JSON.stringify(data));
    };
    if (route === '/api/live-view/frame') {
      framePolls++;
      const expectedOrigin = 'http://' + req.headers.host;
      const initiator = req.headers.origin ?? new URL(req.headers.referer || 'about:blank').origin;
      if (req.headers['x-dashboard-request'] !== '1' || initiator !== expectedOrigin)
        return json({},403);
      if (!state.live_view?.enabled) return json({},404);
      res.writeHead(200,{'Content-Type':'image/jpeg','Cache-Control':'no-store'}); res.end(sampleJpeg); return;
    }
    if (route === '/api/recent-claims') {
      claimPolls++;
      return json({entries:claimEntries});
    }
    if (route === '/api/public-feeds') {
      feedPolls++;
      return json({updated_at:nowSeconds,refreshing:false,
        sources:[{name:'Fixture Publisher',state:'stale'}],
        news:[{title:'Public updates',url:'https://example.com/news',source:'Fixture Publisher',published_at:nowSeconds}],
        freebies:[{title:'Free virtual rewards',url:'https://example.com/bonus',source:'Fixture Publisher',published_at:null},
          {title:'Untrusted link',url:'javascript:alert(1)',source:'Bad Feed',published_at:null}]});
    }
    if (route === '/api/performance') {
      performancePolls++;
      return json({sampled_at:nowSeconds,dashboard_uptime_seconds:3800,
        cpu:{usage_percent:37.5,capacity_cores:2,scope:'cgroup'},
        memory:{used_bytes:1073741824,limit_bytes:2147483648,scope:'cgroup'},
        io:{some_avg10:48.9,full_avg10:12,scope:'visible-kernel'},
        filesystem:{used_bytes:2147483648,total_bytes:10737418240,free_bytes:8589934592,
          sampled_at:nowSeconds-60,scope:'dashboard-state-filesystem'}});
    }
    if (route === '/api/logs') {
      const after = Number(url.searchParams.get('after'));
      const previousStream = url.searchParams.get('stream');
      seenPolls.push([after, previousStream]);
      return json({stream, cursor: rows.at(-1)?.id || 0,
        entries: rows.filter(row => previousStream !== stream || row.id > after)});
    }
    if (req.method === 'GET' && route === '/api/font-library') return json({fonts:catalogFonts});
    if (route.startsWith('/fonts/library/')) {
      const id = path.basename(route,'.woff2');
      fontGets.push(id);
      if (!installedFonts.has(id)) return json({},404);
      const body = await fs.readFile(path.join(staticPath,'fonts/inter-latin-wght-normal.woff2'));
      res.writeHead(200,{'Content-Type':'font/woff2'}); res.end(body); return;
    }
    if (req.method === 'POST') {
      if (req.headers['x-dashboard-request'] !== '1' ||
          req.headers.origin !== 'http://' + req.headers.host) return json({}, 403);
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const body = JSON.parse(Buffer.concat(chunks));
      mutations.push({route, body});
      if (route === '/api/font-library') {
        installedFonts.add(body.id);
        return json({installed:body.id});
      }
      if (route === '/api/workspace') {
        state.workspace.home = body.widgets;
        state.live_view = {enabled:body.widgets.some(row=>row.id==='live-view')};
      }
      else if (route === '/api/config') state.config = body.config;
      else if (route === '/api/layout') state.layout = body.layout;
      else if (route === '/api/balance') {
        const site = state.sites.find(x => x.id === body.id);
        for (const key of ['balance', 'redeemable']) if (Object.hasOwn(body,key)) {
          site['recorded_' + key] = body[key];
          site[key + '_source'] = 'manual';
        }
      }
      return json(state);
    }
    if (route === '/api/balance-movement') {
      const period = url.searchParams.get('period');
      const count = {day: 1, week: 7, month: 30}[period];
      const observed = period !== 'day';
      const totals = observed ? {net_cents: 124, increase_cents: 270, decrease_cents: 146, comparisons: 2} :
        {net_cents: null, increase_cents: null, decrease_cents: null, comparisons: 0};
      const points = Array.from({length:count}, (_,i) => ({
        date:'2026-04-' + String(30-count+i+1).padStart(2, '0'), ...(i === count-1 ? totals :
          {net_cents:null, increase_cents:null, decrease_cents:null, comparisons:0}),
      }));
      return json({period,unit:'SC',timezone:'America/New_York',start:points[0].date,end:points.at(-1).date,points,totals});
    }
    if (route === '/api/state') return json(state);
    if (route === '/api/projection') return json({net_cents_by_day: []});
    if (route === '/api/update') return json({});
    const file = ({'/': 'index.html', '/settings': 'settings.html', '/redemptions': 'redemptions.html', '/live-view': 'live-view.html'})[route] || (route.startsWith('/fonts/') ? 'fonts/' : '') + path.basename(route);
    try {
      const body = await fs.readFile(path.join(staticPath, file));
      res.writeHead(200, {'Content-Type': ({
        '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2',
      })[path.extname(file)] || 'application/octet-stream',
      'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"});
      res.end(body);
    } catch (_) { res.writeHead(404).end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));

  let browser;
  try {
    const chromium = process.env.CHROMIUM ? null : require('@sparticuz/chromium').default;
    browser = await puppeteer.launch({
      executablePath: process.env.CHROMIUM || await chromium.executablePath(),
      headless: chromium ? 'shell' : true,
      pipe: true,
      args: (chromium?.args || ['--no-sandbox'])
        .filter(arg => !arg.includes('--disable-web-security')),
    });
    const page = await browser.newPage();
    await page.setViewport({width: 1300, height: 930});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const origin = 'http://127.0.0.1:' + server.address().port;
    await page.goto(origin, {waitUntil: 'networkidle0'});
    await page.waitForSelector('#logs-list .log-row[data-level="warning"]');
    assert.match(await page.$eval('[data-site-id="funrize"] [data-timer-kind="expiry"]',
      node => node.textContent), /^Expires in \d\d:\d\d:\d\d$/);
    const unlockWidget = await page.evaluate(() => {
      const now = Date.now();
      const timer = (name, hours) => ({site:{name},time:now+hours*3600000});
      const withinWindow = Array.from({length:8}, (_,i)=>timer('Site '+(i+1),4+i/4));
      const widget = window.CCVisuals.unlock([timer('Outside',24),timer('Earlier',1),...withinWindow.reverse()],now);
      document.body.append(widget);
      const heading = widget.querySelector('.viz-unlock-heading');
      const items = () => Array.from(widget.querySelectorAll('.viz-soonest li'), node => node.firstChild.textContent);
      const read = () => [getComputedStyle(heading).display, heading.querySelector('p').textContent, items()];
      const initial = read();
      const recorded = Number(widget.querySelector('.viz-headline').textContent);
      const hasDefaultCaption = widget.textContent.includes('Soonest unlocks');
      widget.querySelectorAll('.viz-bin-button')[1].click();
      const filtered = read();
      heading.querySelector('button').click();
      const restored = read();
      widget.remove();
      return {initial, recorded, hasDefaultCaption, filtered, restored};
    });
    const eight = Array.from({length:8}, (_,i)=>'Site '+(i+1));
    assert.deepEqual(unlockWidget, {
      initial:['none','',['Earlier',...eight]], recorded:9, hasDefaultCaption:false,
      filtered:['flex','4–8 hours · 8 recorded',eight],
      restored:['none','',['Earlier',...eight]],
    });
    assert.equal(await page.$('#update-action'), null);
    assert.equal(await page.$('#discord-light'), null);
    assert.equal(await page.$eval('#add-chart', button => button.getClientRects().length), 0);
    assert.equal(await page.$eval('.log-row[data-level="warning"] .log-message', node => node.textContent), attack);
    assert.equal(await page.$('#logs-list img'), null);
    assert.deepEqual(await page.$$eval('#workbench > .widget', all =>
      all.slice(0, 3).map(x => [x.dataset.widget, x.dataset.span, x.dataset.rows])),
    [['sites','6','4'], ['logs','6','4'], ['balances','12','3']]);
    assert.equal(await page.$$eval('#workbench > :not([hidden])', nodes => nodes.at(-1).dataset.widget), 'config');
    assert.equal(await page.$eval('[data-widget="redemptions-summary"]', widget => widget.nextElementSibling.dataset.widget), 'config');
    assert.deepEqual(await page.$$eval('.redemptions-totals dd', entries =>
      entries.map(entry => entry.textContent)), ['$123.45', '$90.10', '-$13.95']);
    assert.equal(await page.$eval('#redemptions-profit', value => value.classList.contains('loss')), true);
    assert.equal(await page.$eval('.redemptions-ledger-link', link => link.getAttribute('href')), '/redemptions');
    await page.select('#log-severity', '30');
    assert.equal((await page.$$('#logs-list .log-row')).length, 1);
    rows.push(log(3, 'ERROR', 'Connection closed'));
    await page.waitForSelector('#logs-list [data-log-id="3"]');
    assert(seenPolls.some(([after, current]) => after === 2 && current === 'first'));
    stream = 'second';
    rows = [log(1, 'CRITICAL', 'Restart completed')];
    await page.waitForSelector('[data-level="critical"]');
    assert.equal((await page.$$('#logs-list .log-row')).length, 1);

    assert.match(await page.$eval('#movement-chart', e => e.textContent), /No paired balance scans/);
    await page.click('[data-movement-period="week"]');
    await page.waitForSelector('.movement-up');
    assert.equal(await page.$$eval('.movement-breakdown li', rows => rows.length), 7);
    assert.match(await page.$eval('#movement-chart', e => e.textContent), /\+1\.24/);
    await page.click('[data-movement-period="month"]');
    await page.waitForFunction(() => document.querySelectorAll('.movement-breakdown li').length === 30);
    assert.equal(await page.$eval('[data-movement-period="month"]', e => e.getAttribute('aria-pressed')), 'true');
    await page.click('#movement-pin');
    await page.waitForSelector('#movement-pin[aria-pressed="true"]');
    assert.equal(state.workspace.home.find(widget => widget.id === 'balance-movement').pinned, true);
    await page.click('#layout-edit');
    assert.equal(await page.$eval('[aria-label="Resize Observed balance change"]', e => e.disabled), true);
    await page.click('#layout-cancel');
    await page.click('#movement-pin');
    await page.waitForSelector('#movement-pin[aria-pressed="false"]');
    assert.match(await page.$eval('#balance-list', e => e.textContent), /Fortune WinsUSD equivalentAccount\$2\.00/);
    assert.match(await page.$eval('#balance-list', e => e.textContent), /Fortune WheelzAccount200\.00 SCRedeemable125\.00 SC/);
    assert.doesNotMatch(await page.$eval('#balance-list', e => e.textContent), /excluded from SC totals/);
    assert.match(await page.$eval('#metrics .metric:first-child', e => e.textContent), /208\.19 SC/);
    assert.match(await page.$eval('#metrics .metric:nth-child(2)', e => e.textContent), /126\.39 SC/);
    await page.click('[aria-label="Balances for Fortune Wheelz"]');
    await page.waitForSelector('#dialog[open]');
    assert.match(await page.$eval('#dialog', e => e.textContent), /Enter the native Fortune Coins/);
    await page.keyboard.press('Escape');
    await page.click('[aria-label="Balances for Fortune Wins"]');
    await page.waitForSelector('#dialog[open]');
    assert.match(await page.$eval('#dialog', e => e.textContent), /100 FC = \$1 prize value/);
    await page.keyboard.press('Escape');

    await page.focus('#balance-filter');
    await page.keyboard.type('yay');
    assert.equal((await page.$$('.balance-rows .data-row')).length, 1);
    assert.equal((await page.$$('.api-rows .data-row')).length, 5);
    await page.click('[aria-label="Balances for Yay Casino"]');
    await page.waitForSelector('#dialog[open]');
    assert.equal(await page.$eval('#dialog input[name="redeemable"]', e => e.value), '0.19');
    await page.$eval('#dialog input[name="balance"]', e => { e.value = '4.20'; });
    await page.click('#dialog button[type="submit"]');
    await page.waitForFunction(() => document.querySelector('#balance-list').textContent.includes('4.20 SC'));
    assert.deepEqual(mutations.find(m => m.route === '/api/balance').body,
      {id:'yaycasino', action:'record', balance:4.2});
    assert.match(await page.$eval('#balance-list', e => e.textContent), /Manual.*0\.19 SC.*Auto/);
    state.redemption_summary = {pending_cents: 0, cleared_cents: 21355, net_cents: 10950};
    state.sites[0].recorded_balance = 3.19;
    state.sites[0].balance_source = 'auto';
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await page.waitForFunction(() => document.querySelector('#balance-list').textContent.includes('3.19 SC'));
    assert.doesNotMatch(await page.$eval('#balance-list', e => e.textContent), /Manual/);
    assert.deepEqual(await page.$$eval('.redemptions-totals dd', entries =>
      entries.map(entry => entry.textContent)), ['$0.00', '$213.55', '$109.50']);
    assert.equal(await page.$eval('#redemptions-profit', value => value.classList.contains('gain')), true);
    await page.focus('#site-filter');
    await page.keyboard.type('zula');
    assert.equal((await page.$$('.api-rows .data-row')).length, 1);
    assert.equal(await page.$eval('.balance-rows .row-title', e => e.textContent), 'Yay Casino');

    await page.click('#logs-pin');
    await page.waitForSelector('#logs-pin[aria-pressed="true"]');
    assert.equal(state.workspace.home.find(widget => widget.id === 'logs').pinned, true);
    await page.click('#layout-edit');
    assert.equal(await page.$eval('[aria-label="Resize Live logs"]', e => e.disabled), true);
    await page.click('#layout-cancel');
    await page.click('#logs-pin');
    await page.waitForSelector('#logs-pin[aria-pressed="false"]');
    await page.click('#layout-edit');
    await page.click('[aria-label="Widen Live logs"]');
    assert.equal(await page.$eval('[data-widget="logs"]', e => e.dataset.span), '7');
    await page.click('#add-chart');
    await page.waitForSelector('#dialog[open] select[name="type"]');
    await page.click('#dialog [type="submit"]');
    await page.waitForSelector('[data-chart]');
    assert.match(await page.$eval('[data-chart]', e => e.textContent), /Fortune Wheelz/);
    assert.equal(await page.$eval('[data-widget="logs"]', e => e.dataset.span), '7');
    assert.equal(await page.$eval('#layout-actions', e => e.hidden), false);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    assert.equal(state.workspace.home.find(widget => widget.id === 'logs').width, 7);
    assert.equal(state.layout.length, 1);
    assert.ok(state.workspace.home.some(widget => widget.id === 'chart:' + state.layout[0].id));
    assert.equal(await page.$eval('#add-chart', button => button.getClientRects().length), 0);

    assert.equal(await page.$$eval('[data-optional]:not([hidden])', nodes=>nodes.length), 0);
    assert.equal(performancePolls, 0);
    assert.equal(feedPolls, 0);
    const chooseWidgets = async (ids) => {
      await page.click('#choose-widgets');
      await page.waitForSelector('#dialog[open] input[name=widget]');
      for (const id of ids) await page.click('label:has(input[value="' + id + '"])');
      await page.click('#dialog [type=submit]');
      await page.waitForFunction(() => !document.querySelector('#dialog').open);
    };
    await page.click('#layout-edit');
    const beforeOptionals = JSON.stringify(state.workspace);
    await chooseWidgets(['system-performance','next-claims','balance-coverage','social-news','public-freebies']);
    await page.waitForFunction(() => document.querySelector('#system-performance-body').textContent.includes('37.5%'));
    assert.match(await page.$eval('#system-performance-body', e=>e.textContent), /48.9%.*8 GiB.*stale/);
    assert.deepEqual(await page.$$eval('.unlock-queue li span', e=>e.map(n=>n.textContent)), ['Zula Casino','Yay Casino']);
    assert.match(await page.$eval('#balance-coverage-body', e=>e.textContent), /Zula CasinoOlder/);
    await page.waitForSelector('#social-news-body a');
    assert.equal(await page.$eval('#social-news-body a', e=>e.href),'https://example.com/news');
    assert.equal(await page.$eval('#public-freebies-body a', e=>e.textContent),'Free virtual rewards');
    assert.equal(await page.$$eval('#public-freebies-body a', e=>e.length),1);
    assert.match(await page.$eval('#public-freebies-body', e=>e.textContent),/stale.*eligibility are not verified/);
    assert.equal(JSON.stringify(state.workspace), beforeOptionals);
    await page.click('#layout-cancel');
    assert.equal(await page.$$eval('[data-optional]:not([hidden])',e=>e.length),0);
    await page.click('#layout-edit');
    await chooseWidgets(['system-performance','next-claims','balance-coverage','social-news','public-freebies']);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    for (const id of ['system-performance','next-claims','balance-coverage','social-news','public-freebies']) {
      assert(state.workspace.home.some(row => row.id === id));
    }
    await page.reload({waitUntil:'networkidle0'});
    await page.waitForSelector('#system-performance-body progress');
    assert.equal(await page.$$eval('[data-optional]:not([hidden])',e=>e.length),5);
    await page.click('#system-performance-pin');
    await page.waitForSelector('#system-performance-pin[aria-pressed=true]');
    await page.click('#layout-edit');
    await page.click('#choose-widgets');
    assert.equal(await page.$eval('#dialog [value=system-performance]', e=>e.disabled),true);
    await page.click('#dialog [aria-label="Close dialog"]');
    await chooseWidgets(['next-claims']);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    assert.equal(await page.$eval('[data-widget=next-claims]',e=>e.hidden),true);
    assert.equal(state.workspace.home.some(row=>row.id==='next-claims'),false);
    assert.equal(claimPolls,0,'Hidden claims widget never fetches history for a saved layout');
    const beforeClaims = state.workspace.home.map(row=>({...row}));
    await page.click('#layout-edit');
    await chooseWidgets(['recent-claims']);
    await page.waitForSelector('.recent-claim-rows li');
    assert.deepEqual(await page.$$eval('.recent-claim-status', els=>els.map(el=>el.textContent)),
      ['Claimed','Unavailable','Unverified']);
    assert.equal(await page.$eval('.recent-claim-rows li:first-child time', el=>el.dateTime),
      '2026-12-18T03:00:00.000Z');
    assert.equal(await page.$$eval('#recent-claims-body img', els=>els.length),0);
    assert.match(await page.$eval('#recent-claims-body', el=>el.textContent),/must-not-load/);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    assert.deepEqual(state.workspace.home.filter(row=>row.id!=='recent-claims'),beforeClaims);
    await page.reload({waitUntil:'networkidle0'});
    await page.waitForSelector('.recent-claim-rows li');
    await page.click('#recent-claims-pin');
    await page.waitForSelector('#recent-claims-pin[aria-pressed=true]');
    assert.equal(state.workspace.home.find(row=>row.id==='recent-claims').pinned,true);

    assert.equal(framePolls,0);
    assert.equal(await page.$eval('[data-widget="live-view"]', el=>el.hidden),true);
    await page.click('#layout-edit');
    await chooseWidgets(['live-view']);
    await page.$eval('#live-view-toggle', e=>e.scrollIntoView({block:'center'}));
    assert.equal(await page.$eval('#live-view-toggle', e=>e.disabled),true);
    assert.match(await page.$eval('#live-view-status', e=>e.textContent),/Save the layout/);
    assert.equal(framePolls,0);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    assert.equal(state.live_view.enabled,true);
    assert.equal(await page.$eval('#live-view-toggle', e=>e.disabled),false,'Saving enables and renders preview controls without a reload');
    assert.equal(await page.$eval('[data-widget="live-view"]', e=>e.dataset.span),'4');
    assert.equal(await page.$eval('#live-view-status', e=>e.textContent),'Paused');
    assert.deepEqual(await page.$eval('#live-view-open', e=>[e.getAttribute('href'), e.target,
      e.relList.contains('noopener'), e.relList.contains('noreferrer')]), ['/live-view','_blank',true,true]);
    await page.evaluate(() => scrollTo(0,0));
    await page.$eval('#live-view-toggle', e=>e.click());
    await page.waitForFunction(() => document.querySelector('#live-view-status').textContent.includes('in view'));
    assert.equal(framePolls,0,'No frame request until the preview scrolls onscreen');
    await page.$eval('#live-view-canvas', e=>e.parentElement.scrollIntoView({block:'center'}));
    await page.waitForSelector('#live-view-canvas:not([hidden])');
    assert.equal(page.url(),origin+'/');
    assert.equal(await page.$eval('#live-view-canvas', e=>e.width),16);
    const pixel = await page.$eval('#live-view-canvas', e=>Array.from(e.getContext('2d').getImageData(2,2,1,1).data));
    assert(pixel[1]>200 && pixel[1]>pixel[0] && pixel[1]>pixel[2],'Local JPEG is painted under CSP');
    await page.evaluate(() => scrollTo(0,0));
    await page.waitForSelector('#live-view-canvas[hidden]');
    const offscreenPolls = framePolls;
    await new Promise(resolve=>setTimeout(resolve,1200));
    assert.equal(framePolls,offscreenPolls);
    assert.equal(await page.$eval('#live-view-canvas',e=>e.width),1);
    await page.$eval('#live-view-canvas', e=>e.parentElement.scrollIntoView({block:'center'}));
    await page.waitForSelector('#live-view-canvas:not([hidden])');
    await page.click('#live-view-toggle');
    await page.waitForSelector('#live-view-canvas[hidden]');
    assert.equal(await page.$eval('#live-view-status', e=>e.textContent),'Paused');
    await page.reload({waitUntil:'networkidle0'});
    assert.equal(await page.$eval('#live-view-status', e=>e.textContent),'Paused');
    assert.equal(await page.$eval('#live-view-canvas', e=>e.hidden),true);
    const previewSize = () => page.$eval('.live-view-stage', e=>[e.clientWidth,e.clientHeight]);
    const compact = await previewSize();
    await page.click('#layout-edit');
    const dragCorner = '[aria-label="Resize Live Browser"]';
    await page.$eval(dragCorner, e=>e.scrollIntoView({block:'center'}));
    const drag = await page.$eval(dragCorner, handle=>{
      const tile=handle.closest('[data-widget]');
      const board=tile.parentElement;
      const corner=handle.getBoundingClientRect();
      const tileBounds=tile.getBoundingClientRect();
      const gap=Number.parseFloat(getComputedStyle(board).columnGap)||0;
      return {x:corner.left+corner.width/2, y:corner.top+corner.height/2,
        dx:(board.clientWidth+gap)/12, dy:91,
        width:tileBounds.width, height:tileBounds.height, rows:Number(tile.dataset.rows)};
    });
    await page.mouse.move(drag.x,drag.y);
    await page.mouse.down();
    await page.mouse.move(drag.x+drag.dx,drag.y+drag.dy,{steps:7});
    // The in-progress gesture does not change the saved layout on the host.
    assert.equal(state.workspace.home.find(row=>row.id==='live-view').width,4);
    const growing = await page.$eval('[data-widget="live-view"]', e=>[e.classList.contains('tile-resizing'),
      e.getBoundingClientRect().width,e.getBoundingClientRect().height,e.dataset.span,e.dataset.rows]);
    assert.deepEqual([growing[0],growing[3],Number(growing[4])],[true,'4',drag.rows]);
    assert(growing[1]>drag.width+10 && growing[2]>drag.height+10, 'The preview tracks both pointer axes');
    await page.mouse.up();
    assert.deepEqual(await page.$eval('[data-widget="live-view"]', e=>[Number(e.dataset.span),Number(e.dataset.rows)]),
      [5,drag.rows+1]);
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    const larger = await previewSize();
    assert(larger[0]>compact[0] && larger[1]>compact[1], 'The preview follows both dimensions of the widget');
    await page.reload({waitUntil:'networkidle0'});
    assert.deepEqual(await previewSize(),larger,'The resized preview persists on reload');
    await page.click('#live-view-toggle');
    await page.waitForSelector('#live-view-canvas:not([hidden])');
    assert.equal(await page.$eval('#live-view-canvas',e=>getComputedStyle(e).objectFit),'contain');
    await page.click('#layout-edit');
    await chooseWidgets(['live-view']);
    assert.equal(await page.$eval('#live-view-canvas', e=>e.hidden),true);
    assert.equal(state.live_view.enabled,true,'The layout draft does not change host settings');
    await page.click('#layout-save');
    await page.waitForFunction(() => document.getElementById('layout-status').textContent === 'Layout saved.');
    assert.equal(state.live_view.enabled,false);
    assert.equal(await page.$eval('[data-widget="live-view"]', e=>e.hidden),true);
    assert.equal(await page.$eval('#live-view-toggle', e=>e.disabled),true);

    // Standalone view is independent, starts paused and clears frames when the server revokes preview.
    const fullView = await browser.newPage();
    try {
      state.live_view.enabled = true;
      const beforeFull = framePolls;
      await fullView.goto(origin+'/live-view', {waitUntil:'networkidle0'});
      assert.equal(await fullView.$eval('#live-view-canvas', e=>e.hidden),true);
      assert.equal(framePolls,beforeFull,'Opening the full view does not start capture');
      await fullView.click('#live-view-toggle');
      await fullView.waitForFunction(()=> !document.querySelector('#live-view-canvas').hidden &&
        document.querySelector('#live-view-canvas').width>1);
      assert.equal(await fullView.$eval('#live-view-canvas', e=>getComputedStyle(e).objectFit),'contain');
      state.live_view.enabled = false;
      await fullView.waitForSelector('#live-view-canvas[hidden]');
      assert.equal(await fullView.$eval('#live-view-canvas', e=>e.width),1);
    } finally {
      state.live_view.enabled = false;
      await fullView.close();
      await page.bringToFront();
    }




    await page.click('[data-control="restart"]');
    await page.waitForSelector('#dialog[open]');
    assert.equal(mutations.filter(row => row.route === '/api/control').length, 0);
    await page.click('#dialog button[type="submit"]');
    await page.waitForFunction(() => document.getElementById('notice').textContent.includes('Restart requested'));
    assert.deepEqual(mutations.filter(row => row.route === '/api/control'), [{route:'/api/control', body:{action:'restart'}}]);

    await page.click('nav a[href="/settings"]');
    await page.waitForSelector('[name="bot:loop_stagger_seconds"]');
    assert.equal(await page.title(), 'CasinoClaim | Settings');
    await page.waitForSelector('#discord-light.online');
    assert.equal(await page.$eval('#discord-link', e => e.textContent), 'discord');
    state.discord = {connected: false, discord_enabled: false};
    await page.reload({waitUntil:'networkidle0'});
    await page.waitForSelector('#discord-disabled');
    assert.equal(await page.$eval('#discord-link', e=>e.hidden), true);
    assert.equal(await page.$eval('#discord-light', e=>e.hidden), true);
    const game = await browser.newPage();
    try {
      await game.goto(origin,{waitUntil:'networkidle0'});
      assert.equal(await game.$eval('[data-control="pause"]', e=>e.disabled),false);
      assert.equal(await game.$eval('[data-control="stop"]', e=>e.disabled),false);
      assert.equal(await game.$eval('[data-control="start"]', e=>e.disabled),true);
      state.discord = {connected:false, discord_enabled:true};
      await game.reload({waitUntil:'networkidle0'});
      assert.equal(await game.$eval('[data-control="pause"]', e=>e.disabled),true);
      await page.reload({waitUntil:'networkidle0'});
      assert.equal(await page.$eval('#discord-disabled', e=>e.hidden),true);
      assert.equal(await page.$eval('#discord-light', e=>e.title),'Discord disconnected');
    } finally {
      state.discord = {connected:true, discord_enabled:true};
      await game.close();
    }

    assert.ok(await page.$('#update-action'));
    await page.type('#schedule-search','not a site');
    assert.equal(await page.$eval('.casino-config',e=>e.hidden),true);
    assert.equal(await page.$eval('.schedule-count',e=>e.textContent),'0 of 1 site');
    for (const [key, amount, unit] of [
      ['autoauth:interval_minutes', 12, 'hours'],
      ['autodataclear:interval_minutes', initial.config.autodataclear.interval_minutes, 'minutes'],
      ['interval:yaycasino', 1, 'days'],
    ]) {
      assert.equal(await page.$eval(`[name="${key}"]`, input => input.valueAsNumber), amount);
      assert.equal(await page.$eval(`[name="${key}:unit"]`, select => select.value), unit);
    }
    await page.$eval('[name="bot:loop_stagger_seconds"]', input => { input.value = '47'; });
    await page.click('#config-form [type="submit"]');
    await page.waitForFunction(() => document.getElementById('notice').textContent === 'Settings saved to TOML.');
    assert.equal(state.config.bot.loop_stagger_seconds, 47);
    assert.deepEqual(state.config.casinos, initial.config.casinos);
    assert.deepEqual(state.config.autodataclear, initial.config.autodataclear);
    assert.deepEqual(state.config.autoauth, initial.config.autoauth);

    await page.$eval('#schedule-search', input => { input.value = ''; input.dispatchEvent(new Event('input')); });
    await page.select('[name="interval:yaycasino:unit"]', 'hours');
    await page.$eval('[name="interval:yaycasino"]', input => { input.value = '1.5'; });
    await page.select('[name="autoauth:interval_minutes:unit"]', 'days');
    assert.equal(await page.$eval('[name="autoauth:interval_minutes"]', input => {
      input.value = '366'; return input.checkValidity();
    }), false);
    await page.$eval('[name="autoauth:interval_minutes"]', input => { input.value = '2'; });
    const previousSaves = mutations.filter(row => row.route === '/api/config').length;
    await page.click('#config-form [type="submit"]');
    await page.waitForFunction(() => document.querySelector('[name="interval:yaycasino"]').valueAsNumber === 90);
    assert.equal(mutations.filter(row => row.route === '/api/config').length, previousSaves + 1);
    assert.deepEqual(state.config.autoauth, {...initial.config.autoauth, interval_minutes: 2880});
    assert.deepEqual(state.config.autodataclear, initial.config.autodataclear);
    assert.deepEqual(state.config.casinos, [{...initial.config.casinos[0], interval_minutes: 90}]);

    assert.equal(await page.$eval('#data-storage + #security h2', e=>e.textContent), 'Security');
    assert.equal(await page.$eval('#security a', e=>new URL(e.href).pathname),
      '/DrakeHooks/CasinoClaim/blob/testing/SECURITY.md');

    await page.waitForSelector('.appearance-panel:not([hidden])');
    if(process.env.SETTINGS_SHOT) await page.screenshot({path:process.env.SETTINGS_SHOT});
    assert.equal(await page.$eval('[name=dashboard-theme]:checked', radio => radio.value), 'original');
    assert.equal((await page.$$('[name=dashboard-theme]')).length, 36);
    assert.equal((await page.$$('#dashboard-font option')).length, 10);
    const beforeThemeChanges = mutations.length;
    assert.equal(await page.$eval('#appearance-presets', e=>e.open), false);
    assert.equal(await page.$eval('#appearance-current-theme', e=>e.textContent), 'Original (default)');
    assert.match(await page.$eval('#about', e=>e.textContent), /made possible by Drake Hooks/);
    assert.equal(await page.$eval('#about a', e=>e.href), 'https://github.com/sponsors/DrakeHooks');
    const openThemePresets = async () => {
      if (!await page.$eval('#appearance-presets', e=>e.open))
        await page.click('#appearance-presets summary');
    };
    const chooseTheme = async theme => {
      await openThemePresets();
      await page.click('label:has([name=dashboard-theme][value=' + theme + '])');
    };
    await openThemePresets();
    await page.type('#appearance-search','rain of april');
    assert.equal(await page.$eval('#appearance-preset-count',e=>e.textContent),'1 preset');
    assert.deepEqual(await page.$$eval('.appearance-choice:not([hidden]) input', nodes=>nodes.map(e=>e.value)), ['rain-of-april']);
    await page.$eval('#appearance-search',input=>{input.value='';input.dispatchEvent(new Event('input'));});
    await page.select('#appearance-group','appearance-blue');
    assert.equal(await page.$eval('#appearance-preset-count',e=>e.textContent),'6 presets');
    await page.select('#appearance-group','all');
    await page.click('#appearance-custom summary');
    const customColor = (key,value) => page.$eval('[data-palette-color='+key+']',(input, color)=>{
      input.value=color; input.dispatchEvent(new Event('change'));
    },value);
    await customColor('accent','#224466');
    await customColor('canvas','#fafafa');
    await page.select('#appearance-density','compact');
    await page.select('#appearance-corners','square');
    await page.goto(origin, {waitUntil:'networkidle0'});
    assert.deepEqual(await page.$eval('html',e=>[e.dataset.appearanceDensity,e.dataset.appearanceCorners]), ['compact','square']);
    assert.equal(await page.$eval('body',e=>getComputedStyle(e).backgroundColor),'rgb(250, 250, 250)');
    assert.equal(await page.$eval('.workbench',e=>getComputedStyle(e).gap),'9px');
    assert.equal(await page.$eval('.widget',e=>getComputedStyle(e).borderRadius),'3px');
    await page.goto(origin+'/settings', {waitUntil:'networkidle0'});
    await chooseTheme('steel-blue');
    assert.equal(await page.$eval('html',e=>e.style.getPropertyValue('--theme-accent')),'');
    await chooseTheme('original');
    assert.equal(await page.$eval('html',e=>e.style.getPropertyValue('--theme-accent')),'#224466');
    await page.click('#appearance-custom summary');
    await customColor('ink','#fafafa');
    assert.equal(await page.$eval('#appearance-contrast',e=>e.hidden),false);
    await page.click('#appearance-palette-reset');
    assert.equal(await page.$eval('html',e=>e.dataset.customPalette),'false');
    assert.equal(await page.$eval('#appearance-density',e=>e.value),'compact');
    await page.select('#appearance-density','theme');
    await page.select('#appearance-corners','theme');
    if (process.env.APPEARANCE_CUSTOM_SHOT)
      await (await page.$('#appearance')).screenshot({path:process.env.APPEARANCE_CUSTOM_SHOT});
    assert.equal(mutations.length,beforeThemeChanges);

    const paletteIssues = await page.evaluate(() => {
      function luminance(hex) {
        const c = hex.trim().slice(1).match(/../g).map(s => Number.parseInt(s, 16) / 255)
          .map(n => n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4);
        return c[0] * .2126 + c[1] * .7152 + c[2] * .0722;
      }
      const ratio = (a,b) => (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
      const warnings = [];
      for (const card of document.querySelectorAll('[data-palette]')) {
        if (['original', 'system'].includes(card.dataset.palette)) continue;
        const style = getComputedStyle(card);
        const value = name => {
          const raw = style.getPropertyValue('--theme-' + name).trim();
          return luminance(raw.length === 4 ? '#' + [...raw.slice(1)].map(c => c + c).join('') : raw);
        };
        for (const foreground of ['ink','muted','accent','alternate','positive','negative','warning']) {
          for (const background of ['paper','canvas','wash']) {
            if (ratio(value(foreground),value(background)) < 4.5)
              warnings.push([card.dataset.palette,foreground,background]);
          }
        }
        if (ratio(value('on-accent'),value('accent')) < 4.5)
          warnings.push([card.dataset.palette,'primary button']);
      }
      return warnings;
    });
    assert.deepEqual(paletteIssues, []);
    const apiWrites = mutations.length;
    assert.equal(await page.$eval('#dashboard-timer-font', e=>e.value), 'theme');
    await chooseTheme('rain-of-april');
    await page.select('#dashboard-font', 'inter');
    await page.select('#dashboard-timer-font', 'georgia');
    assert.equal(await page.$eval('#dashboard-balance-font', e=>e.value), 'interface');
    await page.select('#dashboard-balance-font','system');
    assert.match(await page.$eval('.balance-font-sample',e=>getComputedStyle(e).fontFamily), /^system-ui/);
    assert.match(await page.$eval('.balance-font-sample',e=>getComputedStyle(e).fontFeatureSettings), /"zero" 0/);
    assert.match(await page.$eval('.timer-font-sample', e=>getComputedStyle(e).fontFamily), /^Georgia,/);
    assert.equal(await page.$eval('body', e=>getComputedStyle(e).backgroundColor), 'rgb(255, 255, 255)');
    assert.equal(await page.$eval('html', e=>getComputedStyle(e).getPropertyValue('--theme-brand').trim()), '#21abe1');
    await page.goto(origin, {waitUntil:'networkidle0'});
    await page.waitForSelector('.row-time [data-deadline]');
    assert.match(await page.$eval('.row-time [data-deadline]', e=>getComputedStyle(e).fontFamily), /^Georgia,/);
    assert.match(await page.$eval('body', e=>getComputedStyle(e).fontFamily), /^Inter,/);
    assert.match(await page.$eval('.widget-summary .metric .value',e=>getComputedStyle(e).fontFamily), /^system-ui/);
    const donutFonts = await page.evaluate(() => {
      const chart = CCVisuals.donut([{name:'Fixture',value:107}],{kind:'balance'});
      document.body.append(chart);
      const fonts = [...chart.querySelectorAll('.viz-ring-value,.viz-series-value')].map(e=>getComputedStyle(e).fontFamily);
      chart.remove();
      return fonts;
    });
    assert.equal(donutFonts.length, 2);
    for (const font of donutFonts) assert.match(font,/^system-ui/);
    if (process.env.RAIN_APRIL_SHOT) await page.screenshot({path:process.env.RAIN_APRIL_SHOT});
    assert.equal(mutations.length, apiWrites);
    await page.click('#layout-edit');
    await chooseWidgets(['next-claims']);
    assert.match(await page.$eval('.unlock-queue [data-unlock-ms]', e=>getComputedStyle(e).fontFamily), /^Georgia,/);
    await page.click('#layout-cancel');
    // Check SVG/timeline and row durations use the same preference.
    const chartFont = await page.evaluate(() => {
      const now = Date.now();
      const chart = window.CCVisuals.unlock([{site:{name:'Fixture'},time:now+3600000}],now);
      document.body.append(chart);
      const font = getComputedStyle(chart.querySelector('.viz-clock')).fontFamily;
      chart.remove();
      return font;
    });
    assert.match(chartFont, /^Georgia,/);
    await page.goto(origin+'/settings', {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('#dashboard-timer-font', e=>e.value),'georgia');
    assert.equal(await page.$eval('#dashboard-balance-font',e=>e.value),'system');
    await page.select('#dashboard-balance-font','theme');
    assert.match(await page.$eval('.balance-font-sample',e=>getComputedStyle(e).fontFamily), /IBM Plex Mono/);
    await page.select('#dashboard-balance-font','interface');
    assert.match(await page.$eval('.balance-font-sample',e=>getComputedStyle(e).fontFamily), /^Inter,/);
    await page.select('#dashboard-timer-font','interface');
    assert.match(await page.$eval('.timer-font-sample', e=>getComputedStyle(e).fontFamily), /^Inter,/);
    await page.select('#dashboard-timer-font','theme');
    await page.select('#dashboard-font','original');
    const bluePanel = '[aria-labelledby="appearance-blue"]';
    assert.deepEqual(await page.$$eval(bluePanel + ' [name=dashboard-theme]', radios => radios.map(r => r.value)),
      ['rain-of-april', 'steel-blue', 'cobalt', 'ocean', 'harbor', 'midnight-navy']);
    for (const [theme, scheme] of [['steel-blue','light'], ['cobalt','light'], ['harbor','dark'], ['midnight-navy','dark']]) {
      await chooseTheme(theme);
      assert.equal(await page.$eval('html', root => root.dataset.theme), theme);
      assert.equal(await page.$eval('html', root => getComputedStyle(root).colorScheme), scheme);
      assert.equal(await page.$eval('html', root => root.dataset.topBar), 'classic');
    }
    await page.goto(origin + '/', {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('html', root => root.dataset.theme), 'midnight-navy');
    assert.equal(await page.$eval('body', root => getComputedStyle(root).backgroundColor), 'rgb(13, 21, 36)');
    if (process.env.BLUE_SHOTS) await page.screenshot({path:process.env.BLUE_SHOTS+'-midnight.png'});
    await page.setViewport({width:390,height:844,isMobile:true,hasTouch:true});
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('[name=dashboard-theme]:checked',radio=>radio.value),'midnight-navy');
    await openThemePresets();
    const blueLayouts = await page.$eval(bluePanel, group=>{
      const grid=group.querySelector('.appearance-themes');
      return [grid.scrollWidth<=grid.clientWidth, getComputedStyle(grid).gridTemplateColumns.split(' ').length];
    });
    assert.deepEqual(blueLayouts,[true,2]);
    await chooseTheme('steel-blue');
    if (process.env.BLUE_SHOTS) await (await page.$(bluePanel)).screenshot({path:process.env.BLUE_SHOTS+'-picker-mobile.png'});
    await page.setViewport({width:1300,height:930,isMobile:false,hasTouch:false});
    if (process.env.BLUE_SHOTS) await (await page.$(bluePanel)).screenshot({path:process.env.BLUE_SHOTS+'-picker-desktop.png'});
    assert.equal(mutations.length, apiWrites);
    await chooseTheme('dracula');
    await page.select('#dashboard-font', 'inter');
    await page.evaluate(() => document.fonts.load('400 14px Inter'));
    assert.equal(await page.$eval('html', e => getComputedStyle(e).colorScheme), 'dark');
    assert.match(await page.$eval('body', e => getComputedStyle(e).fontFamily), /^Inter,/);
    assert.equal(await page.evaluate(() => [...document.fonts].find(f => f.family === 'Inter').status), 'loaded');
    assert.equal(mutations.length, apiWrites);
    if (process.env.APPEARANCE_SCREENSHOT) await page.screenshot({path:process.env.APPEARANCE_SCREENSHOT, fullPage:true});
    for (const route of ['/', '/redemptions', '/settings']) {
      await page.goto(origin + route, {waitUntil: 'networkidle0'});
      assert.equal(await page.$eval('html', e => e.dataset.theme), 'dracula');
      assert.equal(await page.$eval('html', e => e.dataset.dashboardFont), 'inter');
      assert.equal(await page.$eval('body', e => getComputedStyle(e).backgroundColor), 'rgb(32, 33, 43)');
    }
    await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:'dark'}]);
    await chooseTheme('system');
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark');
    await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:'light'}]);
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'original');
    await page.select('#dashboard-font', 'original');
    await chooseTheme('cupertino');
    assert.match(await page.$eval('body', e=>getComputedStyle(e).fontFamily), /-apple-system.*system-ui/);
    assert.equal(await page.$eval('html',e=>getComputedStyle(e).colorScheme),'light');
    assert.equal(await page.$eval('body',e=>getComputedStyle(e).backgroundColor),'rgb(242, 243, 246)');
    assert.notEqual(await page.$eval('.mast',e=>getComputedStyle(e).backdropFilter),'none');
    await page.select('#dashboard-timer-font','jetbrains');
    await page.goto(origin, {waitUntil:'networkidle0'});
    assert.match(await page.$eval('.row-time [data-deadline]', e=>getComputedStyle(e).fontFamily), /JetBrains Mono/);
    await page.goto(origin+'/settings', {waitUntil:'networkidle0'});
    await page.select('#dashboard-timer-font','theme');
    for (const route of ['/', '/redemptions', '/settings']) {
      await page.goto(origin + route, {waitUntil:'networkidle0'});
      assert.equal(await page.$eval('html',e=>e.dataset.theme),'cupertino');
      assert.equal(await page.$eval('.section-nav a[aria-current]',e=>e.getAttribute('href')),route);
      assert.equal(await page.$eval('.mast',e=>getComputedStyle(e).position),'sticky');
      if(route==='/' && process.env.CUPERTINO_SHOT)
        await page.screenshot({path:process.env.CUPERTINO_SHOT+'-desktop.png'});
    }
    await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:'dark'}]);
    await page.waitForFunction(()=>getComputedStyle(document.documentElement).colorScheme==='dark');
    assert.equal(await page.$eval('body',e=>getComputedStyle(e).backgroundColor),'rgb(22, 23, 27)');
    // The navigation remains operable and fits with browser/device text scaling.
    await page.setViewport({width:390,height:844,isMobile:true,hasTouch:true});
    await page.goto(origin, {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('.section-nav a',e=>e.getBoundingClientRect().height>=44),true);
    assert.equal(await page.$eval('html',e=>e.scrollWidth<=e.clientWidth),true);
    assert.equal(await page.$eval('.widget',e=>getComputedStyle(e).backdropFilter),'none');
    if(process.env.CUPERTINO_SHOT)
      await page.screenshot({path:process.env.CUPERTINO_SHOT+'-mobile.png'});
    await page.setViewport({width:1300,height:930,isMobile:false,hasTouch:false});
    await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:'light'}]);
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    await page.select('#dashboard-font','inter');
    assert.match(await page.$eval('body',e=>getComputedStyle(e).fontFamily),/^Inter,/);
    assert.equal(mutations.length,apiWrites);
    await chooseTheme('rose');
    assert.equal(await page.$eval('body', e => getComputedStyle(e).backgroundColor), 'rgb(248, 243, 245)');
    await chooseTheme('hot-pink');
    assert.equal(await page.$eval('html',e=>e.dataset.theme),'hot-pink');
    await chooseTheme('pink-terminal');
    assert.equal(await page.$eval('html',e=>getComputedStyle(e).colorScheme),'dark');
    await page.select('#dashboard-preferences [name=clock]', '12');
    await page.select('#dashboard-preferences [name=logLevel]', '30');
    await page.select('#dashboard-preferences [name=refresh]', 'quiet');
    rows = [log(77,'WARNING','Preference test warning')];
    stream = 'preference-test';
    await page.goto(origin, {waitUntil:'networkidle0'});
    await page.waitForSelector('#logs-list [data-level=warning]');
    assert.equal(await page.$eval('#log-severity',e=>e.value),'30');
    assert.match(await page.$eval('#logs-list .log-time',e=>e.textContent), /(?:AM|PM)/i);
    assert.equal(await page.evaluate(()=>window.CCDashboardPrefs.get().refresh),'quiet');
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('#dashboard-preferences [name=clock]',e=>e.value),'12');
    await page.click('#dashboard-preferences button');
    assert.equal(await page.$eval('#dashboard-preferences [name=refresh]',e=>e.value),'standard');
    // Hand-painted rain must stay behind controls, stop on demand, and leave
    // the existing static Rain on Glass theme untouched.
    await chooseTheme('rain-on-glass');
    assert.equal(await page.$('.rain-glass'),null);
    await chooseTheme('rain-glass-live');
    await page.waitForSelector('.rain-glass[data-motion=playing] [data-rain-moving]');
    await page.waitForSelector('[data-rain-moving][data-rain-visible=true]');
    const renderedRain = await page.evaluate(() => {
      const pane = document.querySelector('.rain-glass');
      const canvas = pane.querySelector('[data-rain-still]');
      const pixels = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
      return {painted:pixels.some((alpha,i)=>i%4===3 && alpha>0),
        budget:canvas.width*canvas.height, pointer:getComputedStyle(pane).pointerEvents,
        hidden:pane.getAttribute('aria-hidden')};
    });
    assert.equal(renderedRain.painted,true);
    assert(renderedRain.budget <= 1700000);
    assert.equal(renderedRain.pointer,'none');
    assert.equal(renderedRain.hidden,'true');
    await page.click('#rain-pause');
    await page.waitForSelector('.rain-glass[data-motion=paused]');
    assert.equal(await page.$eval('[data-rain-moving]',e=>e.dataset.rainVisible),'false');
    await page.goto(origin + '/', {waitUntil:'networkidle0'});
    await page.waitForSelector('.rain-glass[data-motion=paused]');
    assert.equal(await page.$eval('html',e=>e.dataset.theme),'rain-glass-live');
    assert.equal(await page.$eval('html',e=>e.dataset.rainPaused),'true');
    if (process.env.RAIN_SCREENSHOT) await page.screenshot({path:process.env.RAIN_SCREENSHOT});
    await page.goto(origin + '/redemptions', {waitUntil:'networkidle0'});
    await page.waitForSelector('.rain-glass[data-motion=paused]');
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('#rain-pause',e=>e.checked),true);
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    await page.click('#rain-pause');
    assert.equal(await page.$eval('.rain-glass',e=>e.dataset.motion),'paused');
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'no-preference'}]);
    await page.waitForSelector('.rain-glass[data-motion=playing]');
    await page.evaluate(() => {
      Object.defineProperty(document,'hidden',{value:true,configurable:true});
      document.dispatchEvent(new Event('visibilitychange'));
    });
    assert.equal(await page.$eval('.rain-glass',e=>e.dataset.motion),'paused');
    await page.evaluate(() => {
      delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForSelector('.rain-glass[data-motion=playing]');
    await page.setViewport({width:350,height:790,isMobile:true,hasTouch:true,deviceScaleFactor:3});
    await page.goto(origin + '/', {waitUntil:'networkidle0'});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.waitForSelector('.rain-glass[data-motion=playing]');
    const viewport = await page.$eval('[data-rain-still]', canvas=>canvas.width/canvas.clientWidth);
    assert(viewport > 0 && viewport <= 1.55);
    if (process.env.RAIN_MOBILE_SCREENSHOT) await page.screenshot({path:process.env.RAIN_MOBILE_SCREENSHOT});
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    await page.waitForSelector('#appearance-reset', {visible:true});
    await page.click('#appearance-reset');
    assert.equal(await page.$eval('[name=dashboard-theme]:checked', radio => radio.value), 'original');
    assert.equal(await page.$eval('#dashboard-font', input => input.value), 'original');
    assert.equal(await page.$('.rain-glass'),null);
    await page.evaluate(() => localStorage.setItem('casinoclaim.appearance.v1', '{"theme":"invalid","font":"unknown"}'));
    await page.reload({waitUntil:'networkidle0'});
    assert.equal(await page.$eval('html', e => e.dataset.theme), 'original');
    assert.equal(await page.$eval('html', e => e.dataset.dashboardFont), 'original');

    await page.setViewport({width: 1280, height: 900, isMobile: false, hasTouch: false});
    await chooseTheme('lavender');
    await page.select('#dashboard-top-bar','cupertino');
    assert.equal(await page.$eval('html',e=>e.dataset.theme),'lavender');
    assert.equal(await page.$eval('html',e=>e.dataset.topBar),'cupertino');
    for (const route of ['/', '/redemptions', '/settings']) {
      await page.goto(origin + route, {waitUntil:'networkidle0'});
      assert.equal(await page.$eval('html',e=>e.dataset.theme),'lavender');
      assert.equal(await page.$eval('.mast',e=>getComputedStyle(e).position),'sticky');
      assert.equal(await page.$eval('body',e=>getComputedStyle(e).backgroundColor),'rgb(244, 239, 251)');
    }
    await page.select('#dashboard-top-bar','classic');
    assert.notEqual(await page.$eval('.mast',e=>getComputedStyle(e).position),'sticky');
    assert.equal(await page.$eval('html',e=>e.dataset.theme),'lavender');
    assert.deepEqual(fontGets, []);
    assert.equal(installedFonts.size, 0);
    await page.click('#font-library summary');
    await page.waitForFunction(() => document.querySelector('#font-library-choice').options.length > 200);
    assert.deepEqual(fontGets, []);
    assert.equal(installedFonts.size, 0);
    const candidate = catalogFonts.find(x=>x.name === 'Space Grotesk') || catalogFonts[0];
    await page.type('#font-library-search', candidate.name);
    await page.select('#font-library-choice', candidate.id);
    await page.click('#font-library-apply');
    await page.waitForFunction(() => [...document.fonts].some(face=>face.family.includes('CasinoClaim Library Selection') && face.status === 'loaded'));
    assert.deepEqual([...installedFonts],[candidate.id]);
    assert.deepEqual(fontGets,[candidate.id]);
    await page.goto(origin, {waitUntil:'networkidle0'});
    assert.equal(await page.$eval('html',e=>e.dataset.dashboardFont),'library');
    assert.match(await page.$eval('body',e=>getComputedStyle(e).fontFamily), /CasinoClaim Library Selection/);
    assert.deepEqual([...installedFonts],[candidate.id]);
    await page.goto(origin + '/settings', {waitUntil:'networkidle0'});
    await page.click('#appearance-reset');
    assert.equal(await page.$eval('html',e=>e.dataset.dashboardFont),'original');

    await page.setViewport({width: 300, height: 800, isMobile: true, hasTouch: true});
    for (const url of ['/settings', '/']) {
      await page.goto(origin + url, {waitUntil: 'networkidle0'});
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (url === '/') {
        assert(await page.$eval('.widget-redemptions-summary .widget-scroll',
          box => box.scrollHeight <= box.clientHeight + 1));
      }
    }
    state.workspace.home = [];
    claimEntries = [];
    await page.goto(origin,{waitUntil:'networkidle0'});
    await page.waitForFunction(() => document.getElementById('recent-claims-body').textContent.includes('No claim results recorded yet.'));
    assert.equal(await page.$eval('[data-widget="recent-claims"]', el=>el.hidden),false);
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
    await new Promise(resolve => server.close(resolve));
  }
});
