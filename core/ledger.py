"""USER_TODO ledger parser (Phase 14.0): docs/USER_TODO.md se open items nikalta hai.

Sirf padhta hai (read-only). Doctor ka "Ab kya karna baqi hai" section aur panel isi se
banta hai. Format:
  ## Open items
  ### T12 — Kuch kaam (zaroori)
  - **Kaam:** ...
  - **Status:** open
  ## Done
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from core.config import ROOT

TODO_FILE = "docs/USER_TODO.md"
PRIORITY_ORDER = ("zaroori", "behtar", "optional")
_HEAD_RE = re.compile(r"^###\s+(T\d+)\s*[—–-]\s*(.+?)\s*$")
_PRIO_RE = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_FIELD_RE = re.compile(r"^-\s+\*\*([^*]+?):\*\*\s*(.*)$")


@dataclass
class LedgerItem:
    id: str
    title: str
    priority: str = "behtar"
    status: str = "open"
    kaam: str = ""

    @property
    def is_open(self) -> bool:
        st = self.status.lower()
        if re.match(r"^(?:n/?a\b|not applicable\b|skip\b)", st):
            return False
        return not st.startswith(("done", "ho gaya", "band"))

    @property
    def short_kaam(self) -> str:
        text = " ".join(self.kaam.split())
        return text if len(text) <= 80 else text[:77].rstrip() + "..."


def todo_path(path: str | Path | None = None) -> Path:
    p = Path(path) if path else ROOT / TODO_FILE
    return p if p.is_absolute() else ROOT / p


def _open_section(text: str) -> str:
    """`## Open items` se agle `## ` heading tak (ya file ke aakhir tak)."""
    lines = text.splitlines()
    start = -1
    for i, ln in enumerate(lines):
        if re.match(r"^##\s+Open items\b", ln.strip(), re.I):
            start = i + 1
            break
    if start < 0:
        return ""
    out: list[str] = []
    for ln in lines[start:]:
        if re.match(r"^##\s+\S", ln.strip()):
            break
        out.append(ln)
    return "\n".join(out)


def _priority(raw: str) -> tuple[str, str]:
    """'Title (zaroori)' -> ('Title', 'zaroori'); unknown priority -> behtar."""
    m = _PRIO_RE.match(raw)
    if not m:
        return raw.strip(), "behtar"
    title, paren = m.group(1).strip(), m.group(2).lower()
    for pr in PRIORITY_ORDER:
        if pr in paren:
            return title, pr
    return raw.strip(), "behtar"


def parse(text: str) -> list[LedgerItem]:
    """Open items section ke saare items (order file jaisa)."""
    section = _open_section(text)
    if not section:
        return []
    items: list[LedgerItem] = []
    cur: LedgerItem | None = None
    field: str | None = None
    for ln in section.splitlines():
        hm = _HEAD_RE.match(ln.strip())
        if hm:
            title, prio = _priority(hm.group(2))
            cur = LedgerItem(id=hm.group(1), title=title, priority=prio)
            items.append(cur)
            field = None
            continue
        if cur is None:
            continue
        if ln.startswith("## "):
            cur = None
            continue
        fm = _FIELD_RE.match(ln.strip())
        if fm:
            name, val = fm.group(1).strip().lower(), fm.group(2).strip()
            field = name
            if name == "status":
                cur.status = val or "open"
            elif name == "kaam":
                cur.kaam = (cur.kaam + " " + val).strip()
            continue
        if field == "kaam" and ln.startswith(("  ", "\t")) and ln.strip():
            cur.kaam = (cur.kaam + " " + ln.strip()).strip()
        elif ln.strip():
            field = None
    return items


def load(path: str | Path | None = None) -> list[LedgerItem]:
    p = todo_path(path)
    try:
        return parse(p.read_text(encoding="utf-8"))
    except OSError:
        return []


def open_items(path: str | Path | None = None) -> list[LedgerItem]:
    """Open items, priority ke hisab se (zaroori > behtar > optional), stable order."""
    items = [it for it in load(path) if it.is_open]
    return sorted(items, key=lambda it: PRIORITY_ORDER.index(it.priority)
                  if it.priority in PRIORITY_ORDER else len(PRIORITY_ORDER))


def counts(items: list[LedgerItem]) -> dict[str, int]:
    out = {p: 0 for p in PRIORITY_ORDER}
    for it in items:
        out[it.priority] = out.get(it.priority, 0) + 1
    return out


def summary_lines(items: list[LedgerItem] | None = None, path: str | Path | None = None) -> list[str]:
    """Ek line per open item: '[zaroori] T1 — Secrets rotate karo — kaam...'."""
    if items is None:
        items = open_items(path)
    out: list[str] = []
    for it in items:
        line = f"[{it.priority}] {it.id} — {it.title}"
        if it.short_kaam:
            line += f" — {it.short_kaam}"
        out.append(line)
    return out
