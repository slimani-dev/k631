"""hidraw access to the vendor interface of the keyboard.

The board exposes two HID interfaces.  Interface 1 (usage page 0xFF00) has
three feature reports; this module only ever sends report 0x08, the live
per-key LED frame:

    byte 0      0x08           report id
    bytes 1-3   0A 7A 01       command header
    bytes 4..   126 x RGB      one interleaved triplet per LED slot

Report 0x06 (1031 bytes) writes the settings block at flash page 0xB600 and is
deliberately not implemented: a wrong packet there can erase the firmware.
"""

from __future__ import annotations

import errno
import fcntl
import glob
import os
import threading
import time

from . import PID, VID

REPORT_ID = 0x08
FRAME_HEADER = bytes((0x08, 0x0A, 0x7A, 0x01))
FRAME_LEN = 382           # report id + 3 header bytes + 126 * 3
SLOTS = 126


def _ioc(nr: int, size: int) -> int:
    """_IOWR('H', nr, size), as used by HIDIOCGFEATURE/HIDIOCSFEATURE."""
    return (3 << 30) | (size << 16) | (ord("H") << 8) | nr


def find_hidraw() -> str | None:
    """Return the hidraw node of the vendor interface, or None."""
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            uevent = open(os.path.join(sys_path, "device/uevent")).read()
        except OSError:
            continue
        if f"{VID:08X}:{PID:08X}" not in uevent.upper():
            continue
        try:
            desc = open(os.path.join(sys_path, "device/report_descriptor"), "rb").read()
        except OSError:
            continue
        # report 0x08 with a payload of 0x017d bytes: the live LED frame
        if b"\x85\x08" in desc and b"\x96\x7d\x01" in desc:
            return "/dev/" + os.path.basename(sys_path)
    return None


def find_keyboard_hidraw() -> str | None:
    """Return the hidraw node of the normal keyboard interface (report 0x01)."""
    vendor = find_hidraw()
    fallback = None
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        node = "/dev/" + os.path.basename(sys_path)
        if node == vendor:
            continue
        try:
            uevent = open(os.path.join(sys_path, "device/uevent")).read()
        except OSError:
            continue
        if f"{VID:08X}:{PID:08X}" not in uevent.upper():
            continue
        try:
            desc = open(os.path.join(sys_path, "device/report_descriptor"), "rb").read()
        except OSError:
            continue
        if b"\x85\x08" in desc:
            continue
        fallback = fallback or node
        if b"\x05\x01" in desc and b"\x09\x06" in desc:
            return node
    return fallback


def usb_info(path: str) -> dict:
    """Read the USB device attributes behind a hidraw node."""
    usb = os.path.realpath(f"/sys/class/hidraw/{os.path.basename(path)}/device")
    for _ in range(6):                      # climb to the USB device node
        if os.path.exists(os.path.join(usb, "idVendor")):
            break
        usb = os.path.dirname(usb)
    out = {}
    for key, attr in (("manufacturer", "manufacturer"), ("product", "product"),
                      ("serial", "serial"), ("bcdDevice", "bcdDevice"),
                      ("idVendor", "idVendor"), ("idProduct", "idProduct")):
        try:
            with open(os.path.join(usb, attr)) as fh:
                out[key] = fh.read().strip()
        except OSError:
            pass
    return out


class DeviceError(RuntimeError):
    """The keyboard is missing, busy or not accessible."""


