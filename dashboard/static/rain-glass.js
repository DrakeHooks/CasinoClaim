'use strict';

/* Opt-in rain, painted from shapes and light; no images, downloads, or weather API.
   Condensation is painted once per view size. The separate motion layer is small,
   capped at ~22fps, and unmounted when leaving the palette. */
(() => {
  const root = document.documentElement;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let glass, still, dynamic, stillContext, liveContext, drops = [], sprites = [];
  let timer = 0, frame = 0, resizeTimer = 0;
  let width = 0, height = 0, scale = 1, last = 0, nextDrop = 0, nextEdge = 0;
  const now = () => performance.now();
  const active = () => root.dataset.theme === 'rain-glass-live';
  const canMove = () => glass && width > 0 && height > 0 && !document.hidden && !motion.matches && root.dataset.rainPaused !== 'true';
  const range = (min, max) => min + (max - min) * Math.random();

  function seeded(seed) {
    return () => {
      seed = (Math.imul(1664525,seed) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
  }
  const point = (context, x, y, rx, ry) => {
    context.beginPath();
    context.ellipse(x,y,rx,ry,0,0,2 * Math.PI);
    context.fill();
  };

  // A convex bead with a shaded rim, inverted light inside the lens, and two
  // restrained specular highlights. Aspect and asymmetry change with gravity.
  function lens(context, x, y, radius, aspect, tilt, brightness) {
    context.save();
    context.translate(x,y);
    context.rotate(tilt);
    context.scale(radius,radius * aspect);
    context.globalAlpha = brightness;
    const penumbra = context.createRadialGradient(.15,.21,.45,.17,.23,1.38);
    penumbra.addColorStop(0,'#090b0cdc');
    penumbra.addColorStop(.58,'#090b0c9e');
    penumbra.addColorStop(1,'#090b0c00');
    context.fillStyle = penumbra;
    point(context,.13,.18,1.38,1.38);

    context.beginPath();
    context.moveTo(-.16,-.96);
    context.bezierCurveTo(.40,-1.10,.92,-.60,.98,-.09);
    context.bezierCurveTo(1.10,.43,.58,.94,.12,.98);
    context.bezierCurveTo(-.46,1.11,-1.03,.63,-1.00,.10);
    context.bezierCurveTo(-1.10,-.36,-.68,-.92,-.16,-.96);
    context.closePath();
    const silhouette = context.createLinearGradient(-.48,-1,.51,1);
    silhouette.addColorStop(0,'#111416d9');
    silhouette.addColorStop(.27,'#4f55596e');
    silhouette.addColorStop(.53,'#262b2e58');
    silhouette.addColorStop(.80,'#929a9d9e');
    silhouette.addColorStop(1,'#dce3e7bc');
    context.fillStyle = silhouette;
    context.fill();
    context.lineWidth = .16;
    context.strokeStyle = '#1012149f';
    context.stroke();
    context.clip();
    const light = context.createRadialGradient(-.48,-.59,.055,-.30,-.50,.63);
    light.addColorStop(0,'#f6fbffcf');
    light.addColorStop(.27,'#e9f2f6a4');
    light.addColorStop(.62,'#e7edf027');
    light.addColorStop(1,'#e7edf000');
    context.fillStyle = light;
    point(context,-.31,-.47,.72,.59);
    context.fillStyle = '#f4f9fbbe';
    point(context,-.45,-.58,.19,.11);
    context.restore();
  }

  function streak(context, x, y, length, radius, alpha, drift) {
    const light = context.createLinearGradient(x,y-length,x,y);
    light.addColorStop(0,'rgba(237,242,245,0)');
    light.addColorStop(.7,`rgba(237,242,245,${alpha * .38})`);
    light.addColorStop(1,`rgba(237,242,245,${alpha})`);
    context.fillStyle = light;
    context.beginPath();
    context.moveTo(x + drift,y-length);
    context.quadraticCurveTo(x + drift * .52,y-length * .38,x + radius * .52,y);
    context.quadraticCurveTo(x,y+1,x-radius * .47,y);
    context.quadraticCurveTo(x + drift * .15,y-length * .48,x+drift,y-length);
    context.fill();
  }

  function makeSprites() {
    return [1.0,1.14,1.31].map((aspect,n) => {
      const sprite = document.createElement('canvas');
      sprite.width = sprite.height = 40;
      const ctx = sprite.getContext('2d');
      lens(ctx,20,20,9,aspect,(-1 + n) * .12,.89);
      return sprite;
    });
  }

  function geometry() {
    width = glass.clientWidth;
    height = glass.clientHeight;
    if (!width || !height) return;
    // Limit backing stores on high-DPI laptops and large displays.
    scale = Math.min(window.devicePixelRatio || 1,1.55,Math.sqrt(1700000 / (width * height)));
    for (const canvas of [still,dynamic]) {
      canvas.width = Math.max(1,Math.floor(width * scale));
      canvas.height = Math.max(1,Math.floor(height * scale));
    }
    for (const ctx of [stillContext,liveContext]) ctx.setTransform(scale,0,0,scale,0,0);
    drops = [];
    drawCondensation();
  }

  function drawCondensation() {
    // Fixed positions so a casual resize doesn't make the whole pane flicker.
    const wobble = seeded(4793);
    const cell = Math.max(width < 530 ? 36 : 33,Math.ceil(Math.sqrt(width * height / 850)));
    const count = Math.min(1100,Math.ceil(width/cell) * Math.ceil(height/cell));
    const cols = Math.ceil(width/cell);
    for (let n=0; n<count; n++) {
      const part = n % cols, row = Math.floor(n / cols);
      const x = (part + wobble()) * cell;
      const y = (row + wobble()) * cell;
      const size = wobble();
      const skew = wobble() - .5;
      const grouping = .5 + .5 * Math.sin(x*.013 + Math.cos(y*.018));
      if (wobble() > .92 - grouping * .28) continue;
      const radius = .60 + size ** 3.1 * 3.13;
      const alpha = (.51 + wobble() * .31) * (.94 - .16 * y / height);
      if (size > .93 && wobble() < .55) {
        streak(stillContext,x,y,13 + wobble()*45,radius,.13,skew*6);
      }
      lens(stillContext,x,y,radius, .83 + wobble()*.44,skew*.65,alpha);
      // Give sparsely clustered pinprick condensation a different scale.
      if (wobble() > .77) {
        lens(stillContext,x + 6 + wobble()*8,y + wobble()*9,.65 + wobble()*.48,1,0,.49);
      }
    }
  }

  function addDrop(time, edge) {
    if (drops.length >= (width < 560 ? 4 : 7)) return;
    let x = range(4,width-4);
    let y = range(12,height*.83);
    if (edge) {
      // Sample visible cards only when a new edge drip is due, never per frame.
      const ledges = [...document.querySelectorAll('#workbench > .widget:not([hidden])')].slice(0,24)
        .map(tile => tile.getBoundingClientRect())
        .filter(rect => rect.width >= 145 && rect.bottom > 110 && rect.bottom + 24 < height);
      if (!ledges.length || document.querySelector('.workbench.is-editing')) return;
      const rim = ledges[Math.floor(Math.random()*ledges.length)];
      x = Math.random() > .52 ? rim.right-range(19,45) : rim.left+range(19,45);
      y = rim.bottom - .4;
    }
    drops.push({ x,y,start:time, length:edge ? range(590,940) : range(2650,4300),
      distance:edge ? range(14,22) : range(30,100), radius:edge ? range(1.45,2.0) : range(1.3,2.7),
      trail:edge ? range(6,13) : range(13,31), lean: range(-2.9,2.9),
      sprite: Math.floor(range(0,sprites.length)), edge });
  }

  function paint(time) {
    liveContext.clearRect(0,0,width,height);
    drops = drops.filter(drop => time - drop.start < drop.length);
    for (const drop of drops) {
      const t = Math.max(0,(time-drop.start) / drop.length);
      const glide = t < .18 ? t * .12 : .0216 + (.9784 * ((t-.18)/.82) ** 1.45);
      const y = drop.y + glide * drop.distance;
      const x = drop.x + drop.lean * Math.sin(glide * 2.4);
      const amount = Math.min(1,t/.12,(1-t)/.26);
      const alpha = amount * (drop.edge ? .70 : .77);
      const trail = Math.min(drop.trail, glide * drop.distance * .81);
      liveContext.globalAlpha = 1;
      if (trail > 1) streak(liveContext,x,y,trail,drop.radius,.29*alpha,-drop.lean);
      const size = drop.radius * (40/9);
      liveContext.globalAlpha = alpha;
      liveContext.drawImage(sprites[drop.sprite],x-size/2,y-size/2,size,size);
    }
    liveContext.globalAlpha = 1;
  }

  function loop() {
    if (timer || frame || !canMove()) return;
    timer = window.setTimeout(() => {
      timer = 0;
      if (!canMove()) return;
      frame = requestAnimationFrame(time => {
        frame = 0;
        if (!canMove()) return;
        if (time - last >= 38) {
          if (time >= nextDrop) {
            addDrop(time,false);
            nextDrop = time + range(1450,2850);
          }
          if (time >= nextEdge) {
            addDrop(time,true);
            nextEdge = time + range(6500,10500);
          }
          if (drops.length || dynamic.dataset.rainVisible === 'true') paint(time);
          const visible = String(drops.length > 0);
          if (dynamic.dataset.rainVisible !== visible) dynamic.dataset.rainVisible = visible;
          last = time;
        }
        loop();
      });
    },45);
  }
  function stop() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    timer = frame = 0;
    drops = [];
    if (dynamic) dynamic.dataset.rainVisible = 'false';
    liveContext?.clearRect(0,0,width,height);
  }

  function sync() {
    if (!active()) {
      stop();
      clearTimeout(resizeTimer);
      glass?.remove();
      glass = still = dynamic = stillContext = liveContext = null;
      sprites = [];
      return;
    }
    if (!glass) {
      glass = document.createElement('div');
      glass.className = 'rain-glass';
      glass.setAttribute('aria-hidden','true');
      still = document.createElement('canvas');
      dynamic = document.createElement('canvas');
      still.dataset.rainStill = '';
      dynamic.dataset.rainMoving = '';
      stillContext = still.getContext('2d');
      liveContext = dynamic.getContext('2d');
      if (!stillContext || !liveContext) {
        glass = still = dynamic = stillContext = liveContext = null;
        return;
      }
      glass.append(still,dynamic);
      document.body.prepend(glass);
      geometry();
    }
    if (!canMove()) {
      glass.dataset.motion = 'paused';
      stop();
      return;
    }
    glass.dataset.motion = 'playing';
    if (!sprites.length) sprites = makeSprites();
    if (!timer && !frame) {
      nextDrop = now() + 220;
      nextEdge = now() + 3900;
      last = 0;
      loop();
    }
  }

  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    if (glass) resizeTimer = window.setTimeout(() => {
      if (glass && !document.hidden) { geometry(); sync(); }
    },115);
  }, {passive:true});
  document.addEventListener('visibilitychange', () => {
    if (glass && !document.hidden && (width !== glass.clientWidth || height !== glass.clientHeight)) geometry();
    sync();
  });
  window.addEventListener('pagehide',stop);
  window.addEventListener('pageshow',sync);
  document.addEventListener('cc:appearance',sync);
  motion.addEventListener('change',sync);
  sync();
})();
