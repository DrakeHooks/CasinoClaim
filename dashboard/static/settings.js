'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const finite = n => typeof n === 'number' && Number.isFinite(n);
  const labelize = s => s.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  let state, saving = false;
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

  function setNode(id, node) { $(id).replaceChildren(...(Array.isArray(node) ? node : [node])); }
  function setNotice(message, error = false) {
    const notice = $('notice');
    notice.textContent = message;
    notice.classList.toggle('error', error);
    notice.hidden = false;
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

  async function save(path, body, message) {
    if (saving) return;
    saving = true;
    const submit = $('config-form').querySelector('[type="submit"]');
    if (submit) submit.disabled = true;
    try {
      state = await request(path, body);
      renderConfig();
      setNotice(message);
    } catch (error) {
      setNotice(error.message, true);
    } finally {
      if (submit) submit.disabled = false;
      saving = false;
    }
  }
  function field(name, label, attrs = {}, hint) {
    return el('label', { class: 'field' }, label, el('input', { name, ...attrs }), hint ? el('small', {}, hint) : null);
  }
  function selectField(label, control) { return el('label', { class: 'field' }, label, control); }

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

  $('config-form').addEventListener('submit', submitConfig);
  request('/api/state').then(data => { state = data; renderConfig(); }).catch(error => {
    setNode('config-form', el('p', { class: 'empty' }, 'Settings could not be loaded. Reload the page to retry.'));
    setNotice(error.message, true);
  });
})();
