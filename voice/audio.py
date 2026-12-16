"""Mic level analysis (Phase 14.2): ambient noise, input level meter, clipping, recommended threshold.

`pcm_stats`/`analyze`/`meter_line` pure hain (fake PCM se test hote hain). `capture_pcm` Windows
winmm waveIn (ctypes) se 16-bit mono PCM leta hai — koi pip package nahi, koi network nahi.
"""
from __future__ import annotations

import array
import ctypes
import math
import os
import time
from typing import Callable

SAMPLE_RATE = 16000
CLIP_LEVEL = 32700
_SILENCE_DB = -90.0


def pcm_stats(pcm: bytes, rate: int = SAMPLE_RATE) -> dict:
    """16-bit little-endian mono PCM -> rms, peak, dbfs, clip_ratio, clipped."""
    even = len(pcm) - (len(pcm) % 2)
    arr = array.array("h")
    if even:
        arr.frombytes(pcm[:even])
    n = len(arr)
    if not n:
        return {"samples": 0, "seconds": 0.0, "rms": 0.0, "peak": 0, "dbfs": _SILENCE_DB,
                "clip_ratio": 0.0, "clipped": False}
    total = 0
    peak = 0
    clipped = 0
    for s in arr:
        a = -s if s < 0 else s
        total += s * s
        if a > peak:
            peak = a
        if a >= CLIP_LEVEL:
            clipped += 1
    rms = math.sqrt(total / n)
    ratio = clipped / n
    return {"samples": n, "seconds": round(n / float(rate), 3), "rms": round(rms, 1), "peak": int(peak),
            "dbfs": round(dbfs(rms), 1), "clip_ratio": round(ratio, 4), "clipped": ratio > 0.005}


def dbfs(rms: float) -> float:
    if rms <= 0:
        return _SILENCE_DB
    return max(_SILENCE_DB, min(0.0, 20.0 * math.log10(rms / 32768.0)))


def meter_line(db: float, width: int = 24) -> str:
    """Input level meter: [######..................] -23.4 dBFS"""
    frac = max(0.0, min(1.0, (float(db) + 60.0) / 60.0))
    filled = int(round(frac * width))
    return f"[{'#' * filled}{'.' * (width - filled)}] {float(db):6.1f} dBFS"


def analyze(frames: list[dict]) -> dict:
    """frames = pcm_stats() list. Ambient = sab se quiet frame, peak = sab se loud."""
    frames = [f for f in frames if f and f.get("samples", 0) > 0]
    if not frames:
        return {"ok": False, "error": "koi audio frame nahi mila"}
    ambient = min(float(f["dbfs"]) for f in frames)
    peak = max(float(f["dbfs"]) for f in frames)
    clip = max(float(f.get("clip_ratio", 0.0)) for f in frames)
    clipping = clip > 0.005
    advice: list[str] = []
    if ambient > -30.0:
        rec = 0.75
        advice.append("Kamra shor-mand hai — wake_threshold 0.75 rakho, ya mic ke qareeb aur saaf bolo.")
    elif ambient > -40.0:
        rec = 0.65
        advice.append("Halka shor hai — wake_threshold 0.65 theek rahega.")
    else:
        rec = 0.55
    if peak < -45.0:
        advice.append("Awaaz bohat dheemi aayi — mic volume barhao ya qareeb aao.")
    if clipping:
        advice.append("Clipping hai (awaaz zyada tez) — thora door ho jao ya mic input volume kam karo.")
    return {"ok": True, "ambient_db": round(ambient, 1), "peak_db": round(peak, 1),
            "clip_ratio": round(clip, 4), "clipping": clipping, "recommended_threshold": rec,
            "recommended_confirm": round(max(0.15, rec - 0.2), 2), "advice": advice}


