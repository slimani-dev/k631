      /* ============ transport glue: the page talks to the board through K631 ============
         Chrome / Edge: WebHID directly.  Firefox / Zen: the k631d bridge.
         Both give the same Board object (ui/k631.js), so every feature below
         works the same way on both. */
      const SLOTS = __SLOTS__;
      const TABLES = __TABLES__;            /* key id -> per-key frame index */
      const API = '';                       /* legacy, unused */
      let board = null;                      /* K631.Board once connected */
      const boardSubs = new Set();           /* UI handlers for board events */

      function hexToRgb(hex){
        const h = (hex || '#000000').replace('#','');
        if (h.length !== 6) return [0,0,0];
        return [parseInt(h.slice(0,2),16)||0, parseInt(h.slice(2,4),16)||0, parseInt(h.slice(4,6),16)||0];
      }

      function showToast(msg){
        syncToast.textContent = msg;
        syncToast.classList.remove('opacity-0');
        syncToast.classList.add('opacity-100');
        clearTimeout(showToast._t);
        showToast._t = setTimeout(() => {
          syncToast.classList.remove('opacity-100');
          syncToast.classList.add('opacity-0');
        }, 2600);
      }

      function setBadge(text){ modeBadgeText.textContent = text; }

      function setLink(state, title){
        const el = document.getElementById('feedState');
        if (!el) return;
        const live = state === 'live';
        el.textContent = live ? '● live' : '● ' + state;
        el.className = 'font-mono text-mono-sm ' + (live ? 'text-secondary' : 'text-primary');
        el.title = title || '';
      }

      function showHelper(show, text){
        const help = document.getElementById('hidHelp');
        if (!help) return;
        if (text) document.getElementById('hidHelpText').textContent = text;
        help.style.display = show ? 'flex' : 'none';
      }

      function onBoard(fn){ boardSubs.add(fn); return () => boardSubs.delete(fn); }

      function attachBoard(b){
        board = b;
        window.k631board = b;               /* for the console */
        b.events.on((ev) => {
          if (ev.type === 'device'){
            if (ev.connected){ setBadge(boardLabel()); setLink('live'); showHelper(false); }
            else { setBadge('keyboard · not connected'); setLink('offline', ev.error || ''); }
          }
          boardSubs.forEach(fn => { try { fn(ev); } catch (e) { console.error(e); } });
        });
        setBadge(boardLabel());
        setLink(b.t.connected === false ? 'offline' : 'live',
                b.kind === 'webhid' ? 'WebHID' : 'k631d bridge');
        showHelper(false);
        boardSubs.forEach(fn => fn({ type: 'connected', kind: b.kind }));
      }

      function boardLabel(){
        if (!board) return 'keyboard · not connected';
        return board.kind === 'webhid' ? 'USB · WebHID' : 'USB · k631d bridge';
      }

      /* Connect.  interactive=true only from a click (WebHID needs a user
         gesture to show the device picker). */
      async function connectHid(interactive){
        if (board) return board;
        try {
          const b = await K631.connect({ interactive: interactive !== false });
          if (!b){
            setBadge('click to connect the keyboard');
            showHelper(true, 'Click the "click to connect" badge at the top and pick the K631 in the browser dialog.');
            return null;
          }
          attachBoard(b);
          if (b.kind === 'webhid') navigator.hid.addEventListener('disconnect', (e) => {
            if (b.t.device === e.device){ board = null; setBadge('keyboard · disconnected'); setLink('offline'); }
          });
          return b;
        } catch (e) {
          if (!K631.HidTransport.available()){
            setBadge('bridge not running');
            setLink('offline', 'k631d is not running');
            showHelper(true);
            setTimeout(() => connectHid(false), 3000);   /* repair only: retry the socket */
          } else {
            showToast('Connect failed: ' + e.message);
          }
          return null;
        }
      }

      /* ---- the operations the UI uses ---- */
      function uiToEffect(p){
        return {
          mode: p.effect,
          color: p.multicolour ? null : p.color,
          multicolour: !!p.multicolour,
          speed: Math.round(p.speed) - 1,              /* UI 1..5 -> board 0..4 */
          brightness: Math.round(p.brightness * 4),    /* UI 0..1 -> board 0..4 */
        };
      }
      async function boardApply(payload){
        if (!board) throw new Error('keyboard not connected');
        if (payload.effect === 'perkey') {
          const colors = {};
          for (const [id, hex] of Object.entries(payload.perkey || {})) {
            if (TABLES[id] == null || !hex) continue;
            colors[TABLES[id]] = hexToRgb(hex).map(v => Math.round(v * payload.brightness));
          }
          return board.setPerKey(colors);
        }
        if (payload.effect === 'off')        /* LED off = static at brightness 0 */
          return board.setEffect({ mode: 'static', brightness: 0 });
        if (K631.MODES.indexOf(payload.effect) < 0 || K631.MODES.indexOf(payload.effect) > 19)
          throw new Error(payload.effect + ' cannot be stored on the board');
        return board.setEffect(uiToEffect(payload));
      }
      async function boardReadPerKey(){
        const byTable = await board.readPerKey(0), out = {};
        for (const [id, t] of Object.entries(TABLES)) if (byTable[t]) out[id] = byTable[t];
        return out;
      }
      async function boardRead(){
        if (!board) throw new Error('keyboard not connected');
        return board.readState();
      }

      /* onboard macros at 0xDC00: six 0x80-byte slots, "00 01" header, then
         (delay|release, HID usage) pairs, "00 00" ends (docs/MACROS.md) */
      const MACRO = (() => {
        const CODES = {};
        'abcdefghijklmnopqrstuvwxyz'.split('').forEach((c, i) => CODES[c] = 0x04 + i);
        '1234567890'.split('').forEach((c, i) => CODES[c] = 0x1e + i);
        CODES[' '] = 0x2c;
        const CHARS = {}; for (const k in CODES) CHARS[CODES[k]] = k;
        function decode(b){
          if (b[0] !== 0x00 || b[1] !== 0x01) return '';
          let out = '', shift = false;
          for (let i = 2; i + 1 < b.length; i += 2){
            const d = b[i], c = b[i + 1];
            if (d === 0 && c === 0) break;
            const rel = !!(d & 0x80);
            if (c === 0xe1) shift = !rel;
            else if (c === 0x28 && !rel) out += '\n';
            else if (!rel && CHARS[c]) out += shift ? CHARS[c].toUpperCase() : CHARS[c];
          }
          return out;
        }
        function encode(text){
          const ev = [];
          for (const ch of text){
            if (ch === '\n'){ ev.push(0x01, 0x28, 0x80, 0x28); continue; }
            const c = CODES[ch.toLowerCase()];
            if (c == null) throw new Error('cannot type "' + ch + '" in a board macro (letters, digits, space)');
            const up = ch !== ch.toLowerCase();
            if (up) ev.push(0x01, 0xe1);
            ev.push(0x01, c, 0x80, c);
            if (up) ev.push(0x80, 0xe1);
          }
          if (ev.length + 4 > 0x80) throw new Error('too long for one slot');
          const out = new Uint8Array(0x80);
          out[0] = 0x00; out[1] = 0x01; out.set(ev, 2);
          return out;
        }
        return { decode, encode };
      })();
      async function boardMacros(){
        if (!board) throw new Error('keyboard not connected');
        const page = await board.readMacros();
        return [0,1,2,3,4,5].map(i => MACRO.decode(page.subarray(i * 0x80, i * 0x80 + 0x80)));
      }
      async function boardWriteMacro(slot, text){
        if (!board) throw new Error('keyboard not connected');
        const page = new Uint8Array(await board.readMacros());
        page.set(MACRO.encode(text), (slot - 1) * 0x80);
        await board.writeMacros(page);
      }

      (function initTransport(){
        const repo = decodeURIComponent(location.pathname).replace(/\/index\.html$/, '');
        const c0 = document.getElementById('hidCmd0');
        if (c0 && location.protocol === 'file:') c0.textContent = 'cd ' + repo;
        const close = document.getElementById('hidHelpClose');
        if (close) close.onclick = () => showHelper(false);
        const retry = document.getElementById('hidHelpRetry');
        if (retry) retry.onclick = () => connectHid(true);
        document.querySelectorAll('.hid-copy').forEach(btn => {
          btn.onclick = () => {
            navigator.clipboard?.writeText(document.getElementById(btn.dataset.cmd).textContent);
            showToast('Copied to clipboard');
          };
        });
        /* silent connect at load: a WebHID device granted before, or the bridge */
        setTimeout(() => connectHid(false), 0);
      })();
