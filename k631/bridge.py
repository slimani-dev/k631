"""k631d: a thin HID bridge for browsers without WebHID (Firefox, Zen).

Chrome and Edge talk to the keyboard directly with WebHID.  Firefox and Zen
cannot, so this daemon gives them the same primitives over a WebSocket and
nothing more:

    set   report id + payload  -> HIDIOCSFEATURE on the vendor interface
    get   report id + length   -> HIDIOCGFEATURE
    xfer  set report 5, wait, get report 6, under one lock (a page read)
    input reports from the keyboard are pushed to every client as they arrive

All protocol logic (what to read, what to write, how to decode it) lives in
the page, in ui/k631.js, and is the same code for both transports.  The daemon
never sends anything to the keyboard on its own: no polling, no LED streaming,
no reads behind the page's back.

Safety: only the commands the vendor software itself sends are forwarded
(see ALLOWED_* below).  Anything else is refused, so a page cannot overwrite
the firmware through the bridge.  The WebSocket only accepts pages opened from
file:// or from this daemon, so other websites cannot reach the keyboard.

Protocol (JSON text frames):

    -> {"id": 1, "op": "set",  "report": 8, "data": "<hex payload>"}
    -> {"id": 2, "op": "get",  "report": 6, "length": 1031}
    -> {"id": 3, "op": "xfer", "cmd": "83c6000000", "delay": 0.08}
    -> {"id": 4, "op": "info"}
    <- {"id": n, "ok": true, "data": "<hex>"} | {"id": n, "ok": false, "error": "..."}
    <- {"type": "input", "iface": "vendor"|"keyboard", "data": "<hex report>"}
    <- {"type": "device", "connected": true|false, ...}
"""

from __future__ import annotations

import base64
import fcntl
import glob
import hashlib
import json
import os
import select
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VID, PID = 0x258A, 0x0049
HOST, PORT = "127.0.0.1", 8731
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --------------------------------------------------------------- allowlist
# Report 5 (mailbox, 5-byte payload): page reads the vendor app uses.
#   81        identify ("GetPassword")
#   83 C6     settings page
#   84 HH     table pages (keymap D8, macros DC, factory keymap D4)
#   88 / 89   colour table / stored per-key frames (read only)
ALLOWED_MAILBOX_OPS = {0x81, 0x83, 0x84, 0x88, 0x89}
# Report 6 (block write, 1031-byte payload): (opcode, page high byte).
ALLOWED_WRITES = {
    (0x03, 0xC6),   # settings
    (0x08, 0xC8),   # colour table
    (0x09, 0xCC),   # per-key frame 1
    (0x09, 0xD0),   # per-key frame 2
    (0x04, 0xD8),   # keymap
    (0x04, 0xDC),   # onboard macros
}
FRAME_HEADER = bytes((0x0A, 0x7A, 0x01))    # report 8, live LED buffer


def check_set(report: int, data: bytes) -> str | None:
    """Return why a SET_FEATURE is refused, or None if it is allowed."""
    if report == 8:
        if len(data) != 381 or data[:3] != FRAME_HEADER:
            return "report 8 must be 381 bytes starting 0A 7A 01"
        return None
    if report == 5:
        if len(data) != 5 or data[0] not in ALLOWED_MAILBOX_OPS:
            return "report 5: only page-read commands are allowed"
        return None
    if report == 6:
        if len(data) != 1031:
            return "report 6 must be 1031 bytes"
        if (data[0], data[1]) not in ALLOWED_WRITES or data[2] != 0:
            return f"report 6: write {data[0]:02x} {data[1]:02x}{data[2]:02x} is not allowed"
        return None
    return f"report {report} is not writable"


# ------------------------------------------------------------------ hidraw
def _ioc(nr: int, size: int) -> int:
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr


def _nodes():
    """Yield (path, report_descriptor) for every hidraw node of the keyboard."""
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            uevent = open(os.path.join(sys_path, "device/uevent")).read().upper()
            if f"{VID:08X}:{PID:08X}" not in uevent:
                continue
            desc = open(os.path.join(sys_path, "device/report_descriptor"), "rb").read()
        except OSError:
            continue
        yield "/dev/" + os.path.basename(sys_path), desc


