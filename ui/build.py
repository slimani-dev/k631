#!/usr/bin/env python3
"""Build the self-contained Studio UI.

Inputs
    ui/studio.html        design (Tailwind classes, mock interactions)
    ui/tailwind.js        vendored Tailwind Play CDN, inlined for offline use
    k631/data/keys.json   key -> LED slot map

Output
    index.html (root)     the page you open from file:// (or the server serves it)

The built page drives the keyboard two ways:
    * WebHID        when the browser has it (Chrome/Edge) — no server needed
    * local daemon  otherwise, via the k631 server (`./bin/k631 ui`)
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def slot_map() -> dict[str, int]:
    """Map the design's key ids to the report 0x08 slots."""
    ids = {
        "esc": "Esc", "minus": "-", "equal": "=", "backspace": "Backspace",
        "del": "Delete", "tab": "Tab", "lbracket": "[", "rbracket": "]",
        "backslash": "\\", "tilde": "`", "caps": "CapsLock", "semi": ";",
        "quote": "'", "enter": "Enter", "pgup": "PgUp", "lshift": "LShift",
        "comma": ",", "period": ".", "slash": "/", "rshift": "RShift",
        "up": "Up", "pgdn": "PgDn", "lctrl": "LCtrl", "win": "LWin",
        "lalt": "LAlt", "space": "Space", "ralt": "RAlt", "fn": "Fn",
        "fn2": "App", "left": "Left", "down": "Down", "right": "Right",
    }
    for c in "1234567890":
        ids[c] = c
    for c in "abcdefghijklmnopqrstuvwxyz":
        ids[c] = c.upper()

    keys = json.load(open(os.path.join(ROOT, "k631", "data", "keys.json"), encoding="utf-8"))
    by_name = {k["name"]: k["slot"] for k in keys}

    slots, missing = {}, []
    for kid, name in ids.items():
        if name in by_name:
            slots[kid] = by_name[name]
        else:
            missing.append((kid, name))
    if missing:
        sys.exit(f"unmapped key ids: {missing}")
    if len(slots) != len(keys):
        sys.exit(f"mapped {len(slots)} ids but keys.json has {len(keys)} keys")
    return slots


def table_map() -> dict[str, int]:
    """key id -> per-key frame index (the `table` field; verified: index 35 lights Delete)."""
    keys = json.load(open(os.path.join(ROOT, "k631", "data", "keys.json"), encoding="utf-8"))
    by_slot = {k["slot"]: k["table"] for k in keys}
    return {kid: by_slot[slot] for kid, slot in slot_map().items()}


def cartoon_map() -> dict[str, list[list[int]]]:
    """Animation paths from the vendor unit files, in report 0x08 slot space."""
    keys = json.load(open(os.path.join(ROOT, "k631", "data", "keys.json"), encoding="utf-8"))
    slots = {k["name"].lower(): k["slot"] for k in keys}
    try:
        raw = json.load(open(os.path.join(ROOT, "k631", "data", "cartoon.json"), encoding="utf-8"))
    except OSError:
        return {}
    out = {}
    for name, groups in raw.items():
        units = []
        for group in groups:
            unit = [slots[key.lower()] for key in group if key.lower() in slots]
            if unit:
                units.append(unit)
        if units:
            out[name] = units
    return out


