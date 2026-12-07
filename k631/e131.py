"""E1.31 (sACN) bridge: lets OpenRGB drive the keyboard.

OpenRGB cannot speak the keyboard's protocol, but it can drive an
"E1.31 (sACN)" device.  This daemon listens on UDP/5568 and forwards the
colours to the board as report 0x08 frames.

OpenRGB setup (Settings -> Manual Devices -> E1.31):

    Name            K631 PRO
    IP (Unicast)    127.0.0.1
    Start Universe  1
    Start Channel   1
    Num LEDs        68
    Universe Size   512        <- channels, not LEDs
    Keepalive Time  (empty)    <- see docs/OPENRGB.md, non-zero crashes 0.9/1.x
"""

from __future__ import annotations

import argparse
import colorsys
import socket
import struct
import sys
import threading
import time

from .device import SLOTS, DeviceError, Keyboard
from .layout import load_keys, row_order

ACN_ID = b"ASC-E1.17\x00\x00\x00"


class Bridge:
    def __init__(self, kb: Keyboard, order: str = "row", fps: float = 45.0):
        self.kb = kb
        keys = load_keys()
        self.order = sorted(keys, key=lambda k: k["slot"]) if order == "slot" else row_order(keys)
        self.led_count = len(self.order)
        self.period = 1.0 / fps
        self.packets = 0
        self.frames = 0
        self.last_rx = 0.0
        self._lock = threading.Lock()
        self._pending = None
        self._stop = threading.Event()
        self._writer = threading.Thread(target=self._write_loop, daemon=True)

    def start(self):
        self._writer.start()

    def stop(self):
        self._stop.set()
        self.kb.close()

    def submit(self, rgb: list[tuple[int, int, int]]):
        with self._lock:
            self._pending = rgb
        self.packets += 1
        self.last_rx = time.monotonic()

    def _write_loop(self):
        while not self._stop.is_set():
            with self._lock:
                pending, self._pending = self._pending, None
            if pending is None:
                time.sleep(0.002)
                continue
            frame = [(0, 0, 0)] * SLOTS
            for i, key in enumerate(self.order):
                if i < len(pending):
                    frame[key["slot"]] = pending[i]
            try:
                self.kb.send_frame(frame)
                self.frames += 1
            except DeviceError as exc:
                print(f"device error: {exc}", file=sys.stderr)
                time.sleep(0.5)
            time.sleep(self.period)


def parse_sacn(data: bytes):
    """Return (universe, first_channel, slots) or None.

    OpenRGB's libe131 writes a root layer 16 bytes longer than the spec one, so
    the framing layer is located by its vector instead of a fixed offset.
    """
    if len(data) < 130 or data[4:16] != ACN_ID:
        return None
    i = data.find(b"\x00\x00\x00\x02", 18, 90)      # framing vector
    if i < 0:
        return None
    fs = i - 2                                       # framing layer start
    universe = struct.unpack_from(">H", data, fs + 75)[0]
    dmp = fs + 79                                    # DMP layer start
    if dmp + 9 > len(data) or data[dmp] != 0x02 or data[dmp + 1] != 0xA1:
        return None
    first = struct.unpack_from(">H", data, dmp + 2)[0]
    count = struct.unpack_from(">H", data, dmp + 6)[0]
    slots = data[dmp + 9:dmp + 9 + max(0, count - 1)]
    return universe, first, slots


def run_bridge(args) -> int:
    kb = Keyboard(args.device)
    bridge = Bridge(kb, args.order, args.fps)
    bridge.start()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    except OSError:
        pass
    sock.bind(("", args.port))
    sock.settimeout(0.5)

    if args.mcast:
        for group in {f"239.255.{(args.universe >> 8) & 0xFF}.{args.universe & 0xFF}",
                      "239.255.0.1"}:
            try:
                mreq = socket.inet_aton(group) + socket.inet_aton("0.0.0.0")
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                print(f"joined {group}")
            except OSError as exc:
                print(f"multicast {group}: {exc}", file=sys.stderr)

    print(f"listening on udp/{args.port} for universe {args.universe}, "
          f"{bridge.led_count} LEDs ({args.order} order)")

    last_report = time.monotonic()
    try:
        while True:
            try:
                data, _ = sock.recvfrom(2048)
            except socket.timeout:
                data = None
            if data:
                parsed = parse_sacn(data)
                if parsed:
                    universe, first, slots = parsed
                    if universe == args.universe:
                        base = first if first == 0 else first - 1
                        rgb = []
                        for i in range(bridge.led_count):
                            o = base + i * 3
                            rgb.append((slots[o], slots[o + 1], slots[o + 2])
                                       if o + 2 < len(slots) else (0, 0, 0))
                        bridge.submit(rgb)
            now = time.monotonic()
            if now - last_report >= 2.0:
                last_report = now
                age = now - bridge.last_rx if bridge.last_rx else 99
                print(f"{'receiving' if age < 2 else 'idle'}: {bridge.packets} packets, "
                      f"{bridge.frames} frames sent", flush=True)
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        sock.close()
        bridge.stop()
    return 0


def run_test(args) -> int:
    """No OpenRGB: stream a local rainbow to prove the path."""
    kb = Keyboard(args.device)
    bridge = Bridge(kb, args.order, args.fps)
    bridge.start()
    print("test pattern running - Ctrl+C to stop")
    t0 = time.monotonic()
    try:
        while True:
            t = time.monotonic() - t0
            rgb = []
            for i in range(bridge.led_count):
                r, g, b = colorsys.hsv_to_rgb((i / bridge.led_count - t * 0.25) % 1, 1, 1)
                rgb.append((int(r * 255), int(g * 255), int(b * 255)))
            bridge.submit(rgb)
            time.sleep(1 / 30)
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        bridge.stop()
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="k631 e131",
                                description="E1.31 bridge: OpenRGB -> K631 PRO")
    p.add_argument("--universe", type=int, default=1)
    p.add_argument("--start", type=int, default=1, help="first channel (1-based)")
    p.add_argument("--port", type=int, default=5568)
    p.add_argument("--fps", type=float, default=45)
    p.add_argument("--order", choices=("row", "slot"), default="row")
    p.add_argument("--mcast", action="store_true", help="also join the multicast group")
    p.add_argument("--device", default=None)
    p.add_argument("--test", action="store_true", help="run a local demo pattern")
    args = p.parse_args(argv)
    try:
        return run_test(args) if args.test else run_bridge(args)
    except DeviceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