def find_nodes() -> tuple[str | None, str | None]:
    """(vendor interface, boot keyboard interface)."""
    vendor = keyboard = None
    for path, desc in _nodes():
        if b"\x85\x06" in desc and b"\x06\x00\xff" in desc:
            vendor = path
        elif desc.startswith(b"\x05\x01\x09\x06"):
            keyboard = path
    return vendor, keyboard


class Board:
    """Opens the two hidraw nodes, forwards input, serialises feature I/O."""

    def __init__(self, broadcast):
        self.broadcast = broadcast
        self.lock = threading.Lock()        # one feature transaction at a time
        self.vendor_fd = None
        self.vendor_path = None
        self.keyboard_path = None
        self.error = None
        threading.Thread(target=self._watch, daemon=True).start()

    # -- connection ------------------------------------------------------
    def _watch(self):
        """Open the device when it appears; reopen after unplug."""
        while True:
            if self.vendor_fd is None:
                self._open()
            time.sleep(1.0)

    def _open(self):
        vendor, keyboard = find_nodes()
        if not vendor:
            self.error = "keyboard not found (USB 258a:0049)"
            return
        try:
            fd = os.open(vendor, os.O_RDWR)
        except OSError as exc:
            self.error = f"cannot open {vendor}: {exc.strerror} (run install.sh for the udev rule)"
            return
        with self.lock:
            self.vendor_fd, self.vendor_path, self.keyboard_path = fd, vendor, keyboard
            self.error = None
        threading.Thread(target=self._reader, args=(fd, "vendor"), daemon=True).start()
        if keyboard:
            try:
                kfd = os.open(keyboard, os.O_RDONLY)
                threading.Thread(target=self._reader, args=(kfd, "keyboard"), daemon=True).start()
            except OSError:
                pass
        log(f"connected: vendor {vendor}, keyboard {keyboard}")
        self.broadcast({"type": "device", **self.info()})

    def _lost(self, fd):
        with self.lock:
            if self.vendor_fd == fd:
                try:
                    os.close(fd)
                except OSError:
                    pass
                self.vendor_fd = None
                self.error = "keyboard disconnected"
                log("disconnected")
                self.broadcast({"type": "device", **self.info()})

    def _reader(self, fd, iface):
        """Forward every input report as it arrives (blocking read, no polling)."""
        while True:
            try:
                data = os.read(fd, 64)
            except OSError:
                data = b""
            if not data:
                if iface == "vendor":
                    self._lost(fd)
                else:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
                return
            self.broadcast({"type": "input", "iface": iface, "data": data.hex()})

    def info(self) -> dict:
        return {"connected": self.vendor_fd is not None, "vendor": self.vendor_path,
                "keyboard": self.keyboard_path, "error": self.error}

    # -- feature reports -------------------------------------------------
    def _fd(self):
        if self.vendor_fd is None:
            raise IOError(self.error or "keyboard not connected")
        return self.vendor_fd

    def _set(self, report: int, data: bytes):
        buf = bytearray([report]) + data
        fcntl.ioctl(self._fd(), _ioc(0x06, len(buf)), buf)

    def _get(self, report: int, length: int) -> bytes:
        buf = bytearray(length + 1)
        buf[0] = report
        fcntl.ioctl(self._fd(), _ioc(0x07, len(buf)), buf)
        return bytes(buf[1:])

    def set(self, report: int, data: bytes):
        why = check_set(report, data)
        if why:
            raise PermissionError(why)
        with self.lock:
            self._set(report, data)
            if report == 6:
                time.sleep(0.05)     # the vendor app waits 50 ms after a page write

    def get(self, report: int, length: int) -> bytes:
        if report not in (5, 6) or not 1 <= length <= 1031:
            raise PermissionError("only feature reports 5 and 6 can be read")
        with self.lock:
            return self._get(report, length)

    def xfer(self, cmd: bytes, delay: float) -> bytes:
        """Page read: SET report 5 (cmd), wait, GET report 6.  Atomic."""
        why = check_set(5, cmd)
        if why:
            raise PermissionError(why)
        with self.lock:
            self._set(5, cmd)
            time.sleep(max(0.01, min(delay, 0.5)))
            return self._get(6, 1031)