class Keyboard:
    """Writer for the vendor HID interface."""

    def __init__(self, path: str | None = None):
        self.path = path or find_hidraw()
        if not self.path:
            raise DeviceError(
                "Keyboard not found. Connect it with the USB-C cable "
                "(the 2.4 GHz dongle does not expose the vendor interface)."
            )
        try:
            self.fd = os.open(self.path, os.O_RDWR)
        except PermissionError:
            raise DeviceError(
                f"No permission on {self.path}. Install the udev rule:\n"
                "  sudo install -m644 udev/99-redragon-k631.rules /etc/udev/rules.d/\n"
                "  sudo udevadm control --reload-rules && sudo udevadm trigger"
            ) from None
        self._lock = threading.Lock()

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------------------------------------------------------- feature reports
    def _set_feature(self, payload: bytes) -> None:
        buf = bytearray(payload)
        fcntl.ioctl(self.fd, _ioc(0x06, len(buf)), buf)

    def _get_feature(self, report_id: int, size: int) -> bytes:
        buf = bytearray(size)
        buf[0] = report_id
        fcntl.ioctl(self.fd, _ioc(0x07, size), buf)
        return bytes(buf)

    def read_page(self, page: int) -> bytes:
        """Read a 1 KB flash page (vendor handshake 05 83 HH LL)."""
        return self.read_table(0x83, page)

    def read_table(self, op: int, page: int) -> bytes:
        """Read a 1 KB page with a specific mailbox opcode.

        ``0x83`` is the settings view, ``0x84`` the table view (keymap, macros),
        ``0x88`` the colour table and ``0x89`` the stored per-key frames.
        """
        with self._lock:
            try:
                self._set_feature(bytes((0x05, op, (page >> 8) & 0xFF, page & 0xFF, 0, 0)))
                time.sleep(0.08)
                return self._get_feature(0x06, 1032)[8:8 + 1024]
            except OSError as exc:
                raise DeviceError(f"page read failed ({exc.strerror})") from None

    def read_palette(self) -> list[tuple[int, int, int]] | None:
        """The 7-colour palette the board uses (configured, not the live frame).

        The board's 0xC800 page has a 21-byte prefix before the repeating
        palette; the reply is scanned for the first run that looks like seven
        RGB triples made of 0/255 components.
        """
        try:
            data = self.read_table(0x88, 0xC800)
        except DeviceError:
            return None
        for start in range(0, 64):
            chunk = data[start:start + 21]
            if len(chunk) != 21 or any(b not in (0, 255) for b in chunk):
                continue
            colours = [tuple(chunk[i:i + 3]) for i in range(0, 21, 3)]
            if len(set(colours)) == 7 and (0, 0, 0) not in colours:
                return colours
        return None


    def write_page(self, page: int, data: bytes, op: int = 0x03, param: int = 0x00) -> None:
        """Write a 1 KB page (vendor command 06 <op> HH LL <param> 00 00 00)."""
        if len(data) != 1024:
            raise ValueError("page must be 1024 bytes")
        with self._lock:
            try:
                self._set_feature(bytes((0x06, op, (page >> 8) & 0xFF, page & 0xFF,
                                       param, 0, 0, 0)) + data)
                time.sleep(0.12)
            except OSError as exc:
                raise DeviceError(f"page write failed ({exc.strerror})") from None

    def write_raw(self, payload: bytes) -> None:
        """Send a complete report-6 payload exactly as captured from the vendor app."""
        with self._lock:
            try:
                self._set_feature(payload)
                time.sleep(0.12)
            except OSError as exc:
                raise DeviceError(f"raw write failed ({exc.strerror})") from None

    def send_frame(self, colors) -> None:
        """Write one LED frame. ``colors`` is a sequence of 126 (r, g, b)."""
        buf = bytearray(FRAME_HEADER + bytes(SLOTS * 3))
        off = len(FRAME_HEADER)
        for r, g, b in colors:
            buf[off] = r & 0xFF
            buf[off + 1] = g & 0xFF
            buf[off + 2] = b & 0xFF
            off += 3
        with self._lock:
            try:
                fcntl.ioctl(self.fd, _ioc(0x06, FRAME_LEN), buf)
            except OSError as exc:
                if exc.errno in (errno.ENODEV, errno.EPIPE, errno.EIO, errno.ETIMEDOUT):
                    raise DeviceError(f"Keyboard stopped answering ({exc.strerror})") from None
                raise
