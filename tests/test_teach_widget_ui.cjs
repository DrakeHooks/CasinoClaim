// Optional real Chromium smoke test; uses a fake local dashboard API only.
// CHROMIUM=/usr/bin/chromium node --test tests/test_teach_widget_ui.cjs
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {createServer} = require('node:http');
const {test} = require('node:test');

const chromiumExecutable = process.env.CHROMIUM || '/usr/bin/chromium';
let chromium;
try { ({chromium} = require('playwright')); } catch (_) { /* optional browser test */ }

test('Teach Mode uses saved captures to train, replay, and approve shadow rules only', {skip: !chromium}, async t => {
  try { await fs.access(chromiumExecutable); } catch (_) { return t.skip('Chromium is not available'); }
  const root = path.resolve(__dirname, '../dashboard/static');
  async function expand(widget, name) {
    const summary = widget.getByText(name,{exact:true});
    if (!await summary.evaluate(el=>el.parentElement.open)) await summary.click();
  }
  const settings = widget => widget.getByRole('button',{name:'Settings',exact:true}).click();
  const review = widget => widget.getByRole('button',{name:'Review queue',exact:true}).click();
  async function training(widget, action='Train this capture') {
    await expand(widget,'Training tools');
    await widget.getByRole('button',{name:action,exact:true}).click();
  }
  const teach = {
    capture_enabled: false, visual_enabled:false, annotations:{reelzappy:[]}, close_searches:[],
    live_claim_fallback:{eligible_sites:['reelzappy'],enrollments:{},
      readiness:{reelzappy:{ready:false,reason:'Add exact positive and negative replay examples.'}}},
    sites:[{id:'reelzappy', label:'Reel Zappy', capture_mode:'passive'},
      {id:'testmanual', label:'Manual test site', capture_mode:'manual_only', note:'No automatic capture for this test.'}],
    review:[], review_count:0, popup_decisions:[],
    profiles:{}, observations: {reelzappy: []}, reports: {},
    suggestions: {reelzappy: []}, fixture_counts: {reelzappy: 0}, rollback_available: {},
  };
  const unsafeLabel = '<img src=/executed onerror=alert(1)>';
  const url = 'https://example.test/rewards?private=yes#secret';
  const observation = {
    id:'sample-1', url, stage:'before', observed_at:1776000000, blocked:false,
    elements:[
      {id:'reward', role:'group', label:'Daily Bonus', visible:true, enabled:true},
      {id:'collect', role:'button', label:'Collect', scope:'Daily Bonus', visible:true, enabled:true},
      {id:'other', role:'button', label:unsafeLabel, visible:true, enabled:true},
      {id:'wallet', role:'status', label:'Sweeps wallet', visible:true, enabled:true},
      {id:'paid', role:'button', label:'Paid action', visible:true, enabled:false, unsafe:true},
    ],
    decision:{state:'ready'}, legacy_outcome:'ready',
  };
  const state = {
    bot:{state:'running'}, discord:{connected:false}, sites:[], history:[], layout:[],
    workspace:{home:[{id:'summary',width:4,height:3}]},
  };
  const writes = [];
  const imageReads = [];
  const jpg = Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwQFBQkGBQUFBQoICAcJDQoLCwwKCwwMDhIQDA0RDgsLEBYQERMUFRUVDA8XGBYUBxARExT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAIAAgDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAF//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABBQL/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/AX//xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAECAQE/AX//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAY/An//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAE/IX//2Q==','base64');
  let injectionRequests = 0;
  const server = createServer(async (req,res) => {
    const pathname = new URL(req.url, 'http://127.0.0.1').pathname;
    const json = (value, status = 200) => {
      res.writeHead(status, {'content-type':'application/json'});
      res.end(JSON.stringify(value));
    };
    if (pathname === '/api/teach/visual') {
      const id = new URL(req.url, 'http://127.0.0.1').searchParams.get('capture_id');
      imageReads.push({id,guard:req.headers['x-dashboard-request']});
      if (req.headers['x-dashboard-request'] !== '1') return json({},403);
      if (!teach.visual_enabled || !['visual-new','observed-1'].includes(id)) return json({},404);
      res.writeHead(200,{'content-type':'image/jpeg','cache-control':'no-store'}); res.end(jpg); return;
    }
    if (pathname === '/api/teach') {
      if (req.headers['x-dashboard-request'] !== '1') return json({error:'Missing request guard'},403);
      if (req.method === 'GET') return json(teach);
      let buffer = '';
      for await (const chunk of req) buffer += chunk;
      const payload = JSON.parse(buffer);
      writes.push(payload);
      switch (payload.action) {
        case 'capture': teach.capture_enabled = payload.enabled; break;
        case 'set_adapter_policy': {
          if (payload.scope === 'global') teach.adapter_policy.default = payload.mode;
          else if (payload.scope === 'site' && payload.mode === 'inherit') delete teach.adapter_policy.sites[payload.site];
          else if (payload.scope === 'site') teach.adapter_policy.sites[payload.site] = payload.mode;
          else return json({error:'Unexpected adapter policy scope'},400);
          break;
        }
        case 'set_claim_fallback': {
          const settings = teach.live_claim_fallback;
          if (!settings.eligible_sites.includes(payload.site)
              || payload.enabled && (!payload.confirm || !settings.readiness[payload.site]?.ready)) {
            return json({error:'Missing exact live fallback readiness or confirmation'},400);
          }
          settings.enrollments[payload.site] = {status:payload.enabled ? 'active' : 'disabled'};
          break;
        }
        case 'set_visual':
          teach.visual_enabled = payload.enabled;
          if (!payload.enabled) for (const captures of Object.values(teach.observations)) {
            for (const capture of captures) capture.visual = false;
          }
          break;
        case 'save_annotation': {
          const records = teach.annotations[payload.site] ?? (teach.annotations[payload.site] = []);
          const row = records.find(mark => mark.id === payload.annotation_id);
          if (row) Object.assign(row,{category:payload.category,note:payload.note,
            ...(Object.hasOwn(payload,'pin') ? {pin:payload.pin} : {})});
          else records.push({id:'mark-'+(records.length+1),site:payload.site,observation_id:payload.capture_id,
            category:payload.category,note:payload.note,pin:payload.pin,match_count:0,learnable:true});
          if (payload.future_action === 'search_close') {
            const capture = teach.observations[payload.site].find(row => row.id === payload.capture_id);
            if (!payload.confirm || !capture?.can_search_close) return json({error:'Missing exact future action confirmation'},400);
            teach.close_searches.push({id:'close-search-id',site:payload.site,observation_id:capture.id,
              title:capture.dialog_title,annotation_id:(row || records.at(-1)).id,status:'active'});
          }
          break;
        }
        case 'revoke_close_search':
          teach.close_searches.find(search => search.id===payload.decision_id && search.site===payload.site).status = 'revoked';
          break;
        case 'delete_annotation':
          teach.annotations[payload.site] = teach.annotations[payload.site].filter(mark => mark.id !== payload.annotation_id);
          break;
        case 'ack_review': {
          const row = teach.review.find(row => row.site === payload.site && row.id === payload.review_id);
          if (!row) return json({error:'Missing review flag'},400);
          row.acknowledged = true;
          teach.review_count = teach.review.filter(item => !item.acknowledged).length;
          break;
        }
        case 'judge_popup': {
          const row = teach.review.find(row => row.site === payload.site && row.id === payload.review_id && row.popup);
          if (!row) return json({error:'Missing verified popup'},400);
          teach.popup_decisions.push({id:'saved-' + payload.review_id,site:payload.site,popup:row.popup,
            decision:payload.decision,status:'active'});
          row.acknowledged = payload.decision !== 'review';
          teach.review_count = teach.review.filter(item => !item.acknowledged).length;
          break;
        }
        case 'revoke_popup': {
          const saved = teach.popup_decisions.find(row => row.site === payload.site && row.id === payload.decision_id);
          if (!saved) return json({error:'Missing saved popup decision'},400);
          saved.status = 'revoked';
          break;
        }
        case 'train_page': teach.profiles.reelzappy = {url, rules:{}}; break;
        case 'label':
          teach.profiles.reelzappy.rules[payload.role] = [{role:'button',label:'Collect',scope:'Daily Bonus'}];
          break;
        case 'label_finish': {
          const finished = teach.observations[payload.site].find(row => row.id === payload.observation_id && row.stage === 'finish');
          if (!finished) return json({error:'No adapter finish capture'},400);
          const element = finished.elements.find(row => row.id === payload.element_id);
          finished.owner_finish = {state:payload.state,...(element ? {element_id:element.id,label:element.label} : {})};
          break;
        }
        case 'preview': teach.observations.reelzappy[0].preview = {state:'ready',claim_id:'collect'}; break;
        case 'fixture': teach.fixture_counts.reelzappy++; break;
        case 'replay':
          teach.reports.reelzappy = {passed:true,cases:[{passed:true,expected:{state:'ready'},actual:{state:'ready'}}]};
          teach.suggestions.reelzappy = [{id:'repair-1',kind:'claim',label:'Collect Daily',cases_passed:1}];
          break;
        case 'approve': teach.suggestions.reelzappy = []; teach.rollback_available.reelzappy = true; break;
        case 'rollback': teach.rollback_available.reelzappy = false; break;
        case 'reset_profile': delete teach.profiles.reelzappy; break;
        default: return json({error:'Unexpected mutation'},400);
      }
      return json({state:teach});
    }
    if (pathname === '/api/state') return json(state);
    if (pathname === '/api/workspace') {
      let body = '';
      for await (const chunk of req) body += chunk;
      const {page,widgets} = JSON.parse(body);
      state.workspace[page] = widgets;
      return json(state);
    }
    if (pathname.startsWith('/api/')) return json({});
    if (pathname === '/executed') { injectionRequests++; return json({},404); }
    const file = pathname === '/' ? 'index.html' : pathname.slice(1);
    if (!/^[\w.-]+(?:\/[\w.-]+)?$/.test(file) || file.split('/').includes('..')) return json({},404);
    try {
      const kind = file.endsWith('.css') ? 'text/css' : file.endsWith('.js') ? 'text/javascript' : 'text/html';
      res.writeHead(200, {'content-type':kind});
      res.end(await fs.readFile(path.join(root,file)));
    } catch (_) { res.end(); }
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  let browser;
  try {
    browser = await chromium.launch({executablePath:chromiumExecutable, headless:true,args:['--no-sandbox']});
    const page = await browser.newPage({viewport:{width:1440,height:1100}});
    page.setDefaultTimeout(9000);
    await page.goto('http://127.0.0.1:' + server.address().port);
    const widget = page.locator('[data-widget=teach-mode]');
    await widget.waitFor({state:'hidden'});
    await page.getByRole('button',{name:'Edit layout'}).click();
    await page.getByRole('button',{name:'Widgets'}).click();
    await page.locator('dialog input[value="teach-mode"]').check();
    await page.getByRole('button',{name:'Apply selection'}).click();
    await page.getByRole('button',{name:'Save layout'}).click();
    await page.getByRole('button',{name:'Edit layout'}).waitFor();
    assert.ok(state.workspace.home.some(item => item.id === 'teach-mode'));
    await widget.getByText('No flags need review yet.').waitFor();
    assert.equal(await widget.getByRole('button',{name:'Review queue'}).getAttribute('aria-pressed'),'true');
    assert.equal(await widget.getByRole('group',{name:'Adapter policy',exact:true}).count(),0);
    assert.equal(await widget.locator('#teach-advanced').isVisible(),false);
    await widget.getByRole('button',{name:'Enable captures'}).click();
    await settings(widget);
    await widget.getByText('Site coverage (1 of 2 with passive observation)').click();
    await widget.getByText('Manual review only').waitFor();
    await widget.getByRole('button',{name:'Pause captures'}).waitFor();
    await review(widget);

    teach.observations.reelzappy = [observation];
    teach.review = [
      {id:'queue-dom',site:'reelzappy',observation_id:observation.id,reason:'The engine found two matching controls.',kind:'ambiguous',state:'unknown',created_at:1776000000,count:2},
      {id:'queue-manual',site:'testmanual',reason:unsafeLabel,kind:'no_capture',created_at:1776000000},
    ];
    teach.review_count = 2;
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByText('2 need review').waitFor();
    await page.setViewportSize({width:390,height:850});
    const reviewNav = widget.getByRole('group',{name:'Teach & Learn view'});
    assert.equal(await reviewNav.getByRole('button').count(),3);
    assert.equal(await widget.getByLabel('Review site',{exact:true}).isVisible(),false);
    assert.equal(await widget.locator('#teach-advanced').isVisible(),false);
    assert.equal(await widget.getByRole('group',{name:'Adapter policy',exact:true}).count(),0);
    const overflow = await widget.locator('.teach-body').evaluate(el=>el.scrollWidth > el.clientWidth + 1);
    assert.equal(overflow,false);
    await page.setViewportSize({width:1440,height:1100});
    await expand(widget,'Filter review');
    await widget.getByLabel('Review site',{exact:true}).selectOption('testmanual');
    await widget.getByText(unsafeLabel,{exact:true}).waitFor();
    assert.equal(injectionRequests,0);
    assert.equal(await widget.getByRole('button',{name:'Open capture'}).count(),0);
    await widget.getByRole('button',{name:'Acknowledge'}).click();
    await widget.getByText('1 need review').waitFor();
    await widget.getByLabel('Review status',{exact:true}).selectOption('acknowledged');
    await widget.getByRole('list',{name:'Review flags'}).getByText('Acknowledged',{exact:true}).waitFor();
    await widget.getByLabel('Review site',{exact:true}).selectOption('reelzappy');
    await widget.getByLabel('Review status',{exact:true}).selectOption('open');
    await widget.getByText('The engine found two matching controls.').waitFor();
    await widget.getByText('Decision: Unclear').waitFor();
    await widget.getByText('Seen 2 times.').waitFor();
    const flagged = widget.getByRole('listitem').filter({hasText:'The engine found two matching controls.'});
    assert.equal(await flagged.getByRole('button').count(),1);
    await flagged.getByRole('button',{name:'Review evidence'}).click();
    await widget.getByRole('button',{name:'Mark reviewed',exact:true}).waitFor();
    assert.equal(await widget.getByLabel('Flag category',{exact:true}).isVisible(),false);
    await training(widget);
    assert.equal(await widget.getByLabel('Capture',{exact:true}).inputValue(),'sample-1');
    await widget.getByRole('button',{name:'Train this page'}).click();
    await widget.getByRole('button',{name:'Page trained'}).waitFor();
    assert.equal(await widget.locator('#teach-page').textContent(), 'https://example.test/rewards');
    assert.ok((await widget.locator('#teach-element').textContent()).includes(unsafeLabel));
    assert.equal(await widget.locator('#teach-element option[value=paid]').count(),0);
    assert.equal(injectionRequests,0);
    await widget.getByLabel('Captured element').selectOption('collect');
    await widget.getByLabel('Teach as').selectOption('claim');
    await widget.getByRole('button',{name:'Save label'}).click();
    await widget.getByText('Saved shadow rules (1)').waitFor();
    await widget.getByRole('button',{name:'Check what it learned'}).click();
    await widget.getByRole('button',{name:'Check this capture now'}).click();
    await widget.getByText('Most recent preview').waitFor();
    await widget.getByText('Save a verified replay example').click();
    await widget.getByLabel('Expected state').selectOption('ready');
    await widget.getByLabel('Expected Collect button').selectOption('collect');
    await widget.getByLabel('Expected SC wallet (optional)').selectOption('wallet');
    await widget.getByRole('button',{name:'Save replay example'}).click();
    await widget.getByText('1 saved replay example.').waitFor();
    await widget.getByRole('button',{name:'Run replay'}).click();
    await widget.getByText('1 of 1 examples passed').waitFor();
    await widget.getByRole('button',{name:'Review repairs'}).click();
    await widget.getByRole('button',{name:'Review approval'}).click();
    assert.equal(writes.some(r=>r.action==='approve'), false);
    await widget.getByRole('button',{name:'Approve shadow alias'}).click();
    await widget.getByRole('button',{name:'Roll back last repair'}).click();
    await widget.getByRole('button',{name:'Restore previous profile'}).click();
    await widget.getByText('Previous shadow profile restored.').waitFor();
    assert.deepEqual(writes.map(row=>row.action), ['capture','ack_review','train_page','label','preview','fixture','replay','approve','rollback']);
    assert.deepEqual(writes.find(row=>row.action==='fixture').expected,{state:'ready',claim_id:'collect',wallet_ids:['wallet']});

    teach.observations.reelzappy.push({...observation,id:'blocked-2',blocked:true});
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByLabel('Capture', {exact:true}).selectOption('blocked-2');
    await widget.getByRole('button',{name:'Label elements'}).click();
    await widget.getByText('Access was blocked.', {exact:false}).waitFor();
    assert.equal(await widget.getByRole('button',{name:'Train this page'}).count(),0);
    assert.equal(injectionRequests,0);

    teach.observations.reelzappy.push({...observation,id:'moved',url:'https://example.test/new-rewards'});
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByLabel('Capture', {exact:true}).selectOption('moved');
    await widget.getByRole('button',{name:'Review route reset'}).click();
    assert.equal(writes.some(r=>r.action==='reset_profile'),false);
    await widget.getByRole('button',{name:'Reset shadow profile'}).click();
    await widget.getByRole('button',{name:'Train this page'}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'reset_profile',site:'reelzappy',confirm:true});

    teach.review = Array.from({length:13},(_,i)=>({
      id:'review-' + i, site:'reelzappy', kind:'untrained', reason:'Flag ' + i, created_at:1776000000,
    }));
    teach.review_count = 13;
    await widget.getByRole('button',{name:'Review queue'}).click();
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByText('13 need review').waitFor();
    const list = widget.getByRole('list',{name:'Review flags'});
    assert.equal(await list.getByRole('listitem').count(),10);
    await widget.getByRole('button',{name:'Show 13 of 13'}).click();
    assert.equal(await list.getByRole('listitem').count(),13);
    assert.deepEqual(writes.filter(row=>row.action==='ack_review'),[{action:'ack_review',site:'testmanual',review_id:'queue-manual'}]);

    const wheelOffer = {url:'https://example.test/lobby?hidden=yes#fragment',title:'Get extra wheel spins',close_label:'Close',kind:'paid_wheel_offer'};
    const promo = {url:'https://example.test/rewards',title:unsafeLabel,close_label:'No thanks',kind:'promo'};
    teach.review = [
      {id:'popup-once',site:'reelzappy',kind:'popup_candidate',reason:'Exact verified wheel upsell.',popup:wheelOffer},
      {id:'popup-keep',site:'reelzappy',kind:'popup_candidate',reason:'Exact verified welcome offer.',popup:promo},
      {id:'popup-review',site:'reelzappy',kind:'popup_candidate',reason:'Verified but not decided.',popup:wheelOffer},
      {id:'popup-always',site:'reelzappy',kind:'popup_candidate',reason:'Recurring exact offer.',popup:{...promo,title:'Recurring promotion'}},
      {id:'unsafe-popup',site:'reelzappy',kind:'protected',reason:'Protected verification screen.',popup:wheelOffer},
      {id:'outcome-popup',site:'reelzappy',kind:'popup_action',reason:'Last closure uncertain.',popup:wheelOffer},
      {id:'incomplete-popup',site:'reelzappy',kind:'popup_candidate',reason:'No verified close button.',popup:{...promo,close_label:''}},
    ];
    teach.review_count = teach.review.length;
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByText('7 need review').waitFor();
    const withReason = value => list.getByRole('listitem').filter({hasText:value});
    const paidFlag = withReason('Exact verified wheel upsell.');
    assert.equal(await withReason('Protected verification screen.').getByRole('button',{name:'Choose popup action'}).count(),0);
    assert.equal(await withReason('Last closure uncertain.').getByRole('button',{name:'Choose popup action'}).count(),0);
    assert.equal(await withReason('No verified close button.').getByRole('button',{name:'Choose popup action'}).count(),0);
    assert.equal(await paidFlag.getByRole('button').count(),1);
    await paidFlag.getByRole('button',{name:'Choose popup action'}).click();
    assert.match(await paidFlag.textContent(),/https:\/\/example.test\/lobby/);
    assert.doesNotMatch(await paidFlag.textContent(),/hidden=yes|#fragment/);
    await paidFlag.getByRole('button',{name:'Always close exact match'}).click();
    assert.equal(writes.some(row=>row.action==='judge_popup'),false);
    await paidFlag.getByRole('button',{name:'Back'}).click();
    await paidFlag.getByRole('button',{name:'Close once',exact:true}).click();
    assert.equal(writes.some(row=>row.action==='judge_popup'),false);
    await paidFlag.getByRole('button',{name:'Confirm: Close once'}).click();
    await paidFlag.waitFor({state:'hidden'});
    assert.deepEqual(writes.at(-1),{action:'judge_popup',site:'reelzappy',review_id:'popup-once',decision:'close_once'});

    const keepFlag = withReason('Exact verified welcome offer.');
    await keepFlag.getByRole('button',{name:'Choose popup action'}).click();
    assert.ok((await keepFlag.textContent()).includes(unsafeLabel));
    assert.equal(injectionRequests,0);
    await keepFlag.getByRole('button',{name:'Keep this popup'}).click();
    await keepFlag.waitFor({state:'hidden'});
    assert.deepEqual(writes.at(-1),{action:'judge_popup',site:'reelzappy',review_id:'popup-keep',decision:'keep'});

    const reviewFlag = withReason('Verified but not decided.');
    await reviewFlag.getByRole('button',{name:'Choose popup action'}).click();
    await reviewFlag.getByRole('button',{name:'Leave for review'}).click();
    await widget.getByText('Leave it in the Review queue.',{exact:false}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'judge_popup',site:'reelzappy',review_id:'popup-review',decision:'review'});
    assert.equal(await reviewFlag.count(),1);

    const recurringFlag = withReason('Recurring exact offer.');
    await recurringFlag.getByRole('button',{name:'Choose popup action'}).click();
    await recurringFlag.getByRole('button',{name:'Always close exact match'}).click();
    assert.equal(writes.some(row=>row.review_id==='popup-always'),false);
    await recurringFlag.getByRole('button',{name:'Confirm: Always close exact match'}).click();
    await recurringFlag.waitFor({state:'hidden'});
    assert.deepEqual(writes.at(-1),{action:'judge_popup',site:'reelzappy',review_id:'popup-always',decision:'close_always'});

    await settings(widget);
    if (!await widget.locator('#teach-advanced').evaluate(el=>el.open)) {
      await widget.getByText('Advanced training & popup decisions',{exact:true}).click();
    }
    await widget.getByRole('button',{name:'Popup decisions'}).click();
    const decisions = widget.getByRole('list',{name:'Saved popup decisions'});
    const once = decisions.getByRole('listitem').filter({hasText:'Close once'});
    await once.getByText('Status: Active').waitFor();
    await once.getByRole('button',{name:'Cancel decision'}).click();
    assert.equal(writes.some(row=>row.action==='revoke_popup'),false);
    await once.getByRole('button',{name:'Confirm cancellation'}).click();
    await once.getByText('Status: Cancelled').waitFor();
    assert.deepEqual(writes.at(-1),{action:'revoke_popup',site:'reelzappy',decision_id:'saved-popup-once'});
    assert.equal(await once.getByRole('button',{name:'Cancel decision'}).count(),0);

    teach.popup_decisions.push({id:'consumed-popup',site:'reelzappy',popup:wheelOffer,
      decision:'close_once',status:'closed',last_result:'closed'});
    teach.popup_decisions.push({id:'reserved-popup',site:'reelzappy',popup:{...promo,title:'Reserved promotion'},
      decision:'close_once',status:'reserved'});
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    const reserved = decisions.getByRole('listitem').filter({hasText:'Reserved promotion'});
    await reserved.getByText('Status: Matching run in progress').waitFor();
    assert.equal(await reserved.getByRole('button',{name:'Cancel decision'}).count(),0);
    await widget.getByLabel('Popup decision status',{exact:true}).selectOption('history');
    await decisions.getByText('Status: Closed once').waitFor();
    await decisions.getByText('Last result: Exact popup closed').waitFor();
    assert.equal(await decisions.getByRole('button',{name:'Cancel decision'}).count(),0);
    assert.equal(injectionRequests,0);

    teach.observations.reelzappy.push({
      ...observation,id:'finish-ready',stage:'finish',legacy_outcome:'unverified',decision:{state:'unavailable'},
      elements:[...observation.elements,{id:'receipt',role:'status',label:'Reward claimed',scope:'Daily Bonus',visible:true,enabled:true}],
    });
    teach.observations.reelzappy.push({
      ...observation,id:'finish-blocked',stage:'finish',blocked:true,review_code:'protected',
      legacy_outcome:'unknown',decision:{state:'blocked'},elements:[],
    });
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByRole('button',{name:'Label elements'}).click();
    await widget.getByLabel('Capture',{exact:true}).selectOption('finish-ready');
    await widget.getByText('Adapter finish',{exact:true}).waitFor();
    const finish = widget.locator('.teach-finish-results');
    assert.match(await finish.textContent(),/Adapter reportedUnverified/);
    assert.match(await finish.textContent(),/Shadow engineUnavailable/);
    assert.equal(await widget.getByRole('button',{name:'Save finish label'}).isEnabled(),false);
    await widget.getByLabel('Observed finish',{exact:true}).selectOption('claimed');
    await widget.getByLabel('Finish evidence (optional)',{exact:true}).selectOption('receipt');
    await widget.getByRole('button',{name:'Save finish label'}).click();
    await finish.getByText('Reward claimed',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'label_finish',site:'reelzappy',observation_id:'finish-ready',state:'claimed',element_id:'receipt'});
    assert.match(await widget.locator('#teach-capture option:checked').textContent(),/Adapter finish.*Adapter: Unverified.*Your label: Claimed/);

    await widget.getByRole('button',{name:'Test recognition'}).click();
    await widget.getByText('Finish comparison',{exact:true}).waitFor();
    assert.match(await finish.textContent(),/Adapter reportedUnverified/);
    assert.match(await finish.textContent(),/Shadow engineUnavailable/);
    assert.match(await finish.textContent(),/Your finish labelClaimed/);
    await widget.getByRole('button',{name:'Label elements'}).click();
    await widget.getByLabel('Capture',{exact:true}).selectOption('finish-blocked');
    await widget.getByText('Access was blocked.',{exact:false}).waitFor();
    assert.match(await finish.textContent(),/Adapter reportedNo recognized outcome/);
    assert.equal(await widget.getByLabel('Finish evidence (optional)',{exact:true}).isEnabled(),false);
    await widget.getByLabel('Observed finish',{exact:true}).selectOption('blocked');
    await widget.getByRole('button',{name:'Save finish label'}).click();
    await finish.getByText('Access blocked',{exact:true}).nth(1).waitFor();
    assert.deepEqual(writes.at(-1),{action:'label_finish',site:'reelzappy',observation_id:'finish-blocked',state:'blocked'});

    teach.review.push({id:'finish-review',site:'reelzappy',kind:'result_difference',reason:'Finish comparison differs.',
      observation_id:'finish-ready',state:'unavailable'});
    teach.review_count = teach.review.filter(item => !item.acknowledged).length;
    await widget.getByRole('button',{name:'Review queue'}).click();
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    const finishReview = withReason('Finish comparison differs.');
    await finishReview.getByText('Adapter finish: Unverified',{exact:true}).waitFor();
    await finishReview.getByText('Your finish label: Claimed',{exact:true}).waitFor();
    await finishReview.getByRole('button',{name:'Review evidence'}).click();
    await training(widget,'Label the adapter finish');
    assert.equal(await widget.getByLabel('Capture',{exact:true}).inputValue(),'finish-ready');

    await widget.getByRole('button',{name:'Capture evidence',exact:true}).click();
    await widget.getByText('Screenshots are off. You can still add a note.',{exact:true}).waitFor();
    await settings(widget);
    await widget.getByRole('button',{name:'Enable screenshots',exact:true}).click();
    assert.equal(writes.some(row=>row.action==='set_visual'),false);
    await widget.getByRole('button',{name:'Confirm enabling screenshots'}).click();
    await widget.getByText('Saved screenshots enabled',{exact:true}).waitFor();
    await widget.getByRole('button',{name:'Capture evidence',exact:true}).click();
    teach.observations.reelzappy.unshift({...observation,id:'visual-new',visual:true,boxes:{collect:[2000,3000,4500,4100],paid:[0,0,300,300]},observed_at:Date.now()/1000});
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByLabel('Capture',{exact:true}).selectOption('visual-new');
    await widget.getByRole('img',{name:'Saved screenshot from this adapter capture'}).waitFor();
    assert.deepEqual(imageReads.at(-1),{id:'visual-new',guard:'1'});
    const shot = widget.getByRole('img',{name:'Saved screenshot from this adapter capture'});
    const marker = widget.locator('.teach-target button');
    assert.equal(await marker.count(),1);
    await marker.click();
    const picker = widget.getByLabel('Element to flag',{exact:true});
    const intent = widget.getByLabel('Action or context',{exact:true});
    assert.equal(await picker.inputValue(),'collect');
    await intent.selectOption('claim');
    await widget.getByRole('button',{name:'Review training label'}).waitFor();
    assert.equal(await marker.getAttribute('aria-pressed'),'true');
    await picker.selectOption('');
    await intent.selectOption('');
    const shotSource = await shot.getAttribute('src');
    assert.ok(shotSource.startsWith('blob:'));
    await widget.getByRole('button',{name:'View larger screenshot'}).click();
    const largeShot = widget.getByRole('dialog',{name:'Larger saved screenshot'});
    await largeShot.waitFor();
    assert.equal(await largeShot.getByRole('img').getAttribute('src'),shotSource);
    await largeShot.getByRole('button',{name:'Close screenshot'}).click();
    await widget.getByRole('button',{name:'Place a pin on screenshot'}).click();
    await shot.click({position:{x:35,y:40}});
    await widget.getByText('Pin placed.',{exact:false}).waitFor();
    await widget.getByLabel('Pin Across (%)',{exact:true}).fill('25');
    await widget.getByLabel('Pin Down (%)',{exact:true}).fill('50');
    await expand(widget,'Label or pin (optional)');
    await widget.getByLabel('Flag category',{exact:true}).selectOption('!custom');
    await widget.getByLabel('Custom flag category',{exact:true}).fill('Lobby decoration');
    await widget.getByLabel('Flag note',{exact:true}).fill('Compare this visual: '+unsafeLabel);
    await widget.getByRole('button',{name:'Save flag',exact:true}).click();
    const mark = widget.getByRole('list',{name:'Flags on this capture'}).getByRole('listitem');
    await mark.getByText('Lobby decoration',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'save_annotation',site:'reelzappy',capture_id:'visual-new',
      category:'Lobby decoration',note:'Compare this visual: '+unsafeLabel,pin:{x:0.25,y:0.5}});
    assert.equal(injectionRequests,0);
    assert.equal(await widget.locator('.teach-image-pin:not(.draft)').count(),1);

    const savedFlag = teach.annotations.reelzappy[0];
    Object.assign(savedFlag,{match_count:2,last_seen_at:Date.now()/1000,last_observation_id:'recurred'});
    teach.observations.reelzappy.unshift({...observation,id:'recurred',matched_annotations:['mark-1']});
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByRole('button',{name:'Learn',exact:true}).click();
    await widget.getByText('Seen again in 2 runs',{exact:false}).waitFor();
    await widget.getByRole('button',{name:'Open latest match'}).click();
    assert.equal(await widget.getByLabel('Capture',{exact:true}).inputValue(),'recurred');
    await widget.getByText('Learned context from earlier matching captures',{exact:true}).waitFor();
    assert.equal(await widget.locator('.teach-image-pin').count(),0);

    teach.observations.reelzappy = teach.observations.reelzappy.filter(row=>row.id!=='visual-new');
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await widget.getByRole('button',{name:'Learn',exact:true}).click();
    await widget.getByRole('button',{name:'Edit saved context'}).click();
    await widget.getByLabel('Saved flag note',{exact:true}).fill('Edited after the original expired.');
    await widget.getByRole('button',{name:'Save context changes'}).click();
    await widget.getByText('Edited after the original expired.',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'save_annotation',site:'reelzappy',annotation_id:'mark-1',
      category:'Lobby decoration',note:'Edited after the original expired.'});
    await widget.getByRole('button',{name:'Remove flag',exact:true}).click();
    assert.equal(writes.some(row=>row.action==='delete_annotation'),false);
    await widget.getByRole('button',{name:'Confirm removal'}).click();
    await widget.getByText('No saved flags yet.',{exact:false}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'delete_annotation',site:'reelzappy',annotation_id:'mark-1'});

    teach.observations.reelzappy.unshift({...observation,id:'observed-1',stage:'popup',visual:true,
      can_search_close:true,dialog_title:'Welcome weekend offer'});
    teach.review.push({id:'observed-popup-review',site:'reelzappy',kind:'observed_popup',
      reason:'Saw a named popup with no verified close.',observation_id:'observed-1'});
    teach.review_count = teach.review.filter(item => !item.acknowledged).length;
    await widget.getByRole('button',{name:'Review queue'}).click();
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await withReason('Saw a named popup with no verified close.').getByRole('button',{name:'Review evidence'}).click();
    await widget.getByText('Review evidence: Popup observed (review only)',{exact:true}).waitFor();
    await widget.getByRole('img',{name:'Saved screenshot from this adapter capture'}).waitFor();
    await widget.getByText(/^Detected page elements/).click();
    await widget.getByRole('list',{name:'Detected page elements'}).getByRole('listitem')
      .filter({hasText:'Collect · button'}).getByRole('button',{name:'Use as flag context'}).click();
    assert.match(await widget.getByLabel('Flag note',{exact:true}).inputValue(),/Detected element: Collect/);
    await expand(widget,'Popup action');
    await widget.getByRole('checkbox',{name:'Find and close this popup next run'}).check();
    await widget.getByRole('button',{name:'Save flag',exact:true}).click();
    assert.equal(writes.some(row=>row.future_action==='search_close'),false);
    await widget.getByRole('button',{name:'Confirm next-run search'}).click();
    await widget.getByText('A future close search is already queued',{exact:false}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'save_annotation',site:'reelzappy',capture_id:'observed-1',
      element_id:'collect',category:'claim_control',note:'Detected element: Collect · button · in Daily Bonus',pin:null,
      future_action:'search_close',confirm:true});
    await widget.getByRole('button',{name:'Learn',exact:true}).click();
    const searches = widget.getByRole('list',{name:'Future popup searches'});
    await searches.getByText('Welcome weekend offer',{exact:true}).waitFor();
    teach.close_searches[0].status = 'held';
    teach.close_searches[0].last_result = 'no_verified_close';
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await searches.getByText('Last result: No unique verified Close found. Nothing was clicked.',{exact:true}).waitFor();
    await searches.getByRole('button',{name:'Cancel close search',exact:true}).click();
    assert.equal(writes.some(row=>row.action==='revoke_close_search'),false);
    await searches.getByRole('button',{name:'Confirm cancel search',exact:true}).click();
    await searches.getByText('Reel Zappy · Cancelled',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'revoke_close_search',site:'reelzappy',decision_id:'close-search-id'});

    await settings(widget);
    await widget.getByRole('button',{name:'Disable and delete screenshots',exact:true}).click();
    assert.equal(teach.visual_enabled,true);
    await widget.getByRole('button',{name:'Confirm disable and delete'}).click();
    await expand(widget,'Advanced training & popup decisions');
    await widget.getByText('Saved screenshots are off',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_visual',enabled:false});

    await widget.getByRole('button',{name:'Test recognition'}).click();
    const fallback = widget.getByRole('group',{name:'Live Collect fallback',exact:true});
    const enableFallback = fallback.getByRole('button',{name:'Enable missed Collect fallback'});
    await fallback.getByText('Add exact positive and negative replay examples.',{exact:true}).waitFor();
    assert.equal(await enableFallback.isEnabled(),false);
    await widget.getByLabel('Site',{exact:true}).selectOption('testmanual');
    await fallback.getByText('This site is not supported. Available for: Reel Zappy.',{exact:true}).waitFor();
    assert.equal(await enableFallback.count(),0);
    await widget.getByLabel('Site',{exact:true}).selectOption('reelzappy');
    teach.live_claim_fallback.readiness.reelzappy = {ready:true,reason:'Exact eligible replay verified.'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await enableFallback.click();
    assert.equal(writes.some(row=>row.action==='set_claim_fallback'),false);
    await fallback.getByText(/Confirm one live fallback attempt for Reel Zappy/).waitFor();
    await fallback.getByRole('button',{name:'Cancel',exact:true}).click();
    assert.equal(writes.some(row=>row.action==='set_claim_fallback'),false);
    await enableFallback.click();
    await fallback.getByRole('button',{name:'Confirm one-use Collect fallback'}).click();
    await fallback.getByText('Reel Zappy · Enabled for one attempt',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_claim_fallback',site:'reelzappy',enabled:true,confirm:true});
    await fallback.getByRole('button',{name:'Disable fallback'}).click();
    await fallback.getByText('Reel Zappy · Disabled',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_claim_fallback',site:'reelzappy',enabled:false});

    teach.live_claim_fallback.enrollments.reelzappy = {status:'held',last_result:'unverified'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('Check the site yourself.',{exact:false}).waitFor();
    assert.equal(await enableFallback.count(),0);
    assert.equal(await fallback.getByRole('button',{name:'Disable fallback'}).count(),0);
    teach.live_claim_fallback.enrollments.reelzappy = {status:'reserved'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('One attempt is already in progress.',{exact:false}).waitFor();
    assert.equal(await enableFallback.count(),0);
    assert.equal(await fallback.getByRole('button',{name:'Disable fallback'}).count(),0);
    teach.live_claim_fallback.enrollments.reelzappy = {status:'used',last_result:'claimed'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('Reel Zappy · Used — claim verified',{exact:true}).waitFor();
    assert.equal(await enableFallback.isEnabled(),true);
    teach.live_claim_fallback.enrollments.reelzappy = {status:'stale'};
    teach.live_claim_fallback.readiness.reelzappy = {ready:false,reason:'Train and replay the changed profile.'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('Reel Zappy · Needs fresh replay and approval',{exact:true}).waitFor();
    assert.equal(await enableFallback.isEnabled(),false);
    assert.equal(writes.filter(row=>row.action==='set_claim_fallback').length,2);

    teach.adapter_policy = {default:'adapter_only',sites:{reelzappy:'adapter_with_teach'}};
    teach.live_claim_fallback.readiness.reelzappy = {ready:true,reason:'Exact eligible replay verified.'};
    teach.live_claim_fallback.coverage = {reelzappy:{mode:'live',reason:'Guarded live fallback.'},
      testmanual:{mode:'manual_only',reason:'No verified automatic action.'}};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('Effective policy: Adapter only.',{exact:true}).waitFor();
    assert.equal(await enableFallback.isEnabled(),false);
    teach.live_claim_fallback.enrollments.reelzappy = {status:'paused'};
    await widget.getByRole('button',{name:'Refresh Teach & Learn captures'}).click();
    await fallback.getByText('The fallback cannot act while Adapter only is effective.',{exact:false}).waitFor();
    assert.equal(await fallback.getByRole('button',{name:'Disable fallback'}).isEnabled(),true);
    await fallback.getByRole('button',{name:'Manage adapter policy'}).click();
    const policy = widget.getByRole('group',{name:'Adapter policy',exact:true});
    await policy.getByText('Effective for Reel Zappy: Adapter only.',{exact:true}).waitFor();
    assert.equal(await policy.getByLabel('Site adapter policy',{exact:true}).inputValue(),'adapter_with_teach');
    await policy.getByLabel('Policy site',{exact:true}).selectOption('testmanual');
    await policy.getByText('Manual review only · No verified automatic action.',{exact:true}).waitFor();
    await policy.getByLabel('Policy site',{exact:true}).selectOption('reelzappy');

    await policy.getByLabel('Global adapter policy',{exact:true}).selectOption('adapter_with_teach');
    await policy.getByRole('button',{name:'Save global adapter policy'}).click();
    assert.equal(writes.some(row=>row.action==='set_adapter_policy'),false);
    await policy.getByText(/does not approve a Collect click/).waitFor();
    await policy.getByRole('button',{name:'Confirm adapter policy change'}).click();
    await policy.getByText('Effective for Reel Zappy: Adapter + approved Teach actions.',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_adapter_policy',scope:'global',mode:'adapter_with_teach'});
    assert.equal(writes.filter(row=>row.action==='set_claim_fallback').length,2);

    await policy.getByLabel('Site adapter policy',{exact:true}).selectOption('adapter_only');
    await policy.getByRole('button',{name:'Save site adapter policy'}).click();
    await policy.getByText('Effective for Reel Zappy: Adapter only.',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_adapter_policy',scope:'site',site:'reelzappy',mode:'adapter_only'});
    await policy.getByLabel('Site adapter policy',{exact:true}).selectOption('inherit');
    await policy.getByRole('button',{name:'Save site adapter policy'}).click();
    assert.equal(writes.at(-1).mode,'adapter_only');
    await policy.getByRole('button',{name:'Confirm adapter policy change'}).click();
    await policy.getByText('Effective for Reel Zappy: Adapter + approved Teach actions.',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_adapter_policy',scope:'site',site:'reelzappy',mode:'inherit'});

    await policy.getByLabel('Global adapter policy',{exact:true}).selectOption('adapter_only');
    await policy.getByRole('button',{name:'Save global adapter policy'}).click();
    await policy.getByText(/This is a master veto/).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_adapter_policy',scope:'global',mode:'adapter_only'});
    await policy.getByLabel('Site adapter policy',{exact:true}).selectOption('adapter_with_teach');
    await policy.getByRole('button',{name:'Save site adapter policy'}).click();
    await policy.getByText(/This saves the site preference only/).waitFor();
    await policy.getByRole('button',{name:'Confirm adapter policy change'}).click();
    await policy.getByText('Effective for Reel Zappy: Adapter only.',{exact:true}).waitFor();
    assert.deepEqual(writes.at(-1),{action:'set_adapter_policy',scope:'site',site:'reelzappy',mode:'adapter_with_teach'});

    const pinnedModal = withReason('Verified but not decided.');
    await review(widget);
    await pinnedModal.getByRole('button',{name:'Choose popup action'}).click();
    assert.equal(await pinnedModal.getByRole('button',{name:'Close once',exact:true}).isEnabled(),false);
    assert.equal(await pinnedModal.getByRole('button',{name:'Always close exact match',exact:true}).isEnabled(),false);
    assert.equal(await pinnedModal.getByRole('button',{name:'Leave for review',exact:true}).isEnabled(),true);

    await widget.getByRole('button',{name:'Capture evidence',exact:true}).click();
    await widget.getByLabel('Capture',{exact:true}).selectOption('observed-1');
    await expand(widget,'Popup action');
    assert.equal(await widget.getByRole('checkbox',{name:'Find and close this popup next run'}).isEnabled(),false);
    await widget.getByLabel('Element to flag',{exact:true}).selectOption('wallet');
    await widget.getByLabel('Action or context',{exact:true}).selectOption('wallet');
    await widget.getByLabel('Flag note',{exact:true}).fill('Passive note while using the adapter alone.');
    await widget.getByRole('button',{name:'Save flag',exact:true}).click();
    await widget.getByText('Passive note while using the adapter alone.',{exact:true}).waitFor();
    assert.equal(writes.at(-1).action,'save_annotation');
    assert.equal(writes.at(-1).element_id,'wallet');
    assert.equal(writes.at(-1).intent,'wallet');
    assert.equal(Object.hasOwn(writes.at(-1),'future_action'),false);
  } finally {
    await browser?.close();
    await new Promise(resolve => server.close(resolve));
  }
});

test('Read-only observer extracts scoped controls from rendered DOM and stops at payment or access screens', {skip: !chromium}, async t => {
  try { await fs.access(chromiumExecutable); } catch (_) { return t.skip('Chromium is not available'); }
  const {execFileSync} = require('node:child_process');
  const injected = execFileSync('python3', ['-c','from teach_capture import READ_VISIBLE; print(READ_VISIBLE)'], {
    cwd:path.resolve(__dirname,'..'), encoding:'utf8',
  });
  const browser = await chromium.launch({executablePath:chromiumExecutable, headless:true,args:['--no-sandbox']});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:950}});
    let fixture = `<!doctype html><style>article,dialog{padding:1rem}dialog{position:relative;margin:1rem}</style>
      <article><h2>Progressive Daily Bonus</h2><button>Collect</button></article>
      <article><h2>Weekly Reward</h2><button>Collect</button></article>
      <dialog open><h2>Spring Promotion</h2><button aria-label="Close">×</button></dialog>
      <article hidden><h2>Daily Bonus</h2><button>Collect</button></article>
      <footer><button>Buy coins</button><span class="sc-wallet">50 SC</span></footer>`;
    const route = 'https://reelzappy.com/lobby';
    await page.route('**/*',r => r.request().url() === route
      ? r.fulfill({contentType:'text/html',body:fixture})
      : r.abort());
    await page.goto(route);
    const capture = async () => page.evaluate(([script,url]) => new Function(script)(url), [injected,route]);
    let out = await capture();
    assert.equal(out.blocked,false);
    const buttons = out.elements.filter(e=>e.role==='button' && e.label==='Collect');
    assert.deepEqual(buttons.map(e=>e.scope), ['Progressive Daily Bonus','Weekly Reward']);
    assert.ok(buttons.every(e=>e.enabled));
    assert.ok(buttons.every(({bounds:[l,t,r,b]})=>l<r && t<b && l>=0 && b<=10000));
    assert.ok(out.elements.find(e=>e.label==='Close' && e.scope==='Spring Promotion'));
    assert.ok(out.elements.find(e=>e.label==='Paid action' && e.unsafe && !e.enabled));
    assert.ok(out.elements.find(e=>e.label==='Sweeps wallet' && !e.unsafe));
    fixture += '<dialog open><h2>Checkout</h2><p>Payment details</p></dialog>';
    await page.reload();
    out = await capture();
    assert.deepEqual(out,{blocked:true,review_code:'paid',elements:[]});
    fixture = '<h1>Verify your account</h1><input type="password" value="ignore-me">';
    await page.reload();
    assert.deepEqual(await capture(),{blocked:true,review_code:'protected',elements:[]});
    fixture = '<dialog open><h2>Free Daily Wheel</h2><button>Spin</button></dialog>';
    await page.reload();
    assert.deepEqual(await capture(),{blocked:true,review_code:'manual_play',elements:[]});
  } finally { await browser.close(); }
});
