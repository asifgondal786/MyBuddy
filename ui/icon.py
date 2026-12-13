"""Buddy ka tray icon — pure Python se .ico ban jata hai (PIL ki zaroorat nahi).

Windows ko tray ke liye ek asli HICON chahiye. Hum 32x32 ka 32-bit ICO khud likh
dete hain: amber ring, transparent background — dark taskbar par saaf dikhta hai.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

from core.config import ROOT

AMBER = (196, 146, 42)
SIZE = 32


def icon_path() -> Path:
    return ROOT / "memory" / "buddy.ico"


def _pixels(size: int = SIZE) -> list[tuple[int, int, int, int]]:
    """Amber ring: bahar se andar tak anti-aliased alpha."""
    c = (size - 1) / 2
    outer, inner = size / 2 - 0.5, size * 0.22
    px = []
    for y in range(size):
        for x in range(size):
            d = math.hypot(x - c, y - c)
            a_out = max(0.0, min(1.0, outer - d + 0.5))
            a_in = max(0.0, min(1.0, d - inner + 0.5))
            a = int(round(255 * min(a_out, a_in)))
            px.append((AMBER[0], AMBER[1], AMBER[2], a))
    return px


def _bmp(size: int) -> bytes:
    """BITMAPINFOHEADER + BGRA (neeche se upar) + AND mask."""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    px = _pixels(size)
    rows = []
    for y in range(size - 1, -1, -1):  # bottom-up
        row = bytearray()
        for x in range(size):
            r, g, b, a = px[y * size + x]
            row += bytes((b, g, r, a))
        rows.append(bytes(row))
    mask_row = ((size + 31) // 32) * 4
    mask = b"\x00" * (mask_row * size)
    return header + b"".join(rows) + mask


def build_ico(size: int = SIZE) -> bytes:
    image = _bmp(size)
    entry = struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image), 22)
    return struct.pack("<HHH", 0, 1, 1) + entry + image


def ensure_icon(size: int = SIZE) -> Path | None:
    """Icon file banao (agar pehle se theek hai to chhoro). Fail ho to None."""
    path = icon_path()
    try:
        if path.exists() and path.stat().st_size == 22 + len(_bmp(size)):
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(build_ico(size))
        return path
    except OSError:
        return None
