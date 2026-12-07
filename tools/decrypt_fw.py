#!/usr/bin/env python3
"""Decrypt the firmware image appended to the vendor's Update.exe.

Layout at the end of Update.exe (found by searching for 5A A5 'SINO'):

    5A A5 'S' 'I' 'N' 'O'  VID(2, BE) PID(2, BE) SIZE(2, BE)   12-byte header
    SIZE bytes of ciphertext                                   0xF000 for the K631
    4-byte key                                                 last 4 bytes

Cipher: TEA, 32 rounds, ECB on 8-byte blocks, words big-endian, non-standard
delta 0x9E3769B9 (sum starts at 0xC6ED3720), key words are the four key
*bytes* (k[i] = key[i]). Recovered from Update.exe @ 0x4038e0 / 0x403970.

Usage: decrypt_fw.py Update.exe out.bin
The output is the flash image 0x0000-0xEFFF (0xD800 = factory keymap).
Do NOT flash it: it is a different build from what ships on the board.
"""
import sys

M = 0xFFFFFFFF


def decrypt(blob: bytes) -> bytes:
    o = blob.find(b"\x5a\xa5SINO")
    if o < 0:
        raise SystemExit("no 5A A5 SINO header")
    size = int.from_bytes(blob[o + 10:o + 12], "big")
    data = blob[o + 12:o + 12 + size]
    k = list(blob[o + 12 + size:o + 16 + size])
    out = bytearray()
    for i in range(0, len(data), 8):
        v0 = int.from_bytes(data[i:i + 4], "big")
        v1 = int.from_bytes(data[i + 4:i + 8], "big")
        s = 0xC6ED3720
        for _ in range(32):
            v1 = (v1 - ((((v0 >> 5) + k[3]) ^ ((v0 << 4) + k[2]) ^ (s + v0)))) & M
            v0 = (v0 - ((((v1 >> 5) + k[1]) ^ ((v1 << 4) + k[0]) ^ (s + v1)))) & M
            s = (s + 0x61C89647) & M
        out += v0.to_bytes(4, "big") + v1.to_bytes(4, "big")
    return bytes(out)


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    with open(src, "rb") as fh:
        img = decrypt(fh.read())
    with open(dst, "wb") as fh:
        fh.write(img)
    print(f"{len(img)} bytes -> {dst}")
