'use strict';

(() => {
  const tile = document.querySelector('[data-widget="teach-mode"]');
  if (!tile) return;
  const $ = id => tile.querySelector('#teach-' + id);
  const panel = $('contents');
  const roles = {
    reward: 'Daily reward card',
    claim: 'Collect / Claim button',
    dismiss: 'Harmless popup close button',
    keep: 'Useful popup or control: keep',
    success: 'Claim receipt / confirmation',
    locked: 'Locked / already claimed marker',
    wallet: 'SC wallet label',
  };
  const stateNames = {
    ready: 'Ready', unavailable: 'Unavailable / locked', locked: 'Locked', claimed: 'Claimed',
    success: 'Claim receipt visible', confirmed: 'Confirmed', unknown: 'Unclear', unverified: 'Unverified',
    ambiguous: 'Ambiguous', blocked: 'Access blocked', wrong_page: 'Wrong page',
    unmatched: 'Unmatched', dismiss: 'Harmless popup in the way', keep: 'Useful popup',
    needs_dismiss: 'Harmless popup in the way', needs_dismissal: 'Harmless popup in the way', not_ready: 'Not ready',
  };
  const stages = {popup:'Popup', before:'Before claim', after:'After claim', locked:'Locked', unknown:'Unclear', finish:'Adapter finish'};
  const ui = {data: {}, site: '', snapshot: '', element: '', role: '', view: 'review', reviewSite: '', reviewFilter: 'open', reviewLimit: 10, popupSite: '', popupFilter: 'all', popupLimit: 10,
    popupReview: '', confirmPopup: null, revokePopup: '', loaded: false, busy: false, confirmRepair: '', confirmRollback: false, confirmReset: false};

  const node = (tag, text = '', attrs = {}) => {
    const el = document.createElement(tag);
    el.textContent = text;
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    return el;
  };
  const rows = value => Array.isArray(value) ? value.filter(row => row && typeof row === 'object') : [];
  const text = value => typeof value === 'string' ? value : '';
  const caption = state => stateNames[state] || text(state) || 'Not evaluated';
  const notice = (message, error = false) => {
    $('status').textContent = message;
    $('status').dataset.error = String(error);
  };
  const note = t => node('p', t, {class: 'teach-note'});
  const card = () => node('div', '', {class:'teach-card'});
  const actionGroup = () => node('div', '', {class:'teach-actions'});
  const button = (label, onClick, disabled = false, id) => {
    const el = node('button', label, {type:'button', class:'layout-button', ...(id ? {id:'teach-' + id} : {})});
    el.disabled = ui.busy || disabled;
    el.addEventListener('click', onClick);
    return el;
  };
  const selectRows = (select, options, value, prompt) => {
    select.replaceChildren();
    if (prompt) select.append(node('option', prompt, {value:''}));
    for (const [id, title] of options) select.append(node('option', title, {value:id}));
    select.value = value;
    if (select.selectedIndex < 0) select.selectedIndex = 0;
    select.disabled = ui.busy || !options.length;
  };
  const dateLabel = stamp => {
    if (!stamp) return '';
    const date = new Date(typeof stamp === 'number' && stamp < 1e12 ? stamp * 1000 : stamp);
    return Number.isFinite(date.getTime()) ? date.toLocaleString([], {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}) : '';
  };
  // An observation is external page data. Expose only the path/origin string, never a
  // clickable link, query string, fragment, or HTML from a captured page.
  function sanitizedURL(value) {
    try {
      const url = new URL(value);
      if (url.protocol === 'https:' && !url.username && !url.password) return url.origin + url.pathname;
    } catch (_) { /* no printable route */ }
    return '';
  }

  const siteRows = () => rows(ui.data.sites).filter(site => text(site.id));
  const profile = () => ui.data.profiles?.[ui.site];
  const capturesFor = site => rows(ui.data.observations?.[site]).filter(row => text(row.id));
  const captures = () => capturesFor(ui.site);
  const siteName = site => text(site?.label ?? site?.name) || text(site?.id);
  const selected = () => captures().find(row => row.id === ui.snapshot);
  const elements = () => rows(selected()?.elements).filter(el => text(el.id) && el.visible !== false && el.unsafe !== true);
  const adapterFinishOutcome = outcome => ['claimed','unavailable','unverified'].includes(outcome)
    ? caption(outcome) : 'No recognized outcome';
  const captureName = row => {
    const parts = [dateLabel(row.observed_at), stages[row.stage] || 'Page'];
    if (row.stage === 'finish') {
      parts.push('Adapter: ' + adapterFinishOutcome(row.legacy_outcome));
      if (text(row.owner_finish?.state)) parts.push('Your label: ' + caption(row.owner_finish.state));
    } else {
      if (row.blocked) parts.push('Blocked');
      const state = row.decision?.state || row.legacy_outcome;
      if (text(state)) parts.push(caption(state));
    }
    return parts.filter(Boolean).join(' · ');
  };
  const elementName = el => {
    const label = text(el.label) || '(unnamed)';
    const scope = text(el.scope);
    return [label, text(el.role), scope ? 'in ' + scope : '', el.enabled === false ? 'disabled' : ''].filter(Boolean).join(' · ');
  };
  const statusCard = (title, state, reason) => {
    const item = card();
    item.append(node('strong', title), node('p', caption(state)));
    if (text(reason)) item.append(note(reason));
    return item;
  };

  async function request(payload) {
    const response = await fetch('/api/teach', {
      credentials:'same-origin', cache:'no-store', referrerPolicy:'same-origin',
      headers: {'X-Dashboard-Request':'1', ...(payload ? {'Content-Type':'application/json'} : {})},
      ...(payload ? {method:'POST', body: JSON.stringify(payload)} : {}),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(text(result.error) || (response.status === 404
        ? 'Teach Mode is not available on this dashboard version.'
        : 'The dashboard could not finish that Teach Mode request.'));
    }
    return result;
  }
  async function submit(payload, fallback = '') {
    if (ui.busy) return;
    ui.busy = true;
    ui.loaded = true;
    const focus = document.activeElement?.id;
    tile.setAttribute('aria-busy', 'true');
    render();
    notice(payload ? 'Saving…' : 'Loading captures…');
    try {
      const result = await request(payload);
      ui.data = result.state || (Array.isArray(result.sites) ? result : await request());
      if (!payload) {
        ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false;
        clearPopupInteraction();
      }
      notice(text(result.message) || fallback || 'Captures refreshed.');
    } catch (error) {
      notice(error.message, true);
    } finally {
      ui.busy = false;
      tile.setAttribute('aria-busy', 'false');
      render();
      if (focus?.startsWith('teach-') && (document.activeElement === document.body || tile.contains(document.activeElement))) {
        document.getElementById(focus)?.focus({preventScroll:true});
      }
    }
  }
  const operation = (action, extra = {}) => ({action, site: ui.site, ...extra});
  const trainingBlocked = row => !row || row.blocked || !sanitizedURL(row.url);

  function rulesList(current) {
    if (!current?.rules) return null;
    const li = node('ul', '', {class:'teach-rule-list'});
    for (const [role, values] of Object.entries(current.rules)) {
      for (const item of rows(values)) {
        const scope = text(item.scope);
        li.append(node('li', (roles[role] || role) + ': ' + (text(item.label) || '(unnamed)') + (scope ? ' in ' + scope : '')));
      }
    }
    if (!li.childNodes.length) return null;
    const details = node('details');
    details.append(node('summary', 'Saved shadow rules (' + li.childNodes.length + ')'), li);
    return details;
  }

  const finishStates = [
    ['claimed','Claimed'],
    ['unavailable','Unavailable / already claimed'],
    ['unverified','Unverified / no reliable confirmation'],
    ['blocked','Blocked / needs manual handling'],
    ['wrong_page','Wrong page'],
  ];

  function renderFinish(row, editable = false) {
    if (row?.stage !== 'finish') return;
    const box = card();
    const heading = editable ? 'Adapter finish' : 'Finish comparison';
    box.append(node('strong',heading));
    const report = node('dl','',{class:'teach-finish-results'});
    const owner = row.owner_finish;
    for (const [label,value] of [
      ['Adapter reported',adapterFinishOutcome(row.legacy_outcome)],
      ['Shadow engine',text(row.decision?.state) ? caption(row.decision.state) : 'Not evaluated'],
      ['Your finish label',text(owner?.state) ? caption(owner.state) : 'Not added'],
      ['Your evidence',text(owner?.label)],
    ]) {
      if (value) report.append(node('dt',label),node('dd',value));
    }
    box.append(report);
    if (editable) {
      box.append(note('Record what you verified after this run. A click or balance change by itself does not prove a claim. This is an annotation, not a new rule, and won’t change the adapter report or take any site action. Use element labels and positive and negative replay examples to teach recognition.'));
      const form = node('div','',{class:'teach-form'});
      const stateLabel = node('label','Observed finish',{for:'teach-finish-state'});
      const state = node('select','',{id:'teach-finish-state','aria-label':'Observed finish'});
      selectRows(state,finishStates,text(owner?.state),'Choose the verified finish');
      stateLabel.append(state);
      const evidenceLabel = node('label','Finish evidence (optional)',{for:'teach-finish-element'});
      const evidence = node('select','',{id:'teach-finish-element','aria-label':'Finish evidence (optional)'});
      const options = row.blocked ? [] : elements().map(el => [el.id,elementName(el)]);
      selectRows(evidence,options,text(owner?.element_id),options.length ? 'No element selected' : 'No safe elements captured');
      evidenceLabel.append(evidence);
      form.append(stateLabel,evidenceLabel);
      const actions = actionGroup();
      const canSave = () => !!state.value && !ui.busy && !ui.data.storage_error;
      const save = button('Save finish label', () => {
        if (!canSave()) return;
        submit(operation('label_finish', {
          observation_id:row.id, state:state.value,
          ...(evidence.value ? {element_id:evidence.value} : {}),
        }), 'Finish label saved. No site action was taken.');
      }, !canSave(), 'save-finish');
      state.addEventListener('change', () => { save.disabled = !canSave(); });
      actions.append(save); box.append(form,actions);
    }
    panel.append(box);
  }

  function renderLabels(row) {
    renderFinish(row,true);
    if (trainingBlocked(row)) {
      const paidOrPlay = ['paid','manual_play','paid_or_play'].includes(row?.review_code);
      panel.append(note(paidOrPlay
        ? 'Purchase or play surface detected. This capture cannot teach any controls or authorize a site action.'
        : row?.blocked ? 'Access was blocked. This capture cannot be used to teach clicks or page rules.'
        : 'Select a capture to teach the reward page and its elements.'));
      return;
    }
    const registered = sanitizedURL(profile()?.url);
    const candidate = sanitizedURL(row.url);
    const page = card();
    page.append(node('strong', '1. Confirm the reward page'));
    page.append(note(registered === candidate
      ? 'This path matches the trained page. Continue with the element labels.'
      : registered
        ? 'This is a different path from the saved reward page. This profile cannot train controls here.'
        : 'Choose a capture that shows the correct daily reward page, not the lobby, login, or purchase page.'));
    const exact = registered === candidate;
    if (registered && !exact) {
      page.append(node('p', 'Trained page: ' + registered));
      const resetActions = actionGroup();
      if (ui.confirmReset) {
        page.append(note('Reset only if the site moved to a new reward page. This clears the current shadow rules, replay examples, and repair history for this site. Captures and existing claims stay unchanged.'));
        resetActions.append(button('Reset shadow profile', () => {
          ui.confirmReset = false;
          submit(operation('reset_profile', {confirm:true}), 'Shadow profile reset. Verify the correct capture, then train its page.');
        }, false, 'confirm-reset'),button('Cancel', () => {
          ui.confirmReset = false; render(); $('offer-reset')?.focus();
        }));
      } else {
        resetActions.append(button('Review route reset', () => {
          ui.confirmReset = true; render(); $('confirm-reset')?.focus();
        }, false, 'offer-reset'));
      }
      page.append(resetActions);
    }
    if (!registered || exact) page.append(button(exact ? 'Page trained' : 'Train this page', () => submit(operation('train_page', {observation_id: row.id}), 'Reward page saved for shadow testing.'), exact, 'train-page'));
    panel.append(page);

    const box = card();
    box.append(node('strong', '2. Label what the bot should recognize'));
    box.append(note('Start with the daily reward card and its Collect or Claim button. Label a useful popup as Keep; only label a known harmless popup’s close button as Dismiss.'));
    const options = elements().map((el, index, all) => [
      el.id,
      elementName(el) + (all.some((other, i) => i !== index && elementName(other) === elementName(el)) ? ' · candidate ' + (index + 1) : ''),
    ]);
    const form = node('div', '', {class:'teach-form'});
    const elementLabel = node('label', 'Captured element', {for:'teach-element'});
    const element = node('select', '', {id:'teach-element'});
    selectRows(element, options, ui.element, 'Choose an element');
    elementLabel.append(element);
    const roleLabel = node('label', 'Teach as', {for:'teach-role'});
    const role = node('select', '', {id:'teach-role'});
    selectRows(role, Object.entries(roles), ui.role, 'Choose a label');
    roleLabel.append(role);
    form.append(elementLabel, roleLabel);
    const actions = actionGroup();
    const save = button('Save label', () => submit(operation('label', {
      observation_id:row.id, element_id:ui.element, role:ui.role,
    }), 'Label saved for shadow testing.'), !ui.element || !ui.role || !exact, 'save-label');
    const update = () => { save.disabled = ui.busy || !ui.element || !ui.role || !exact; };
    element.addEventListener('change', () => { ui.element = element.value; update(); });
    role.addEventListener('change', () => { ui.role = role.value; update(); });
    actions.append(save);
    box.append(form, actions);
    if (!options.length) box.append(note('No labelable controls were visible in this capture.'));
    if (!registered) box.append(note('Train the reward page first. Then label elements on captures of that same page.'));
    else if (!exact) box.append(note('You can still save this as a wrong-page replay example.'));
    const rules = rulesList(profile());
    if (rules) box.append(rules);
    panel.append(box);
  }

  function renderReplay(row) {
    panel.append(note('Compare what the shared engine saw with the existing integration’s outcome. Replay reads saved training examples; it does not navigate, click, or retry a live claim.'));
    renderFinish(row);
    if (row?.decision || row?.worker_status || row?.legacy_outcome) {
      const assessment = statusCard('Shadow assessment at capture', row.decision?.state || row.worker_status, row.decision?.reason || row.worker_reason);
      const proposed = elements().find(el => el.id === row.decision?.claim_id);
      if (proposed) assessment.append(node('p', 'Would select: ' + elementName(proposed)));
      panel.append(assessment);
      if (row.stage !== 'finish' && row.legacy_outcome) panel.append(statusCard('Existing integration', row.legacy_outcome, ''));
    }
    if (row?.preview) {
      const fresh = statusCard('Most recent preview', row.preview.state, row.preview.reason);
      const target = elements().find(el => el.id === row.preview.claim_id);
      if (target) fresh.append(node('p', 'Would select: ' + elementName(target)));
      panel.append(fresh);
    }
    if (row && profile()?.rules?.claim?.length) {
      panel.append(button('Check this capture now',
        () => submit(operation('preview', {observation_id:row.id}), 'Read-only preview finished.'),
        false, 'preview'));
    }
    const replay = ui.data.reports?.[ui.site];
    if (replay) {
      const box = card();
      const cases = rows(replay.cases);
      const passing = cases.filter(result => result.passed === true).length;
      box.append(node('strong', 'Last replay'));
      box.append(node('p', passing + ' of ' + cases.length + ' examples passed'));
      const list = node('ol', '', {class:'teach-rule-list'});
      for (const result of cases) {
        const want = caption(result.expected?.state);
        const actual = caption(result.actual?.state);
        const kind = result.passed ? 'Pass' : 'Review';
        const mismatches = [];
        if (!result.passed) {
          for (const [key, title] of [['claim_id','Collect'],['dismiss_ids','Dismiss'],['wallet_ids','Wallet']]) {
            if (!Object.hasOwn(result.expected || {}, key)) continue;
            const wanted = [result.expected[key]].flat().filter(Boolean).join(', ') || 'none';
            const seen = [result.actual?.[key]].flat().filter(Boolean).join(', ') || 'none';
            if (wanted !== seen) mismatches.push(title + ': expected ' + wanted + ', saw ' + seen);
          }
        }
        const reasons = [...mismatches, ...(!result.passed && text(result.actual?.reason) ? [result.actual.reason] : [])];
        list.append(node('li', kind + ': expected ' + want + ' · saw ' + actual + (reasons.length ? ' · ' + reasons.join(' · ') : '')));
      }
      box.append(list);
      panel.append(box);
    }
    const count = ui.data.fixture_counts?.[ui.site];
    if (Number.isInteger(count)) panel.append(note(count + (count === 1 ? ' saved replay example.' : ' saved replay examples.')));
    panel.append(button('Run replay', () => submit(operation('replay'), 'Replay finished.'), !ui.site || !profile() || !count, 'replay'));
    // Explicitly accept a snapshot as a test using the expected output fields,
    // never by blindly copying the engine's prediction.
    if (!row || !profile()) return;
    const details = node('details');
    details.append(node('summary', 'Save a verified replay example'));
    details.append(note('Use a capture you checked yourself. A “ready” example requires the exact Collect button to be identified.'));
    const form = node('div', '', {class:'teach-form'});
    const expectedLabel = node('label', 'Expected state', {for:'teach-expected'});
    const expected = node('select', '', {id:'teach-expected'});
    const feedbackStates = [
      ['ready', 'Claim button available'],
      ['unavailable', 'Daily reward locked / already claimed'],
      ...(row.has_previous === true ? [['claimed', 'New claim confirmation visible']] : []),
      ['needs_dismissal', 'Known harmless popup is blocking'],
      ['unknown', 'Unclear: do not click'],
      ['wrong_page', 'Wrong page: do not click'],
      ['blocked', 'Access blocked: do not click'],
    ];
    selectRows(expected, feedbackStates, '', 'Choose the verified state');
    expectedLabel.append(expected);
    const claimLabel = node('label', '', {for:'teach-expected-claim'});
    const targetLabel = node('span', 'Expected Collect button');
    const claim = node('select', '', {id:'teach-expected-claim'});
    selectRows(claim, elements().map(el => [el.id, elementName(el)]), '', 'Choose the verified button');
    claimLabel.append(targetLabel, claim);
    const walletLabel = node('label', 'Expected SC wallet (optional)', {for:'teach-expected-wallet'});
    const wallet = node('select', '', {id:'teach-expected-wallet', 'aria-label':'Expected SC wallet (optional)'});
    const noWallet = '!none';
    selectRows(wallet, [[noWallet, 'No wallet should be selected'], ...elements().map(el => [el.id, elementName(el)])], '', 'Do not test wallet recognition');
    walletLabel.append(wallet);
    form.append(expectedLabel, claimLabel, walletLabel);
    const actions = actionGroup();
    const save = button('Save replay example', () => {
      const needsTarget = expected.value === 'ready' || expected.value === 'needs_dismissal';
      if (!expected.value || (needsTarget && !claim.value)) return;
      const chosen = {state:expected.value,
        ...(expected.value === 'ready' ? {claim_id:claim.value} : {}),
        ...(expected.value === 'needs_dismissal' ? {dismiss_ids:[claim.value]} : {}),
        ...(wallet.value ? {wallet_ids: wallet.value === noWallet ? [] : [wallet.value]} : {}),
      };
      submit(operation('fixture', {observation_id:row.id, expected:chosen}), 'Verified replay example saved.');
    }, true, 'save-example');
    const syncFixture = () => {
      const dismiss = expected.value === 'needs_dismissal';
      claimLabel.hidden = expected.value !== 'ready' && !dismiss;
      targetLabel.textContent = dismiss ? 'Expected close button' : 'Expected Collect button';
      save.disabled = ui.busy || !expected.value || (!claimLabel.hidden && !claim.value);
    };
    expected.addEventListener('change', syncFixture);
    claim.addEventListener('change', syncFixture);
    syncFixture();
    actions.append(save);
    details.append(form, actions);
    panel.append(details);
  }

  const captureModes = {
    full: 'Page captures + outcome reviews', dom: 'Page captures + outcome reviews',
    enhanced: 'Page captures + outcome reviews', 'dom+outcome':'Page captures + outcome reviews',
    outcome: 'Outcome review only', 'outcome-only':'Outcome review only',
    'outcome_only':'Outcome review only', passive:'Passive observation available', manual: 'Manual review only', manual_only: 'Manual review only',
    unavailable:'No verified capture source', unsupported: 'Not connected',
  };
  const reviewKinds = {
    'unknown': 'Unclear result', 'ambiguous': 'Ambiguous controls',
    'wrong_page': 'Unexpected page', 'blocked': 'Access blocked', 'unverified': 'Claim unverified',
    'mismatch': 'Shadow and existing results differ', 'result_difference': 'Shadow and existing results differ', 'worker': 'Shadow worker issue',
    'untrained': 'Training needed', 'outcome': 'Existing integration result',
    'needs_dismissal': 'Popup needs review', 'drift': 'Layout changed',
    'new_popup': 'Popup needs review', 'preview': 'Check this capture',
    'paid_or_play':'Purchase or play detected', 'protected':'Protected page — no action',
    'action_candidate':'Action candidate needs review', 'repair':'Shadow repair suggestion',
    'no_capture':'No page capture available', 'popup_candidate':'Verified popup needs your decision',
    'popup_action':'Popup decision result',
  };
  const displayKey = value => text(value).replace(/[_-]+/g,' ').replace(/^./, c => c.toUpperCase());
  const reviewKind = kind => reviewKinds[kind] || displayKey(kind) || 'Needs review';

  const popupChoices = {
    close_once: {label:'Close once', guidance:'On the next existing run that sees this exact popup, Teach Mode may use its verified close button once. It does not start a run.'},
    close_always: {label:'Always close exact match', guidance:'On future existing runs, Teach Mode may use this verified close button when the site, page, popup title and close label still match. Changed or ambiguous popups are held for review.'},
    keep: {label:'Keep this popup', guidance:'Teach Mode will leave this exact popup alone.'},
    review: {label:'Leave for review', guidance:'Teach Mode will not close this popup. Leave it in the Review queue.'},
  };
  const popupStatus = {
    active:'Active', reserved:'Matching run in progress', closed:'Closed once',
    held:'Held for review', revoked:'Cancelled',
  };
  const popupResults = {
    closed:'Exact popup closed', unverified:'Closure could not be verified',
    not_sent:'No dismissal was sent', stale:'Popup no longer matched the saved decision',
  };
  const popupKinds = {promo:'Promotional offer', paid_wheel_offer:'Paid wheel offer (close only)'};
  const popupActive = new Set(['active','reserved']);
  const popupFinal = new Set(['closed','held','revoked']);
  const popupEditable = new Set(['active','held']);
  const validPopup = popup => !!(popup && sanitizedURL(popup.url) && text(popup.title).trim()
    && text(popup.close_label).trim() && Object.hasOwn(popupKinds,popup.kind));
  function clearPopupInteraction() {
    ui.popupReview = ''; ui.confirmPopup = null; ui.revokePopup = '';
  }
  function popupDetails(popup) {
    const details = node('dl','',{class:'teach-popup-details'});
    for (const [key,value] of [
      ['Popup',text(popup.title)], ['Type',popupKinds[popup.kind]], ['Page',sanitizedURL(popup.url)], ['Close button',text(popup.close_label)],
    ]) {
      if (value) details.append(node('dt',key),node('dd',value));
    }
    return details;
  }
  function popupFlagControls(review) {
    // Historical results and all unverified flags remain review-only, even if
    // another field from the server happens to describe a popup.
    if (review.kind !== 'popup_candidate' || !validPopup(review.popup)) return null;
    const section = node('div','',{class:'teach-popup-choice'});
    section.append(popupDetails(review.popup));
    const choose = actionGroup();
    if (ui.popupReview !== review.id) {
      choose.append(button('Choose popup action', () => {
        clearPopupInteraction();
        ui.popupReview = review.id;
        render();
        $('popup-choice-close_once')?.focus({preventScroll:true});
      }));
    } else if (ui.confirmPopup?.reviewId === review.id) {
      const {decision} = ui.confirmPopup;
      const choice = popupChoices[decision];
      section.append(note(choice.guidance + ' Capture must be enabled. This permits only the close button, never buying, spinning, playing, or bypassing a protected screen.'));
      choose.append(button('Confirm: ' + choice.label, async () => {
        clearPopupInteraction();
        await submit({action:'judge_popup',site:review.site,review_id:review.id,decision}, 'Popup decision saved.');
        if (document.activeElement === document.body) $('review-status')?.focus({preventScroll:true});
      }, false, 'popup-confirm'));
      choose.append(button('Back', () => {
        ui.confirmPopup = null;
        render();
        $('popup-choice-' + decision)?.focus({preventScroll:true});
      }));
    } else {
      section.append(note('This choice is separate from your existing adapter’s rules. Nothing is clicked now.'));
      for (const [decision, choice] of Object.entries(popupChoices)) {
        const option = button(choice.label, async () => {
          if (decision === 'close_once' || decision === 'close_always') {
            ui.confirmPopup = {reviewId:review.id,decision};
            render();
            $('popup-confirm')?.focus({preventScroll:true});
            return;
          }
          clearPopupInteraction();
          await submit({action:'judge_popup',site:review.site,review_id:review.id,decision}, choice.guidance);
          if (document.activeElement === document.body) $('review-status')?.focus({preventScroll:true});
        }, false, 'popup-choice-' + decision);
        option.title = choice.guidance;
        choose.append(option);
      }
      choose.append(button('Cancel', () => {clearPopupInteraction(); render(); $('review-status')?.focus({preventScroll:true});}));
    }
    section.append(choose);
    return section;
  }

  function renderPopupDecisions(sites) {
    panel.append(note('Popup decisions are separate from training and the existing adapter. A close rule applies only to its exact verified popup during an existing run. Capture must be enabled. It never authorizes buying, spinning or playing, or bypassing an access or verification screen.'));
    const rules = rows(ui.data.popup_decisions).filter(row => text(row.id)
      && Object.hasOwn(popupChoices,row.decision) && sites.some(site => site.id === row.site));
    if (!sites.some(site => site.id === ui.popupSite)) ui.popupSite = '';
    const filter = node('div','',{class:'teach-selects'});
    const siteLabel = node('label','Popup decision site',{for:'teach-popup-site'});
    const site = node('select','',{id:'teach-popup-site','aria-label':'Popup decision site'});
    selectRows(site, [['','All sites'], ...sites.map(item => [item.id,siteName(item)])],ui.popupSite);
    site.addEventListener('change', () => {
      ui.popupSite = site.value; ui.popupLimit = 10; clearPopupInteraction(); render(); $('popup-site')?.focus({preventScroll:true});
    });
    siteLabel.append(site);
    const statusLabel = node('label','Popup decision status',{for:'teach-popup-status'});
    const status = node('select','',{id:'teach-popup-status','aria-label':'Popup decision status'});
    selectRows(status, [['all','All decisions'],['active','Active decisions'],['history','Finished, held or cancelled']],ui.popupFilter);
    status.addEventListener('change', () => {
      ui.popupFilter = status.value; ui.popupLimit = 10; clearPopupInteraction(); render(); $('popup-status')?.focus({preventScroll:true});
    });
    statusLabel.append(status); filter.append(siteLabel,statusLabel); panel.append(filter);
    const visible = rules.filter(row => (!ui.popupSite || ui.popupSite === row.site)
      && (ui.popupFilter === 'all' || (ui.popupFilter === 'active' ? popupActive.has(row.status) : popupFinal.has(row.status))));
    if (!visible.length) {
      panel.append(note(rules.length ? 'No popup decisions match this site and status.' : 'No popup decisions saved. Choose an action on a verified popup in the Review queue.'));
      return;
    }
    const list = node('ul','',{class:'teach-review-list','aria-label':'Saved popup decisions'});
    for (const rule of visible.slice(0,ui.popupLimit)) {
      const site = sites.find(item => item.id === rule.site);
      const item = node('li','',{class:'teach-card'});
      const heading = node('div','',{class:'teach-review-heading'});
      const updated = dateLabel(rule.updated_at);
      heading.append(node('strong',popupChoices[rule.decision].label),node('span',siteName(site) + (updated ? ' · ' + updated : '')));
      item.append(heading);
      if (validPopup(rule.popup)) item.append(popupDetails(rule.popup));
      item.append(node('p','Status: ' + (popupStatus[rule.status] || displayKey(rule.status) || 'Unknown')));
      const result = text(rule.last_result) || text(rule.last_result?.message) || text(rule.last_result?.status);
      if (result) item.append(note('Last result: ' + (popupResults[result] || result)));
      if (rule.status === 'held') item.append(note('This rule won’t run again without a fresh verified popup and a new decision.'));
      if (rule.status === 'reserved') item.append(note('A close is already in progress. Refresh to see the result before changing this decision.'));
      if (popupEditable.has(rule.status)) {
        const actions = actionGroup();
        if (ui.revokePopup === rule.id) {
          item.append(note('Cancel this saved decision? It will no longer apply to future runs. Any earlier dismissal is unchanged.'));
          actions.append(button('Confirm cancellation', async () => {
            clearPopupInteraction();
            await submit({action:'revoke_popup',site:rule.site,decision_id:rule.id}, 'Popup decision cancelled.');
            if (document.activeElement === document.body) $('popup-status')?.focus({preventScroll:true});
          }, false, 'popup-revoke-confirm'));
          actions.append(button('Back', () => {
            ui.revokePopup = ''; render(); $('popup-status')?.focus({preventScroll:true});
          }));
        } else {
          actions.append(button('Cancel decision', () => {
            clearPopupInteraction();
            ui.revokePopup = rule.id; render(); $('popup-revoke-confirm')?.focus({preventScroll:true});
          }));
        }
        item.append(actions);
      }
      list.append(item);
    }
    panel.append(list);
    if (visible.length > ui.popupLimit) {
      const limit = Math.min(visible.length,ui.popupLimit + 10);
      panel.append(button('Show ' + limit + ' of ' + visible.length, () => {
        ui.popupLimit = limit; render(); $('popup-more')?.focus({preventScroll:true});
      }, false, 'popup-more'));
    }
  }

  function renderCoverage(sites) {
    if (!sites.length) return;
    const covered = sites.filter(site => !!text(site.capture_mode) && !['manual','manual_only','unavailable','unsupported'].includes(site.capture_mode)).length;
    const details = node('details','',{class:'teach-coverage'});
    details.append(node('summary', 'Site coverage (' + covered + ' of ' + sites.length + ' with passive observation)'));
    details.append(note('Page captures support element labels. If a site has only an outcome or is manual-only, the queue can still list its review flags without page controls.'));
    const list = node('ul', '', {class:'teach-coverage-list'});
    for (const site of sites) {
      const item = node('li');
      const mode = captureModes[site.capture_mode] || displayKey(site.capture_mode) || 'Coverage not reported';
      item.append(node('strong',siteName(site)),node('span',mode));
      if (text(site.note)) item.append(note(site.note));
      list.append(item);
    }
    details.append(list);
    panel.append(details);
  }

  function renderReviews(sites) {
    panel.append(note('Unclear or unexpected results are flagged here. Acknowledging a flag marks it reviewed; it does not approve a rule, retry a claim, or authorize a click.'));
    const records = rows(ui.data.review).filter(row => text(row.id) && text(row.site) && sites.some(site => site.id === row.site));
    const openCount = records.filter(row => !row.acknowledged).length;
    const count = Number.isSafeInteger(ui.data.review_count) && ui.data.review_count >= 0
      ? ui.data.review_count : openCount;
    panel.append(node('p', count + ' need review', {class:'teach-review-count'}));

    if (!sites.some(site => site.id === ui.reviewSite)) ui.reviewSite = '';
    const filter = node('div','',{class:'teach-selects teach-review-filters'});
    const siteLabel = node('label','Review site',{for:'teach-review-site'});
    const site = node('select','',{id:'teach-review-site','aria-label':'Review site'});
    selectRows(site, [['','All sites'], ...sites.map(item => [item.id,siteName(item)])], ui.reviewSite);
    site.addEventListener('change', () => {
      ui.reviewSite = site.value; ui.reviewLimit = 10; clearPopupInteraction(); render(); $('review-site')?.focus({preventScroll:true});
    });
    siteLabel.append(site);
    const stateLabel = node('label','Review status',{for:'teach-review-status'});
    const state = node('select','',{id:'teach-review-status','aria-label':'Review status'});
    selectRows(state, [['open','Needs review'],['acknowledged','Acknowledged'],['all','All flags']],ui.reviewFilter);
    state.addEventListener('change', () => {
      ui.reviewFilter = state.value; ui.reviewLimit = 10; clearPopupInteraction(); render(); $('review-status')?.focus({preventScroll:true});
    });
    stateLabel.append(state);
    filter.append(siteLabel,stateLabel);
    panel.append(filter);

    const visible = records.filter(row => (!ui.reviewSite || ui.reviewSite === row.site)
      && (ui.reviewFilter === 'all' || (ui.reviewFilter === 'open') === !row.acknowledged));
    if (!visible.length) {
      if (!ui.busy) panel.append(note(ui.reviewFilter === 'acknowledged'
        ? 'No acknowledged flags for this selection.'
        : ui.reviewSite ? 'No flags match this site and status.' : 'No flags need review yet.'));
    } else {
      const list = node('ul','',{class:'teach-review-list','aria-label':'Review flags'});
      for (const review of visible.slice(0, ui.reviewLimit)) {
        const site = sites.find(item => item.id === review.site);
        const capture = capturesFor(review.site).find(item => item.id === review.observation_id);
        const item = node('li','',{class:'teach-card'});
        const stamp = dateLabel(review.last_seen || review.created_at);
        const title = node('div','',{class:'teach-review-heading'});
        title.append(node('strong', reviewKind(review.kind)),node('span', siteName(site) + (stamp ? ' · ' + stamp : '')));
        item.append(title, node('p',text(review.reason) || 'The existing run did not provide a review detail.'));
        const decision = text(review.state) || text(capture?.decision?.state);
        if (decision) item.append(note('Decision: ' + caption(decision)));
        if (capture?.stage === 'finish') {
          item.append(note('Adapter finish: ' + adapterFinishOutcome(capture.legacy_outcome)));
          if (text(capture.owner_finish?.state)) item.append(note('Your finish label: ' + caption(capture.owner_finish.state)));
        }
        if (Number.isSafeInteger(review.count) && review.count > 1) item.append(note('Seen ' + review.count + ' times.'));
        if (review.acknowledged) item.append(note('Acknowledged'));
        const actions = actionGroup();
        if (capture) {
          actions.append(button('Open capture', () => {
            ui.site = review.site; ui.snapshot = capture.id; ui.element = ''; ui.role = '';
            ui.view = 'label'; ui.confirmReset = false; render(); $('capture')?.focus({preventScroll:true});
          }));
        } else {
          item.append(note(review.observation_id ? 'Capture is no longer stored.' : 'This flag has an outcome but no page capture.'));
        }
        if (review.suggestion_id && rows(ui.data.suggestions?.[review.site]).some(repair => repair.id === review.suggestion_id)) {
          actions.append(button('Open shadow repair', () => {
            ui.site = review.site; ui.snapshot = capture?.id || ''; ui.element = ''; ui.role = '';
            ui.view = 'repair'; ui.confirmRepair = ''; render();
            tile.querySelector('[data-teach-view="repair"]')?.focus({preventScroll:true});
          }));
        }
        if (!review.acknowledged) {
          actions.append(button('Acknowledge', async () => {
            await submit({action:'ack_review',site:review.site,review_id:review.id}, 'Flag acknowledged. No click was authorized.');
            if (document.activeElement === document.body) $('review-status')?.focus({preventScroll:true});
          }));
        }
        if (actions.childNodes.length) item.append(actions);
        const popup = popupFlagControls(review);
        if (popup) item.append(popup);
        list.append(item);
      }
      panel.append(list);
      if (visible.length > ui.reviewLimit) {
        const limit = Math.min(visible.length,ui.reviewLimit + 10);
        panel.append(button('Show ' + limit + ' of ' + visible.length, () => {
          ui.reviewLimit = limit; render(); $('review-more')?.focus({preventScroll:true});
        }, false, 'review-more'));
      }
    }
    renderCoverage(sites);
  }

  function renderRepairs() {
    panel.append(note('A new alias is a proposed change to shadow recognition, not a live update. Review the affected rule and its regression checks before approving it.'));
    const choices = rows(ui.data.suggestions?.[ui.site] ?? ui.data.repairs?.[ui.site]);
    if (!choices.length) {
      panel.append(note('No repair suggestions yet. Teach a verified replacement label and replay your examples.'));
    }
    for (const repair of choices) {
      const item = card();
      const id = text(repair.id ?? repair.suggestion_id);
      const alias = repair.alias || repair.rule || {};
      const role = text(repair.kind ?? repair.role ?? alias.role);
      const label = text(alias.label ?? repair.label);
      item.append(node('strong', text(repair.title) || (roles[role] || role || 'Recognition alias')));
      if (label) item.append(node('p', label + (text(alias.scope) ? ' in ' + alias.scope : '')));
      if (text(repair.reason)) item.append(note(repair.reason));
      const regression = repair.replay || repair.regression;
      if (Number.isInteger(repair.cases_passed)) item.append(note(repair.cases_passed + (repair.cases_passed === 1 ? ' replay example passed.' : ' replay examples passed.')));
      else if (typeof regression?.ok === 'boolean') item.append(note(regression.ok ? 'Regression replay passed.' : 'Regression replay did not pass.'));
      const eligible = repair.approvable !== false && repair.status !== 'approved' && repair.status !== 'rejected' && regression?.ok !== false;
      if (id && eligible) {
        const actions = actionGroup();
        if (ui.confirmRepair === id) {
          item.append(note('Approve this alias for shadow recognition only? Existing claim paths will not change.'));
          actions.append(button('Approve shadow alias', () => {
            ui.confirmRepair = '';
            submit(operation('approve', {suggestion_id:id}), 'Shadow repair approved.');
          }),button('Cancel', () => { ui.confirmRepair = ''; render(); }));
        } else {
          actions.append(button('Review approval', () => {
            ui.confirmRepair = id;
            render();
            [...panel.querySelectorAll('button')].find(el => el.textContent === 'Approve shadow alias')?.focus();
          }));
        }
        item.append(actions);
      } else if (text(repair.status)) {
        item.append(note('Status: ' + repair.status));
      }
      panel.append(item);
    }
    if (ui.data.rollback_available?.[ui.site]) {
      const controls = actionGroup();
      if (ui.confirmRollback) {
        panel.append(note('Restore the previous shadow profile? Existing claims will not change.'));
        controls.append(button('Restore previous profile', () => {
          ui.confirmRollback = false;
          submit(operation('rollback'), 'Previous shadow profile restored.');
        }), button('Cancel', () => { ui.confirmRollback = false; render(); }));
      } else {
        controls.append(button('Roll back last repair', () => {
          ui.confirmRollback = true;
          ui.confirmRepair = '';
          render();
          [...panel.querySelectorAll('button')].find(el => el.textContent === 'Restore previous profile')?.focus();
        }));
      }
      panel.append(controls);
    }
  }

  function render() {
    const sites = siteRows();
    if (!sites.some(site => site.id === ui.site)) ui.site = sites[0]?.id || '';
    const snapshots = captures();
    if (!snapshots.some(row => row.id === ui.snapshot)) ui.snapshot = snapshots[0]?.id || '';
    if (!elements().some(el => el.id === ui.element)) ui.element = '';
    const row = selected();
    const route = sanitizedURL(row?.url);
    $('refresh').disabled = ui.busy;
    selectRows($('site'), sites.map(site => [site.id, text(site.label ?? site.name) || site.id]), ui.site, sites.length ? '' : 'No training sites');
    selectRows($('capture'), snapshots.map(snap => [snap.id, captureName(snap) || 'Page capture']), ui.snapshot, snapshots.length ? '' : 'No captures');
    const browsingRules = ui.view === 'review' || ui.view === 'popup';
    $('training-selects').hidden = browsingRules;
    $('page').textContent = browsingRules ? '' : route;
    for (const view of tile.querySelectorAll('[data-teach-view]')) {
      view.disabled = ui.busy || (!['review','popup'].includes(view.dataset.teachView) && !ui.site);
      view.setAttribute('aria-pressed', String(view.dataset.teachView === ui.view));
    }
    panel.replaceChildren();
    if (text(ui.data.storage_error)) panel.append(note(ui.data.storage_error));
    if (typeof ui.data.capture_enabled === 'boolean' && !ui.data.storage_error) {
      const controls = actionGroup();
      const enabled = ui.data.capture_enabled;
      controls.append(button(enabled ? 'Pause captures' : 'Enable captures', () => submit({
        action:'capture', enabled:!enabled,
      }, enabled ? 'Future captures paused.' : 'Capture enabled for existing checks.'), false, 'capture-toggle'));
      controls.append(note(enabled ? 'Capturing approved snapshots during supported existing checks.' : 'Page capture is off. This does not start or cancel an existing check.'));
      panel.append(controls);
    }
    if (ui.view === 'review') { renderReviews(sites); return; }
    if (ui.view === 'popup') { renderPopupDecisions(sites); return; }
    const currentSite = sites.find(site => site.id === ui.site);
    if (currentSite?.note) panel.append(note(currentSite.note));
    if (!row && !ui.busy && currentSite?.capture_mode && !['passive','full','dom','enhanced','dom+outcome'].includes(currentSite.capture_mode)) {
      panel.append(note(currentSite.capture_mode === 'unavailable'
        ? 'There is no verified page capture source for this site. You can still check its Review queue.'
        : 'This site has no automatic page capture. Check its Review queue for flagged results.'));
    } else if (!row && !ui.busy) panel.append(note(ui.site
      ? 'No captures yet. Enable capture, run the selected site’s existing check as usual, then select Refresh. This widget never starts a check.'
      : 'No training sites are available. Refresh after the dashboard finishes starting.'));
    if (!ui.site) return;
    if (ui.view === 'label') renderLabels(row);
    if (ui.view === 'replay') renderReplay(row);
    if (ui.view === 'repair') renderRepairs();
  }
  $('site').addEventListener('change', () => {
    ui.site = $('site').value; ui.snapshot = ''; ui.element = ''; ui.role = ''; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false;
    render();
  });
  $('capture').addEventListener('change', () => {
    ui.snapshot = $('capture').value; ui.element = ''; ui.role = ''; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false;
    render();
  });
  for (const view of tile.querySelectorAll('[data-teach-view]')) view.addEventListener('click', () => {
    ui.view = view.dataset.teachView; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false; clearPopupInteraction(); render();
  });
  $('refresh').addEventListener('click', () => submit());
  document.querySelector('#workbench')?.addEventListener('cc:layout', () => {
    if (!tile.hidden && !ui.loaded) submit();
  });
  if (!tile.hidden) submit();
})();
