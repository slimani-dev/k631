# UI

| file | what it is |
|---|---|
| `../index.html` | **generated** page (repository root) you open from `file://`; the server serves the same file. Do not edit by hand. |
| `studio.html` | design source: the Lighting Studio mockup with Tailwind classes |
| `tailwind.js` | vendored Tailwind Play CDN build (MIT), inlined at build time so the page works offline |
| `build.py` | builds `../index.html`: inlines Tailwind, injects the key → slot map and the HID layer |

Rebuild after editing the design:

```bash
python3 ui/build.py
```

`build.py` also wires the hardware:

- maps the design's key ids (`esc`, `q`, `lbracket`, …) to the report `0x08`
  slots from `k631/data/keys.json`,
- inlines `k631.js` (the protocol: page reads with echo check, settings
  writes, macros, key/Fn input decoding, allowlist) and `transport.js` (glue
  between the UI and `K631.Board`).

Transports: WebHID in Chrome/Edge, the `k631d` WebSocket bridge elsewhere
(`?transport=bridge` forces it). Both give the same `Board` object, so the UI
code has one path. Nothing is sent to the keyboard unless the user acts.