# --------------------------------------------------------------- websocket
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class Client:
    def __init__(self, sock):
        self.sock = sock
        self.wlock = threading.Lock()
        self.alive = True

    def send_text(self, text: str):
        payload = text.encode()
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x81, n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x81, 126, n)
        else:
            head = struct.pack("!BBQ", 0x81, 127, n)
        with self.wlock:
            try:
                self.sock.sendall(head + payload)
            except OSError:
                self.alive = False

    def send(self, obj):
        self.send_text(json.dumps(obj, separators=(",", ":")))

    def recv_frame(self):
        """Return (opcode, payload) or None when the socket closes."""
        def exact(n):
            buf = b""
            while len(buf) < n:
                chunk = self.sock.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError
                buf += chunk
            return buf
        try:
            b0, b1 = exact(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", exact(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", exact(8))[0]
            if n > 1 << 20:
                return None
            mask = exact(4) if b1 & 0x80 else b"\0\0\0\0"
            data = bytes(c ^ mask[i & 3] for i, c in enumerate(exact(n)))
            return b0 & 0x0F, data
        except (ConnectionError, OSError):
            return None


class Hub:
    def __init__(self):
        self.clients: set[Client] = set()
        self.lock = threading.Lock()
        self.board = Board(self.broadcast)

    def broadcast(self, obj):
        text = json.dumps(obj, separators=(",", ":"))
        with self.lock:
            clients = list(self.clients)
        for c in clients:
            c.send_text(text)

    def serve(self, client: Client):
        with self.lock:
            self.clients.add(client)
        client.send({"type": "device", **self.board.info()})
        try:
            while client.alive:
                frame = client.recv_frame()
                if frame is None:
                    break
                op, data = frame
                if op == 0x8:                       # close
                    break
                if op == 0x9:                       # ping -> pong
                    with client.wlock:
                        client.sock.sendall(bytes([0x8A, len(data)]) + data)
                    continue
                if op != 0x1:
                    continue
                threading.Thread(target=self.handle, args=(client, data), daemon=True).start()
        finally:
            with self.lock:
                self.clients.discard(client)

    def handle(self, client: Client, raw: bytes):
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        rid = msg.get("id")
        try:
            op = msg.get("op")
            if op == "set":
                self.board.set(int(msg["report"]), bytes.fromhex(msg["data"]))
                out = ""
            elif op == "get":
                out = self.board.get(int(msg["report"]), int(msg["length"])).hex()
            elif op == "xfer":
                out = self.board.xfer(bytes.fromhex(msg["cmd"]), float(msg.get("delay", 0.08))).hex()
            elif op == "info":
                client.send({"id": rid, "ok": True, "info": self.board.info()})
                return
            else:
                raise ValueError(f"unknown op {op!r}")
            client.send({"id": rid, "ok": True, "data": out})
        except Exception as exc:                    # report every failure to the page
            client.send({"id": rid, "ok": False, "error": str(exc) or type(exc).__name__})


HUB: Hub | None = None
ALLOWED_ORIGINS = {"null", "file://", f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/ws":
            return self.upgrade()
        if self.path.split("?")[0] in ("/", "/index.html"):
            try:
                body = open(os.path.join(ROOT, "index.html"), "rb").read()
            except OSError:
                return self.send_error(404, "index.html missing: run python3 ui/build.py")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def upgrade(self):
        origin = self.headers.get("Origin", "null")
        if origin not in ALLOWED_ORIGINS:
            log(f"refused websocket from origin {origin}")
            return self.send_error(403, "origin not allowed")
        key = self.headers.get("Sec-WebSocket-Key")
        if not key or self.headers.get("Upgrade", "").lower() != "websocket":
            return self.send_error(400)
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        sock = self.connection
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        HUB.serve(Client(sock))


def log(msg):
    print(f"k631d: {msg}", file=sys.stderr, flush=True)


def main(argv=None):
    global HUB
    HUB = Hub()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    log(f"listening on ws://{HOST}:{PORT}/ws (page: http://{HOST}:{PORT}/)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
