'use strict';

(() => {
  function initLiveView(tile, {standalone = false} = {}) {
    if (!tile) return null;
    const stage = tile.querySelector('.live-view-stage');
    const canvas = tile.querySelector('canvas');
    const placeholder = tile.querySelector('#live-view-placeholder');
    const status = tile.querySelector('#live-view-status');
    const button = tile.querySelector('#live-view-toggle');
    const fullLink = tile.querySelector('#live-view-open');
    const context = canvas.getContext('2d', {alpha:false});
    const supported = !!context && typeof createImageBitmap === 'function' &&
      typeof IntersectionObserver === 'function' && typeof AbortSignal.any === 'function' &&
      typeof AbortSignal.timeout === 'function';
    let enabled = standalone, armed = false, inView = false, request, timeout, notice = '';
    // Never store a frame in browser storage, a URL, or rendered page markup.
    function clearFrame() {
      if (!canvas.hidden) {
        canvas.hidden = true;
        canvas.width = canvas.height = 1;
      }
      placeholder.hidden = false;
    }
    const mounted = () => tile.isConnected && !tile.hidden;
    const canRun = () => supported && enabled && armed && mounted() && inView && !document.hidden;
    function renderStatus(message) {
      if (message && status.textContent !== message) status.textContent = message;
      button.textContent = standalone ? (armed ? 'Pause view' : 'Start view') :
        (armed ? 'Pause preview' : 'Start preview');
      if (fullLink) fullLink.hidden = !enabled || !supported;
      button.disabled = !enabled || !supported;
    }
    function stopPending() {
      clearTimeout(timeout);
      timeout = null;
      request?.abort();
      clearFrame();
    }
    function reconcile() {
      if (!mounted()) { armed = false; notice = ''; }
      if (!canRun()) {
        stopPending();
        renderStatus(!enabled ? (standalone ? notice || 'Enable Live Browser in the dashboard and reload this tab.' :
          'Save the layout to enable preview.') : !supported ? 'Preview not supported in this browser.' :
          armed ? 'Waiting for the preview to be in view…' : notice || 'Paused');
      } else if (!request && !timeout) {
        renderStatus('Connecting…');
        void loadFrame();
      }
    }
    async function loadFrame() {
      timeout = null;
      if (!canRun() || request) return;
      const controller = new AbortController();
      request = controller;
      let delay = 1000, bitmap;
      try {
        const result = await fetch('/api/live-view/frame', {
          cache:'no-store', credentials:'same-origin', referrerPolicy:'same-origin', redirect:'error',
          headers:{'X-Dashboard-Request':'1'},
          signal:AbortSignal.any([controller.signal, AbortSignal.timeout(4000)]),
        });
        if ([401,403,404].includes(result.status)) {
          armed = false;
          if (standalone) enabled = false;
          notice = standalone ? (result.status === 404
            ? 'Live Browser is disabled. Enable it in the dashboard and reload this tab.'
            : 'Access ended. Return to the dashboard to sign in.')
            : 'Preview unavailable. It may have been disabled.';
          clearFrame();
          renderStatus(notice);
          return;
        }
        if (!result.ok || result.headers.get('Content-Type')?.split(';')[0].toLowerCase() !== 'image/jpeg')
          throw new Error('Unavailable');
        const frame = await result.blob();
        if (!frame.size || frame.size > 2 * 1024 * 1024) throw new Error('Unsupported frame');
        if (!canRun() || controller.signal.aborted) return;
        bitmap = await createImageBitmap(frame);
        if (!canRun() || controller.signal.aborted) return;
        if (!bitmap.width || !bitmap.height || bitmap.width * bitmap.height > 12e6)
          throw new Error('Unsupported resolution');
        if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
          canvas.width = bitmap.width;
          canvas.height = bitmap.height;
        }
        context.drawImage(bitmap,0,0);
        canvas.hidden = false;
        placeholder.hidden = true;
        renderStatus('Live');
      } catch (_) {
        if (!controller.signal.aborted && canRun()) {
          clearFrame();
          delay = 3000;
          renderStatus('Waiting for the bot’s display…');
        }
      } finally {
        bitmap?.close();
        request = null;
        if (canRun()) timeout = setTimeout(loadFrame, controller.signal.aborted ? 100 : delay);
      }
    }
    if (supported) {
      const observer = new IntersectionObserver(([entry]) => {
        inView = entry.isIntersecting && entry.intersectionRatio >= 0.1;
        reconcile();
      }, {threshold:[0,0.1]});
      observer.observe(stage);
    }
    button.addEventListener('click', () => { if (!button.disabled) {
      armed = !armed; notice = ''; reconcile();
    }});
    document.addEventListener('visibilitychange', reconcile);
    window.addEventListener('pagehide', () => { armed = false; reconcile(); });
    return {reconcile, setEnabled(value) {
      enabled = value === true;
      if (!enabled) { armed = false; notice = ''; }
      reconcile();
    }};
  }
  window.CCLiveView = initLiveView;
  initLiveView(document.querySelector('[data-standalone-live-view]'), {standalone:true})?.reconcile();
})();
