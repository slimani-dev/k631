/* k631.js: the Redragon K631 PRO protocol, shared by both transports.

   Chrome / Edge   -> WebHID, straight to the keyboard
   Firefox / Zen   -> WebSocket to the k631d bridge (k631/bridge.py), which
                      only forwards HID reports

   Everything the page does to the board goes through this file, so both
   paths have the same features.  The commands are the ones the vendor app
   (KeyboardDrv.exe v1.6.9, CUSBDriver at 0x446a30-0x4473a2) sends; see
   docs/VENDOR.md.

   Rules this file enforces (same allowlist as the bridge):
     - page reads: SET report 5 (5 bytes), then GET report 6 (1031 bytes);
       the reply echoes the command, and a reply that does not echo it is a
       stale answer to the previous command: read again.
     - writes: only the pages the vendor app writes (settings C6, colours C8,
       frames CC/D0, keymap D8, macros DC), never anything else.
     - nothing is sent unless the page asks for it. */
const K631 = (() => {
  'use strict';
  const VID = 0x258a, PID = 0x0049;
  const BRIDGE_URL = 'ws://127.0.0.1:8731/ws';
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const hex = (u8) => Array.from(u8, b => b.toString(16).padStart(2, '0')).join('');
  const unhex = (s) => new Uint8Array((s.match(/../g) || []).map(h => parseInt(h, 16)));

  /* ------------------------------------------------------------ allowlist */
  const MAILBOX_OPS = new Set([0x81, 0x83, 0x84, 0x88, 0x89]);
  const WRITES = new Set(['03c6', '08c8', '09cc', '09d0', '04d8', '04dc']);
  function checkSet(report, data) {
    if (report === 8) return data.length === 381 && data[0] === 0x0a && data[1] === 0x7a && data[2] === 0x01
      ? null : 'report 8 must be 381 bytes starting 0A 7A 01';
    if (report === 5) return data.length === 5 && MAILBOX_OPS.has(data[0])
      ? null : 'report 5: only page-read commands are allowed';
    if (report === 6) {
      if (data.length !== 1031) return 'report 6 must be 1031 bytes';
      const k = hex(data.subarray(0, 2));
      return WRITES.has(k) && data[2] === 0 ? null : 'report 6: write ' + k + ' is not allowed';
    }
    return 'report ' + report + ' is not writable';
  }

  /* -------------------------------------------------------------- events */
  function emitter() {
    const subs = new Set();
    return { on: (fn) => (subs.add(fn), () => subs.delete(fn)),
             emit: (ev) => subs.forEach(fn => { try { fn(ev); } catch (e) { console.error(e); } }) };
  }

  /* ---------------------------------------------------- WebHID transport */
  class HidTransport {
    constructor(device) {
      this.kind = 'webhid';
      this.device = device;
      this.events = emitter();
      this.queue = Promise.resolve();
      device.addEventListener('inputreport', (e) => {
        const d = new Uint8Array(e.data.buffer, e.data.byteOffset, e.data.byteLength);
        const r = new Uint8Array(d.length + 1); r[0] = e.reportId; r.set(d, 1);
        this.events.emit({ type: 'input', iface: 'vendor', data: r });
      });
    }
    static available() { return !!(navigator.hid); }
    static async granted() {
      const devs = await navigator.hid.getDevices();
      return devs.find(d => d.vendorId === VID && d.productId === PID
        && d.collections.some(c => c.usagePage === 0xff00)) || null;
    }
    static async request() {
      const [dev] = await navigator.hid.requestDevice({
        filters: [{ vendorId: VID, productId: PID, usagePage: 0xff00 }] });
      return dev || null;
    }
    async open() { if (!this.device.opened) await this.device.open(); return true; }
    get connected() { return !!this.device.opened; }
    locked(fn) { const p = this.queue.then(fn, fn); this.queue = p.catch(() => {}); return p; }
    async _get(report, length) {
      const dv = await this.device.receiveFeatureReport(report);
      let u = new Uint8Array(dv.buffer, dv.byteOffset, dv.byteLength);
      if (u.length === length + 1 && u[0] === report) u = u.subarray(1);   // Linux/Windows keep the id
      return new Uint8Array(u);
    }
    set(report, data) {
      const why = checkSet(report, data);
      if (why) return Promise.reject(new Error(why));
      return this.locked(async () => {
        await this.device.sendFeatureReport(report, data);
        if (report === 6) await sleep(50);
      });
    }
    xfer(cmd, delay) {
      const why = checkSet(5, cmd);
      if (why) return Promise.reject(new Error(why));
      return this.locked(async () => {
        await this.device.sendFeatureReport(5, cmd);
        await sleep(delay);
        return this._get(6, 1031);
      });
    }
    close() { try { this.device.close(); } catch (e) {} }
  }

  /* ---------------------------------------------------- bridge transport */
  class BridgeTransport {
    constructor() {
      this.kind = 'bridge';
      this.events = emitter();
      this.pending = new Map();
      this.seq = 0;
      this.ws = null;
      this.info = { connected: false };
      this.retry = null;
    }
    static probe(timeout = 800) {
      return new Promise((resolve) => {
        let ws;
        try { ws = new WebSocket(BRIDGE_URL); } catch (e) { return resolve(false); }
        const t = setTimeout(() => { try { ws.close(); } catch (e) {} resolve(false); }, timeout);
        ws.onopen = () => { clearTimeout(t); ws.close(); resolve(true); };
        ws.onerror = () => { clearTimeout(t); resolve(false); };
      });
    }
    open() {
      return new Promise((resolve, reject) => {
        const ws = new WebSocket(BRIDGE_URL);
        let opened = false;
        ws.onopen = () => { opened = true; this.ws = ws; resolve(true); };
        ws.onerror = () => { if (!opened) reject(new Error('bridge not running')); };
        ws.onclose = () => {
          this.ws = null;
          for (const [, p] of this.pending) p.reject(new Error('bridge closed'));
          this.pending.clear();
          if (opened) {
            this.info = { connected: false, error: 'bridge stopped' };
            this.events.emit({ type: 'device', connected: false, error: 'bridge stopped' });
            /* repair only: reconnect the socket; no data is polled */
            clearTimeout(this.retry);
            this.retry = setTimeout(() => this.open().catch(() => ws.onclose()), 2000);
          }
        };
        ws.onmessage = (m) => {
          let msg; try { msg = JSON.parse(m.data); } catch (e) { return; }
          if (msg.id != null) {
            const p = this.pending.get(msg.id);
            if (!p) return;
            this.pending.delete(msg.id);
            msg.ok ? p.resolve(msg) : p.reject(new Error(msg.error || 'bridge error'));
          } else if (msg.type === 'input') {
            this.events.emit({ type: 'input', iface: msg.iface, data: unhex(msg.data) });
          } else if (msg.type === 'device') {
            this.info = msg;
            this.events.emit(msg);
          }
        };
      });
    }
    get connected() { return !!this.ws && !!this.info.connected; }
    call(msg) {
      if (!this.ws) return Promise.reject(new Error('bridge not connected'));
      const id = ++this.seq;
      return new Promise((resolve, reject) => {
        this.pending.set(id, { resolve, reject });
        this.ws.send(JSON.stringify({ id, ...msg }));
      });
    }
    async set(report, data) {
      const why = checkSet(report, data);
      if (why) throw new Error(why);
      await this.call({ op: 'set', report, data: hex(data) });
    }
    async xfer(cmd, delay) {
      const why = checkSet(5, cmd);
      if (why) throw new Error(why);
      const r = await this.call({ op: 'xfer', cmd: hex(cmd), delay: delay / 1000 });
      return unhex(r.data);
    }
    close() { clearTimeout(this.retry); if (this.ws) { this.ws.onclose = null; this.ws.close(); } }
  }

  /* ------------------------------------------------------------ the board */
  const PAGE = { settings: 0xC600, colors: 0xC800, frame1: 0xCC00, frame2: 0xD000,
                 keymap: 0xD800, macros: 0xDC00, factoryKeymap: 0xD400 };

  /* Cfg.ini LedOpt1..21: hw code, image, speed?, light?, direct, random?, colour? */
  const MODES = ['static', 'breathing', 'rainbow', 'blink', 'raindrops',
    'rainbowWheel', 'waves', 'stars', 'shadow', 'snake',
    'neonFlow', 'reactive', 'sineWave', 'sweep', 'windmill',
    'waterfall', 'flowers', 'storm', 'collision', 'perfect', 'perkey'];
  const MODE_CAPS = [ // [speed, light, colour]
    [0,1,1],[1,1,1],[1,1,0],[1,1,1],[1,1,1],[1,1,1],[1,1,1],[1,1,1],[1,1,1],[1,1,1],
    [1,1,1],[1,1,1],[1,1,1],[1,1,1],[1,1,0],[1,1,0],[1,1,0],[1,1,1],[1,1,1],[1,1,1],[0,0,0]];
  /* CLedDlg palette: firmware colour index 0..6, 7 = multicolour */
  const PALETTE = [[255,0,0],[0,0,255],[0,255,0],[255,255,0],[255,0,255],[0,255,255],[255,255,255]];
  const MULTI = 7;

  function nearestPalette(rgb) {
    let best = 0, bd = Infinity;
    PALETTE.forEach((p, i) => {
      const d = (p[0]-rgb[0])**2 + (p[1]-rgb[1])**2 + (p[2]-rgb[2])**2;
      if (d < bd) { bd = d; best = i; }
    });
    return best;
  }

  /* Settings page (0xC600).  Profile block at 0x08 (0x7B bytes):
       0x0C  0 -> boot mode from 0x0D
       0x0D  mode, 1..21 (MODES index + 1)
       0x1C + 2N  colour byte of mode N: low nibble colour, high nibble direction
       0x1D + 2N  low nibble brightness 0..4, high nibble speed 0..4
       0x46/0x81  5A A5 markers
     The vendor app sends only the first 0x88 bytes back (rest zero). */
  const SETTINGS_LEN = 0x88;

  function parseSettings(page) {
    /* 0x0C set: the board runs a custom per-key frame, 0x0E = 0x20 + frame
       (Cfg.ini RGBOFFIndex=21, StartGp=0x20; firmware 0x10D7) */
    if (page[0x0C] && page[0x0E] >= 0x20) {
      return { mode: 'perkey', modeCode: 21, frame: page[0x0E] - 0x20, modes: [],
               color_index: null, multicolour: false, color: null, brightness: null, speed: null,
               valid: page[0x06] === 0x5a && page[0x07] === 0xa5 };
    }
    const mode = page[0x0C] ? page[0x0E] : page[0x0D];
    const modes = MODES.slice(0, 20).map((name, i) => {   // 21 (per-key) has no pair
      const n = i + 1, c = page[0x1C + 2 * n], l = page[0x1D + 2 * n];
      return { name, colorIndex: c & 0x0f, direction: c >> 4, brightness: l & 0x0f, speed: (l >> 4) & 0x07 };
    });
    const name = MODES[mode - 1] || null;
    const cur = modes[mode - 1] || {};
    const idx = cur.colorIndex;
    return {
      mode: name, modeCode: mode, modes,
      color_index: idx,
      multicolour: idx === MULTI,
      color: idx != null && idx < 7 ? PALETTE[idx] : null,
      brightness: cur.brightness, speed: cur.speed,
      valid: page[0x06] === 0x5a && page[0x07] === 0xa5,
    };
  }

  class Board {
    constructor(transport) {
      this.t = transport;
      this.events = emitter();
      this.state = null;
      this.keys = new Set();
      this._fnTimer = null;
      transport.events.on((ev) => {
        if (ev.type === 'input') this._input(ev);
        else if (ev.type === 'device') this.events.emit(ev);
      });
    }
    get kind() { return this.t.kind; }

    /* -- page reads ---------------------------------------------------- */
    async readPage(op, page) {
      const cmd = new Uint8Array([op, page >> 8, page & 0xff, 0, 0]);
      for (let attempt = 0; attempt < 5; attempt++) {
        const r = await this.t.xfer(cmd, 60 + attempt * 40);
        if (r[0] === op && r[1] === (page >> 8)) return r.subarray(7, 7 + 1024);
        /* stale reply to an earlier command: read again */
      }
      throw new Error('page ' + page.toString(16) + ': no matching reply');
    }
    readSettings() { return this.readPage(0x83, PAGE.settings); }
    readKeymap()   { return this.readPage(0x84, PAGE.keymap); }
    readMacros()   { return this.readPage(0x84, PAGE.macros); }

    async readState() {
      const st = parseSettings(await this.readSettings());
      this.state = st;
      return st;
    }

    /* -- page writes --------------------------------------------------- */
    async writePage(op, page, data) {
      const buf = new Uint8Array(1031);
      buf[0] = op; buf[1] = page >> 8; buf[2] = page & 0xff;
      if (op !== 0x03) buf[3] = 0x40;           // 1 KB length for table writes
      buf.set(data.subarray(0, 1024), 7);
      await this.t.set(6, buf);
    }

    /* Change the running effect the way the vendor app does: read the
       settings page, patch this mode's bytes, write the settings page back,
       read it again to confirm. */
    async setEffect({ mode, color, multicolour, speed, brightness }) {
      const n = MODES.indexOf(mode) + 1;
      if (n < 1 || n > 20) throw new Error('setEffect: mode ' + mode + ' is not a built-in effect');
      const page = new Uint8Array(await this.readSettings());
      if (page[0x06] !== 0x5a || page[0x07] !== 0xa5) throw new Error('settings page looks wrong (no 5A A5 marker); not writing');
      const out = new Uint8Array(1024);
      out.set(page.subarray(0, SETTINGS_LEN));
      out[0x0C] = 0;
      out[0x0D] = n;
      if (out[0x0E] < 0x20) out[0x0E] = 0x20;   // factory value
      const ci = 0x1C + 2 * n, li = ci + 1;
      const takesColour = (MODE_CAPS[n - 1] || [1, 1, 1])[2];   // vendor LedOptN colour flag
      if (takesColour && multicolour) out[ci] = (out[ci] & 0xf0) | MULTI;
      else if (takesColour && color) out[ci] = (out[ci] & 0xf0) | nearestPalette(color);
      const sp = speed == null ? (out[li] >> 4) & 7 : Math.max(0, Math.min(4, speed | 0));
      const br = brightness == null ? out[li] & 0x0f : Math.max(0, Math.min(4, brightness | 0));
      out[li] = (sp << 4) | br;
      await this.writePage(0x03, PAGE.settings, out);
      await sleep(30);
      const back = await this.readSettings();
      for (let i = 0; i < SETTINGS_LEN; i++) {
        if (back[i] !== out[i]) throw new Error('read-back differs at 0x' + i.toString(16));
      }
      this.state = parseSettings(back);
      return this.state;
    }

    /* Per-key colours ("self-define"), as the vendor app stores them:
       planar frames, plane (frame*3 + c) * 126 + table index, c = R,G,B;
       the 2 KB buffer goes to CC00 then D000.  Then select the frame:
       0x0C = 1, 0x0D = 21, 0x0E = 0x20 + frame.
       colors: { tableIndex: [r, g, b] } */
    async setPerKey(colors, frame = 0) {
      const buf = new Uint8Array(2048);
      const old = await this.readFrames();
      buf.set(old);                                   // keep the other frames
      for (let c = 0; c < 3; c++) buf.fill(0, (frame * 3 + c) * 126, (frame * 3 + c + 1) * 126);
      for (const [idx, rgb] of Object.entries(colors)) {
        const i = +idx;
        if (!(i >= 0 && i < 126)) continue;
        for (let c = 0; c < 3; c++) buf[(frame * 3 + c) * 126 + i] = rgb[c];
      }
      await this.writePage(0x09, PAGE.frame1, buf.subarray(0, 1024)); await sleep(50);
      await this.writePage(0x09, PAGE.frame2, buf.subarray(1024)); await sleep(50);
      const back = await this.readFrames();
      for (let i = 0; i < 2048; i++) if (back[i] !== buf[i]) throw new Error('per-key read-back differs at ' + i);
      const page = new Uint8Array(await this.readSettings());
      if (page[0x06] !== 0x5a || page[0x07] !== 0xa5) throw new Error('settings page looks wrong; not writing');
      const out = new Uint8Array(1024);
      out.set(page.subarray(0, SETTINGS_LEN));
      out[0x0C] = 1; out[0x0D] = 21; out[0x0E] = 0x20 + frame;
      await this.writePage(0x03, PAGE.settings, out);
      await sleep(30);
      this.state = parseSettings(await this.readSettings());
      return this.state;
    }
    async readFrames() {
      const a = await this.readPage(0x84, PAGE.frame1), b = await this.readPage(0x84, PAGE.frame2);
      const out = new Uint8Array(2048); out.set(a); out.set(b, 1024); return out;
    }
    async readPerKey(frame = 0) {
      const buf = await this.readFrames(), out = {};
      for (let i = 0; i < 126; i++) {
        const rgb = [0, 1, 2].map(c => buf[(frame * 3 + c) * 126 + i]);
        if (rgb[0] || rgb[1] || rgb[2]) out[i] = rgb;
      }
      return out;
    }

    async writeMacros(page) {
      await this.writePage(0x04, PAGE.macros, page);
      await sleep(30);
      const back = await this.readMacros();
      for (let i = 0; i < 1024; i++) if (back[i] !== page[i]) throw new Error('macro read-back differs at ' + i);
    }

    /* live LED buffer (report 8); never stored, overrides the effect until
       the next mode change.  Only used when the user turns live mode on. */
    sendFrame(rgb378) {
      const buf = new Uint8Array(381);
      buf[0] = 0x0a; buf[1] = 0x7a; buf[2] = 0x01;
      buf.set(rgb378.subarray(0, 378), 3);
      return this.t.set(8, buf);
    }

    /* -- input --------------------------------------------------------- */
    _input({ iface, data }) {
      if (iface === 'keyboard') return this._keys(bootKeys(data));
      const id = data[0];
      if (id === 4 && data.length >= 16) return this._keys(nkroKeys(data));
      if (id === 2) {                                     // consumer (Fn media)
        const u = data[1] | (data[2] << 8);
        if (u && MEDIA[u]) this.events.emit({ type: 'combo', key: MEDIA[u] });
        return;
      }
      if (id === 3) return this._vendor(data);
    }
    _keys(now) {
      if (!now) return;
      if (this.keys.has('fn2') && !now.has('fn2')) this._scheduleSync();
      for (const k of now) if (!this.keys.has(k)) this.events.emit({ type: 'down', key: k });
      for (const k of this.keys) if (!now.has(k)) this.events.emit({ type: 'up', key: k });
      this.keys = now;
    }
    /* vendor report 3: Fn layer events.  For the lighting combos the board
       changes its own effect; read the settings page once it has committed
       (the read is echo-checked, so it cannot return the previous answer). */
    _vendor(data) {
      /* Fn itself, seen on the board 2026-12-07: 03 20 00 01 down, 03 20 00 00 up */
      const a = data[1], b = data[2];
      if (a === 0x20) {
        const down = data.length >= 4 ? data[3] : b;
        this.fnHeld = !!down;
        this.events.emit({ type: down ? 'down' : 'up', key: 'fn' });
        /* the Fn lighting combos (Fn+arrows, Fn+PgUp...) are handled inside the
           board and send no report of their own: read the settings page when
           Fn is let go, and the UI follows whatever the board now runs */
        if (!down && this._fnCombo) this._scheduleSync();
        this._fnCombo = false;
        return;
      }
      /* Fn combo second key, seen 2026-12-07: press 03 0c 01 00 (Fn+up),
         03 0c 02 00 (down), 03 0d 01 00 (right)...; release 03 00 00 00 */
      if (a === 0x00) { if (!this.fnHeld) this._scheduleSync(); return; }
      const FN_LIGHT = { '0c01': 'up', '0c02': 'down', '0d01': 'right', '0d02': 'left',
                         '0b03': 'pgup', '1203': 'pgdn' };
      const k = hex(new Uint8Array([a, b]));
      if (FN_LIGHT[k]) {
        this.events.emit({ type: 'combo', key: FN_LIGHT[k] });
        /* the board saves the change to its settings page only when Fn is
           let go, so a read now returns the old values.  Show the step right
           away (keycap legends: up/down brightness, right/left speed), and
           read the real state on Fn release. */
        this._fnCombo = true;
        this._predict(FN_LIGHT[k]);
        if (!this.fnHeld) this._scheduleSync();
        return;
      }
      if (a === 0x0e) { this.events.emit({ type: 'combo2', key: String(b === 0x17 ? 7 : b) }); return; }
      this.events.emit({ type: 'raw', key: hex(data) });
      if (typeof console !== 'undefined') console.debug('k631 vendor report', hex(data));
    }
    /* Show an Fn lighting step before the board saves it (it saves on Fn
       release).  Keycap legends: up/down brightness, right/left speed,
       PgUp next mode (1..20, wraps), PgDn next colour in the board's palette
       order (C800: red, blue, green, yellow, magenta, cyan, white, then
       multicolour).  The read on Fn release corrects any wrong guess. */
    _predict(key) {
      const st = this.state;
      if (!st || st.mode === 'perkey' || !Array.isArray(st.modes) || !st.modeCode) return;
      const modes = st.modes.map(m => ({ ...m }));
      let code = st.modeCode;
      const cur = modes[code - 1];
      if (!cur) return;
      const caps = MODE_CAPS[code - 1] || [1, 1, 1];
      if (key === 'up' || key === 'down') {
        if (!caps[1]) return;
        cur.brightness = Math.max(0, Math.min(4, cur.brightness + (key === 'up' ? 1 : -1)));
      } else if (key === 'right' || key === 'left') {
        if (!caps[0]) return;
        cur.speed = Math.max(0, Math.min(4, cur.speed + (key === 'right' ? 1 : -1)));
      } else if (key === 'pgup') {
        code = code % 20 + 1;
      } else if (key === 'pgdn') {
        if (!caps[2]) return;
        cur.colorIndex = (cur.colorIndex + 1) % 8;
      } else return;
      const m = modes[code - 1], idx = m.colorIndex;
      const next = { ...st, mode: MODES[code - 1], modeCode: code, modes,
                     color_index: idx, multicolour: idx === MULTI,
                     color: idx < 7 ? PALETTE[idx] : null,
                     brightness: m.brightness, speed: m.speed, predicted: true };
      this.state = next;
      this.events.emit({ type: 'board', data: next });
    }
    _scheduleSync() {
      clearTimeout(this._fnTimer);
      this._fnTimer = setTimeout(() => this._syncAfterFn(), 200);
    }
    async _syncAfterFn() {
      const key = (st) => JSON.stringify([st.modeCode, st.color_index, st.speed, st.brightness]);
      const cur = this.state, guessed = !!(cur && cur.predicted);
      for (let i = 0; i < 3; i++) {   // the board may commit a moment late
        try {
          const st = parseSettings(await this.readSettings());
          const same = cur && key(st) === key(cur);
          /* emit when: the board moved (no guess pending), it agrees with the
             guess, or the retries ran out (the board is right) */
          if ((!guessed && !same) || (guessed && same) || i === 2) {
            if (guessed && !same && typeof console !== 'undefined')
              console.warn('k631: Fn step guessed', key(cur), 'but the board saved', key(st));
            this.state = st;
            this.events.emit({ type: 'board', data: st });
            return;
          }
        } catch (e) { /* retry */ }
        await sleep(150);
      }
    }
  }

  /* HID usage -> UI key id */
  const HID_KEYS = {
    0x04:'a',0x05:'b',0x06:'c',0x07:'d',0x08:'e',0x09:'f',0x0A:'g',0x0B:'h',0x0C:'i',0x0D:'j',
    0x0E:'k',0x0F:'l',0x10:'m',0x11:'n',0x12:'o',0x13:'p',0x14:'q',0x15:'r',0x16:'s',0x17:'t',
    0x18:'u',0x19:'v',0x1A:'w',0x1B:'x',0x1C:'y',0x1D:'z',
    0x1E:'1',0x1F:'2',0x20:'3',0x21:'4',0x22:'5',0x23:'6',0x24:'7',0x25:'8',0x26:'9',0x27:'0',
    0x28:'enter',0x29:'esc',0x2A:'backspace',0x2B:'tab',0x2C:'space',0x2D:'minus',0x2E:'equal',
    0x2F:'lbracket',0x30:'rbracket',0x31:'backslash',0x33:'semi',0x34:'quote',0x35:'tilde',
    0x36:'comma',0x37:'period',0x38:'slash',0x39:'caps',
    0x3A:'1',0x3B:'2',0x3C:'3',0x3D:'4',0x3E:'5',0x3F:'6',0x40:'7',0x41:'8',0x42:'9',0x43:'0',
    0x44:'minus',0x45:'equal',0x46:'semi',0x49:'quote',0x4A:'lbracket',0x4B:'pgup',0x4C:'del',
    0x4D:'rbracket',0x4E:'pgdn',0x4F:'right',0x50:'left',0x51:'down',0x52:'up',0x65:'fn2',
  };
  const MOD_KEYS = [[0x01,'lctrl'],[0x02,'lshift'],[0x04,'lalt'],[0x08,'win'],[0x20,'rshift'],[0x40,'ralt']];
  const MEDIA = { 0xE9:'x', 0xEA:'z', 0xE2:'c', 0xB7:'v', 0xB6:'b', 0xCD:'n', 0xB5:'m' };
  function mods(m, set) { for (const [bit, k] of MOD_KEYS) if (m & bit) set.add(k); }
  function bootKeys(d) {
    if (d.length < 8) return null;
    const off = (d.length >= 9 && d[0] === 0x01) ? 1 : 0;
    const s = new Set(); mods(d[off], s);
    for (let i = off + 2; i < off + 8; i++) if (HID_KEYS[d[i]]) s.add(HID_KEYS[d[i]]);
    return s;
  }
  function nkroKeys(d) {   // report 4: 120-bit bitmap, bit i = usage 4 + i... modifiers in usage E0-E7
    const s = new Set();
    for (let i = 0; i < 120; i++) {
      if (d[1 + (i >> 3)] & (1 << (i & 7))) {
        const u = 4 + i;
        if (HID_KEYS[u]) s.add(HID_KEYS[u]);
      }
    }
    return s;
  }

  /* -------------------------------------------------------------- connect */
  /* Pick the transport: WebHID where the browser has it (Chrome, Edge),
     otherwise the bridge daemon (Firefox, Zen). */
  async function connect({ interactive = false } = {}) {
    const forceBridge = typeof location !== 'undefined' && /[?&]transport=bridge/.test(location.search);
    if (HidTransport.available() && !forceBridge) {
      let dev = await HidTransport.granted();
      if (!dev && interactive) dev = await HidTransport.request();
      if (!dev) return null;
      const t = new HidTransport(dev);
      await t.open();
      return new Board(t);
    }
    const t = new BridgeTransport();
    await t.open();
    return new Board(t);
  }

  return { connect, Board, HidTransport, BridgeTransport, parseSettings, nearestPalette,
           checkSet, MODES, MODE_CAPS, PALETTE, PAGE, hex, unhex, BRIDGE_URL };
})();
if (typeof module !== 'undefined') module.exports = K631;
