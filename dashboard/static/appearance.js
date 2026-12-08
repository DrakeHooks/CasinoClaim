'use strict';

// Apply before first paint. Preferences are local to this browser and origin.
(() => {
  const key = 'casinoclaim.appearance.v1';
  const themes = new Set(['original', 'system', 'dark', 'graphite', 'dracula', 'nord',
    'gruvbox', 'tokyo-night', 'catppuccin', 'one-dark', 'solarized-dark', 'github-dark',
    'rose', 'latte', 'solarized-light', 'paper', 'ocean', 'lavender', 'high-contrast',
    'hot-pink', 'pink-terminal', 'strawberry-milk', 'cloud-study', 'moss-station',
    'rain-on-glass', 'dusk-film', 'oat-ink', 'mint-console', 'after-hours']);
  const fonts = new Set(['original', 'inter', 'plex-sans', 'manrope', 'work-sans',
    'source-serif', 'jetbrains', 'plex-mono', 'system', 'georgia']);
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  let renderControls = () => {};
  let state = sanitize(null);

  function sanitize(raw) {
    return {
      theme: themes.has(raw?.theme) ? raw.theme : 'original',
      font: fonts.has(raw?.font) ? raw.font : 'original',
    };
  }

  function decode(raw) {
    try { return sanitize(JSON.parse(raw)); } catch (_) { return sanitize(null); }
  }

  function apply() {
    document.documentElement.dataset.theme =
      state.theme === 'system' ? (system.matches ? 'dark' : 'original') : state.theme;
    document.documentElement.dataset.dashboardFont = state.font;
    renderControls();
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
    const choices = [...panel.querySelectorAll('input[name="dashboard-theme"]')];
    renderControls = () => {
      font.value = state.font;
      for (const choice of choices) choice.checked = choice.value === state.theme;
    };
    for (const choice of choices) choice.addEventListener('change', () => {
      if (choice.checked) select({theme: choice.value});
    });
    font.addEventListener('change', () => select({font: font.value}));
    panel.querySelector('#appearance-reset').addEventListener('click', () => {
      select({theme: 'original', font: 'original'});
    });
    panel.hidden = false;
    renderControls();
  });
})();