HELPER_HTML = """
    <!-- fallback helper: shown when the page cannot reach the hardware -->
    <div id="hidHelp"
         class="hidden flex-col gap-gutter-sm rounded-md border border-outline-variant bg-surface-container p-gutter-md font-mono text-mono-sm text-on-surface-variant">
      <div class="flex items-start justify-between gap-gutter-md">
        <div class="flex flex-col gap-1">
          <h3 class="font-title text-title-sm text-on-surface">No browser HID support</h3>
          <p id="hidHelpText">This browser has no WebHID (Firefox, Zen, Safari). Chrome and Edge talk to the keyboard directly; here the page needs the small k631d bridge:</p>
        </div>
        <button id="hidHelpClose" aria-label="dismiss"
                class="px-2 py-1 rounded hover:text-on-surface cursor-pointer">✕</button>
      </div>

      <ol class="flex flex-col gap-2 pt-1">
        <li id="hidStep0" class="flex flex-wrap items-center gap-2">
          <span class="w-5 h-5 rounded-full bg-surface-container-high text-on-surface text-center leading-5">0</span>
          <span class="text-on-surface">Go to the project folder</span>
          <code id="hidCmd0" class="px-2 py-1 rounded bg-surface-container-high text-on-surface">cd /path/to/k631</code>
          <button class="hid-copy px-2 py-1 rounded border border-outline-variant hover:border-outline cursor-pointer" data-cmd="hidCmd0">copy</button>
        </li>
        <li id="hidStep1" class="flex flex-wrap items-center gap-2">
          <span class="w-5 h-5 rounded-full bg-surface-container-high text-on-surface text-center leading-5">1</span>
          <span class="text-on-surface">Install once</span>
          <code id="hidCmd1" class="px-2 py-1 rounded bg-surface-container-high text-on-surface">./install.sh</code>
          <button class="hid-copy px-2 py-1 rounded border border-outline-variant hover:border-outline cursor-pointer" data-cmd="hidCmd1">copy</button>
          <span class="text-outline">(udev rule + k631d service, asks for sudo)</span>
        </li>
        <li id="hidStep2" class="flex flex-wrap items-center gap-2">
          <span class="w-5 h-5 rounded-full bg-surface-container-high text-on-surface text-center leading-5">2</span>
          <span class="text-on-surface">Or run it by hand</span>
          <code id="hidCmd2" class="px-2 py-1 rounded bg-surface-container-high text-on-surface">./bin/k631d</code>
          <button class="hid-copy px-2 py-1 rounded border border-outline-variant hover:border-outline cursor-pointer" data-cmd="hidCmd2">copy</button>
          <span class="text-outline">only forwards HID reports; sends nothing by itself</span>
        </li>
        <li id="hidStep3" class="flex flex-wrap items-center gap-2">
          <span class="w-5 h-5 rounded-full bg-surface-container-high text-on-surface text-center leading-5">3</span>
          <span class="text-on-surface">Open</span>
          <a id="hidHelpLink" href="http://127.0.0.1:8731/"
             class="px-2 py-1 rounded border border-outline-variant hover:border-outline text-secondary">http://127.0.0.1:8731/</a>
          <span id="hidStep3Note" class="text-outline">or keep using this file: it connects by itself</span>
        </li>
      </ol>

      <div class="flex flex-wrap items-center gap-2 pt-1">
        <button id="hidHelpRetry" class="px-3 py-1 rounded bg-primary text-on-primary font-label cursor-pointer">Retry connection</button>
        <span class="text-outline">the page connects by itself once k631d is up</span>
      </div>

      <p class="pt-1 text-outline">
        Prefer no daemon? Open this same file in Chrome or Edge and press
        <span class="text-on-surface">Apply to Keyboard</span>.
      </p>
    </div>
"""

HID_JS = open(os.path.join(HERE, "transport.js"), encoding="utf-8").read()
K631_JS = open(os.path.join(HERE, "k631.js"), encoding="utf-8").read()


def build() -> str:
    studio = open(os.path.join(HERE, "studio.html"), encoding="utf-8").read()
    tw = open(os.path.join(HERE, "tailwind.js"), encoding="utf-8").read()
    slots = slot_map()

    assert "</script" not in tw.lower(), "tailwind bundle contains </script"
    studio = studio.replace(
        '<script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>',
        "<script>/* Tailwind Play CDN, inlined for offline use */\n" + tw + "\n</script>",
    )

    cartoon = json.dumps(cartoon_map(), separators=(",", ":"))
    assert "</script" not in cartoon.lower(), "cartoon data contains </script"
    studio = studio.replace("/*__CARTOON__*/ {}", cartoon, 1)

    studio = studio.replace("    <!-- Centerpiece:", HELPER_HTML + "\n    <!-- Centerpiece:", 1)
    studio = studio.replace("      const keyElements = [];\n",
                            "      const keyElements = [];\n" + K631_JS + "\n" + HID_JS.replace(
                                "__SLOTS__", "{" + ",".join(f'"{k}":{v}' for k, v in slots.items()) + "}").replace(
                                "__TABLES__", json.dumps(table_map(), separators=(",", ":"))),
                            1)

    # the connectivity badge connects; the apply button connects / force-sends
    studio = studio.replace("2.4G · 1000Hz", "USB-C · not connected")
    studio = studio.replace("""      const modes = ['2.4G · 1000Hz', 'BT 5.0 · CH1', 'USB-C · WIRED'];
      let modeIdx = 0;
      modeBadge.addEventListener('click', () => {
        modeIdx = (modeIdx + 1) % modes.length;
        modeBadgeText.textContent = modes[modeIdx];
      });""", "      modeBadge.addEventListener('click', () => connectHid(true));", 1)
    studio = studio.replace("""      syncProfileBtn.addEventListener('click', () => {
        syncToast.classList.remove('opacity-0');
        syncToast.classList.add('opacity-100');
        setTimeout(() => {
          syncToast.classList.remove('opacity-100');
          syncToast.classList.add('opacity-0');
        }, 2200);
      });""", """      syncProfileBtn.addEventListener('click', () => {
        if (!board) { connectHid(true); return; }
        lastApply = ''; scheduleApply(0);
      });""", 1)

    out = os.path.join(ROOT, "index.html")
    open(out, "w", encoding="utf-8").write(studio)
    return out


if __name__ == "__main__":
    path = build()
    print(f"built {path} ({os.path.getsize(path) // 1024} KB, {len(slot_map())} keys mapped)")
