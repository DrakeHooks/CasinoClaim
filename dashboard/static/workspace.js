'use strict';

(() => {
  const create = (tag, attrs = {}, text = '') => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    node.textContent = text;
    return node;
  };
  const limit = (value, min, max) => Math.min(max, Math.max(min, Math.round(value)));
  const pinnable = id => ['logs','balance-movement','system-performance','next-claims','recent-claims','live-view','balance-coverage','social-news','public-freebies'].includes(id);
  const tidy = (rows) => Array.isArray(rows) ? rows.filter(x => x && typeof x.id === 'string' &&
    Number.isInteger(x.width) && Number.isInteger(x.height)).map(({id,width,height,pinned}) => ({
      id, width:limit(width,3,12), height:limit(height,1,8), ...(pinnable(id) && pinned === true ? {pinned:true} : {}),
    })) : [];

  class Workbench {
    constructor(page, {onSaved = () => {}, onError = () => {}} = {}) {
      this.page = page;
      this.board = document.querySelector('#workbench');
      this.edit = document.querySelector('#layout-edit');
      this.actions = document.querySelector('#layout-actions');
      this.status = document.querySelector('#layout-status');
      this.onSaved = onSaved;
      this.onError = onError;
      this.saved = [];
      this.rows = [];
      this.editing = false;
      this.busy = false;
      this.edit.addEventListener('click', () => this.setEditing(true));
      document.querySelector('#layout-cancel').addEventListener('click', () => this.setEditing(false));
      document.querySelector('#layout-reset').addEventListener('click', () => {
        this.rows = this.defaults(false,true);
        this.apply();
        this.announce('Default layout preview. Save layout to keep it.');
      });
      document.querySelector('#layout-save').addEventListener('click', () => this.store());
      this.board.addEventListener('keydown', event => {
        if (!this.editing || event.key !== 'Escape') return;
        if (this.gesture) {
          event.preventDefault();
          this.finish(this.gesture.pointer, false);
          this.announce('Resize or move canceled.');
        } else {
          this.setEditing(false);
        }
      });
      this.apply();
    }

    tiles() { return [...this.board.querySelectorAll(':scope > [data-widget]')]; }

    defaults(includeOptional = false, includeDefaultOptional = false) {
      return this.tiles().filter(tile => includeOptional || !tile.hasAttribute('data-optional') ||
        (includeDefaultOptional && tile.hasAttribute('data-default-optional'))).sort((a,b) => Number(a.dataset.rank)-Number(b.dataset.rank))
        .map(tile => ({id:tile.dataset.widget, width:limit(Number(tile.dataset.width)||4,3,12),
          height:limit(Number(matchMedia('(max-width: 720px)').matches && tile.dataset.mobileHeight || tile.dataset.height)||3,1,8)}));
    }

    sync(workspace) {
      this.synced = true;
      if (!this.editing) this.saved = tidy(workspace?.[this.page]);
      this.apply();
    }

    arrange(rows) {
      if (this.synced && !rows.length) rows = this.defaults(false,true);
      const defaults = this.defaults();
      const base = new Set(defaults.map(item => item.id));
      const current = new Map(this.defaults(true).map(item => [item.id,item]));
      const result = [];
      // Upgrade a saved dashboard without reshuffling its sites or charts. Live
      // logs take the old configuration tile's slot and size; its shortcut goes below.
      if (this.page === 'home' && current.has('logs') &&
          rows.some(item => item.id === 'config') && !rows.some(item => item.id === 'logs')) {
        rows = rows.map(item => item.id === 'config' ? {...item, id: 'logs'} : item);
      }
      for (const item of rows) {
        if (!current.has(item.id)) continue;
        result.push(item);
        current.delete(item.id);
      }
      const arranged = [...result,...[...current.values()].filter(item => base.has(item.id))];
      if (this.page === 'home' && current.has('redemptions-summary')) {
        // Place the new tile above Configuration on upgrade. Once the owner
        // saves the tile in another position, respect their layout.
        const index = arranged.findIndex(item => item.id === 'redemptions-summary');
        const [summary] = arranged.splice(index, 1);
        const config = arranged.findIndex(item => item.id === 'config');
        arranged.splice(config < 0 ? arranged.length : config, 0, summary);
      }
      return arranged;
    }

    apply() {
      this.rows = this.arrange(this.editing ? this.rows : this.saved);
      const tiles = new Map(this.tiles().map(tile => [tile.dataset.widget,tile]));
      const shown = new Set(this.rows.map(row => row.id));
      for (const tile of tiles.values()) {
        if (tile.hasAttribute('data-optional')) tile.hidden = !shown.has(tile.dataset.widget);
      }
      let next = this.board.firstElementChild;
      for (const item of this.rows) {
        const tile = tiles.get(item.id);
        if (tile !== next) this.board.insertBefore(tile,next);
        next = tile.nextElementSibling;
        if (pinnable(item.id)) tile.dataset.locked = String(item.pinned === true);
        this.size(tile,item);
        this.install(tile);
      }
      this.board.dispatchEvent(new Event('cc:layout'));
    }

    selectOptional(ids) {
      if (!this.editing || this.busy) return;
      const optional = new Set(this.tiles().filter(tile => tile.hasAttribute('data-optional'))
        .map(tile => tile.dataset.widget));
      this.rows = this.rows.filter(row => !optional.has(row.id) || row.pinned || ids.has(row.id));
      const shown = new Set(this.rows.map(row => row.id));
      for (const row of this.defaults(true)) {
        if (optional.has(row.id) && ids.has(row.id) && !shown.has(row.id)) this.rows.push(row);
      }
      this.apply();
      this.announce('Widget selection updated. Save layout to keep it.');
    }

    size(tile,item) {
      tile.dataset.span = item.width;
      tile.dataset.rows = item.height;
      const values = tile.querySelector(':scope > .tile-tools .tile-size');
      if (values) values.textContent = item.width + ' × ' + item.height;
    }

    setEditing(on) {
      if (this.busy) return;
      if (this.gesture) this.finish(this.gesture.pointer, false);
      this.editing = on;
      this.board.classList.toggle('is-editing', on);
      this.edit.hidden = on;
      this.actions.hidden = !on;
      this.rows = this.arrange(this.saved);
      this.apply();
      (on ? document.querySelector('#layout-save') : this.edit).focus({preventScroll:true});
      this.announce(on ? 'Drag a panel to move it. Drag its bottom corner or use the size controls to resize.' : '');
    }

    announce(text) { this.status.textContent = text; }

    install(tile) {
      const oldTools = tile.querySelector(':scope > .tile-tools');
      const locked = tile.dataset.locked === 'true';
      if (oldTools) {
        for (const button of oldTools.querySelectorAll('button')) button.disabled = locked;
        tile.querySelector('.tile-corner').disabled = locked;
        oldTools.setAttribute('aria-label', (locked ? 'Pinned. Unpin to edit ' : 'Layout for ') + tile.dataset.label);
        return;
      }
      const make = (text,label,fn,className='') => {
        const b = create('button',{type:'button','aria-label':label,title:label,class:className},text);
        b.disabled = locked;
        if (fn) b.addEventListener('click',fn);
        return b;
      };
      const id = tile.dataset.widget;
      const label = tile.dataset.label || 'panel';
      const tools = create('div',{class:'tile-tools',role:'group','aria-label':(locked?'Pinned. Unpin to edit ':'Layout for ')+label});
      const grip = make('⠿','Move '+label,null,'tile-grip');
      grip.addEventListener('pointerdown', event => this.begin(event,tile,'move'));
      grip.addEventListener('keydown', event => {
        if (!['ArrowLeft','ArrowUp','ArrowRight','ArrowDown'].includes(event.key)) return;
        event.preventDefault();
        this.step(id,['ArrowLeft','ArrowUp'].includes(event.key)?-1:1);
        grip.focus({preventScroll:true});
      });
      const corner = make('','Resize '+label,null,'tile-corner');
      corner.title = 'Drag to resize, or use the arrow keys';
      corner.setAttribute('aria-keyshortcuts','ArrowLeft ArrowRight ArrowUp ArrowDown');
      corner.addEventListener('pointerdown', event => this.begin(event,tile,'size'));
      corner.addEventListener('keydown', event => {
        const delta = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
        if (!delta) return;
        event.preventDefault();
        if (delta[0] && !matchMedia('(min-width: 721px)').matches) return;
        this.resize(id,...delta);
      });
      for (const handle of [grip,corner]) {
        handle.addEventListener('pointermove',event=>this.track(event));
        handle.addEventListener('pointerup',event=>{
          if (this.gesture?.kind === 'size') this.track(event);
          this.finish(event.pointerId,true);
        });
        handle.addEventListener('pointercancel',event=>this.finish(event.pointerId,false));
        handle.addEventListener('lostpointercapture',event=>this.finish(event.pointerId,false));
      }
      const sizes = create('output',{class:'tile-size','aria-hidden':'true'},tile.dataset.span+' × '+tile.dataset.rows);
      tools.append(grip,make('↑','Move '+label+' earlier',()=>this.step(id,-1)),make('↓','Move '+label+' later',()=>this.step(id,1)),
        make('−','Narrow '+label,()=>this.resize(id,-1,0),'tile-width'), sizes,
        make('+','Widen '+label,()=>this.resize(id,1,0),'tile-width'),
        make('−','Shorten '+label,()=>this.resize(id,0,-1),'tile-height'),
        make('+','Make '+label+' taller',()=>this.resize(id,0,1),'tile-height'));
      tile.append(tools,corner);
    }

    movable(id) {
      return this.tiles().find(tile => tile.dataset.widget === id)?.dataset.locked !== 'true';
    }

    step(id,direction) {
      if (!this.editing || !this.movable(id)) return;
      const available = this.rows.filter(item=>this.movable(item.id));
      const index = available.findIndex(item=>item.id===id);
      if (!available[index+direction]) return;
      this.move(id,available[index+direction].id,direction>0);
    }

    move(id,target,after) {
      if (!this.editing || !this.movable(id) || !this.movable(target) || id===target) return;
      const list = this.rows.filter(item=>this.movable(item.id));
      const index = list.findIndex(row=>row.id===id);
      if (index < 0) return;
      const [removed] = list.splice(index,1);
      const where = list.findIndex(row=>row.id===target);
      if (where < 0) return;
      list.splice(where+(after?1:0),0,removed);
      let cursor=0;
      this.rows=this.rows.map(item=>this.movable(item.id)?list[cursor++]:item);
      this.apply();
      this.announce('Panel moved.');
    }

    resize(id,dx,dy,initial) {
      if (!this.editing || !this.movable(id)) return;
      const item = this.rows.find(row=>row.id===id);
      const tile = this.tiles().find(candidate=>candidate.dataset.widget===id);
      if (!item || !tile) return;
      const {width,height}=initial||item;
      item.width=limit(width+dx,3,12); item.height=limit(height+dy,1,8);
      this.size(tile,item);
      if (!initial) this.announce('Size: '+item.width+' columns × '+item.height+' rows.');
    }

    begin(event,tile,kind) {
      if (!this.editing || this.busy || event.button!==0 || this.gesture || !this.movable(tile.dataset.widget)) return;
      const item=this.rows.find(row=>row.id===tile.dataset.widget);
      if (!item) return;
      event.preventDefault();
      const targetHandle=event.currentTarget;
      targetHandle.setPointerCapture(event.pointerId);
      const gesture={pointer:event.pointerId,targetHandle,kind,tile,x:event.clientX,y:event.clientY,initial:{...item},active:false};
      if (kind==='size') {
        targetHandle.focus({preventScroll:true});
        const rect=tile.getBoundingClientRect();
        const grid=getComputedStyle(this.board);
        const columnGap=parseFloat(grid.columnGap)||0;
        const rowGap=parseFloat(grid.rowGap)||0;
        gesture.width=rect.width;
        gesture.height=rect.height;
        gesture.columnPitch=matchMedia('(min-width: 721px)').matches ? (this.board.clientWidth+columnGap)/12 : 0;
        gesture.rowPitch=(rect.height+rowGap)/item.height;
        gesture.scrollX=window.scrollX;
        gesture.scrollY=window.scrollY;
      }
      this.gesture=gesture;
    }

    track(event) {
      const g=this.gesture;
      if (!g || event.pointerId!==g.pointer) return;
      const sizing=g.kind==='size';
      const dx=event.clientX-g.x+(sizing ? window.scrollX-g.scrollX : 0);
      const dy=event.clientY-g.y+(sizing ? window.scrollY-g.scrollY : 0);
      if (!g.active && Math.max(Math.abs(dx),Math.abs(dy))<5) return;
      g.active=true;
      if (sizing) {
        const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
        const x=g.columnPitch ? clamp(dx,(3-g.initial.width)*g.columnPitch,(12-g.initial.width)*g.columnPitch) : 0;
        const y=clamp(dy,(1-g.initial.height)*g.rowPitch,(8-g.initial.height)*g.rowPitch);
        g.preview={
          width:limit(g.initial.width+(g.columnPitch ? x/g.columnPitch : 0),3,12),
          height:limit(g.initial.height+y/g.rowPitch,1,8),
        };
        // Let the corner follow the pointer. Grid reflow happens on release.
        this.board.classList.add('is-resizing');
        g.tile.classList.add('tile-resizing');
        g.tile.style.setProperty('--resize-width',g.width+x+'px');
        g.tile.style.setProperty('--resize-height',g.height+y+'px');
        const output=g.tile.querySelector(':scope > .tile-tools .tile-size');
        if (output) output.textContent=g.preview.width+' × '+g.preview.height;
        return;
      }
      g.tile.classList.add('tile-moving');
      for (const tile of this.tiles()) tile.classList.remove('tile-drop-before','tile-drop-after');
      const tile=document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-widget]');
      g.target=null;
      if (!tile || tile===g.tile || !this.board.contains(tile) || !this.movable(tile.dataset.widget)) return;
      const rect=tile.getBoundingClientRect();
      const sameRow=Math.abs(rect.top-g.tile.getBoundingClientRect().top)<10;
      g.after=sameRow?event.clientX>rect.left+rect.width/2:event.clientY>rect.top+rect.height/2;
      g.target=tile.dataset.widget;
      tile.classList.add(g.after?'tile-drop-after':'tile-drop-before');
    }

    finish(pointer,commit) {
      const g=this.gesture;
      if (!g || pointer!==g.pointer) return;
      this.gesture=null;
      if (g.targetHandle?.hasPointerCapture(pointer)) g.targetHandle.releasePointerCapture(pointer);
      for (const tile of this.tiles()) tile.classList.remove('tile-moving','tile-drop-before','tile-drop-after');
      if (!g.active) return;
      if (g.kind==='size') {
        this.board.classList.remove('is-resizing');
        g.tile.classList.remove('tile-resizing');
        g.tile.style.removeProperty('--resize-width');
        g.tile.style.removeProperty('--resize-height');
        const final=commit ? g.preview : g.initial;
        this.resize(g.initial.id,final.width-g.initial.width,final.height-g.initial.height);
        this.board.dispatchEvent(new Event('cc:layout'));
      } else if (commit && g.target) {
        this.move(g.initial.id,g.target,g.after);
      }
    }

    async store() {
      if (this.busy || !this.editing) return;
      const button=document.querySelector('#layout-save');
      this.busy=true; button.disabled=true;
      try {
        const response=await fetch('/api/workspace',{method:'POST',credentials:'same-origin',
          referrerPolicy:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},
          body:JSON.stringify({page:this.page,widgets:this.rows})});
        const data=await response.json();
        if (!response.ok) throw new Error(data.error||'Could not save the layout.');
        this.saved=tidy(data.workspace?.[this.page]);
        this.onSaved(data);
        this.busy=false;
        this.setEditing(false);
        this.announce('Layout saved.');
      } catch (error) {
        this.announce(error.message);
        this.onError(error.message);
      } finally {this.busy=false;button.disabled=false;}
    }
  }
  window.CCWorkbench=Workbench;
})();
