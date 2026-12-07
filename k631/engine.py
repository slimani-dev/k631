"""The streaming engine: owns the device, the state and the animation loop.

State lives in the daemon (``~/.local/share/k631/state.json``), not in the
browser, so it survives reloads, is shared by every browser on the machine and
can keep running after the page is closed (the page hands the effect over).
"""

from __future__ import annotations

import json
import os
import threading
import time

from .colors import scale
from .device import Keyboard
from .effects import ANIMATED, EFFECTS
from .layout import load_keys

STATE_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "k631")
STATE_FILE = os.path.join(STATE_DIR, "state.json")


class Engine:
    def __init__(self, device_path: str | None = None):
        self.keys = load_keys()
        self.device = Keyboard(device_path)
        self.brightness = 1.0
        self.state = {"effect": "rainbow", "params": {}}
        self.active = False          # only when live preview is on
        self.frames = 0
        self.last_colors = None
        self.last_frame = time.monotonic()
        self.epoch = time.monotonic()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._dirty = threading.Event()
        self._lock = threading.Lock()
        self._save_timer: threading.Timer | None = None
        self.load_state()

    # ---------------------------------------------------------------- state
    def load_state(self) -> None:
        try:
            with open(STATE_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        if isinstance(data.get("state"), dict):
            effect = data["state"].get("effect")
            if effect in EFFECTS:
                self.state = {"effect": effect, "params": data["state"].get("params", {})}
        if isinstance(data.get("brightness"), (int, float)):
            self.brightness = max(0.0, min(1.0, float(data["brightness"])))

    def save_state(self) -> None:
        """Write the state file (debounced)."""
        def write():
            try:
                os.makedirs(STATE_DIR, exist_ok=True)
                tmp = STATE_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"state": self.state, "brightness": self.brightness}, fh)
                os.replace(tmp, STATE_FILE)
            except OSError:
                pass
        with self._lock:
            if self._save_timer:
                self._save_timer.cancel()
            self._save_timer = threading.Timer(0.4, write)
            self._save_timer.daemon = True
            self._save_timer.start()

    def snapshot(self) -> dict:
        return {"state": self.state, "brightness": self.brightness,
                "active": self.active, "frames": self.frames}

    def apply_state(self, state: dict) -> None:
        with self._lock:
            self.state = state
        self._dirty.set()
        self.save_state()

    def set_brightness(self, value: float) -> None:
        self.brightness = max(0.0, min(1.0, value))
        self._dirty.set()
        self.save_state()

    def set_active(self, active: bool) -> None:
        self.active = bool(active)
        self._dirty.set()

    # ---------------------------------------------------------------- frames
    def frame(self, t: float) -> list:
        effect = EFFECTS.get(self.state["effect"], EFFECTS["rainbow"])
        colors = effect.render(t, self.keys, self.state.get("params", {}))
        if self.brightness < 1.0:
            colors = [scale(c, self.brightness) for c in colors]
        return colors

    def _run(self, fps: float) -> None:
        period = 1.0 / fps
        while not self._stop.is_set():
            if not self.active:
                time.sleep(0.05)
                continue
            if self.state["effect"] in ANIMATED or self._dirty.is_set():
                self._dirty.clear()
                try:
                    colors = self.frame(time.monotonic() - self.epoch)
                    self.device.send_frame(colors)
                    self.last_colors = colors
                    self.frames += 1
                except Exception:
                    time.sleep(1.0)
                    continue
            time.sleep(max(0.0, period - 0.002))

    def start(self, fps: float = 30.0) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, args=(fps,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self.device.close()
