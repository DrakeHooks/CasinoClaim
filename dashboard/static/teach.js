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
  const ui = {data: {}, site: '', snapshot: '', element: '', role: '', view: 'review', reviewSite: '', reviewFilter: 'open', reviewLimit: 10, popupSite: '', popupFilter: 'all', popupLimit: 10, learnSite: '', learnFilter: 'all', learnLimit:10,
    visualConfirm: '', annotationDraft: null, deleteAnnotation: '', learnEdit: null, evidenceReview: '', closeSearchRevoke: '', confirmClaimSite: '', policySite:'', policyConfirm:null, reviewFiltersOpen:false, captureSiteChosen:false,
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
    if (ui.busy) return false;
    let saved = false;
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
        ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false; ui.confirmClaimSite = ''; ui.policyConfirm = null;
        clearPopupInteraction();
        ui.visualConfirm = '';
        clearImageAsset();
      }
      notice(text(result.message) || fallback || '');
      saved = true;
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
    return saved;
  }
  const operation = (action, extra = {}) => ({action, site: ui.site, ...extra});
  const adapterModes = {
    adapter_only:'Adapter only',
    adapter_with_teach:'Adapter + approved Teach actions',
    inherit:'Inherit global policy',
  };
  const fallbackCoverageModes = {
    live:'Live fallback supported', preview:'Preview only', manual_only:'Manual review only',
    unavailable:'No verified automatic adapter',
  };
  const getAdapterPolicy = () => ui.data.adapter_policy;
  const storedAdapterMode = site => {
    const mode = getAdapterPolicy()?.sites?.[site];
    return Object.hasOwn(adapterModes,mode) ? mode : 'inherit';
  };
  const canUseTeach = site => {
    const policy = getAdapterPolicy();
    return !policy || policy.default === 'adapter_with_teach' && storedAdapterMode(site) !== 'adapter_only';
  };
  const adapterOnlyExplanation = site => {
    const policy = getAdapterPolicy();
    if (!policy) return '';
    return policy.default !== 'adapter_with_teach'
      ? 'Global Adapter only blocks all taught Collect and popup actions, even when a site allows them.'
      : storedAdapterMode(site) === 'adapter_only'
        ? 'This site uses Adapter only. Taught Collect and popup actions are blocked here.'
        : '';
  };

  const canApproveTeach = site => canUseTeach(site) && ui.data.capture_enabled !== false;
  const newActionBlock = site => adapterOnlyExplanation(site) || 'Enable captures before authorizing a new Teach action.';

  function renderAdapterPolicy(sites) {
    const policy = getAdapterPolicy();
    if (!policy) return;
    const box = card();
    box.classList.add('teach-policy-card');
    box.setAttribute('role','group');
    box.setAttribute('aria-label','Adapter policy');
    box.append(node('strong','Adapter policy'));
    box.append(note('Use Adapter only to keep normal adapter behavior and block all taught Collect and popup actions. Captures, labels, replay, and Review still work in both modes.'));
    const defaultMode = policy.default === 'adapter_with_teach' ? 'adapter_with_teach' : 'adapter_only';
    const pending = ui.policyConfirm;
    const options = [['adapter_only',adapterModes.adapter_only],['adapter_with_teach',adapterModes.adapter_with_teach]];
    const form = node('div','',{class:'teach-selects'});
    const globalLabel = node('label','Global adapter policy',{for:'teach-policy-global'});
    const global = node('select','',{id:'teach-policy-global','aria-label':'Global adapter policy'});
    selectRows(global,options,pending?.scope === 'global' ? pending.mode : defaultMode);
    if (pending) global.disabled = true;
    globalLabel.append(global); form.append(globalLabel);
    const globalActions = actionGroup();
    const globalSave = button('Save global adapter policy',() => {
      if (global.value === defaultMode || !Object.hasOwn(adapterModes,global.value) || ui.busy || pending) return;
      if (global.value === 'adapter_with_teach') {
        ui.policyConfirm = {action:'set_adapter_policy',scope:'global',mode:global.value};
        render(); $('policy-confirm')?.focus({preventScroll:true});
      } else {
        submit({action:'set_adapter_policy',scope:'global',mode:global.value}, 'Adapter only is now the master policy.');
      }
    },true,'policy-save-global');
    global.addEventListener('change',() => { globalSave.disabled = ui.busy || !!pending || global.value === defaultMode; });
    globalActions.append(globalSave);
    box.append(form,note('Current global policy: ' + adapterModes[defaultMode] + '.'
      + (defaultMode === 'adapter_only' ? ' This is a master veto, regardless of site settings.' : ' Individual sites can still choose Adapter only.')),globalActions);

    if (sites.length) {
      const savedSite = sites.some(site => site.id === ui.policySite) ? ui.policySite : '';
      const selected = sites.some(site => site.id === ui.site) ? ui.site : '';
      const siteId = savedSite || selected || sites[0].id;
      const current = sites.find(site => site.id === siteId);
      const stored = storedAdapterMode(siteId);
      const siteForm = node('div','',{class:'teach-selects teach-site-policy'});
      const siteLabel = node('label','Policy site',{for:'teach-policy-site'});
      const site = node('select','',{id:'teach-policy-site','aria-label':'Policy site'});
      selectRows(site,sites.map(entry => [entry.id,siteName(entry)]),siteId);
      if (pending) site.disabled = true;
      site.addEventListener('change',() => {
        ui.policySite = site.value; ui.policyConfirm = null; render(); $('policy-site')?.focus({preventScroll:true});
      });
      siteLabel.append(site);
      const modeLabel = node('label','This site’s adapter policy',{for:'teach-policy-mode'});
      const mode = node('select','',{id:'teach-policy-mode','aria-label':'Site adapter policy'});
      selectRows(mode,[['inherit',adapterModes.inherit],...options],pending?.scope === 'site' ? pending.mode : stored);
      if (pending) mode.disabled = true;
      modeLabel.append(mode);
      siteForm.append(siteLabel,modeLabel);
      const siteActions = actionGroup();
      const siteSave = button('Save site adapter policy',() => {
        if (mode.value === stored || !Object.hasOwn(adapterModes,mode.value) || ui.busy || pending) return;
        const payload = {action:'set_adapter_policy',scope:'site',site:siteId,mode:mode.value};
        ui.policySite = siteId;
        if (mode.value === 'adapter_with_teach' || mode.value === 'inherit' && defaultMode === 'adapter_with_teach' && stored === 'adapter_only') {
          ui.policyConfirm = payload; render(); $('policy-confirm')?.focus({preventScroll:true});
        } else {
          submit(payload, 'Site adapter policy saved.');
        }
      },true,'policy-save-site');
      mode.addEventListener('change',() => { siteSave.disabled = ui.busy || !!pending || mode.value === stored; });
      siteActions.append(siteSave);
      box.append(siteForm,note('Effective for ' + siteName(current) + ': '
        + (canUseTeach(siteId) ? adapterModes.adapter_with_teach : adapterModes.adapter_only) + '.'));
      const coverage = ui.data.live_claim_fallback?.coverage?.[siteId];
      if (coverage?.mode) {
        box.append(note((fallbackCoverageModes[coverage.mode] || displayKey(coverage.mode)) + (text(coverage.reason) ? ' · ' + coverage.reason : '')));
      } else if (Array.isArray(ui.data.live_claim_fallback?.eligible_sites)) {
        box.append(note(ui.data.live_claim_fallback.eligible_sites.includes(siteId)
          ? 'Live Collect fallback supported when its separate safety checks and approval pass.'
          : 'No live Collect fallback is available for this site right now.'));
      }
      box.append(siteActions);
    }
    if (pending) {
      const change = actionGroup();
      const heldByMaster = pending.scope === 'site' && defaultMode === 'adapter_only';
      box.append(note(heldByMaster
        ? 'This saves the site preference only. Global Adapter only will still block every taught action for this site.'
        : 'This policy lets separately approved Teach actions run when their own safety checks pass. It does not approve a Collect click, popup dismissal, or new live run.'));
      change.append(button('Confirm adapter policy change', () => {
        ui.policyConfirm = null;
        submit(pending,'Adapter policy saved.');
      },false,'policy-confirm'));
      change.append(button('Cancel policy change',() => {
        ui.policyConfirm = null; render(); $(pending.scope === 'global' ? 'policy-global' : 'policy-mode')?.focus({preventScroll:true});
      }));
      box.append(change);
    }
    panel.append(box);
  }

  function showAdapterPolicy(site) {
    ui.policySite = site;
    ui.policyConfirm = null;
    ui.view = 'settings';
    render();
    $('policy-global')?.focus();
  }


  const contexts = {
    timer:'Read countdown',switch:'Switch currency',navigate:'Open reward page',
    wait:'Wait for loading',ignore:'Ignore this element',manual:'Leave for manual handling',
    retry_later:'Check again later',review:'Flag for review',
  };
  const markCategories = {
    popup_noise:'Popup noise', useful:'Useful context', claim_control:'Collect / Claim control',
    page_state:'Page or finish state', wrong_page:'Wrong page', blocked:'Blocked',
    other:'Other',
  };
  const markCategory = value => Object.hasOwn(markCategories,value) ? markCategories[value] : text(value) || 'Uncategorized';
  const annotationsFor = site => rows(ui.data.annotations?.[site]).filter(item => text(item.id));
  const annotationCapture = item => text(item.observation_id || item.capture_id);
  const clampPin = value => value && typeof value.x === 'number' && typeof value.y === 'number'
    && Number.isFinite(value.x) && Number.isFinite(value.y)
    && value.x >= 0 && value.x <= 1 && value.y >= 0 && value.y <= 1 ? {x:value.x,y:value.y} : null;
  const pinPercent = value => ((value * 100).toFixed(1)).replace(/\.0$/, '');
  const pinText = pin => pinPercent(pin.x) + '% across, ' + pinPercent(pin.y) + '% down';
  let imageAsset = null;

  function clearImageAsset() {
    if (!imageAsset) return;
    imageAsset.controller.abort();
    if (imageAsset.url) URL.revokeObjectURL(imageAsset.url);
    imageAsset = null;
  }

  function evidenceURL(id) {
    if (imageAsset?.id === id) return imageAsset.promise;
    clearImageAsset();
    const asset = {id,controller:new AbortController(),url:''};
    imageAsset = asset;
    asset.promise = (async () => {
      const response = await fetch('/api/teach/visual?' + new URLSearchParams({capture_id:id}), {
        headers:{'X-Dashboard-Request':'1'}, credentials:'same-origin',
        cache:'no-store', referrerPolicy:'same-origin', signal:asset.controller.signal,
      });
      if (!response.ok) throw new Error('This saved image is no longer available.');
      const blob = await response.blob();
      if (imageAsset !== asset) throw new Error('A different capture is selected.');
      if (!/^image\/(?:png|jpeg|webp)$/i.test(blob.type) || !blob.size || blob.size > 8 * 1024 * 1024) {
        throw new Error('The saved image could not be displayed.');
      }
      asset.url = URL.createObjectURL(blob);
      return asset.url;
    })();
    return asset.promise;
  }

  function showEvidence(site, capture, mark = null, reviewId = '') {
    clearPopupInteraction();
    ui.site = site;
    ui.snapshot = capture.id;
    ui.evidenceReview = reviewId;
    ui.view = 'evidence';
    ui.element = '';
    ui.role = '';
    ui.deleteAnnotation = '';
    ui.visualConfirm = '';
    ui.annotationDraft = mark ? editDraft(site,capture,mark) : null;
    render();
    const scroll = tile.querySelector('.widget-scroll');
    if (scroll) scroll.scrollTop = 0;
    (mark ? $('annotation-note') : reviewId ? $('evidence-heading') : $('capture'))?.focus({preventScroll:true});
  }

  const editDraft = (site, capture, mark = null) => {
    const pin = clampPin(mark?.pin);
    return {
      site,captureId:capture.id,id:text(mark?.id),elementId:text(mark?.element_id),intent:text(mark?.intent),category:text(mark?.category),note:text(mark?.note),
      x:pin ? pinPercent(pin.x) : '',y:pin ? pinPercent(pin.y) : '', originalPin:pin,pinTouched:false,custom:false,
      optionsOpen:!!mark, futureOpen:false,searchClose:false,confirmSearchClose:false,
    };
  };

  function markLine(item) {
    const out = node('div','',{class:'teach-mark-text'});
    out.append(node('strong',item.category ? markCategory(item.category) : roles[item.intent] || contexts[item.intent] || 'Flag'));
    if (item.element_label || item.intent) out.append(note([item.element_label,item.category && (roles[item.intent] || contexts[item.intent])].filter(Boolean).join(' · ')));
    if (text(item.note)) out.append(node('p',item.note,{class:'teach-mark-note'}));
    const pin = clampPin(item.pin);
    if (pin) out.append(note('Image pin: ' + pinText(pin)));
    return out;
  }

  function removeMark(site, mark) {
    const group = actionGroup();
    if (ui.deleteAnnotation !== mark.id) {
      group.append(button('Remove flag', () => {
        ui.deleteAnnotation = mark.id; render(); $('confirm-remove-annotation')?.focus({preventScroll:true});
      }));
    } else {
      group.append(note('Remove this flag and its learned context?'));
      group.append(button('Confirm removal', async () => {
        ui.deleteAnnotation = '';
        if (ui.annotationDraft?.id === mark.id) ui.annotationDraft = null;
        await submit({action:'delete_annotation',site,annotation_id:mark.id}, 'Flag removed.');
      }, false, 'confirm-remove-annotation'));
      group.append(button('Cancel', () => { ui.deleteAnnotation = ''; render(); }));
    }
    return group;
  }

  function visualSetting() {
    if (typeof ui.data.visual_enabled !== 'boolean') return;
    const enabled = ui.data.visual_enabled;
    const box = card();
    box.append(node('strong',enabled ? 'Saved screenshots enabled' : 'Saved screenshots are off'));
    box.append(note('Each eligible capture gets a private screenshot for up to 48 hours. Turning this off deletes saved images, not notes.'));
    const waitingForCaptures = !enabled && ui.data.capture_enabled !== true;
    if (waitingForCaptures) box.append(note('Enable captures to include private screenshots.'));
    const actions = actionGroup();
    if (ui.visualConfirm) {
      const next = ui.visualConfirm === 'enable';
      actions.append(button(next ? 'Confirm enabling screenshots' : 'Confirm disable and delete', () => {
        ui.visualConfirm = '';
        if (!next) clearImageAsset();
        submit({action:'set_visual',enabled:next}, next ? 'Screenshots enabled for future captures.' : 'Screenshots disabled and retained images removed.');
      }, false, 'confirm-visual'));
      actions.append(button('Cancel', () => { ui.visualConfirm = ''; render(); $('toggle-visual')?.focus({preventScroll:true}); }));
    } else {
      actions.append(button(enabled ? 'Disable and delete screenshots' : 'Enable screenshots', () => {
        ui.visualConfirm = enabled ? 'disable' : 'enable'; render(); $('confirm-visual')?.focus({preventScroll:true});
      }, waitingForCaptures, 'toggle-visual'));
    }
    box.append(actions);
    panel.append(box);
  }

  function renderEvidence(row) {
    if (!row) {
      panel.append(note(ui.data.capture_enabled ? 'No captures for this site yet. After its next normal run, come back and refresh.' : 'Captures are off. Turn them on in Settings to see future runs.'));
      return;
    }
    if (!ui.annotationDraft || ui.annotationDraft.site !== ui.site || ui.annotationDraft.captureId !== row.id) {
      ui.annotationDraft = editDraft(ui.site,row);
    }
    const draft = ui.annotationDraft;
    const flags = rows(ui.data.review).filter(flag => flag.site === ui.site && flag.observation_id === row.id);
    const chosenFlag = flags.find(flag => flag.id === ui.evidenceReview);
    const futureFlag = [chosenFlag,...flags].find(flag => flag && popupMayDecide(flag));
    const canSearchClose = !futureFlag && row.can_search_close === true && !!text(row.dialog_title).trim();
    const actionAllowed = canApproveTeach(ui.site);
    if (!actionAllowed) { draft.searchClose = false; draft.confirmSearchClose = false; }
    const pendingSearch = rows(ui.data.close_searches).find(search => search.site === ui.site
      && search.observation_id === row.id && ['active','reserved'].includes(search.status));
    if (chosenFlag) {
      const flag = card();
      flag.append(node('h3','Review evidence: ' + reviewKind(chosenFlag.kind),
        {id:'teach-evidence-heading',tabindex:'-1',class:'teach-evidence-title'}));
      flag.append(note(text(chosenFlag.reason) || 'This capture was flagged for review.'));
      if (text(chosenFlag.state)) flag.append(note('Shadow decision: ' + caption(chosenFlag.state)));
      if (row.stage === 'finish') flag.append(note('Adapter finish: ' + adapterFinishOutcome(row.legacy_outcome)));
      const nav = actionGroup();
      nav.append(button('Back to review',() => showReview()));
      if (!chosenFlag.acknowledged) nav.append(button('Mark reviewed',() => acknowledge(chosenFlag,true),false,'mark-reviewed'));
      flag.append(nav);
      panel.append(flag);
    }
    const marks = annotationsFor(ui.site).filter(item => annotationCapture(item) === row.id);
    const formBox = card();
    formBox.append(node('strong',draft.id ? 'Edit your flag' : 'Add a note or flag'));
    const form = node('div','',{class:'teach-annotation-form'});
    const extras = node('details','',{class:'teach-disclosure teach-mark-options'});
    extras.open = draft.optionsOpen;
    extras.append(node('summary', 'Label or pin (optional)'));
    extras.addEventListener('toggle',() => { draft.optionsOpen = extras.open; });
    const labelFields = node('div','',{class:'teach-annotation-form'});
    const categoryLabel = node('label','Category (optional)',{for:'teach-annotation-category'});
    const category = node('select','',{id:'teach-annotation-category','aria-label':'Flag category'});
    const isCustom = value => !!value && !Object.hasOwn(markCategories,value);
    const customValue = '!custom';
    selectRows(category,[...Object.entries(markCategories),[customValue,'Custom category']],
      (draft.custom || isCustom(draft.category)) ? customValue : draft.category,'Choose a category');
    categoryLabel.append(category);
    const customLabel = node('label','Custom category',{for:'teach-annotation-custom'});
    const custom = node('input','',{type:'text',id:'teach-annotation-custom',maxlength:'64','aria-label':'Custom flag category'});
    custom.value = isCustom(draft.category) ? draft.category : '';
    customLabel.hidden = category.value !== customValue;
    customLabel.append(custom);
    const noteLabel = node('label','Note (optional)',{for:'teach-annotation-note'});
    const flagNote = node('textarea','',{id:'teach-annotation-note',maxlength:'1000',rows:'3','aria-label':'Flag note',
      placeholder:'e.g. This is an upsell, not the daily reward.'});
    flagNote.value = draft.note;
    noteLabel.append(flagNote);
    labelFields.append(categoryLabel,customLabel);
    extras.append(labelFields);
    const primary = new Set([row.decision?.claim_id,...(row.decision?.dismiss_ids || []),...(row.decision?.wallet_ids || [])]);
    const remembered = new Set([...Object.values(row.matched_elements || {}),...marks.map(m=>m.element_id)]);
    const detected = trainingBlocked(row) ? [] : elements();
    const rank = el => remembered.has(el.id) ? -1 : primary.has(el.id) ? 0 : el.role === 'button' && el.enabled ? 1 : el.role === 'status' ? 2 : 3;
    const ordered = [...detected].sort((a,b) => rank(a)-rank(b));
    const target = node('select','',{id:'teach-flag-target','aria-label':'Element to flag'});
    const intent = node('select','',{id:'teach-intent','aria-label':'Action or context'});
    const picker = node('div','',{class:'teach-form teach-picker'});
    const field = (name,input) => {
      const label = node('label',name,{for:input.id});
      label.append(input); picker.append(label);
    };
    const elementTitle=(el,i)=>(i+1)+' · '+elementName(el)+(remembered.has(el.id) ? ' · Labeled' : '');
    selectRows(target,ordered.map((el,i)=>[el.id,elementTitle(el,i)]),draft.elementId,'Whole capture');
    if (ordered.length) field('Element to flag',target);
    const menu = (label,items) => {
      const group = node('optgroup','',{label});
      for (const [value,title] of items) group.append(node('option',title,{value}));
      intent.append(group);
    };
    intent.append(node('option','Add a note or category',{value:''}));
    if (ordered.length) menu('Recognize an element',Object.entries(roles));
    menu('Remember for review',Object.entries(contexts));
    if (futureFlag && !draft.confirmSearchClose) menu('Review popup decision',Object.entries(popupChoices)
      .filter(([key])=>actionAllowed || !key.startsWith('close_')).map(([key,v])=>['popup-'+key,v.label]));
    if (canSearchClose && actionAllowed && !pendingSearch && !draft.confirmSearchClose)
      menu('Popup action',[['queue-close','Find and close next run…']]);
    intent.value=draft.intent;
    intent.disabled=ui.busy;
    field('Action or context',intent);
    const hint=note('');
    hint.setAttribute('role','status');
    const highlight=[];
    const teachTarget=button('Review training label',()=>{
      ui.element=target.value; ui.role=intent.value; ui.view='label'; ui.confirmReset=false;
      render(); $('element')?.focus();
    },false,'train-selected');
    const updateTarget=()=>{
      draft.elementId=target.value; draft.intent=intent.value;
      const training=Object.hasOwn(roles,intent.value);
      teachTarget.hidden=!training || !target.value || trainingBlocked(row);
      hint.textContent=training ? (target.value
        ? 'Save this flag to recognize the element again. Review training to add a rule to the page profile.'
        : 'Choose an element above or select a number on the screenshot.')
        : 'Flags help identify later captures. Saving a flag never clicks the site.';
      for (const [id,marker] of highlight) marker.setAttribute('aria-pressed',String(target.value===id));
    };
    target.addEventListener('change',()=>syncForm());
    intent.addEventListener('change',()=>{
      if (intent.value.startsWith('popup-') && futureFlag) {
        const decision=intent.value.slice(6);
        ui.popupReview=futureFlag.id;
        ui.confirmPopup={reviewId:futureFlag.id,decision};
        render(); $('popup-confirm')?.focus(); return;
      }
      if (intent.value==='queue-close') {
        intent.value=draft.intent;
        const allow=$('next-close');
        if (allow && !allow.disabled) {
          allow.closest('details').open=true;
          allow.checked=true; allow.dispatchEvent(new Event('change')); allow.focus();
        }
      }
      syncForm();
    });
    form.append(picker,hint,noteLabel);

    formBox.append(form,extras);
    if (canSearchClose) {
      const future = node('details','',{class:'teach-future-option teach-disclosure'});
      future.open = draft.futureOpen || draft.searchClose || draft.confirmSearchClose || !!pendingSearch;
      future.append(node('summary','Popup action'));
      future.addEventListener('toggle',() => { draft.futureOpen = future.open; });
      const allowLabel = node('label','Find and close this popup next run',{class:'teach-checkbox',for:'teach-next-close'});
      const allow = node('input','',{type:'checkbox',id:'teach-next-close'});
      allow.checked = draft.searchClose;
      allow.disabled = ui.busy || !actionAllowed || !!pendingSearch || draft.confirmSearchClose;
      allow.addEventListener('change',() => {
        draft.searchClose = allow.checked;
        if (allow.checked && !category.value && !flagNote.value.trim()) category.value = 'popup_noise';
        syncForm();
      });
      allowLabel.prepend(allow);
      future.append(allowLabel);
      future.append(note('Only a verified Close on the same “' + row.dialog_title + '” popup. It won’t buy, play or bypass verification.'));
      if (!actionAllowed) future.append(note(newActionBlock(ui.site)));
      if (pendingSearch) future.append(note('A future close search is already queued for this capture. Manage it in Learn.'));
      formBox.append(future);
    }
    const actions = actionGroup();
    const pinBox = node('div','',{class:'teach-pin-fields'});
    const coords = [['x','Across (%)'],['y','Down (%)']].map(([axis,name]) => {
      const label = node('label',name,{for:'teach-pin-' + axis});
      const input = node('input','',{id:'teach-pin-' + axis,'aria-label':'Pin ' + name,type:'number',min:'0',max:'100',step:'0.1',inputmode:'decimal'});
      input.value = draft[axis];
      label.append(input); pinBox.append(label);
      return input;
    });
    const [x,y] = coords;
    let imageReady = false;
    let placing = false;
    let markerLayer = null;
    let overlayImage = null;
    let placeButton = null;
    const position = () => {
      if (draft.originalPin && !draft.pinTouched) return draft.originalPin;
      if (!x.value && !y.value) return null;
      if (!x.validity.valid || !y.validity.valid || !x.value || !y.value) return undefined;
      return clampPin({x:x.valueAsNumber/100,y:y.valueAsNumber/100}) || undefined;
    };
    const selectedCategory = () => (category.value === customValue ? custom.value : category.value).trim();
    const clearPin = button('Clear pin', () => {
      draft.pinTouched = true; x.value = ''; y.value = ''; syncForm();
    }, false,'clear-pin');
    function updatePins() {
      if (!markerLayer) return;
      markerLayer.replaceChildren();
      const draw = (pin,label,isDraft) => {
        if (!pin) return;
        const mark = node('span',label,{class:'teach-image-pin'+(isDraft ? ' draft' : '')});
        mark.style.left = (pin.x * 100) + '%'; mark.style.top = (pin.y * 100) + '%';
        markerLayer.append(mark);
      };
      for (const [index,mark] of marks.entries()) {
        if (mark.id !== draft.id) draw(clampPin(mark.pin),String(index + 1),false);
      }
      draw(position(),'•',true);
    }
    const pinStatus = note('');
    pinStatus.setAttribute('role','status');
    const maySearch = () => actionAllowed && canSearchClose && !pendingSearch && draft.searchClose;
    const incomplete = () => Object.hasOwn(roles,intent.value)
      ? !target.value : !intent.value && !selectedCategory() && !flagNote.value.trim();
    const save = button(draft.confirmSearchClose ? 'Confirm next-run search' : draft.id ? 'Save flag changes' : 'Save flag', async () => {
      const pin = position();
      if (pin === undefined || incomplete() || ui.busy) return;
      if (maySearch() && !draft.confirmSearchClose) {
        draft.confirmSearchClose = true; render(); $('save-annotation')?.focus({preventScroll:true});
        return;
      }
      if (draft.confirmSearchClose && !maySearch()) {
        draft.searchClose = false; draft.confirmSearchClose = false;
        render(); notice('The named popup is no longer eligible. You can still save its context.',true);
        return;
      }
      const payload = operation('save_annotation',{
        capture_id:row.id,category:selectedCategory(),note:flagNote.value.trim(),
        ...(draft.id || target.value ? {element_id:target.value || null} : {}),
        ...(draft.id || intent.value ? {intent:intent.value || null} : {}),
        ...(draft.id ? {annotation_id:draft.id} : {}),pin,
        ...(maySearch() && draft.confirmSearchClose ? {future_action:'search_close',confirm:true} : {}),
      });
      if (await submit(payload,draft.id ? 'Flag updated.' : 'Flag saved for this capture.')) {
        ui.annotationDraft = null; render(); $('annotation-note')?.focus({preventScroll:true});
      }
    }, false,'save-annotation');
    function syncForm() {
      updateTarget();
      draft.category = selectedCategory(); draft.custom = category.value === customValue;
      draft.note = flagNote.value; draft.x = x.value; draft.y = y.value;
      const pin = position();
      pinStatus.textContent = pin === undefined ? 'Enter two coordinates between 0 and 100, or clear the pin.'
        : pin ? 'Pin: ' + pinText(pin) : '';
      clearPin.disabled = ui.busy || !x.value && !y.value;
      save.disabled = ui.busy || !!ui.data.storage_error || pin === undefined || incomplete();
      updatePins();
    }
    category.addEventListener('change',() => {
      customLabel.hidden = category.value !== customValue;
      if (!customLabel.hidden) custom.focus();
      syncForm();
    });
    custom.addEventListener('input',syncForm);
    flagNote.addEventListener('input',syncForm);
    const pinChanged = () => { draft.pinTouched = true; syncForm(); };
    x.addEventListener('input',pinChanged); y.addEventListener('input',pinChanged);

    const hasImage = row.visual === true && ui.data.visual_enabled === true;
    const visual = hasImage ? card() : node('div','',{class:'teach-no-image'});
    if (hasImage) {
      visual.append(node('strong','Saved screenshot'));
      const figure = node('figure','',{class:'teach-evidence-figure'});
      const frame = node('div','',{class:'teach-evidence-frame',hidden:''});
      overlayImage = node('img','',{alt:'Saved screenshot from this adapter capture',draggable:'false'});
      markerLayer = node('div','',{class:'teach-image-pins','aria-hidden':'true'});
      frame.append(overlayImage,markerLayer);
      const imageState = note('Loading saved screenshot…');
      imageState.setAttribute('role','status');
      const visualActions = actionGroup();
      const markers=node('div','',{class:'teach-targets'});
      const paint=(el,i)=>{
        const rect=row.boxes?.[el.id];
        if (!Array.isArray(rect) || rect.length!==4 || !rect.every(n=>Number.isInteger(n) && n>=0 && n<=10000)) return;
        const [left,top,right,bottom]=rect;
        if (right<=left || bottom<=top) return;
        const area=node('div','',{class:'teach-target'});
        Object.assign(area.style,{left:left/100+'%',top:top/100+'%',width:(right-left)/100+'%',height:(bottom-top)/100+'%'});
        const title=elementTitle(el,i);
        if (remembered.has(el.id)) area.classList.add('remembered');
        const marker=node('button',String(i+1),{type:'button',title,'aria-label':'Select '+title,'aria-pressed':'false'});
        marker.disabled=ui.busy;
        marker.addEventListener('click',()=>{
          target.value=el.id; syncForm(); intent.focus();
        });
        area.append(marker); markers.append(area);
        highlight.push([el.id,marker]);
      };
      // Limit clutter. Selecting any other element reveals its exact bounds.
      const redraw=()=>{
        markers.replaceChildren(); highlight.length=0;
        for (const [i,el] of ordered.entries()) if (highlight.length<10 || el.id===target.value) paint(el,i);
        updateTarget();
      };
      redraw();
      target.addEventListener('change',redraw);
      frame.prepend(markers);
      if(highlight.length){
        const toggle=button('Hide markers',()=>{
          markers.hidden=!markers.hidden;
          toggle.textContent=markers.hidden?'Show markers':'Hide markers';
          toggle.setAttribute('aria-pressed',String(!markers.hidden));
        });
        toggle.setAttribute('aria-pressed','true');
        visualActions.append(toggle);
        visual.append(note('Select a number to label an element. The list includes every detected element.'));
      }

      placeButton = button('Place a pin on screenshot', () => {
        placing = imageReady && !placing;
        placeButton.setAttribute('aria-pressed',String(placing));
        frame.dataset.placing = String(placing);
        imageState.textContent = placing ? 'Select a point on the saved screenshot. This won’t click the site.' : 'Pin placement stopped.';
      }, true,'place-image-pin');
      placeButton.setAttribute('aria-pressed','false');
      frame.addEventListener('click', event => {
        if (!placing || !imageReady) return;
        const rect = overlayImage.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const pct = (offset,size) => (Math.max(0,Math.min(1,offset / size))*100).toFixed(1);
        draft.pinTouched = true;
        x.value = pct(event.clientX - rect.left,rect.width);
        y.value = pct(event.clientY - rect.top,rect.height);
        placing = false; frame.dataset.placing = 'false'; placeButton.setAttribute('aria-pressed','false');
        imageState.textContent = 'Pin placed. Add a note or label and save.';
        extras.open = true;
        syncForm(); flagNote.focus({preventScroll:true});
      });
      const enlarged = node('dialog','',{class:'teach-enlarged-evidence','aria-label':'Larger saved screenshot'});
      const closeEnlarged = button('Close screenshot',() => enlarged.close());
      const enlargedImage = node('img','',{alt:'Larger view of the saved screenshot',draggable:'false'});
      enlarged.append(closeEnlarged,enlargedImage);
      const enlarge = button('View larger screenshot',() => {
        if (!imageReady || !overlayImage.src.startsWith('blob:')) return;
        enlargedImage.src = overlayImage.src;
        enlarged.showModal();
      },true,'enlarge-screenshot');
      enlarged.addEventListener('close',() => {
        enlargedImage.removeAttribute('src');
        if (enlarge.isConnected) enlarge.focus({preventScroll:true});
      });
      figure.append(frame,imageState); visualActions.append(placeButton,enlarge); visual.append(figure,visualActions,enlarged);
      const unavailable = message => {
        if (!figure.isConnected) return;
        imageState.textContent = message; frame.hidden = true; imageReady = false;
        placeButton.disabled = true; enlarge.disabled = true;
      };
      overlayImage.addEventListener('load', () => {
        if (!figure.isConnected) return;
        frame.hidden = false; imageReady = true;
        placeButton.disabled = ui.busy; enlarge.disabled = ui.busy; x.disabled = ui.busy; y.disabled = ui.busy;
        imageState.textContent = '';
        updatePins();
      },{once:true});
      overlayImage.addEventListener('error',() => unavailable('This saved screenshot could not be displayed.'),{once:true});
      evidenceURL(row.id).then(url => {
        if (figure.isConnected) overlayImage.src = url;
      }).catch(error => {
        if (error.name !== 'AbortError') unavailable('No saved screenshot is available for this capture. It may have expired or been removed.');
      });
    } else {
      visual.append(note(ui.data.visual_enabled === false
        ? 'Screenshots are off. You can still add a note.'
        : row.blocked ? 'Protected capture. No image is available.' : 'Image unavailable or expired. You can still label detected elements.'));
    }
    if (!hasImage && ui.data.capture_enabled && ui.data.visual_enabled === false) {
      visual.append(button('Set up screenshots',()=>{
        ui.view='settings'; ui.visualConfirm='enable'; render(); $('confirm-visual')?.focus();
      }));
    }
    x.disabled = true; y.disabled = true;
    if (row.visual === true || draft.x || draft.y) {
      extras.append(pinBox,pinStatus,clearPin);
    }
    if (draft.confirmSearchClose) {
      formBox.append(note('Confirm one future search for “' + text(row.dialog_title) + '”. It does not run or click now. If the exact popup returns and no unique verified Close is found, it is held for review.'));
    }
    const saveClass = draft.confirmSearchClose ? 'teach-confirm' : 'teach-primary';
    save.classList.add(saveClass);
    actions.append(save,teachTarget);
    if (draft.confirmSearchClose) actions.append(button('Back to flag',() => {
      draft.confirmSearchClose = false; render(); $('next-close')?.focus({preventScroll:true});
    }));
    if (draft.id) actions.append(button('Cancel edit',() => {
      ui.annotationDraft = null; render(); $('annotation-note')?.focus({preventScroll:true});
    }));
    formBox.append(actions);
    panel.append(visual,formBox);
    if (detected.length) {
      const details = node('details','',{class:'teach-detected-elements'});
      details.append(node('summary','Detected page elements (' + detected.length + ')'));
      details.append(note('These are observations, not instructions to click. Use an element as context, then add or edit your own note.'));
      const list = node('ul','',{class:'teach-review-list','aria-label':'Detected page elements'});


      for (const el of ordered.slice(0,24)) {
        const item = node('li','',{class:'teach-card'});
        item.append(node('strong',elementName(el)));
        if (primary.has(el.id)) item.append(note('Flagged by the shadow engine for inspection.'));
        item.append(button('Use as flag context',() => {
          target.value=el.id; target.dispatchEvent(new Event('change'));
          if (!category.value) {
            category.value = /^(?:collect|claim)(?:\b|$)/i.test(el.label) ? 'claim_control'
              : /\b(?:close|dismiss|skip)\b/i.test(el.label) ? 'popup_noise' : 'page_state';
            customLabel.hidden = true;
          }
          const headline = 'Detected element: ' + elementName(el);
          if (!flagNote.value.includes(headline)) {
            flagNote.value = [headline,flagNote.value].filter(Boolean).join('\n').slice(0,1000);
          }
          extras.open = true;
          syncForm(); flagNote.focus({preventScroll:true});
        }));
        list.append(item);
      }
      if (detected.length > ordered.slice(0,24).length) details.append(note('Showing the first 24 elements, with flagged candidates first. You can still write a note about any other detail.'));
      details.append(list);
      panel.append(details);
    }
    syncForm();
    if (futureFlag && !canSearchClose) {
      const future = node('details','',{class:'teach-disclosure'});
      future.open = ui.popupReview === futureFlag.id;
      future.append(node('summary','Popup action'));
      future.append(popupFlagControls(futureFlag));
      panel.append(future);
    }
    if (!trainingBlocked(row) || row.stage === 'finish') {
      const options = node('details','',{class:'teach-disclosure'});
      options.append(node('summary','Training tools'));
      const training = actionGroup();
      training.append(button(row.stage === 'finish' ? 'Label the adapter finish' : 'Train this capture',() => {
        ui.element = ''; ui.role = ''; ui.view = 'label'; ui.confirmReset = false; render();
        $('capture')?.focus({preventScroll:true});
      }));
      options.append(training);
      panel.append(options);
    }

    if (marks.length) {
      const list = node('ul','',{class:'teach-review-list','aria-label':'Flags on this capture'});
      for (const [index,item] of marks.entries()) {
        const li = node('li','',{class:'teach-card'});
        if (clampPin(item.pin)) li.append(note('Pin ' + (index + 1)));
        li.append(markLine(item),button('Edit flag',() => {
          ui.annotationDraft = editDraft(ui.site,row,item); ui.deleteAnnotation = '';
          render(); $('annotation-note')?.focus({preventScroll:true});
        }),removeMark(ui.site,item));
        list.append(li);
      }
      panel.append(list);
    }
    const matched = new Set(Array.isArray(row.matched_annotations) ? row.matched_annotations : []);
    const memories = annotationsFor(ui.site).filter(item => matched.has(item.id) && annotationCapture(item) !== row.id);
    if (memories.length) {
      const memory = card();
      memory.append(node('strong','Learned context from earlier matching captures'));
      for (const item of memories) memory.append(markLine({...item,pin:null}));
      panel.append(memory);
    }
  }

  function renderLearnEdit(mark) {
    const edit = ui.learnEdit;
    const box = node('div','',{class:'teach-learn-edit'});
    const form = node('div','',{class:'teach-annotation-form'});
    const categoryLabel = node('label','Category (optional)',{for:'teach-learn-edit-category'});
    const category = node('input','',{id:'teach-learn-edit-category','aria-label':'Saved flag category',maxlength:'64'});
    category.value = edit.category;
    categoryLabel.append(category);
    const noteLabel = node('label','Note (optional)',{for:'teach-learn-edit-note'});
    const flagNote = node('textarea','',{id:'teach-learn-edit-note','aria-label':'Saved flag note',maxlength:'1000',rows:'3'});
    flagNote.value = edit.note;
    noteLabel.append(flagNote); form.append(categoryLabel,noteLabel); box.append(form);
    if (clampPin(mark.pin)) {
      const label = node('label','Remove original image pin',{class:'teach-checkbox',for:'teach-learn-remove-pin'});
      const input = node('input','',{type:'checkbox',id:'teach-learn-remove-pin'});
      input.checked = edit.removePin;
      input.addEventListener('change',()=> { edit.removePin = input.checked; });
      label.prepend(input); box.append(label);
    }
    box.append(note('You can keep or remove the original pin, but adding a new pin requires the original image.'));
    const actions = actionGroup();
    const save = button('Save context changes',async () => {
      if (!category.value.trim() && !flagNote.value.trim()) return;
      if (await submit({action:'save_annotation',site:mark.site,annotation_id:mark.id,
        category:category.value.trim(),note:flagNote.value.trim(),
        ...(edit.removePin ? {pin:null} : {}),
      }, 'Saved flag updated.')) {
        ui.learnEdit = null; render(); $('learn-filter')?.focus({preventScroll:true});
      }
    }, false, 'save-learn-edit');
    const sync = () => {
      edit.category = category.value; edit.note = flagNote.value;
      save.disabled = ui.busy || (!category.value.trim() && !flagNote.value.trim());
    };
    category.addEventListener('input',sync); flagNote.addEventListener('input',sync); sync();
    actions.append(save,button('Cancel edit',() => { ui.learnEdit = null; render(); $('learn-filter')?.focus({preventScroll:true}); }));
    box.append(actions);
    return box;
  }

  function renderCloseSearches(sites) {
    const searches = rows(ui.data.close_searches).filter(search => text(search.id)
      && sites.some(site => site.id === search.site) && (!ui.learnSite || search.site === ui.learnSite));
    if (!searches.length) return;
    const box = card();
    box.append(node('strong','Future popup searches'));
    box.append(note('A search never starts a run. It may close only the exact named popup during a later existing run, or return a new Review flag.'));
    const list = node('ul','',{class:'teach-review-list','aria-label':'Future popup searches'});
    for (const search of searches.slice(0,20)) {
      const item = node('li','',{class:'teach-card'});
      const current = sites.find(site => site.id === search.site);
      const label = popupStatus[search.status] || displayKey(search.status);
      item.append(node('strong',text(search.title) || 'Named popup'));
      item.append(note(siteName(current) + (label ? ' · ' + label : '')));
      if (!canUseTeach(search.site) && ['active','reserved'].includes(search.status)) item.append(note(adapterOnlyExplanation(search.site)));
      if (search.last_result) {
        item.append(note('Last result: ' + (search.last_result === 'no_verified_close'
          ? 'No unique verified Close found. Nothing was clicked.' : popupResults[search.last_result] || displayKey(search.last_result))));
      }
      if (search.status === 'active' || search.status === 'held') {
        const actions = actionGroup();
        if (ui.closeSearchRevoke === search.id) {
          actions.append(button('Confirm cancel search', async () => {
            ui.closeSearchRevoke = '';
            await submit({action:'revoke_close_search',site:search.site,decision_id:search.id}, 'Future popup search cancelled.');
          },false,'search-revoke-confirm'));
          actions.append(button('Back',() => { ui.closeSearchRevoke = ''; render(); }));
        } else {
          actions.append(button('Cancel close search',() => {
            ui.closeSearchRevoke = search.id; render(); $('search-revoke-confirm')?.focus({preventScroll:true});
          }));
        }
        item.append(actions);
      }
      list.append(item);
    }
    box.append(list); panel.append(box);
  }

  function renderLearn(sites) {
    panel.append(note('Learn keeps your flags as context. Element flags follow a unique matching control on the same page. Whole-page flags require the same screen. Nothing here can cause a click or change an existing adapter.'));
    if (!sites.some(site => site.id === ui.learnSite)) ui.learnSite = '';
    const controls = node('div','',{class:'teach-selects'});
    const siteLabel = node('label','Learn site',{for:'teach-learn-site'});
    const site = node('select','',{id:'teach-learn-site','aria-label':'Learn site'});
    selectRows(site,[['','All sites'],...sites.map(item => [item.id,siteName(item)])],ui.learnSite);
    site.addEventListener('change',() => {
      ui.learnSite = site.value; ui.learnLimit = 10; ui.deleteAnnotation = ''; ui.learnEdit = null; render(); $('learn-site')?.focus({preventScroll:true});
    });
    siteLabel.append(site);
    const statusLabel = node('label','Learn filter',{for:'teach-learn-filter'});
    const status = node('select','',{id:'teach-learn-filter','aria-label':'Learn filter'});
    selectRows(status,[['all','All saved flags'],['seen','Seen again'],['new','Not seen again']],ui.learnFilter);
    status.addEventListener('change',() => {
      ui.learnFilter = status.value; ui.learnLimit = 10; ui.deleteAnnotation = ''; ui.learnEdit = null; render(); $('learn-filter')?.focus({preventScroll:true});
    });
    statusLabel.append(status); controls.append(siteLabel,statusLabel); panel.append(controls);
    renderCloseSearches(sites);
    const all = sites.flatMap(current => annotationsFor(current.id).map(mark => ({...mark,site:current.id})));
    const visible = all.filter(mark => (!ui.learnSite || mark.site === ui.learnSite)
      && (ui.learnFilter === 'all' || ((mark.match_count > 0) === (ui.learnFilter === 'seen'))))
      .sort((a,b) => (b.last_seen_at || b.updated_at || b.created_at || 0) - (a.last_seen_at || a.updated_at || a.created_at || 0));
    panel.append(node('p',all.length + ' saved flags · ' + all.filter(mark => mark.match_count > 0).length + ' seen again',{class:'teach-review-count'}));
    if (!visible.length) {
      panel.append(note(all.length ? 'No saved flags match these filters.' : 'No saved flags yet. Open Capture evidence and save a category, note, or both.'));
      return;
    }
    const list = node('ul','',{class:'teach-review-list','aria-label':'Learned flags'});
    for (const mark of visible.slice(0,ui.learnLimit)) {
      const item = node('li','',{class:'teach-card'});
      const title = node('div','',{class:'teach-review-heading'});
      const site = sites.find(current => current.id === mark.site);
      title.append(node('strong',siteName(site)),node('span',dateLabel(mark.updated_at ?? mark.created_at)));
      item.append(title,markLine(mark));
      const matches = Number.isSafeInteger(mark.match_count) && mark.match_count > 0 ? mark.match_count : 0;
      const last = dateLabel(mark.last_seen_at);
      item.append(note(matches ? 'Seen again in ' + matches + (matches === 1 ? ' run' : ' runs') + (last ? ' · Last seen ' + last : '')
        : mark.learnable ? 'Waiting for another exact safe match.' : 'Saved as context for the original capture only.'));
      const original = capturesFor(mark.site).find(row => row.id === annotationCapture(mark));
      const recent = capturesFor(mark.site).find(row => row.id === mark.last_observation_id);
      const actions = actionGroup();
      if (original) actions.append(button('Open original flag',() => showEvidence(mark.site,original,mark)));
      else {
        actions.append(note('The original capture is no longer retained; this flag is still saved.'));
        if (ui.learnEdit?.id !== mark.id) actions.append(button('Edit saved context',() => {
          ui.learnEdit = {id:mark.id,category:text(mark.category),note:text(mark.note),removePin:false};
          render(); $('learn-edit-note')?.focus({preventScroll:true});
        }));
      }
      if (recent && recent !== original) actions.append(button('Open latest match',() => showEvidence(mark.site,recent)));
      item.append(actions);
      if (ui.learnEdit?.id === mark.id) item.append(renderLearnEdit(mark));
      item.append(removeMark(mark.site,mark));
      list.append(item);
    }
    panel.append(list);
    if (visible.length > ui.learnLimit) {
      const limit = Math.min(visible.length,ui.learnLimit + 10);
      panel.append(button('Show ' + limit + ' of ' + visible.length,() => {
        ui.learnLimit = limit; render(); $('learn-more')?.focus({preventScroll:true});
      },false,'learn-more'));
    }
  }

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

  const claimFallbackStatuses = {
    active:'Enabled for one attempt', held:'Held for review', stale:'Needs fresh replay and approval',
    used:'Used — claim verified', paused:'Paused', disabled:'Disabled', reserved:'Attempt in progress',
  };
  const claimFallbackResults = {
    claimed:'The fallback claim was verified.', unverified:'A click may have been sent, but the claim was not verified.',
    uncertain:'A click may have been sent, but the claim was not verified.', blocked:'Access was blocked. No new click was authorized.',
    not_sent:'No fallback click was sent.', stale:'The current page or profile no longer matched.',
    changed_before_click:'The page changed before clicking. No fallback click was sent.',
    approval_changed_or_expired:'The approval changed or expired. No click is authorized.',
  };
  function renderClaimFallback() {
    const settings = ui.data.live_claim_fallback;
    if (!settings || !Array.isArray(settings.eligible_sites)) return;
    const box = card();
    box.classList.add('teach-claim-fallback');
    box.setAttribute('role','group');
    box.setAttribute('aria-label','Live Collect fallback');
    const currentSite = siteRows().find(site => site.id === ui.site);
    box.append(node('strong','Live Collect fallback · one use'));
    const enrollment = settings.enrollments?.[ui.site];
    const eligible = settings.eligible_sites.includes(ui.site);
    const readiness = settings.readiness?.[ui.site];
    const status = Object.hasOwn(claimFallbackStatuses,enrollment?.status) ? enrollment.status : '';
    const label = siteName(currentSite);
    const modeAllows = canUseTeach(ui.site);
    box.append(node('p',(label ? label + ' · ' : '') + (claimFallbackStatuses[status] || 'Not enabled'),{class:'teach-fallback-status'}));
    if (getAdapterPolicy()) {
      box.append(note('Effective policy: ' + (modeAllows ? adapterModes.adapter_with_teach : adapterModes.adapter_only) + '.'));
      if (!modeAllows) box.append(note(adapterOnlyExplanation(ui.site)));
      box.append(button('Manage adapter policy',() => showAdapterPolicy(ui.site)));
    }
    const coverage = settings.coverage?.[ui.site];
    if (coverage?.mode) {
      box.append(note((fallbackCoverageModes[coverage.mode] || displayKey(coverage.mode)) + (text(coverage.reason) ? ' · ' + coverage.reason : '')));
    }
    if (!eligible && !status) {
      const choices = siteRows().filter(site => settings.eligible_sites.includes(site.id)).map(siteName);
      box.append(note(choices.length ? 'This site is not supported. Available for: ' + choices.join(', ') + '.' : 'No sites currently support this live fallback.'));
      panel.append(box);
      return;
    }
    box.append(note('During an existing run, use the exact taught free Collect button only if the normal selector misses before any Collect click was attempted. A change in the coin balance or a click alone is not confirmation.'));
    box.append(note('Teach the free daily reward card and exact Collect control, then pass a Ready and a non-ready replay on the same page. A taught receipt is optional: the adapter can verify a fresh daily-success receipt itself.'));
    if (text(readiness?.reason)) box.append(note(readiness.reason));
    if (status === 'held') box.append(note('Check the site yourself. A held attempt will not click again or re-arm itself.'));
    if (status === 'reserved') box.append(note('One attempt is already in progress. No second click or new approval is available while the outcome is unknown.'));
    if (status === 'paused') box.append(note((modeAllows ? 'The fallback cannot act while capture is off.' : 'The fallback cannot act while Adapter only is effective.') + ' Disable it to cancel the existing one-use approval.'));
    if (status === 'stale') box.append(note('The trained profile changed or the approval expired. Replay the current examples and approve again before it can run.'));
    if (status === 'used') box.append(note('That one-use approval is spent. To allow a future fallback, confirm a new one-use approval.'));
    const lastResult = text(enrollment?.last_result) || text(enrollment?.last_result?.status);
    if (lastResult) box.append(note('Last result: ' + (claimFallbackResults[lastResult] || displayKey(lastResult))));
    const actions = actionGroup();
    const canEnable = canApproveTeach(ui.site) && eligible && readiness?.ready === true && ['', 'used', 'disabled', 'stale'].includes(status);
    const site = ui.site;
    if (['active','paused','stale'].includes(status)) {
      actions.append(button('Disable fallback', () => {
        ui.confirmClaimSite = '';
        submit({action:'set_claim_fallback',site,enabled:false}, 'Live Collect fallback disabled.');
      },false,'disable-claim-fallback'));
    }
    if (!['active','paused','reserved','held'].includes(status)) {
      if (ui.confirmClaimSite === site && canEnable) {
        box.append(note('Confirm one live fallback attempt for ' + label + '. This does not start a run, and the approval expires after 7 days if unused. It may click only a single verified free Collect button if the normal selector missed without attempting a click. It will never retry after an uncertain attempt or authorize a purchase, game, or access bypass.'));
        actions.append(button('Confirm one-use Collect fallback', () => {
          ui.confirmClaimSite = '';
          submit({action:'set_claim_fallback',site,enabled:true,confirm:true}, 'One-use Collect fallback enabled.');
        },false,'confirm-claim-fallback'));
        actions.append(button('Cancel', () => {
          ui.confirmClaimSite = ''; render(); $('enable-claim-fallback')?.focus({preventScroll:true});
        }));
      } else {
        actions.append(button('Enable missed Collect fallback', () => {
          if (!canEnable) return;
          ui.confirmClaimSite = site; render(); $('confirm-claim-fallback')?.focus({preventScroll:true});
        },!canEnable,'enable-claim-fallback'));
      }
    }
    box.append(actions);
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
    renderClaimFallback();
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
    'no_capture':'No page capture available', 'owner_flag':'Your saved flag', 'observed_popup':'Popup observed (review only)', 'popup_candidate':'Verified popup needs your decision',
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
  function popupMayDecide(review) {
    // Historical results and all unverified flags remain review-only, even if
    // another field from the server happens to describe a popup.
    return review.kind === 'popup_candidate' && validPopup(review.popup);
  }

  function popupFlagControls(review, inlineReview = false) {
    if (!popupMayDecide(review)) return null;
    const section = node('div','',{class:'teach-popup-choice'});
    const actionAllowed = canApproveTeach(review.site);
    const choose = actionGroup();
    if (ui.popupReview !== review.id) {
      section.append(note(review.popup.title));
      choose.append(button('Choose popup action', () => {
        clearPopupInteraction();
        ui.popupReview = review.id;
        render();
        $('popup-choice-close_once')?.focus({preventScroll:true});
      }));
    } else if (actionAllowed && ui.confirmPopup?.reviewId === review.id) {
      section.append(popupDetails(review.popup));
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
      section.append(popupDetails(review.popup));
      if (!actionAllowed) section.append(note(newActionBlock(review.site)));
      section.append(note('Nothing is clicked now. These choices only apply to Teach & Learn.'));
      for (const [decision, choice] of Object.entries(popupChoices)) {
        const option = button(choice.label, async () => {
          if (decision === 'close_once' || decision === 'close_always') {
            if (!canApproveTeach(review.site)) return;
            ui.confirmPopup = {reviewId:review.id,decision};
            render();
            $('popup-confirm')?.focus({preventScroll:true});
            return;
          }
          clearPopupInteraction();
          await submit({action:'judge_popup',site:review.site,review_id:review.id,decision}, choice.guidance);
          if (document.activeElement === document.body) $('review-status')?.focus({preventScroll:true});
        }, !actionAllowed && (decision === 'close_once' || decision === 'close_always'), 'popup-choice-' + decision);
        option.title = choice.guidance;
        choose.append(option);
      }
      if (inlineReview && !review.acknowledged) choose.append(button('Mark reviewed',() => {
        clearPopupInteraction(); return acknowledge(review);
      }));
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
      if (!canUseTeach(rule.site) && (rule.decision === 'close_once' || rule.decision === 'close_always') && ['active','reserved'].includes(rule.status)) item.append(note(adapterOnlyExplanation(rule.site)));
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

  function showReview() {
    ui.view = 'review';
    ui.evidenceReview = '';
    clearPopupInteraction();
    render();
    tile.querySelector('[data-teach-view="review"]')?.focus({preventScroll:true});
  }

  async function acknowledge(review, back = false) {
    if (await submit({action:'ack_review',site:review.site,review_id:review.id},
      'Marked reviewed. No site action was approved.')) {
      if (back) showReview();
      else $('review-status')?.focus({preventScroll:true});
    }
  }

  function renderReviews(sites) {
    const records = rows(ui.data.review).filter(row => text(row.id) && text(row.site) && sites.some(site => site.id === row.site));
    const open = records.filter(row => !row.acknowledged).length;
    const count = Number.isSafeInteger(ui.data.review_count) && ui.data.review_count >= 0 ? ui.data.review_count : open;
    const heading = node('div','',{class:'teach-inbox-heading'});
    heading.append(node('h3', count + ' need review', {class:'teach-review-count'}));
    if (ui.data.capture_enabled === true) {
      heading.append(node('span', getAdapterPolicy()?.default === 'adapter_only' ? 'Adapter only' : 'Captures on',
        {class:'teach-mode-label'}));
    }
    panel.append(heading);

    if (!sites.some(site => site.id === ui.reviewSite)) ui.reviewSite = '';
    const filters = node('details','',{class:'teach-disclosure teach-filter'});
    filters.open = ui.reviewFiltersOpen;
    filters.append(node('summary','Filter review'));
    filters.addEventListener('toggle',() => { ui.reviewFiltersOpen = filters.open; });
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
    filters.append(filter);
    if (records.length || ui.reviewFiltersOpen) heading.after(filters);

    const visible = records.filter(row => (!ui.reviewSite || ui.reviewSite === row.site)
      && (ui.reviewFilter === 'all' || (ui.reviewFilter === 'open') === !row.acknowledged));
    if (!visible.length) {
      if (!ui.busy) {
        const empty = card();
        empty.classList.add('teach-empty-review');
        empty.append(node('strong',ui.reviewFilter === 'acknowledged'
          ? 'No acknowledged flags for this selection.'
          : ui.reviewSite ? 'No flags match this site and status.' : 'No flags need review yet.'));
        if (ui.data.capture_enabled === false && !ui.data.storage_error) {
          empty.append(note('Enable captures to review future runs with private screenshots. Images may show balances and expire within 48 hours.'));
          const enable = button('Enable captures',() => submit({action:'capture',enabled:true},'Captures enabled for future runs.'),false,'capture-toggle');
          enable.classList.add('teach-primary');
          empty.append(enable);
        } else if (ui.data.capture_enabled === true && !records.length) {
          empty.append(note('New flags appear after a supported site runs. You can also browse recent captures.'));
        }
        panel.append(empty);
      }
      return;
    }
    const list = node('ul','',{class:'teach-review-list teach-inbox', 'aria-label':'Review flags'});
    for (const review of visible.slice(0, ui.reviewLimit)) {
      const site = sites.find(item => item.id === review.site);
      const capture = capturesFor(review.site).find(item => item.id === review.observation_id);
      const item = node('li','',{class:'teach-card'});
      const stamp = dateLabel(review.last_seen || review.created_at);
      const title = node('div','',{class:'teach-review-heading'});
      title.append(node('strong', siteName(site)),node('span', reviewKind(review.kind) + (stamp ? ' · ' + stamp : '')));
      item.append(title, node('p',text(review.reason) || 'No extra detail was recorded.'));
      const decision = text(review.state) || text(capture?.decision?.state);
      if (decision) item.append(note('Decision: ' + caption(decision)));
      if (capture?.stage === 'finish') {
        item.append(note('Adapter finish: ' + adapterFinishOutcome(capture.legacy_outcome)));
        if (text(capture.owner_finish?.state)) item.append(note('Your finish label: ' + caption(capture.owner_finish.state)));
      }
      if (Number.isSafeInteger(review.count) && review.count > 1) item.append(note('Seen ' + review.count + ' times.'));
      if (review.acknowledged) item.append(note('Acknowledged'));
      const actions = actionGroup();
      const repair = review.suggestion_id && rows(ui.data.suggestions?.[review.site]).some(r => r.id === review.suggestion_id);
      if (repair) {
        actions.append(button('Review proposed repair', () => {
          ui.site = review.site; ui.snapshot = capture?.id || ''; ui.element = ''; ui.role = '';
          ui.view = 'repair'; ui.evidenceReview = review.id; ui.confirmRepair = ''; render();
          tile.querySelector('[data-teach-view="repair"]')?.focus({preventScroll:true});
        }));
      } else if (capture) {
        const open = button('Review evidence', () => showEvidence(review.site,capture,null,review.id));
        open.classList.add('teach-primary');
        actions.append(open);
      } else if (popupMayDecide(review)) {
        item.append(popupFlagControls(review,true));
      } else {
        if (review.observation_id) item.append(note('This capture has expired.'));
        if (!review.acknowledged) actions.append(button('Acknowledge', () => acknowledge(review)));
      }
      if (actions.childNodes.length) item.append(actions);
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

  function renderRepairs() {
    const entry = rows(ui.data.review).find(row => row.id === ui.evidenceReview && row.site === ui.site && row.suggestion_id);
    if (entry) {
      const controls = actionGroup();
      controls.append(button('Back to review',showReview));
      if (!entry.acknowledged) controls.append(button('Mark reviewed',() => acknowledge(entry,true)));
      panel.append(controls);
    }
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
    const browsingRules = ['review','popup','learn','settings'].includes(ui.view);
    const advanced = $('advanced');
    const inAdvanced = ['popup','label','replay','repair'].includes(ui.view);
    if (advanced) {
      advanced.hidden = !inAdvanced && ui.view !== 'settings';
      if (ui.view === 'settings' && panel.nextElementSibling !== advanced) panel.after(advanced);
      if (inAdvanced && advanced.nextElementSibling !== panel) panel.before(advanced);
      if (inAdvanced) advanced.open = true;
      else if (ui.view !== 'settings') advanced.open = false;
    }
    if (ui.view !== 'evidence' || !row?.visual || ui.data.visual_enabled !== true || imageAsset && imageAsset.id !== row.id) clearImageAsset();
    $('training-selects').hidden = browsingRules;
    $('page').textContent = browsingRules ? '' : route;
    for (const view of tile.querySelectorAll('[data-teach-view]')) {
      view.disabled = ui.busy || (!['review','popup','learn','evidence','settings'].includes(view.dataset.teachView) && !ui.site);
      const key = view.dataset.teachView;
      const parentView = ['label','replay','repair'].includes(ui.view) ? 'evidence' : ui.view === 'popup' ? 'learn' : ui.view;
      view.setAttribute('aria-pressed', String(key === ui.view || key === parentView));
    }
    panel.replaceChildren();
    if (!ui.loaded && ui.busy) {
      panel.append(note('Loading Teach & Learn…'));
      return;
    }
    if (text(ui.data.storage_error)) panel.append(note(ui.data.storage_error));
    if (ui.view === 'settings' && typeof ui.data.capture_enabled === 'boolean' && !ui.data.storage_error) {
      const controls = actionGroup();
      const enabled = ui.data.capture_enabled;
      const captureBox = card();
      captureBox.append(node('strong','Capture future runs'));
      controls.append(button(enabled ? 'Pause captures' : 'Enable captures', () => submit({
        action:'capture', enabled:!enabled,
      }, enabled ? 'Future captures paused.' : 'Capture enabled for existing checks.'), false, 'capture-toggle'));
      captureBox.append(note('New captures include private screenshots unless disabled. They can show balances and expire within 48 hours.'),controls);
      panel.append(captureBox);
    }
    if (ui.view === 'settings') {
      visualSetting();
      renderAdapterPolicy(sites);
      renderCoverage(sites);
      return;
    }
    if (ui.view === 'review') { renderReviews(sites); return; }
    if (ui.view === 'learn') {
      panel.append(button('Manage popup decisions',() => {
        ui.view = 'popup'; render(); tile.querySelector('[data-teach-view="popup"]')?.focus({preventScroll:true});
      }));
      renderLearn(sites);
      return;
    }
    if (ui.view === 'evidence') { renderEvidence(row); return; }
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
    if (ui.view === 'label' && profile() && row && !trainingBlocked(row)) {
      panel.append(button('Check what it learned',() => {
        ui.view = 'replay'; ui.confirmClaimSite = ''; render();
        tile.querySelector('[data-teach-view="replay"]')?.focus({preventScroll:true});
      }));
    }
    if (ui.view === 'replay') renderReplay(row);
    if (ui.view === 'repair') renderRepairs();
  }
  $('site').addEventListener('change', () => {
    ui.site = $('site').value; ui.captureSiteChosen = true; ui.confirmClaimSite = ''; ui.snapshot = ''; ui.element = ''; ui.role = ''; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false;
    render();
  });
  $('capture').addEventListener('change', () => {
    ui.snapshot = $('capture').value; ui.confirmClaimSite = ''; ui.element = ''; ui.role = ''; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false;
    render();
  });
  for (const view of tile.querySelectorAll('[data-teach-view]')) view.addEventListener('click', () => {
    ui.visualConfirm = ''; ui.deleteAnnotation = ''; ui.learnEdit = null; ui.closeSearchRevoke = ''; ui.policyConfirm = null;
    if (view.dataset.teachView === 'evidence' && !ui.captureSiteChosen && !captures().length) {
      const next = siteRows().flatMap(site => capturesFor(site.id).map(cap => ({site:site.id,cap})))
        .sort((a,b) => (b.cap.observed_at || 0) - (a.cap.observed_at || 0))[0];
      if (next) { ui.site = next.site; ui.snapshot = next.cap.id; ui.evidenceReview = ''; }
    }
    ui.evidenceReview = '';
    ui.view = view.dataset.teachView; ui.confirmClaimSite = ''; ui.confirmRepair = ''; ui.confirmRollback = false; ui.confirmReset = false; clearPopupInteraction(); render();
  });
  $('refresh').addEventListener('click', () => submit());
  let evidenceWasHidden = tile.hidden;
  document.querySelector('#workbench')?.addEventListener('cc:layout', () => {
    if (tile.hidden) {
      clearImageAsset();
    } else if (!ui.loaded) {
      submit();
    } else if (evidenceWasHidden && ui.view === 'evidence' && !imageAsset) {
      render();
    }
    evidenceWasHidden = tile.hidden;
  });
  window.addEventListener('pagehide',clearImageAsset);
  window.addEventListener('pageshow',event => {
    if (event.persisted && !tile.hidden && ui.view === 'evidence') submit();
  });
  if (!tile.hidden) submit();
})();
