"""OCR layer (Phase 13.2): screen/window ke text lines + boxes (RapidOCR, optional).

Lazy import, engine cache (model load bhaari hai), har call ke baad gc, badi image downscale,
capture kabhi disk par save nahi hota (temp png sirf engine ko dene ke liye, foran delete).
"""
from __future__ import annotations

import gc
import os
import tempfile
from dataclasses import dataclass
from typing import Any, Callable

MAX_SIDE = 1600
MIN_CONF = 0.5


class OcrError(RuntimeError):
    """OCR available nahi ya fail ho gaya."""


@dataclass
class OcrLine:
    text: str
    box: tuple[int, int, int, int]  # left, top, right, bottom
    conf: float = 0.0

    def center(self) -> tuple[int, int]:
        l, t, r, b = self.box
        return ((l + r) // 2, (t + b) // 2)


def available() -> tuple[bool, str]:
    """(ok, package ya install hint)."""
    for name in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            __import__(name)
        except Exception:
            continue
        try:
            import onnxruntime  # noqa: F401
        except Exception:
            return False, "onnxruntime nahi — pip install onnxruntime"
        return True, name
    return False, "rapidocr nahi — pip install rapidocr-onnxruntime"


_engine: Any = None


def engine() -> Any:
    """Cached RapidOCR engine (pehli dafa model load hota hai)."""
    global _engine
    if _engine is None:
        ok, info = available()
        if not ok:
            raise OcrError(info)
        mod = __import__(info)
        try:
            _engine = mod.RapidOCR()
        except Exception as e:
            raise OcrError(f"OCR engine load nahi hua: {type(e).__name__}: {e}") from None
    return _engine


def release() -> None:
    """Engine cache saaf (RAM wapas)."""
    global _engine
    _engine = None
    gc.collect()


def downscale(img, max_side: int = MAX_SIDE):
    """Badi image chhoti karo (aspect ratio same) -> (img, scale)."""
    w, h = img.size
    m = max(w, h)
    if m <= max_side:
        return img, 1.0
    scale = max_side / float(m)
    return img.resize((max(1, int(w * scale)), max(1, int(h * scale)))), scale


def parse_result(res: Any, scale: float = 1.0, min_conf: float = MIN_CONF) -> list[OcrLine]:
    """RapidOCR result [[box_points, text, score], ...] -> OcrLine list (reading order)."""
    out: list[OcrLine] = []
    for row in res or []:
        try:
            pts, text, score = row[0], str(row[1]), float(row[2])
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
        except Exception:
            continue
        if not text.strip() or score < min_conf:
            continue
        box = (int(min(xs) / scale), int(min(ys) / scale), int(max(xs) / scale), int(max(ys) / scale))
        out.append(OcrLine(text.strip(), box, score))
    out.sort(key=lambda ln: (ln.box[1] // 12, ln.box[0]))
    return out


def read_image(img, eng: Any = None, min_conf: float = MIN_CONF, tmp_dir: str | None = None) -> list[OcrLine]:
    """PIL image par OCR (temp png sirf engine ke liye, foran delete)."""
    e = eng if eng is not None else engine()
    small, scale = downscale(img)
    fd, path = tempfile.mkstemp(prefix="buddy_ocr_", suffix=".png", dir=tmp_dir)
    os.close(fd)
    try:
        small.save(path)
        res, _elapse = e(path)
    except Exception as ex:
        raise OcrError(f"OCR fail: {type(ex).__name__}: {ex}") from None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    lines = parse_result(res, scale=scale, min_conf=min_conf)
    gc.collect()
    return lines


def read_bbox(bbox: tuple[int, int, int, int] | None, grab: Callable | None = None,
              eng: Any = None, min_conf: float = MIN_CONF) -> list[OcrLine]:
    """Screen/window ka bbox grab karke OCR. `grab(bbox)` DI (tests)."""
    if grab is None:
        try:
            from PIL import ImageGrab
        except ImportError:
            raise OcrError("Pillow nahi — pip install pillow") from None
        grab = lambda b: ImageGrab.grab(bbox=b) if b else ImageGrab.grab()
    img = grab(bbox)
    return read_image(img, eng=eng, min_conf=min_conf)


def find_text(lines: list[OcrLine], needle: str) -> list[OcrLine]:
    n = (needle or "").strip().lower()
    return [ln for ln in lines if n and n in ln.text.lower()]


def lines_text(lines: list[OcrLine], max_chars: int = 4000) -> str:
    return "\n".join(ln.text for ln in lines)[:max_chars]
