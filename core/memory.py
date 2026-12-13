"""Phase 5: Buddy ki yaaddasht. Do cheezein, ek SQLite file:

  facts   -- "yaad rakho" wali baatein (key / value / tag)
  history -- har action aur har command ka record

Sab kuch local `memory/buddy.db` mein. sqlite3 stdlib hai, koi package nahi.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from core.config import ROOT, cfg

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL,
    tag     TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     REAL NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    text   TEXT NOT NULL DEFAULT '',
    tool   TEXT NOT NULL DEFAULT '',
    args   TEXT NOT NULL DEFAULT '',
    ok     INTEGER,
    output TEXT NOT NULL DEFAULT '',
    ms     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_ts ON history (ts DESC);
"""


def db_path() -> Path:
    """config.json ka 'memory_db' (tests ise badal dete hain)."""
    raw = cfg.get("memory_db") or "memory/buddy.db"
    p = Path(os.path.expandvars(str(raw))).expanduser()
    return p if p.is_absolute() else ROOT / p


def _slug(text: str, words: int = 3) -> str:
    bits = re.findall(r"[a-z0-9]+", text.lower())[:words]
    return "-".join(bits) or "note"


class Memory:
    """Ek DB file ka handle. Threads ke liye safe (ek lock)."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5)
        self._con.row_factory = sqlite3.Row
        with self._lock:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.executescript(_SCHEMA)
            self._con.commit()

    def close(self) -> None:
        with self._lock:
            self._con.close()

    # ---------- facts ----------
    def remember(self, key: str, value: str, tag: str = "") -> tuple[str, bool]:
        """Key naya hai ya purana? (key, created)."""
        key = (key or "").strip() or _slug(value)
        value = (value or "").strip()
        if not value:
            raise ValueError("Yaad rakhne ke liye value khali hai")
        now = time.time()
        with self._lock:
            row = self._con.execute("SELECT created, tag FROM facts WHERE key = ?", (key,)).fetchone()
            if row:
                self._con.execute(
                    "UPDATE facts SET value = ?, tag = ?, updated = ? WHERE key = ?",
                    (value, tag or row["tag"], now, key),
                )
            else:
                self._con.execute(
                    "INSERT INTO facts (key, value, tag, created, updated) VALUES (?, ?, ?, ?, ?)",
                    (key, value, tag, now, now),
                )
            self._con.commit()
        return key, row is None

    def recall(self, query: str = "", limit: int = 20) -> list[dict[str, Any]]:
        q = (query or "").strip()
        with self._lock:
            if q:
                like = f"%{q}%"
                rows = self._con.execute(
                    "SELECT * FROM facts WHERE key LIKE ? OR value LIKE ? OR tag LIKE ? "
                    "ORDER BY updated DESC LIMIT ?",
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = self._con.execute(
                    "SELECT * FROM facts ORDER BY updated DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    def forget(self, key: str) -> bool:
        with self._lock:
            cur = self._con.execute("DELETE FROM facts WHERE key = ?", ((key or "").strip(),))
            self._con.commit()
        return cur.rowcount > 0

    # ---------- history ----------
    def log_action(self, tool: str, args: dict | None = None, ok: bool = True,
                   output: str = "", ms: int = 0, note: str = "") -> None:
        with self._lock:
            self._con.execute(
                "INSERT INTO history (ts, source, text, tool, args, ok, output, ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), "action", note, tool,
                 json.dumps(args or {}, ensure_ascii=False, default=str),
                 1 if ok else 0, (output or "")[:1000], int(ms)),
            )
            self._con.commit()

    def log_turn(self, text: str, source: str = "cli") -> None:
        with self._lock:
            self._con.execute(
                "INSERT INTO history (ts, source, text, tool, args, ok, output, ms) "
                "VALUES (?, ?, ?, '', '', NULL, '', 0)",
                (time.time(), source, (text or "")[:1000]),
            )
            self._con.commit()

    def recent(self, limit: int = 10, only_actions: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM history"
        if only_actions:
            sql += " WHERE source = 'action'"
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock:
            rows = self._con.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def search_history(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        like = f"%{query}%"
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM history WHERE text LIKE ? OR tool LIKE ? OR args LIKE ? OR output LIKE ? "
                "ORDER BY id DESC LIMIT ?",
                (like, like, like, like, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def recap(self, limit: int = 3) -> list[str]:
        """Startup par 'pichhli dafa ye hua tha' wali lines."""
        out = []
        for r in reversed(self.recent(limit, only_actions=True)):
            ts = time.strftime("%d %b %H:%M", time.localtime(r["ts"]))
            flag = "ok " if r["ok"] else "err"
            out.append(f"{ts}  {flag} {r['tool']}")
        return out

    def stats(self) -> dict[str, Any]:
        with self._lock:
            facts = self._con.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
            hist = self._con.execute("SELECT COUNT(*) FROM history").fetchone()[0]
            first = self._con.execute("SELECT MIN(ts) FROM history").fetchone()[0]
        size = self.path.stat().st_size if self.path.exists() else 0
        return {
            "facts": facts,
            "history": hist,
            "since": first,
            "db": str(self.path),
            "size_kb": round(size / 1024, 1),
        }

    def forget_all(self) -> int:
        with self._lock:
            cur = self._con.execute("DELETE FROM facts")
            self._con.commit()
        return cur.rowcount


_CACHE: dict[str, Memory] = {}


def memory() -> Memory:
    """Path ke hisab se cached handle (tests naya path dete hain to naya handle)."""
    if not cfg.get("memory_enabled", True):
        raise RuntimeError("Memory off hai (config: memory_enabled)")
    key = str(db_path())
    m = _CACHE.get(key)
    if m is None:
        m = _CACHE[key] = Memory(key)
    return m


def safe_memory() -> Memory | None:
    """Memory na ho to bhi Buddy chalta rahe."""
    try:
        return memory()
    except Exception:
        return None


@atexit.register
def _close_all() -> None:
    """Process band hone par connections saaf band karo (warna warning aati hai)."""
    for m in list(_CACHE.values()):
        try:
            m.close()
        except Exception:
            pass
    _CACHE.clear()
