'use strict';

// Apply before first paint. Preferences are local to this browser and origin.
(() => {
  const key = 'casinoclaim.appearance.v1';
  const themes = new Set(['original', 'system', 'cupertino', 'dark', 'graphite', 'dracula', 'nord',
    'gruvbox', 'tokyo-night', 'catppuccin', 'one-dark', 'solarized-dark', 'github-dark',
    'rose', 'latte', 'solarized-light', 'paper', 'ocean', 'lavender', 'high-contrast',
    'hot-pink', 'pink-terminal', 'strawberry-milk', 'cloud-study', 'moss-station',
    'rain-on-glass', 'rain-glass-live', 'dusk-film', 'oat-ink', 'mint-console', 'after-hours',
    'steel-blue', 'cobalt', 'harbor', 'midnight-navy', 'rain-of-april']);
  const fonts = new Set(['original', 'inter', 'plex-sans', 'manrope', 'work-sans',
    'source-serif', 'jetbrains', 'plex-mono', 'system', 'georgia']);
  const timerFonts = new Set(['theme', 'interface', ...[...fonts].filter(id => id !== 'original')]);
  const topBars = new Set(['theme', 'classic', 'cupertino']);
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  const libraryId = /^[a-z0-9][a-z0-9-]{0,63}$/;
  const colorGroups = [
    ['Surfaces', [['canvas','Page background','#ffffff'],['paper','Panels','#ffffff'],['wash','Input fill','#f7f7f3'],['line','Borders','#d9d9d1']]],
    ['Text and accents', [['ink','Primary text','#20201c'],['muted','Secondary text','#66665c'],['accent','Primary accent','#346550'],['on-accent','Button text','#ffffff'],['alternate','Chart accent','#286a5d']]],
    ['Status colors', [['positive','Success','#287454'],['negative','Error','#ae4541'],['warning','Warning','#784d13']]],
  ];
  const colors = colorGroups.flatMap(group => group[1]);
  const densityModes = new Set(['theme','compact','roomy']);
  const cornerModes = new Set(['theme','square','soft','round']);
  const hexColor = /^#[0-9a-f]{6}$/i;
  let renderControls = () => {};
  let loadedFace, requestedFace;
  let state = sanitize(null);

  function paletteKey() {
    const theme = state.theme;
    return ['system','cupertino'].includes(theme) ? theme + (system.matches ? '-dark' : '-light') : theme;
  }

  function sanitizePalettes(input) {
    const out = {};
    if (!input || typeof input !== 'object') return out;
    for (const id of [...themes, 'system-dark','system-light','cupertino-dark','cupertino-light']) {
      const clean = {};
      for (const [token] of colors) {
        const value = input[id]?.[token];
        if (typeof value === 'string' && hexColor.test(value)) clean[token] = value.toLowerCase();
      }
      if (Object.keys(clean).length) out[id] = clean;
    }
    return out;
  }

  function sanitize(raw) {
    const fontEntry = raw?.libraryFont;
    const libraryFont = typeof fontEntry?.id === 'string' && libraryId.test(fontEntry.id) &&
      typeof fontEntry.name === 'string' && fontEntry.name.length <= 80 &&
      ['400','400 700'].includes(fontEntry.weight) ?
      {id: fontEntry.id, name: fontEntry.name, weight: fontEntry.weight} : null;
    return {
      theme: themes.has(raw?.theme) ? raw.theme : 'original',
      font: fonts.has(raw?.font) ? raw.font : raw?.font === 'library' && libraryFont ? 'library' : 'original',
      libraryFont,
      timerFont: timerFonts.has(raw?.timerFont) ? raw.timerFont : 'theme',
      balanceFont: timerFonts.has(raw?.balanceFont) ? raw.balanceFont : 'interface',
      rainPaused: raw?.rainPaused === true,
      topBar: topBars.has(raw?.topBar) ? raw.topBar : 'theme',
      density: densityModes.has(raw?.density) ? raw.density : 'theme',
      corners: cornerModes.has(raw?.corners) ? raw.corners : 'theme',
      palettes: sanitizePalettes(raw?.palettes),
    };
  }

  function decode(raw) {
    try { return sanitize(JSON.parse(raw)); } catch (_) { return sanitize(null); }
  }

  function syncLibraryFont() {
    if (!document.fonts || typeof FontFace !== 'function') return;
    const font = state.font === 'library' ? state.libraryFont : null;
    const id = font?.id || '';
    if (id === requestedFace) return;
    requestedFace = id;
    if (!font) {
      if (loadedFace) document.fonts.delete(loadedFace);
      loadedFace = null;
      return;
    }
    const face = new FontFace('CasinoClaim Library Selection',
      'url(/fonts/library/' + id + '.woff2) format("woff2")', {weight:font.weight});
    face.load().then(() => {
      if (requestedFace !== id) return;
      if (loadedFace) document.fonts.delete(loadedFace);
      loadedFace = face;
      document.fonts.add(face);
    }).catch(() => {
      if (requestedFace !== id) return;
      requestedFace = '';
      if (loadedFace) document.fonts.delete(loadedFace);
      loadedFace = null;
      const note = document.getElementById('font-library-status');
      if (note) note.textContent = 'The saved font is not available here. The fallback font is active.';
    });
  }

  function apply() {
    document.documentElement.dataset.theme =
      state.theme === 'system' ? (system.matches ? 'dark' : 'original') : state.theme;
    document.documentElement.dataset.dashboardFont = state.font;
    document.documentElement.dataset.timerFont = state.timerFont;
    document.documentElement.dataset.balanceFont = state.balanceFont;
    document.documentElement.dataset.topBar = state.topBar === 'theme'
      ? (state.theme === 'cupertino' ? 'cupertino' : 'classic') : state.topBar;
    const root = document.documentElement;
    root.dataset.rainPaused = String(state.rainPaused);
    root.dataset.appearanceDensity = state.density;
    root.dataset.appearanceCorners = state.corners;
    const overrides = state.palettes[paletteKey()] || {};
    root.dataset.customPalette = String(Object.keys(overrides).length > 0);
    root.dataset.customAccent = String(Boolean(overrides.accent || overrides['on-accent']));
    for (const [token] of colors) {
      const property = '--theme-' + token;
      if (overrides[token]) root.style.setProperty(property, overrides[token]);
      else root.style.removeProperty(property);
    }
    syncLibraryFont();
    renderControls();
    document.dispatchEvent(new Event('cc:appearance'));
  }

  function select(patch) {
    state = sanitize({...state, ...patch});
    let saved = false;
    try {
      localStorage.setItem(key, JSON.stringify(state));
      saved = true;
    } catch (_) { /* A blocked store still permits a preview on this page. */ }
    apply();
    const note = document.getElementById('appearance-note');
    if (note) note.textContent = saved ? 'Saved in this browser.' :
      'Preview only. This browser blocked saving your preference.';
  }

  try { state = decode(localStorage.getItem(key)); } catch (_) { /* Defaults. */ }
  apply();
  system.addEventListener('change', () => { if (state.theme === 'system' || state.theme === 'cupertino') apply(); });
  window.addEventListener('storage', event => {
    if (event.key !== key && event.key !== null) return;
    if (event.storageArea !== window.localStorage) return;
    state = decode(event.newValue);
    apply();
  });

  document.addEventListener('DOMContentLoaded', () => {
    const panel = document.querySelector('.appearance-panel');
    if (!panel) return;
    const font = panel.querySelector('#dashboard-font');
    const density = panel.querySelector('#appearance-density');
    const corners = panel.querySelector('#appearance-corners');
    const renderPalette = setupPalette(panel);
    const renderSearch = setupSearch(panel);
    const timerFont = panel.querySelector('#dashboard-timer-font');
    const balanceFont = panel.querySelector('#dashboard-balance-font');
    const themeName = panel.querySelector('#appearance-current-theme');
    const activeFont = panel.querySelector('#font-library-active');
    const topBar = panel.querySelector('#dashboard-top-bar');
    const motion = panel.querySelector('#rain-motion');
    const pause = panel.querySelector('#rain-pause');
    const choices = [...panel.querySelectorAll('input[name="dashboard-theme"]')];
    renderControls = () => {
      font.value = state.font === 'library' ? '' : state.font;
      activeFont.textContent = state.font === 'library' ? 'Current library font: ' + state.libraryFont.name : '';
      activeFont.hidden = state.font !== 'library';
      topBar.value = state.topBar;
      timerFont.value = state.timerFont;
      balanceFont.value = state.balanceFont;
      density.value = state.density;
      corners.value = state.corners;
      renderPalette();
      renderSearch();
      font.options[0].textContent = state.theme === 'cupertino'
        ? 'Theme default (Apple system font)' : 'Original (Helvetica + IBM Plex Mono)';
      motion.hidden = state.theme !== 'rain-glass-live';
      pause.checked = state.rainPaused;
      for (const choice of choices) choice.checked = choice.value === state.theme;
      const chosen = choices.find(choice => choice.checked)?.closest('label');
      themeName.textContent = chosen?.querySelector('.appearance-palette-name')?.textContent ||
        chosen?.querySelector('.appearance-card')?.textContent?.trim() || '';
    };
    for (const choice of choices) choice.addEventListener('change', () => {
      if (choice.checked) select({theme: choice.value});
    });
    density.addEventListener('change', () => select({density: density.value}));
    corners.addEventListener('change', () => select({corners: corners.value}));
    font.addEventListener('change', () => select({font: font.value}));
    timerFont.addEventListener('change', () => select({timerFont: timerFont.value}));
    balanceFont.addEventListener('change', () => select({balanceFont: balanceFont.value}));
    topBar.addEventListener('change', () => select({topBar: topBar.value}));
    pause.addEventListener('change', () => select({rainPaused: pause.checked}));
    panel.querySelector('#appearance-reset').addEventListener('click', () => {
      select({theme: 'original', font: 'original', timerFont: 'theme', balanceFont: 'interface', density: 'theme', corners: 'theme', palettes: {}, rainPaused: false, topBar: 'theme', libraryFont: null});
    });
    setupLibrary(panel);
    panel.hidden = false;
    renderControls();
  });

  function setupSearch(panel) {
    const search = panel.querySelector('#appearance-search');
    const group = panel.querySelector('#appearance-group');
    const count = panel.querySelector('#appearance-preset-count');
    const sections = [...panel.querySelectorAll('.appearance-collection')];
    const update = () => {
      const query = search.value.trim().toLowerCase();
      let shown = 0;
      for (const section of sections) {
        const active = group.value === 'all' || group.value === section.getAttribute('aria-labelledby');
        let matches = 0;
        for (const choice of section.querySelectorAll('.appearance-choice')) {
          choice.hidden = !active || !choice.textContent.toLowerCase().includes(query);
          if (!choice.hidden) matches++;
        }
        section.hidden = matches === 0;
        shown += matches;
      }
      const text = shown ? shown + (shown === 1 ? ' preset' : ' presets') : 'No matching presets.';
      if (text !== count.textContent) count.textContent = text;
    };
    search.addEventListener('input', update);
    group.addEventListener('change', update);
    return update;
  }

  function setupPalette(panel) {
    const box = panel.querySelector('#appearance-colors');
    const badge = panel.querySelector('#appearance-custom-status');
    const reset = panel.querySelector('#appearance-palette-reset');
    const warning = panel.querySelector('#appearance-contrast');
    const controls = new Map();
    for (const [group, groupColors] of colorGroups) {
      const fields = document.createElement('fieldset');
      const heading = document.createElement('legend');
      heading.textContent = group;
      fields.append(heading);
      for (const [token, label, fallback] of groupColors) {
        const field = document.createElement('label');
        const name = document.createElement('span');
        name.textContent = label;
        const input = document.createElement('input');
        input.type = 'color';
        input.dataset.paletteColor = token;
        const code = document.createElement('code');
        code.setAttribute('aria-hidden', 'true');
        field.append(name, input, code);
        fields.append(field);
        controls.set(token, {input, code, fallback});
        input.addEventListener('change', () => {
          const key = paletteKey();
          select({palettes: {...state.palettes, [key]: {...state.palettes[key], [token]: input.value}}});
        });
      }
      box.append(fields);
    }
    reset.addEventListener('click', () => {
      const next = {...state.palettes};
      delete next[paletteKey()];
      select({palettes: next});
    });
    const light = hex => [1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255)
      .map(v=>v<=.04045 ? v/12.92 : ((v+.055)/1.055)**2.4)
      .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
    const contrast = (a,b) => (Math.max(light(a),light(b))+.05)/(Math.min(light(a),light(b))+.05);
    return () => {
      const current = getComputedStyle(document.documentElement);
      for (const [token, {input, code, fallback}] of controls) {
        let value = current.getPropertyValue('--theme-' + token).trim();
        if (/^#[0-9a-f]{3}$/i.test(value)) value = '#' + [...value.slice(1)].map(char=>char+char).join('');
        input.value = hexColor.test(value) ? value : fallback;
        code.textContent = input.value.toUpperCase();
      }
      const count = Object.keys(state.palettes[paletteKey()] || {}).length;
      badge.textContent = count ? count + (count === 1 ? ' color changed' : ' colors changed') : 'Base colors';
      reset.disabled = !count;
      const value = key => controls.get(key).input.value;
      const poor = count && [['ink','canvas'],['ink','paper'],['muted','paper'],['accent','paper'],['on-accent','accent']]
        .some(([a,b])=>contrast(value(a),value(b))<4.5);
      warning.hidden = !poor;
      warning.textContent = poor ? 'Some text colors may be hard to read. Aim for at least 4.5:1 contrast.' : '';
    };
  }

  function setupLibrary(panel) {
    const details = panel.querySelector('#font-library');
    const list = panel.querySelector('#font-library-choice');
    const search = panel.querySelector('#font-library-search');
    const category = panel.querySelector('#font-library-category');
    const form = panel.querySelector('#font-library-form');
    const applyButton = panel.querySelector('#font-library-apply');
    const status = panel.querySelector('#font-library-status');
    let entries = null, fetching = false, installing = false;

    function rebuild() {
      const previous = list.value || state.libraryFont?.id;
      const query = search.value.trim().toLocaleLowerCase();
      const filtered = (entries || []).filter(row =>
        (!category.value || row.category === category.value) &&
        (!query || row.name.toLocaleLowerCase().includes(query)));
      list.replaceChildren(new Option('Choose a font…',''));
      for (const row of filtered) list.append(new Option(row.name,row.id));
      if (filtered.some(row => row.id === previous)) list.value = previous;
      list.disabled = installing || !filtered.length;
      applyButton.disabled = installing || !list.value;
      status.textContent = filtered.length ? filtered.length + ' fonts available.' : 'No fonts match those filters.';
    }
    details.addEventListener('toggle', async () => {
      if (!details.open || entries || fetching) return;
      fetching = true;
      status.textContent = 'Loading the catalog…';
      try {
        const response = await fetch('/api/font-library', {credentials:'same-origin', cache:'no-store'});
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (!Array.isArray(result.fonts)) throw new Error();
        entries = result.fonts.filter(row => typeof row?.id === 'string' && libraryId.test(row.id) &&
          typeof row.name === 'string' && typeof row.category === 'string' && ['400','400 700'].includes(row.weight));
        for (const value of [...new Set(entries.map(row => row.category))].sort()) category.append(new Option(value,value));
        rebuild();
      } catch (_) {
        status.textContent = 'Could not load the library. Built-in fonts are still available.';
      } finally { fetching = false; }
    });
    search.addEventListener('input', rebuild);
    category.addEventListener('change', rebuild);
    list.addEventListener('change', () => { applyButton.disabled = installing || !list.value; });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const font = entries?.find(row => row.id === list.value);
      if (!font || installing) return;
      installing = true;
      applyButton.disabled = true;
      list.disabled = true;
      search.disabled = true;
      category.disabled = true;
      status.textContent = 'Preparing ' + font.name + '…';
      try {
        const response = await fetch('/api/font-library', {
          method:'POST',credentials:'same-origin',referrerPolicy:'same-origin',
          headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},
          body:JSON.stringify({id:font.id}),
        });
        const result = await response.json();
        if (!response.ok || result.installed !== font.id) throw new Error(result.error || 'Could not prepare this font.');
        select({font:'library', libraryFont:font});
        status.textContent = font.name + ' is ready.';
      } catch (error) {
        status.textContent = error.message || 'Could not prepare this font.';
      } finally {
        installing = false;
        applyButton.disabled = !list.value;
        list.disabled = false;
        search.disabled = false;
        category.disabled = false;
      }
    });
  }
})();
