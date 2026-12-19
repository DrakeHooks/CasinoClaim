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
  let renderControls = () => {};
  let loadedFace, requestedFace;
  let state = sanitize(null);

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
      rainPaused: raw?.rainPaused === true,
      topBar: topBars.has(raw?.topBar) ? raw.topBar : 'theme',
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
    document.documentElement.dataset.topBar = state.topBar === 'theme'
      ? (state.theme === 'cupertino' ? 'cupertino' : 'classic') : state.topBar;
    document.documentElement.dataset.rainPaused = String(state.rainPaused);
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
  system.addEventListener('change', () => { if (state.theme === 'system') apply(); });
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
    const timerFont = panel.querySelector('#dashboard-timer-font');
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
      font.options[0].textContent = state.theme === 'cupertino'
        ? 'Theme default (Apple system font)' : 'Original (Helvetica + IBM Plex Mono)';
      motion.hidden = state.theme !== 'rain-glass-live';
      pause.checked = state.rainPaused;
      for (const choice of choices) choice.checked = choice.value === state.theme;
    };
    for (const choice of choices) choice.addEventListener('change', () => {
      if (choice.checked) select({theme: choice.value});
    });
    font.addEventListener('change', () => select({font: font.value}));
    timerFont.addEventListener('change', () => select({timerFont: timerFont.value}));
    topBar.addEventListener('change', () => select({topBar: topBar.value}));
    pause.addEventListener('change', () => select({rainPaused: pause.checked}));
    panel.querySelector('#appearance-reset').addEventListener('click', () => {
      select({theme: 'original', font: 'original', timerFont: 'theme', rainPaused: false, topBar: 'theme', libraryFont: null});
    });
    setupLibrary(panel);
    panel.hidden = false;
    renderControls();
  });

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
