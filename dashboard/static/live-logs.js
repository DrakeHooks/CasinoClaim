'use strict';

(() => {
  const severity = Object.freeze({DEBUG: 10, INFO: 20, WARNING: 30, ERROR: 40, CRITICAL: 50});
  const levelLabels = Object.freeze({DEBUG: 'Debug', INFO: 'Info', WARNING: 'Warning', ERROR: 'Error', CRITICAL: 'Critical'});
  const list = document.getElementById('logs-list');
  const scroller = document.getElementById('logs-scroll');
  const empty = document.getElementById('logs-empty');
  const connection = document.getElementById('logs-connection');
  const filter = document.getElementById('log-severity');
  const latest = document.getElementById('logs-latest');
  const preference = () => window.CCDashboardPrefs.get();
  const makeClock = () => new Intl.DateTimeFormat(undefined, {hour: '2-digit', minute: '2-digit',
    second: '2-digit', hourCycle: preference().clock === '12' ? 'h12' : 'h23'});
  let clock = makeClock();
  filter.value = preference().logLevel;
  const dateTime = new Intl.DateTimeFormat(undefined, {dateStyle: 'medium', timeStyle: 'medium'});
  const maxRows = 200;
  const liveInterval = () => preference().refresh === 'quiet' ? 6000 : 1500;
  let cursor = 0, stream = '', rows = [], requestPending = false, failures = 0, timer, online = false;

  function node(tag, className, text) {
    const item = document.createElement(tag);
    item.className = className;
    item.textContent = text;
    return item;
  }

  function rowElement(row) {
    const date = new Date(row.timestamp);
    const validDate = Number.isFinite(date.getTime());
    const time = node('time', 'log-time', validDate ? clock.format(date) : '—');
    if (validDate) {
      time.dateTime = date.toISOString();
      time.title = dateTime.format(date);
    }
    const line = node('li', 'log-row', '');
    line.dataset.logId = String(row.id);
    line.dataset.level = row.level.toLowerCase();
    const text = node('span', 'log-copy', '');
    if (row.source) text.append(node('span', 'log-source', row.source));
    text.append(node('span', 'log-message', row.message));
    line.append(time, node('span', 'log-level', levelLabels[row.level]), text);
    return line;
  }

  const visibleRow = row => severity[row.level] >= Number(filter.value);
  const following = () => scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop < 24;

  function jump() {
    scroller.scrollTop = scroller.scrollHeight;
    latest.hidden = true;
  }

  function emptyState() {
    empty.hidden = list.childElementCount > 0;
    if (empty.hidden) return;
    empty.textContent = rows.length ? 'No events at this severity.' :
      online ? 'Waiting for bot activity…' : 'Waiting for the log feed…';
  }

  function update(newRows, reset) {
    const follow = reset || following();
    const previousScroll = scroller.scrollTop;
    const firstNew = reset ? null : [...list.children].find(item =>
      item.offsetTop + item.offsetHeight >= previousScroll && Number(item.dataset.logId) >= rows[0]?.id);
    const anchorTop = firstNew?.offsetTop;
    if (reset) list.replaceChildren();
    while (list.firstElementChild && Number(list.firstElementChild.dataset.logId) < rows[0]?.id) {
      list.firstElementChild.remove();
    }
    const fragment = document.createDocumentFragment();
    for (const row of newRows) if (visibleRow(row)) fragment.append(rowElement(row));
    list.append(fragment);
    emptyState();
    if (follow) jump();
    else if (firstNew?.isConnected && anchorTop !== undefined) {
      scroller.scrollTop = previousScroll + firstNew.offsetTop - anchorTop;
    }
    latest.hidden = following();
  }

  function status(mode) {
    if (connection.dataset.status === mode) return;
    connection.dataset.status = mode;
    connection.textContent = mode === 'live' ? 'Live' : 'Reconnecting';
  }

  async function poll() {
    if (requestPending || document.hidden) return;
    requestPending = true;
    try {
      const response = await fetch('/api/logs?after=' + cursor + (stream ? '&stream=' + encodeURIComponent(stream) : ''), {
        credentials: 'same-origin', cache: 'no-store', referrerPolicy: 'same-origin',
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error('Log feed unavailable');
      const data = await response.json();
      if (!Array.isArray(data.entries) || typeof data.stream !== 'string' ||
          !Number.isSafeInteger(data.cursor) || data.cursor < 0) throw new Error('Invalid log feed');
      const reset = stream !== data.stream;
      if (reset) {
        rows = [];
        cursor = 0;
        stream = data.stream;
      }
      const incoming = [];
      // Trust neither string markup nor level keys coming from the server.
      for (const row of data.entries.slice(-maxRows)) {
        if (!row || !Number.isSafeInteger(row.id) || row.id <= cursor ||
            !Object.hasOwn(severity, row.level) || typeof row.message !== 'string') continue;
        cursor = row.id;
        incoming.push({
          id: row.id, level: row.level, message: row.message.slice(0, 400),
          source: typeof row.source === 'string' ? row.source.slice(0, 64) : '',
          timestamp: typeof row.timestamp === 'string' ? row.timestamp.slice(0, 40) : '',
        });
      }
      cursor = Math.max(cursor, data.cursor);
      rows = rows.concat(incoming).slice(-maxRows);
      online = true;
      failures = 0;
      status('live');
      if (reset || incoming.length) update(incoming, reset);
      else emptyState();
    } catch (_) {
      online = false;
      failures = Math.min(6, failures + 1);
      status('offline');
      emptyState();
    } finally {
      requestPending = false;
      if (!document.hidden) timer = setTimeout(poll, Math.min(15000, liveInterval() * 1.65 ** failures));
    }
  }

  document.addEventListener('cc:preferences', () => {
    clock = makeClock();
    filter.value = preference().logLevel;
    update(rows, true);
    clearTimeout(timer);
    if (!document.hidden) void poll();
  });
  filter.addEventListener('change', () => update(rows, true));
  latest.addEventListener('click', jump);
  scroller.addEventListener('scroll', () => { latest.hidden = following(); }, {passive: true});
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (!document.hidden) void poll();
  });
  void poll();
})();
