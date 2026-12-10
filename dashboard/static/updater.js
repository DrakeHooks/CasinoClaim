'use strict';

(() => {
  const action = document.getElementById('update-action');
  const note = document.getElementById('update-status');
  if (!action || !note) return;

  const busyPhases = new Set(['queued','checking','installing']);
  const help = 'https://github.com/DrakeHooks/CasinoClaim/blob/testing/docs/dashboard-updater.md';
  let state, pending = false, started = 0, activeJob = null, installing = false, pollInFlight = false;
  let interact = false, submitting = false, sequence = 0, pollTimer;

  function message(text, setup = false) {
    note.replaceChildren();
    if (text) note.append(text);
    if (setup) {
      const link = document.createElement('a');
      link.href = help;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'One-time setup';
      note.append(' ', link);
    }
    note.hidden = !text;
  }

  function render() {
    const phase = state?.phase;
    const waiting = busyPhases.has(phase) || pending;
    action.disabled = waiting;
    action.dataset.ready = String(phase === 'ready' && !waiting);
    if (waiting) action.textContent = installing || phase === 'installing' ? 'Installing…' : 'Checking…';
    else if (phase === 'ready' && state.available && state.image) action.textContent = 'Install ' + state.available;
    else action.textContent = 'Check for update';

    if (!interact && (phase === 'offline' || phase === 'idle' || !phase)) {
      message('');
    } else if (phase === 'offline' && !waiting) {
      message('Updates need the host helper running in your LXC.', true);
    } else if (waiting) {
      message(installing || phase === 'installing' ? 'Restarting the bot. This tab will reconnect automatically.' :
        'Checking and downloading the build in the background. The bot stays running.');
    } else if (phase === 'ready') {
      message(state.available + ' is downloaded. Install briefly restarts the bot; this page stays open.');
    } else if (phase === 'current') {
      message('You’re up to date' + (state.current ? ' · ' + state.current : '') + '.');
    } else if (phase === 'installed') {
      message('Installed ' + (state.current || 'the update') + '. The dashboard is back online.');
    } else if (phase === 'rolled_back') {
      message('The new build didn’t start cleanly. Your previous build is back online.');
    } else if (phase === 'recovery_needed') {
      message('The updater couldn’t verify recovery. Check the bot in the LXC before retrying.');
    } else if (phase === 'error') {
      message('The updater couldn’t complete that request. Check again or review the updater log in the LXC.');
    } else {
      message('');
    }
  }

  async function request(body) {
    const args = {credentials:'same-origin', cache:'no-store', signal:AbortSignal.timeout(6000)};
    if (body) Object.assign(args, {method:'POST',
      headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'}, body:JSON.stringify(body)});
    const response = await fetch('/api/update', args);
    if (!response.ok) {
      const info = await response.json().catch(()=>({}));
      const error = new Error(info.error || 'Update status is temporarily unavailable.');
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  async function poll() {
    if (pollInFlight || submitting || (document.hidden && !pending)) return;
    pollInFlight = true;
    const marker = sequence;
    try {
      const next = await request();
      if (marker !== sequence || submitting) return;
      if (next.phase === 'installing') installing = true;
      if (pending && Date.now() - started < 620000 &&
          (!next.enabled || (activeJob && next.job !== activeJob))) {
        if (installing) message('Waiting for the dashboard to reconnect. Leave this tab open.');
        return;
      }
      state = next;
      if (!pending && busyPhases.has(state.phase)) started = Date.now();
      pending = busyPhases.has(state.phase);
      if (!pending) {
        activeJob = null;
        installing = false;
      }
      render();
    } catch (_) {
      if (marker !== sequence || submitting) return;
      if (installing && Date.now() - started < 620000) {
        message('Waiting for the dashboard to reconnect. Leave this tab open.');
      } else if (pending && Date.now() - started >= 620000) {
        pending = false;
        activeJob = null;
        installing = false;
        state = null;
        render();
        message('Still can’t reach the updater. Check the bot status in 104 before retrying.');
      }
    } finally {
      pollInFlight = false;
    }
  }

  action.addEventListener('click', async () => {
    if (pending || busyPhases.has(state?.phase)) return;
    interact = true;
    if (state?.enabled === false) {
      render();
      await poll();
      return;
    }
    installing = state?.phase === 'ready' && !!state.image;
    const body = installing ? {action:'install', image:state.image} : {action:'check'};
    const was = state;
    pending = true;
    submitting = true;
    sequence++;
    started = Date.now();
    activeJob = null;
    render();
    try {
      state = await request(body);
      activeJob = state.job;
      render();
    } catch (error) {
      // The POST may have been accepted just before a proxy disconnect.
      // Never automatically submit it a second time.
      if (installing && (error.name === 'TypeError' || error.name === 'TimeoutError' || error.status >= 500)) {
        message('Install may have started. Waiting for the dashboard to reconnect.');
        return;
      }
      state = was;
      pending = false;
      installing = false;
      render();
      message(error.message);
    } finally {
      submitting = false;
      schedule(400);
    }
  });

  window.CCUpdater = Object.freeze({restarting:()=>installing && pending});
  function schedule(delay) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(async () => {
      await poll();
      schedule(pending ? 1500 : 7000);
    }, delay);
  }
  schedule(0);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) schedule(0); });
})();
