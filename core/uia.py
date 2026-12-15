"""UIA layer (Phase 13.2): app ka tree padhna + button **naam se** dhoondna / invoke karna.

`uiautomation` optional package hai (pip install uiautomation). Har function backend
inject leta hai taake tests bina COM/Windows ke chal sakein. COM policy se block ho to
`UiaError` aata hai — crash nahi.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

DEFAULT_SYNONYMS: dict[str, list[str]] = {
    "allow": ["allow", "continue", "run", "yes", "approve", "accept", "run command", "allow once",
              "keep", "always allow", "allow all edits"],
    "deny": ["deny", "skip", "cancel", "no", "reject", "reject all", "block", "decline", "stop"],
}
_BUTTON_TYPES = ("ButtonControl", "SplitButtonControl", "MenuItemControl")


class UiaError(RuntimeError):
    """UIA available nahi ya COM ne block kiya."""


@dataclass
class Control:
    name: str
    ctype: str = ""
    enabled: bool = True
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)  # left, top, right, bottom
    depth: int = 0
    raw: Any = field(default=None, repr=False, compare=False)


def synonyms(kind: str = "allow") -> list[str]:
    """Button ke naam (config `ui_synonyms` se override/add)."""
    try:
        from core.config import cfg

        raw = cfg.get("ui_synonyms") or {}
    except Exception:
        raw = {}
    out = list(DEFAULT_SYNONYMS.get(kind, []))
    if isinstance(raw, dict) and isinstance(raw.get(kind), (list, tuple)):
        out = [str(x).lower() for x in raw[kind]] + out
    return list(dict.fromkeys(out))


def load_backend(mod: Any = None) -> Any:
    """uiautomation module load karo; na ho to UiaError (install hint ke saath)."""
    if mod is not None:
        return mod
    try:
        import uiautomation  # type: ignore

        return uiautomation
    except ImportError:
        raise UiaError("uiautomation package nahi — pip install uiautomation") from None
    except Exception as e:  # COM/policy
        raise UiaError(f"UIA load nahi hua (blocked): {type(e).__name__}: {e}") from None


def _rect(node) -> tuple[int, int, int, int]:
    try:
        r = node.BoundingRectangle
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        return (0, 0, 0, 0)


def _to_control(node, depth: int) -> Control:
    try:
        name = str(getattr(node, "Name", "") or "")
    except Exception:
        name = ""
    try:
        ctype = str(getattr(node, "ControlTypeName", "") or type(node).__name__)
    except Exception:
        ctype = type(node).__name__
    try:
        enabled = bool(getattr(node, "IsEnabled", True))
    except Exception:
        enabled = True
    return Control(name=name.strip(), ctype=ctype, enabled=enabled, rect=_rect(node), depth=depth, raw=node)


def list_controls(hwnd: int, max_nodes: int = 400, max_depth: int = 12, mod: Any = None) -> list[Control]:
    """Window ke UIA tree ke named controls (BFS)."""
    if not hwnd:
        return []
    m = load_backend(mod)
    try:
        root = m.ControlFromHandle(hwnd)
    except Exception as e:
        raise UiaError(f"COM access nahi mila: {type(e).__name__}: {e}") from None
    if root is None:
        raise UiaError("ControlFromHandle ne None diya (COM blocked?)")
    out: list[Control] = []
    queue: list[tuple[Any, int]] = [(root, 0)]
    while queue and len(out) < max_nodes:
        node, depth = queue.pop(0)
        ctl = _to_control(node, depth)
        if ctl.name:
            out.append(ctl)
        if depth >= max_depth:
            continue
        try:
            kids = list(node.GetChildren() or [])
        except Exception:
            kids = []
        queue.extend((k, depth + 1) for k in kids)
    return out


def window_text(hwnd: int, max_chars: int = 4000, mod: Any = None) -> str:
    """Window ke Text/Document/Edit controls ka text (order mein)."""
    parts: list[str] = []
    size = 0
    for c in list_controls(hwnd, mod=mod):
        if c.ctype not in ("TextControl", "DocumentControl", "EditControl"):
            continue
        parts.append(c.name)
        size += len(c.name) + 1
        if size >= max_chars:
            break
    return "\n".join(parts)[:max_chars]


def norm(name: str) -> str:
    """Button naam normalize: lowercase, whitespace collapse, '&' / '...' hatao."""
    s = " ".join((name or "").lower().replace("&", "").replace("…", "...").split())
    return s.rstrip(".").strip()


def find_controls(controls: Iterable[Control], names: Iterable[str], exact: bool = False,
                  button_only: bool = False) -> list[Control]:
    """Naam se controls dhoondo — exact match pehle, phir prefix/contains; enabled + kam depth pehle."""
    wanted = [norm(n) for n in names if norm(n)]
    out: list[tuple[int, int, int, Control]] = []
    for c in controls:
        if button_only and c.ctype not in _BUTTON_TYPES:
            continue
        cn = norm(c.name)
        if not cn:
            continue
        rank = None
        for w in wanted:
            if cn == w:
                rank = 0
                break
            if not exact and (cn.startswith(w) or (w in cn and len(cn) <= len(w) + 24)):
                rank = 1 if rank is None else rank
        if rank is not None:
            out.append((rank, 0 if c.enabled else 1, c.depth, c))
    out.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in out]


def find_button(hwnd: int, names: Iterable[str] | None = None, kind: str = "allow",
                mod: Any = None, controls: list[Control] | None = None) -> list[Control]:
    """Allow/Deny jaisa button naam se (synonyms config se)."""
    ctls = controls if controls is not None else list_controls(hwnd, mod=mod)
    wanted = list(names) if names else synonyms(kind)
    return find_controls(ctls, wanted, button_only=True)


def invoke(control: Control) -> tuple[bool, str]:
    """UIA Invoke pattern (preferred) ya Click — mouse coordinates se nahi."""
    raw = control.raw
    if raw is None:
        return False, "control ka raw handle nahi"
    try:
        pat = raw.GetInvokePattern()
        if pat is not None:
            pat.Invoke()
            return True, "uia-invoke"
    except Exception:
        pass
    try:
        raw.Click(simulateMove=False)
        return True, "uia-click"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def safe_list_controls(hwnd: int, mod: Any = None) -> tuple[list[Control], str]:
    """(controls, error) — UiaError ko crash ki jagah error string bana do."""
    try:
        return list_controls(hwnd, mod=mod), ""
    except UiaError as e:
        return [], str(e)
