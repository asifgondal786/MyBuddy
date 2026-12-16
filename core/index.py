"""File index (Phase 13.4): SQLite FTS5 (LIKE fallback), incremental, deny-list.

Sirf config `index_roots` ke andar ki text files index hoti hain. Secrets wali files
(`core/deny.py` + browser profiles + `.git`, `node_modules`, `.venv` ...) kabhi index
nahi hoti, aur search results mein bhi dobara deny-check hota hai. Body redact ho kar
store hoti hai aur snippet bhi redact hota hai. Default: koi root nahi = kuch index nahi.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from core import deny, redact
from core.config import ROOT, cfg

DEFAULT_EXTENSIONS: tuple[str, ...] = (
    ".py", ".pyw", ".js", ".jsx", ".ts", ".tsx", ".json", ".jsonc", ".md", ".txt", ".rst",
    ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".css", ".scss", ".html", ".htm",
    ".xml", ".csv", ".tsv", ".sql", ".sh", ".bash", ".ps1", ".bat", ".cmd", ".java", ".kt",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".dart", ".swift", ".lua",
    ".vue", ".svelte", ".env.example", ".gitignore", ".editorconfig",
)

# Browser profiles / VCS / dependency dirs / OS junk — kabhi index nahi.
INDEX_DENY: tuple[str, ...] = (
    ".git/**", "**/.git/**", "node_modules/**", "**/node_modules/**", ".venv/**", "**/.venv/**",
    "venv/**", "**/venv/**", "__pycache__/**", "**/__pycache__/**", ".mypy_cache/**",
    ".pytest_cache/**", ".ruff_cache/**", "dist/**", "build/**", ".next/**", ".nuxt/**",
    ".ssh/**", "**/.ssh/**", ".aws/**", "**/.aws/**", ".gnupg/**", "**/.gnupg/**",
    "**/User Data/**", "**/AppData/Local/Google/**", "**/AppData/Local/Microsoft/Edge/**",
    "**/AppData/Local/BraveSoftware/**", "**/AppData/Local/Chromium/**",
    "**/AppData/Roaming/Mozilla/**", "**/AppData/Roaming/Opera Software/**",
    "Cookies", "Cookies-journal", "Login Data", "Login Data For Account", "Web Data",
    "Local State", "History", "Bookmarks", "Preferences", "Secure Preferences",
    "key4.db", "logins.json", "cert9.db", "places.sqlite", "cookies.sqlite",
    "*.sqlite", "*.sqlite3", "*.db", "*.db-wal", "*.db-shm",
)

MAX_CHARS = 200_000
_SNIPPET = 70


# ---------------------------------------------------------------- config / paths
def db_path() -> Path:
    raw = str(cfg.get("index_db") or "memory/index.db")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def state_path() -> Path:
    raw = str(cfg.get("index_state_file") or "memory/index_state.json")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def _extra(pairs) -> tuple[str, ...]:
    out: list[str] = []
    for raw in pairs:
        if isinstance(raw, str):
            raw = [raw]
        if isinstance(raw, (list, tuple)):
            out += [str(x).strip() for x in raw if str(x).strip()]
    return tuple(out)


def extensions() -> tuple[str, ...]:
    """Config `index_extensions` khali = default text list; warna sirf wahi (override)."""
    extra = _extra([cfg.get("index_extensions")])
    if extra:
        return tuple(sorted({e.lower() if e.startswith(".") else "." + e.lower() for e in extra}))
    return DEFAULT_EXTENSIONS


def deny_globs() -> tuple[str, ...]:
    return INDEX_DENY + _extra([cfg.get("index_deny")])


def denied_by(path: str | Path) -> str:
    """Kaun sa glob isay rokta hai (khali = allowed). deny_read bhi lagta hai."""
    hit = deny.denied_by(path)
    if hit:
        return hit
    parts = [x for x in str(path).replace("\\", "/").lower().split("/") if x]
    for pat in deny_globs():
        if deny._match_one(parts, pat):
            return pat
    return ""


def is_denied(path: str | Path) -> bool:
    return bool(denied_by(path))


def roots_from_config() -> list[Path]:
    out: list[Path] = []
    for raw in _extra([cfg.get("index_roots")]):
        p = Path(os.path.expandvars(raw)).expanduser()
        if not p.is_absolute():
            p = ROOT / p
        try:
            p = p.resolve()
        except OSError:
            pass
        if p.is_dir() and p not in out:
            out.append(p)
    return out


# ---------------------------------------------------------------- state
def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def load_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"paused": bool(data.get("paused")), "reason": str(data.get("reason", "")),
            "since": str(data.get("since", "")), "last_build": data.get("last_build") or {}}


def save_state(data: dict) -> dict:
    try:
        p = state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass
    return data


def paused() -> bool:
    return bool(load_state().get("paused"))


def pause(reason: str = "user") -> dict:
    st = load_state()
    if st.get("paused"):
        return st
    st.update({"paused": True, "reason": str(reason or "user"), "since": _now()})
    return save_state(st)


def resume() -> dict:
    st = load_state()
    st.update({"paused": False, "reason": "", "since": ""})
    return save_state(st)


def on_battery() -> bool:
    """psutil ho to battery status (plugged in = False). Warna False."""
    try:
        import psutil

        b = psutil.sensors_battery()
        return bool(b is not None and not b.power_plugged)
    except Exception:
        return False


def pause_reason() -> str:
    """Build/watcher rokne ki waja ('paused' / 'battery') ya khali."""
    st = load_state()
    if st.get("paused"):
        return str(st.get("reason") or "paused")
    if cfg.get("index_pause_on_battery", True) and on_battery():
        return "battery"
    return ""


# ---------------------------------------------------------------- db
def connect(db: str | Path | None = None, fts: bool = True) -> sqlite3.Connection:
    p = Path(db) if db else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=5.0)
    conn.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, name TEXT, body TEXT, "
                 "mtime REAL, size INTEGER, root TEXT, indexed_at REAL)")
    conn.execute("CREATE INDEX IF NOT EXISTS files_root ON files(root)")
    if fts:
        try:
            conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5("
                         "path UNINDEXED, name, body, tokenize='unicode61')")
        except sqlite3.OperationalError:
            pass  # FTS5 nahi hai -> LIKE fallback
    conn.commit()
    return conn


def has_fts(conn: sqlite3.Connection) -> bool:
    try:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='files_fts'").fetchone()
        return bool(row)
    except sqlite3.Error:
        return False


def _upsert(conn, fts: bool, path: str, name: str, body: str, mtime: float, size: int,
            root: str) -> None:
    conn.execute("INSERT OR REPLACE INTO files(path, name, body, mtime, size, root, indexed_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (path, name, body, mtime, size, root, time.time()))
    if fts:
        conn.execute("DELETE FROM files_fts WHERE path = ?", (path,))
        conn.execute("INSERT INTO files_fts(path, name, body) VALUES (?, ?, ?)", (path, name, body))


def _delete(conn, fts: bool, path: str) -> None:
    conn.execute("DELETE FROM files WHERE path = ?", (path,))
    if fts:
        conn.execute("DELETE FROM files_fts WHERE path = ?", (path,))


def _read_text(p: Path, max_bytes: int) -> tuple[str | None, str]:
    """(text ya None, skip_reason). Binary / bada file skip."""
    try:
        size = p.stat().st_size
    except OSError as e:
        return None, f"stat: {e}"
    if size > max_bytes:
        return None, "big"
    try:
        with open(p, "rb") as f:
            raw = f.read(max_bytes + 1)
    except OSError as e:
        return None, f"read: {e}"
    if b"\x00" in raw[:8192]:
        return None, "binary"
    text = raw.decode("utf-8", errors="replace")
    return text[:MAX_CHARS], ""


def _walk(root: Path, max_files: int):
    """(path, stat) yield karo — symlink dirs follow nahi, denied dirs prune."""
    seen_dirs: set[str] = set()
    for cur, dirs, files in os.walk(root, followlinks=False):
        cp = Path(cur)
        key = str(cp).lower()
        if key in seen_dirs:  # symlink loop / duplicate
            dirs[:] = []
            continue
        seen_dirs.add(key)
        keep = []
        for d in dirs:
            dp = cp / d
            if dp.is_symlink() or denied_by(str(dp) + "/x"):
                continue
            keep.append(d)
        dirs[:] = keep
        for fn in files:
            fp = cp / fn
            if fp.is_symlink():
                continue
            yield fp


# ---------------------------------------------------------------- build
def build(roots=None, force: bool = False, db: str | Path | None = None, fts: bool = True,
          max_files: int | None = None) -> dict:
    """Roots scan karo, nayi/badli files index karo, gayab files hatao (incremental)."""
    t0 = time.time()
    stats = {"roots": [], "scanned": 0, "indexed": 0, "unchanged": 0, "removed": 0,
             "skipped_denied": 0, "skipped_ext": 0, "skipped_big": 0, "skipped_binary": 0,
             "errors": 0, "truncated": False, "paused": False, "reason": "", "fts": False}
    why = pause_reason()
    if why:
        stats.update({"paused": True, "reason": why, "elapsed": round(time.time() - t0, 3)})
        return stats
    rl = [Path(r) for r in roots] if roots is not None else roots_from_config()
    stats["roots"] = [str(r) for r in rl]
    if not rl:
        stats.update({"reason": "index_roots khali hai", "elapsed": round(time.time() - t0, 3)})
        return stats
    max_kb = int(cfg.get("index_max_file_kb", 512) or 512)
    max_bytes = max(1, max_kb) * 1024
    cap = int(max_files if max_files is not None else (cfg.get("index_max_files", 20000) or 20000))
    exts = extensions()
    conn = connect(db, fts=fts)
    use_fts = has_fts(conn)
    stats["fts"] = use_fts
    try:
        for root in rl:
            if not root.is_dir():
                stats["errors"] += 1
                continue
            root_s = str(root)
            seen: set[str] = set()
            for fp in _walk(root, cap):
                stats["scanned"] += 1
                sp = str(fp)
                seen.add(sp)
                hit = denied_by(sp)
                if hit:
                    stats["skipped_denied"] += 1
                    continue
                if fp.suffix.lower() not in exts and fp.name.lower() not in exts:
                    stats["skipped_ext"] += 1
                    continue
                try:
                    st = fp.stat()
                except OSError:
                    stats["errors"] += 1
                    continue
                if st.st_size > max_bytes:
                    stats["skipped_big"] += 1
                    continue
                if not force:
                    row = conn.execute("SELECT mtime, size FROM files WHERE path = ?", (sp,)).fetchone()
                    if row and float(row[0]) == st.st_mtime and int(row[1]) == st.st_size:
                        stats["unchanged"] += 1
                        continue
                text, skip = _read_text(fp, max_bytes)
                if text is None:
                    if skip == "big":
                        stats["skipped_big"] += 1
                    elif skip == "binary":
                        stats["skipped_binary"] += 1
                    else:
                        stats["errors"] += 1
                    continue
                body = redact.redact(text)
                _upsert(conn, use_fts, sp, fp.name, body, st.st_mtime, st.st_size, root_s)
                stats["indexed"] += 1
                if stats["indexed"] + stats["unchanged"] >= cap:
                    stats["truncated"] = True
                    break
            # gayab files hatao
            rows = conn.execute("SELECT path FROM files WHERE root = ?", (root_s,)).fetchall()
            for (old,) in rows:
                if old not in seen:
                    _delete(conn, use_fts, old)
                    stats["removed"] += 1
            if stats["truncated"]:
                break
        conn.commit()
    finally:
        conn.close()
    stats["elapsed"] = round(time.time() - t0, 3)
    st = load_state()
    st["last_build"] = {"at": _now(), "stats": {k: v for k, v in stats.items() if k != "roots"}}
    save_state(st)
    return stats


# ---------------------------------------------------------------- search
def _tokens(query: str) -> list[str]:
    return re.findall(r"[^\W_]+", query, re.UNICODE)[:12]


def _snippet(body: str, tokens: list[str]) -> str:
    low = body.lower()
    pos, hit = -1, ""
    for t in tokens:
        pos = low.find(t.lower())
        if pos != -1:
            hit = body[pos:pos + len(t)]
            break
    if pos == -1:
        return redact.redact(body[:_SNIPPET * 2].replace("\n", " "))
    a = max(0, pos - _SNIPPET)
    b = min(len(body), pos + len(hit) + _SNIPPET)
    txt = (body[a:pos] + "[" + hit + "]" + body[pos + len(hit):b]).replace("\n", " ").replace("\r", " ")
    return redact.redact(txt)


def _search_fts(conn, q: str, limit: int, root: str | None) -> list[dict]:
    toks = _tokens(q)
    if not toks:
        return []
    match = " AND ".join('"' + t.replace('"', '""') + '"*' for t in toks)
    sql = ("SELECT f.path, f.name, snippet(files_fts, 2, '[', ']', '…', 10) AS snip, "
           "bm25(files_fts) AS score FROM files_fts JOIN files f ON f.path = files_fts.path "
           "WHERE files_fts MATCH ?")
    params: list = [match]
    if root:
        sql += " AND REPLACE(f.path, '\\', '/') LIKE ?"
        params.append(str(root).replace("\\", "/").rstrip("/") + "%")
    sql += " ORDER BY score LIMIT ?"
    params.append(int(limit) * 3)
    rows = conn.execute(sql, params).fetchall()
    return [{"path": r[0], "name": r[1], "snippet": r[2], "score": round(float(r[3]), 4)} for r in rows]


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_like(conn, q: str, limit: int, root: str | None) -> list[dict]:
    toks = _tokens(q)
    if not toks:
        return []
    where = []
    params: list = []
    for t in toks:
        pat = "%" + _like_escape(t) + "%"
        where.append("(name LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')")
        params += [pat, pat]
    sql = "SELECT path, name, body FROM files WHERE " + " AND ".join(where)
    if root:
        sql += " AND REPLACE(path, '\\', '/') LIKE ?"
        params.append(str(root).replace("\\", "/").rstrip("/") + "%")
    sql += " LIMIT ?"
    params.append(int(limit) * 3)
    out = []
    for path, name, body in conn.execute(sql, params).fetchall():
        out.append({"path": path, "name": name, "snippet": _snippet(body or "", toks), "score": 0.0})
    return out


def search(query: str, limit: int = 10, db: str | Path | None = None, root: str | None = None) -> list[dict]:
    """Index mein dhoondo. Denied paths kabhi wapas nahi aate (dobara check)."""
    q = str(query or "").strip()
    if not q:
        return []
    p = Path(db) if db else db_path()
    if not p.is_file():
        return []
    conn = connect(p, fts=False)
    try:
        try:
            hits = _search_fts(conn, q, limit, root) if has_fts(conn) else _search_like(conn, q, limit, root)
        except sqlite3.Error:
            hits = _search_like(conn, q, limit, root)
    finally:
        conn.close()
    out, seen = [], set()
    for h in hits:
        path = h["path"]
        if path in seen or denied_by(path):
            continue
        seen.add(path)
        h["snippet"] = redact.redact(str(h.get("snippet") or ""))
        out.append(h)
        if len(out) >= int(limit):
            break
    return out


# ---------------------------------------------------------------- status / forget / wipe
def status(db: str | Path | None = None) -> dict:
    p = Path(db) if db else db_path()
    st = load_state()
    files = 0
    use_fts = False
    size_kb = 0.0
    if p.is_file():
        try:
            size_kb = round(p.stat().st_size / 1024.0, 1)
            conn = connect(p, fts=False)
            try:
                files = int(conn.execute("SELECT COUNT(*) FROM files").fetchone()[0])
                use_fts = has_fts(conn)
            finally:
                conn.close()
        except sqlite3.Error:
            pass
    return {"db": str(p), "exists": p.is_file(), "size_kb": size_kb, "files": files, "fts": use_fts,
            "roots": [str(r) for r in roots_from_config()],
            "paused": bool(st.get("paused")), "paused_reason": str(st.get("reason", "")),
            "pause_reason": pause_reason(), "on_battery": on_battery(),
            "pause_on_battery": bool(cfg.get("index_pause_on_battery", True)),
            "max_file_kb": int(cfg.get("index_max_file_kb", 512) or 512),
            "extensions": len(extensions()), "deny_globs": len(deny_globs()),
            "last_build": st.get("last_build") or {}}


def forget(path: str, db: str | Path | None = None) -> int:
    """Ek file ya folder (us ke andar ki indexed files) index se hatao."""
    raw = str(path or "").strip().strip('"')
    if not raw:
        return 0
    p = Path(os.path.expandvars(raw)).expanduser()
    is_rel = not p.is_absolute() and ":" not in raw
    if not p.is_absolute():
        p = ROOT / p
    targets = {str(p), str(p.resolve()) if p.exists() else str(p)}
    if is_rel:
        targets.add(raw)  # relative: stored path ke andar kisi bhi jagah `/sub/` match karega
    p0 = Path(db) if db else db_path()
    if not p0.is_file():
        return 0
    conn = connect(p0, fts=False)
    use_fts = has_fts(conn)
    try:
        rows = conn.execute("SELECT path FROM files").fetchall()
        n = 0
        for (stored,) in rows:
            s_norm = str(stored).replace("\\", "/").rstrip("/").lower()
            for t in targets:
                t_norm = str(t).replace("\\", "/").rstrip("/").lower()
                if (s_norm == t_norm or s_norm.startswith(t_norm + "/")
                        or ("/" + t_norm + "/") in s_norm):
                    _delete(conn, use_fts, stored)
                    n += 1
                    break
        conn.commit()
        return n
    finally:
        conn.close()


def wipe(db: str | Path | None = None) -> bool:
    """Poora index DB delete karo (roots/config wahi rehte hain)."""
    p = Path(db) if db else db_path()
    removed = False
    for suffix in ("", "-wal", "-shm", "-journal"):
        q = Path(str(p) + suffix)
        try:
            if q.is_file():
                q.unlink()
                removed = True
        except OSError:
            pass
    return removed


# ---------------------------------------------------------------- watcher (polling)
class IndexWatcher:
    """Polling thread: har interval incremental build (paused / battery par skip)."""

    def __init__(self, interval: float | None = None, build_fn=None, roots_fn=None) -> None:
        raw = cfg.get("index_poll_seconds", 30) if interval is None else interval
        self.interval = max(5.0, float(raw or 30))
        self._build = build_fn or build
        self._roots = roots_fn or roots_from_config
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @classmethod
    def from_config(cls) -> "IndexWatcher":
        return cls(interval=cfg.get("index_poll_seconds", 30))

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="buddy-index", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)
            self._thread = None

    def tick(self) -> dict:
        """Ek incremental pass. Rukne ki waja ho to skipped."""
        why = pause_reason()
        if why:
            return {"skipped": why}
        if not self._roots():
            return {"skipped": "no roots"}
        return self._build(force=False)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # watcher kabhi app na giraye
                pass
            self._stop.wait(self.interval)
