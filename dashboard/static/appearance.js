'use strict';

// Apply before first paint. Preferences are local to this browser and origin.
(() => {
  const key = 'casinoclaim.appearance.v1';
  const themes = new Set(['original', 'system', 'cupertino', 'dark', 'graphite', 'dracula', 'nord',
    'gruvbox', 'tokyo-night', 'catppuccin', 'one-dark', 'solarized-dark', 'github-dark',
    'rose', 'latte', 'solarized-light', 'paper', 'ocean', 'lavender', 'high-contrast',
    'hot-pink', 'pink-terminal', 'strawberry-milk', 'cloud-study', 'moss-station',
    'rain-on-glass', 'rain-glass-live', 'dusk-film', 'oat-ink', 'mint-console', 'after-hours']);
  const fonts = new Set(['original', 'inter', 'plex-sans', 'manrope', 'work-sans',
    'source-serif', 'jetbrains', 'plex-mono', 'system', 'georgia']);
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  let renderControls = () => {};
  let state = sanitize(null);

  function sanitize(raw) {
    return {
      theme: themes.has(raw?.theme) ? raw.theme : 'original',
      font: fonts.has(raw?.font) ? raw.font : 'original',
      rainPaused: raw?.rainPaused === true,
    };
  }

  function decode(raw) {
    try { return sanitize(JSON.parse(raw)); } catch (_) { return sanitize(null); }
  }

  function apply() {
    document.documentElement.dataset.theme =
      state.theme === 'system' ? (system.matches ? 'dark' : 'original') : state.theme;
    document.documentElement.dataset.dashboardFont = state.font;
    document.documentElement.dataset.rainPaused = String(state.rainPaused);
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
    const motion = panel.querySelector('#rain-motion');
    const pause = panel.querySelector('#rain-pause');
    const choices = [...panel.querySelectorAll('input[name="dashboard-theme"]')];
    renderControls = () => {
      font.value = state.font;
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
    pause.addEventListener('change', () => select({rainPaused: pause.checked}));
    panel.querySelector('#appearance-reset').addEventListener('click', () => {
      select({theme: 'original', font: 'original', rainPaused: false});
    });
    panel.hidden = false;
    renderControls();
  });
})();
