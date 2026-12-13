"""Key names: "ctrl+alt+b" <-> (modifiers, virtual key). Windows VK codes.

Yahan koi Win32 call nahi — sirf naam se number. Hotkey (RegisterHotKey) aur
send_keys (keybd_event) dono isi ko use karte hain.
"""
from __future__ import annotations

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

NAMED = {
    "space": 0x20, "tab": 0x09, "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B, "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "backspace": 0x08, "capslock": 0x14, "printscreen": 0x2C,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}

_MOD_NAMES = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN, "windows": MOD_WIN, "super": MOD_WIN,
}


def vk(key: str) -> int:
    key = key.strip().lower()
    if len(key) == 1 and key.isalnum():
        return ord(key.upper())
    if key in NAMED:
        return NAMED[key]
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return 0x70 + int(key[1:]) - 1
    raise ValueError(f"Key samajh nahi aya: {key!r}")


def parse(spec: str) -> tuple[int, int]:
    """'ctrl+alt+b' -> (modifiers, virtual key). Khali spec -> (0, 0) = band."""
    spec = (spec or "").strip().lower()
    if not spec:
        return 0, 0
    mods = 0
    key = ""
    for part in spec.replace(" ", "").split("+"):
        if not part:
            raise ValueError(f"Hotkey ghalat hai: {spec!r}")
        if part in _MOD_NAMES:
            mods |= _MOD_NAMES[part]
        elif key:
            raise ValueError(f"Ek hi asli key ho sakti hai: {spec!r}")
        else:
            key = part
    if not key:
        raise ValueError("Ek asli key chahiye, jaise ctrl+alt+b")
    return mods, vk(key)


def pretty(spec: str) -> str:
    """'ctrl+alt+b' -> 'Ctrl+Alt+B'."""
    names = {"esc": "Esc", "escape": "Esc", "enter": "Enter", "return": "Enter",
             "pageup": "PgUp", "pagedown": "PgDn", "space": "Space", "tab": "Tab",
             "backspace": "Backspace", "delete": "Delete", "del": "Delete",
             "printscreen": "PrintScreen", "capslock": "CapsLock"}
    mods = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift",
            "win": "Win", "windows": "Win", "super": "Win"}
    bits = []
    for part in (spec or "").replace(" ", "").split("+"):
        if not part:
            continue
        low = part.lower()
        bits.append(mods.get(low) or names.get(low) or part.upper())
    return "+".join(bits)
