#!/usr/bin/env python3
"""Record the keyboard with a webcam so its animation can be analysed.

The keyboard has no "read the LEDs" request: report 0x08 only goes *to* the
board.  A camera is therefore the only way to capture what it is actually
showing.

Examples:

    # one still, to check the framing
    python3 tools/capture_board.py --still /tmp/board.jpg

    # 10 seconds of video at 30 fps
    python3 tools/capture_board.py --seconds 10

    # one clip per mode (change modes on the keyboard while it records)
    python3 tools/capture_board.py --seconds 12 --out captures/rainbowWheel.mkv

Aim the camera at the keyboard, keep it steady and dim the room lights.  The
board's own LEDs should be the brightest thing in the frame; do not point a
desk lamp at it.  Change effects with Fn+PgUp / Fn+PgDn (no host write) or from
the Studio UI, then record.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import shutil
import subprocess
import sys


def run(cmd: list[str]) -> int:
    print("+", " ".join(cmd))
    return subprocess.call(cmd)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device", default="/dev/video0")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--size", default="", help="e.g. 1280x720 (default: camera default)")
    ap.add_argument("--still", metavar="FILE", help="grab one JPEG and exit")
    ap.add_argument("--out", metavar="FILE", help="output video (default captures/board_<time>.mkv)")
    args = ap.parse_args()

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not installed")
    if not os.path.exists(args.device):
        sys.exit(f"no camera at {args.device} (try: ls /dev/video*)")

    common = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
              "-f", "v4l2", "-i", args.device]
    if args.size:
        common = common[:7] + ["-video_size", args.size] + common[7:]

    if args.still:
        os.makedirs(os.path.dirname(os.path.abspath(args.still)), exist_ok=True)
        cmd = common + ["-frames:v", "1", "-q:v", "2", args.still]
        sys.exit(run(cmd))

    out = args.out
    if not out:
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = os.path.join("captures", f"board_{stamp}.mkv")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    cmd = common + [
        "-t", f"{args.seconds:g}",
        "-framerate", str(args.fps),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        out,
    ]
    code = run(cmd)
    if code == 0:
        print(f"wrote {out} ({os.path.getsize(out) // 1024} KB)")
    sys.exit(code)


if __name__ == "__main__":
    main()