def capture_pcm(seconds: float = 2.0, rate: int = SAMPLE_RATE, device: int | None = None) -> tuple[bytes, str]:
    """(pcm bytes, error) — Windows waveIn se 16-bit mono recording. Error saaf Roman Urdu mein."""
    if os.name != "nt":
        return b"", "level meter sirf Windows par chalta hai"
    try:
        winmm = ctypes.WinDLL("winmm")
    except OSError as e:
        return b"", f"winmm load nahi hua: {e}"

    class WAVEFORMATEX(ctypes.Structure):
        _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort),
                    ("nSamplesPerSec", ctypes.c_uint), ("nAvgBytesPerSec", ctypes.c_uint),
                    ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort),
                    ("cbSize", ctypes.c_ushort)]

    class WAVEHDR(ctypes.Structure):
        _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint),
                    ("dwBytesRecorded", ctypes.c_uint), ("dwUser", ctypes.c_void_p),
                    ("dwFlags", ctypes.c_uint), ("dwLoops", ctypes.c_uint),
                    ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]

    try:
        winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.c_void_p,
                                     ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
        winmm.waveInOpen.restype = ctypes.c_uint
        for fn in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
            getattr(winmm, fn).argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
            getattr(winmm, fn).restype = ctypes.c_uint
        winmm.waveInStart.argtypes = [ctypes.c_void_p]
        winmm.waveInStart.restype = ctypes.c_uint
        winmm.waveInStop.argtypes = [ctypes.c_void_p]
        winmm.waveInReset.argtypes = [ctypes.c_void_p]
        winmm.waveInClose.argtypes = [ctypes.c_void_p]
    except AttributeError as e:
        return b"", f"winmm functions nahi mile: {e}"

    secs = max(0.2, min(30.0, float(seconds)))
    fmt = WAVEFORMATEX(1, 1, int(rate), int(rate) * 2, 2, 16, 0)
    handle = ctypes.c_void_p()
    dev = 0xFFFFFFFF if device is None else int(device)
    rc = winmm.waveInOpen(ctypes.byref(handle), dev, ctypes.byref(fmt), None, None, 0)
    if rc != 0:
        hint = "koi mic nahi / busy hai" if rc in (2, 4, 32) else f"error code {rc}"
        return b"", f"mic capture nahi hua (waveInOpen: {hint})"
    nbytes = int(rate * 2 * secs)
    buf = ctypes.create_string_buffer(nbytes)
    hdr = WAVEHDR(ctypes.cast(buf, ctypes.c_void_p), nbytes, 0, None, 0, 0, None, None)
    try:
        winmm.waveInPrepareHeader(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
        winmm.waveInAddBuffer(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
        rc = winmm.waveInStart(handle)
        if rc != 0:
            return b"", f"mic capture start nahi hua (waveInStart error {rc})"
        time.sleep(secs)
        winmm.waveInStop(handle)
        winmm.waveInReset(handle)
        got = int(hdr.dwBytesRecorded) or nbytes
        return buf.raw[:got], ""
    except Exception as e:  # pragma: no cover - hardware/driver edge
        return b"", f"mic capture fail: {type(e).__name__}: {e}"
    finally:
        try:
            winmm.waveInUnprepareHeader(handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
            winmm.waveInClose(handle)
        except Exception:
            pass


def measure(seconds: float = 2.0, rate: int = SAMPLE_RATE, device: int | None = None,
            capture: Callable[..., tuple[bytes, str]] | None = None) -> dict:
    """Record karo aur stats lao. {'ok','stats','error'} — kabhi raise nahi."""
    cap = capture or capture_pcm
    try:
        pcm, err = cap(seconds, rate, device)
    except TypeError:
        pcm, err = cap(seconds)
    except Exception as e:
        return {"ok": False, "error": f"mic capture fail: {type(e).__name__}: {e}", "stats": None}
    if err:
        return {"ok": False, "error": err, "stats": None}
    stats = pcm_stats(pcm, rate)
    if not stats["samples"]:
        return {"ok": False, "error": "mic se koi audio nahi aaya (mute?)", "stats": stats}
    return {"ok": True, "error": "", "stats": stats}


def live_meter(seconds: float = 2.0, rate: int = SAMPLE_RATE, device: int | None = None,
               capture: Callable[..., tuple[bytes, str]] | None = None,
               out: Callable[[str], None] = print) -> dict:
    """2-second capture ko 0.2s chunks mein meter ki tarah dikhao (fake capture se test hota hai)."""
    cap = capture or capture_pcm
    steps = max(1, int(round(seconds / 0.2)))
    frames: list[dict] = []
    for _ in range(steps):
        try:
            pcm, err = cap(0.2, rate, device)
        except Exception as e:
            return {"ok": False, "error": f"mic capture fail: {type(e).__name__}: {e}", "stats": None}
        if err:
            return {"ok": False, "error": err, "stats": None}
        st = pcm_stats(pcm, rate)
        frames.append(st)
        out("  " + meter_line(st["dbfs"]))
    res = analyze(frames)
    res["frames"] = frames
    return res
