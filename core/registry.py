"""Tool registry: tools khud register hote hain. plugins/ folder bhi auto-load hota hai."""
from __future__ import annotations

import importlib
import importlib.util
import logging
import pkgutil
from pathlib import Path

log = logging.getLogger("jarvis.registry")

_TOOLS: dict[str, object] = {}
_discovered = False


def register(cls):
    """Decorator: @register class MyTool(Tool): ..."""
    inst = cls()
    if not inst.name:
        raise ValueError(f"{cls.__name__} ka name khali hai")
    _TOOLS[inst.name] = inst
    return cls


def get(name: str):
    discover()
    return _TOOLS.get(name)


def all_tools() -> list:
    discover()
    return sorted(_TOOLS.values(), key=lambda t: t.name)


def discover(force: bool = False) -> None:
    global _discovered
    if _discovered and not force:
        return
    _discovered = True
    import tools as tools_pkg
    for m in pkgutil.iter_modules(tools_pkg.__path__):
        if not m.name.startswith("_") and m.name != "base":
            importlib.import_module(f"tools.{m.name}")
    load_plugins()


def load_plugins() -> None:
    from core.config import ROOT
    pdir = ROOT / "plugins"
    if not pdir.is_dir():
        return
    for f in sorted(Path(pdir).glob("*.py")):
        if f.name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{f.stem}", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:  # ek kharab plugin baqi ko na roke
            log.exception("Plugin load nahi hua: %s", f.name)


def reload_plugins() -> None:
    load_plugins()
