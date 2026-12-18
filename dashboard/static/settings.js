'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const finite = n => typeof n === 'number' && Number.isFinite(n);
  const labelize = s => s.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
  let scheduleQuery = '';
  let state, saving = false, statusRequestInFlight = false;
  const fallbackDiscordURL = "https://discord.com/developers/applications";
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
  async function request(path, body, signal) {
    const response = await fetch(path, {
      credentials: 'same-origin',
      referrerPolicy: 'same-origin',
      cache: 'no-store',
      signal,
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

  // Keep minutes as the API unit; the selector is only a display/input choice.
  const intervalUnits = { minutes: 1, hours: 60, days: 1440 };
  const minimumInterval = 0.000001, maximumInterval = 525600;
  const intervalRead = new WeakMap();
  function intervalField(name, label, minutes, context) {
    const initialUnit = minutes % 1440 === 0 ? 'days' : minutes % 60 === 0 ? 'hours' : 'minutes';
    const initialValue = minutes / intervalUnits[initialUnit];
    const input = el('input', { type: 'number', name, value: initialValue, step: 'any', required: true,
      'aria-label': context + ' ' + label.toLowerCase() });
    const unit = el('select', { name: name + ':unit', 'aria-label': context + ' interval unit' },
      Object.keys(intervalUnits).map(value => el('option', { value, selected: value === initialUnit }, value)));
    function updateLimits() {
      const multiplier = intervalUnits[unit.value];
      input.min = minimumInterval / multiplier;
      input.max = maximumInterval / multiplier;
    }
    updateLimits();
    unit.addEventListener('change', updateLimits);
    intervalRead.set(input, () => {
      const amount = input.valueAsNumber;
      if (amount === initialValue && unit.value === initialUnit) return minutes;
      const converted = amount * intervalUnits[unit.value];
      if (!finite(converted) || converted < minimumInterval || converted > maximumInterval)
        throw new Error(context + ' interval must be positive and no longer than 365 days.');
      return converted;
    });
    return el('div', { class: 'interval-field' }, el('span', { class: 'interval-label' }, label),
      el('div', { class: 'interval-controls' }, input, unit));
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
      const valueContext = label;
      const fields = collection.map(([key, value]) => {
        const name = section + ':' + key;
        const label = labelize(key);
        if (typeof value === 'boolean') return el('label', { class: 'field checkbox' }, el('input', { type: 'checkbox', name, checked: value }), label);
        if (finite(value) && key === 'interval_minutes') return intervalField(name, 'Run every', value, valueContext);
        if (finite(value)) return field(name, label, { type: 'number', step: section === 'bot' ? '1' : 'any',
          min: key === 'loop_stagger_seconds' ? 0 : 1, max: section === 'bot' ? 86400 : 525600, value, required: true });
        if (Array.isArray(value)) return selectField(label, el('textarea', { name, rows: 3 }, JSON.stringify(value)));
        return field(name, label, { type: 'text', value });
      });
      fieldsets.push(el('fieldset', {}, el('legend', {}, label), el('div', { class: 'config-grid' }, fields)));
    }
    if (Array.isArray(config.casinos) && config.casinos.length) {
      const rows = config.casinos.map(item => el('div', { class: 'casino-config',
        'data-name': (item.display_name || item.key).toLowerCase() + ' ' + item.key.toLowerCase() },
        el('label', { class: 'field checkbox' }, el('input', { type: 'checkbox', name: 'enabled:' + item.key, checked: !!item.enabled }), item.display_name || item.key),
        intervalField('interval:' + item.key, 'Check every', item.interval_minutes ?? 1440, item.display_name || item.key)));
      const search = el('input', {type:'search', id:'schedule-search', value:scheduleQuery,
        placeholder:'Filter casinos', autocomplete:'off'});
      const count = el('span', {role:'status',class:'schedule-count'});
      function filterSchedule() {
        scheduleQuery = search.value;
        const query = scheduleQuery.trim().toLowerCase();
        let shown = 0;
        for (const row of rows) {
          row.hidden = !row.dataset.name.includes(query) && !row.querySelector('input:invalid');
          if (!row.hidden) shown++;
        }
        count.textContent = shown + ' of ' + rows.length + (rows.length === 1 ? ' site' : ' sites');
      }
      search.addEventListener('input',filterSchedule);
      filterSchedule();
      fieldsets.push(el('fieldset', {}, el('legend', {}, 'Casino schedule'),
        el('div', {class:'schedule-filter'}, el('label', {class:'site-filter'},
          el('span', {class:'visually-hidden'}, 'Filter casino schedule'), search), count), rows));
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
          else if (finite(current)) group[key] = intervalRead.has(input) ? intervalRead.get(input)() : input.valueAsNumber;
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
        interval_minutes: intervalRead.get(controls.namedItem('interval:' + item.key))?.() ?? item.interval_minutes,
      }));
      await save('/api/config', { config }, 'Settings saved to TOML.');
    } catch (error) { setNotice(error.message, true); }
  }

  let discordDisabled = false;
  function updateDiscordStatus(discord) {
    if (discord !== undefined) discordDisabled = discord?.discord_enabled === false;
    const lamp = $('discord-light');
    const link = $('discord-link');
    lamp.hidden = link.hidden = discordDisabled;
    $('discord-disabled').hidden = !discordDisabled;
    if (discordDisabled) return;
    const connected = discord?.connected;
    const label = connected === true ? 'Discord connected' :
      connected === false ? 'Discord disconnected' : 'Discord status unknown';
    if (lamp.title !== label) {
      lamp.title = label;
      lamp.setAttribute('aria-label', label);
      lamp.classList.toggle('online', connected === true);
      lamp.classList.toggle('unknown', typeof connected !== 'boolean');
    }

    // A temporary failed read does not discard the last valid invite.
    if (discord === undefined) return;
    let href = fallbackDiscordURL;
    try {
      const invite = new URL(discord?.invite);
      if (invite.protocol === 'https:' && !invite.username && !invite.password && !invite.port &&
          ['discord.com', 'www.discord.com', 'discord.gg'].includes(invite.hostname)) href = invite.href;
    } catch (_) { /* No Discord invite was configured. */ }
    link.href = href;
  }

  async function loadStatus({ initial = false } = {}) {
    if (statusRequestInFlight || (!initial && document.hidden)) return;
    statusRequestInFlight = true;
    try {
      const next = await request('/api/state', undefined, AbortSignal.timeout(6000));
      updateDiscordStatus(next.discord);
      // Never rebuild a working form during status polling: the user may be editing it.
      if (!state) {
        state = next;
        renderConfig();
        $('notice').hidden = true;
      }
    } catch (error) {
      updateDiscordStatus(undefined);
      if (!state && initial) {
        setNode('config-form', el('p', { class: 'empty' }, 'Settings could not be loaded. Reconnecting…'));
        setNotice(error.message, true);
      }
    } finally {
      statusRequestInFlight = false;
    }
  }

  $('config-form').addEventListener('submit', submitConfig);
  void loadStatus({ initial: true });
  window.setInterval(loadStatus, 20000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) void loadStatus();
  });
})();
