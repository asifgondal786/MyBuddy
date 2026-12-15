"""File tools: read / write / edit / list / search / delete / restore (backup ke saath)."""
import fnmatch
import json
import os
import re
import shutil
import time
from pathlib import Path

from core.config import cfg
from core.deny import denied_by
from core.models import Result, Risk
from core.redact import redact
from core.registry import register
from tools.base import Tool, arg
from tools.shell import truncate

IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".dart_tool", "build", ".idea", ".mypy_cache"}


def backup_file(p: Path) -> Path | None:
    """Edit/delete se pehle copy rakho taake undo ho sake."""
    if not p.is_file():
        return None
    dest = cfg.backup_dir / f"{time.strftime('%Y%m%d_%H%M%S')}_{time.time_ns() % 10**6:06d}_{p.name}"
    shutil.copy2(p, dest)
    with open(cfg.backup_dir / "index.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"original": str(p), "backup": str(dest)}) + "\n")
    return dest


@register
class ReadFile(Tool):
    name = "read_file"
    description = "File ka text padhta hai."
    risk_level = Risk.SAFE
    args_schema = {
        "path": arg("str", "File path", required=True),
        "max_chars": arg("int", "Itne chars tak", default=20000),
    }
    rest_arg = "path"

    def run(self, path, max_chars):
        p = cfg.user_path(path)
        hit = denied_by(p)
        if hit:
            # Phase 13: secrets wali file ka content bahar nahi jata (sirf glob ka naam).
            return Result.failure(f"Block: yeh file padhne se mana hai (deny_read: {hit}) — {p.name}")
        if not p.is_file():
            return Result.failure(f"File nahi mili: {p}")
        text = p.read_text(encoding="utf-8", errors="replace")
        # Phase 13: file ke andar ke tokens/passwords bahar nahi jate.
        shown = redact(text)
        return Result.success(truncate(shown, max_chars), path=str(p), size=len(text),
                              redacted=shown != text)


@register
class WriteFile(Tool):
    name = "write_file"
    description = "File likhta hai (pehle se ho to backup le kar overwrite)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "path": arg("str", "File path", required=True),
        "content": arg("str", "Poora content", required=True),
        "overwrite": arg("bool", "Maujood file overwrite karni hai?", default=True),
    }
    write_paths = ("path",)

    def run(self, path, content, overwrite):
        p = cfg.user_path(path)
        if p.exists() and not overwrite:
            return Result.failure(f"File pehle se hai: {p}")
        b = backup_file(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return Result.success(f"Likh di: {p} ({len(content)} chars)", path=str(p), backup=str(b) if b else None)


@register
class EditFile(Tool):
    name = "edit_file"
    description = "File mein text replace karta hai (old text sirf ek baar hona chahiye)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "path": arg("str", "File path", required=True),
        "old": arg("str", "Purana text", required=True),
        "new": arg("str", "Naya text", required=True),
        "replace_all": arg("bool", "Saari occurrences badlo", default=False),
    }
    write_paths = ("path",)

    def run(self, path, old, new, replace_all):
        p = cfg.user_path(path)
        if not p.is_file():
            return Result.failure(f"File nahi mili: {p}")
        text = p.read_text(encoding="utf-8")
        n = text.count(old)
        if n == 0:
            return Result.failure("Old text file mein nahi mila.")
        if n > 1 and not replace_all:
            return Result.failure(f"Old text {n} baar mila. Zyada context do ya replace_all=true.")
        b = backup_file(p)
        p.write_text(text.replace(old, new) if replace_all else text.replace(old, new, 1), encoding="utf-8")
        return Result.success(f"Edit ho gayi: {p} ({n if replace_all else 1} replacement)", backup=str(b))


@register
class DeleteFile(Tool):
    name = "delete_file"
    description = "Ek file delete karta hai (backup ban jata hai)."
    risk_level = Risk.DANGEROUS
    args_schema = {"path": arg("str", "File path", required=True)}
    write_paths = ("path",)

    def run(self, path):
        p = cfg.user_path(path)
        if not p.is_file():
            return Result.failure(f"File nahi mili (sirf files delete hoti hain): {p}")
        b = backup_file(p)
        p.unlink()
        return Result.success(f"Delete ho gayi: {p}", backup=str(b))


@register
class RestoreBackup(Tool):
    name = "restore_backup"
    description = "Kisi file ka sab se naya backup wapas rakhta hai (undo)."
    risk_level = Risk.MEDIUM
    args_schema = {"path": arg("str", "Original file path", required=True)}
    write_paths = ("path",)

    def _latest(self, p: Path) -> dict | None:
        idx = cfg.backup_dir / "index.jsonl"
        if not idx.exists():
            return None
        last = None
        for line in idx.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if os.path.normcase(rec["original"]) == os.path.normcase(str(p)) and Path(rec["backup"]).exists():
                last = rec
        return last

    def sandbox_exempt(self, args):
        """Buddy ne khud is file ka backup liya tha (jaise VS Code settings.json) to restore allowed."""
        return self._latest(cfg.user_path(args.get("path", ""))) is not None

    def run(self, path):
        p = cfg.user_path(path)
        last = self._latest(p)
        if not last:
            if not (cfg.backup_dir / "index.jsonl").exists():
                return Result.failure("Koi backup record nahi.")
            return Result.failure(f"Is file ka backup nahi mila: {p}")
        shutil.copy2(last["backup"], p)
        return Result.success(f"Restore ho gayi: {p} <- {last['backup']}")


@register
class ListDir(Tool):
    name = "list_dir"
    description = "Folder ki contents dikhata hai."
    risk_level = Risk.SAFE
    args_schema = {
        "path": arg("str", "Folder path", default="."),
        "depth": arg("int", "Kitni gehrai tak", default=1),
        "max_entries": arg("int", "Zyada se zyada entries", default=200),
    }
    rest_arg = "path"

    def run(self, path, depth, max_entries):
        root = cfg.user_path(path)
        if not root.is_dir():
            return Result.failure(f"Folder nahi mila: {root}")
        lines, count = [], 0
        base_depth = len(root.parts)
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if d not in IGNORE_DIRS)
            level = len(Path(dp).parts) - base_depth
            if level >= depth:
                dns[:] = []
            for name in dns + sorted(fns):
                full = Path(dp) / name
                rel = full.relative_to(root)
                if full.is_dir():
                    lines.append(f"{rel}{os.sep}")
                else:
                    try:
                        size = full.stat().st_size
                    except OSError:
                        size = 0
                    lines.append(f"{rel}  ({size} B)")
                count += 1
                if count >= max_entries:
                    lines.append("...(entries limit)")
                    return Result.success("\n".join(lines), root=str(root))
        return Result.success("\n".join(lines) or "(khali)", root=str(root))


@register
class SearchInFiles(Tool):
    name = "search_in_files"
    description = "Folder ki files mein text/regex dhoondta hai."
    risk_level = Risk.SAFE
    args_schema = {
        "pattern": arg("str", "Text ya regex", required=True),
        "path": arg("str", "Folder", default="."),
        "glob": arg("str", "File filter, jaise *.py", default="*"),
        "regex": arg("bool", "Pattern regex hai?", default=False),
        "max_results": arg("int", "Zyada se zyada matches", default=50),
    }
    rest_arg = "pattern"

    def run(self, pattern, path, glob, regex, max_results):
        root = cfg.user_path(path)
        if not root.is_dir():
            return Result.failure(f"Folder nahi mila: {root}")
        try:
            rx = re.compile(pattern if regex else re.escape(pattern), re.IGNORECASE)
        except re.error as e:
            return Result.failure(f"Regex galat hai: {e}")
        hits = []
        skipped = 0
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in IGNORE_DIRS]
            for fn in fns:
                if not fnmatch.fnmatch(fn, glob):
                    continue
                fp = Path(dp) / fn
                if denied_by(fp):
                    skipped += 1  # deny_read: na kholo, na snippet do
                    continue
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        for i, line in enumerate(f, 1):
                            if rx.search(line):
                                snippet = redact(line.strip()[:200])
                                hits.append(f"{fp.relative_to(root)}:{i}: {snippet}")
                                if len(hits) >= max_results:
                                    return Result.success("\n".join(hits) + "\n...(limit)", count=len(hits),
                                                           skipped=skipped)
                except OSError:
                    continue
        return Result.success("\n".join(hits) or "Kuch nahi mila.", count=len(hits), skipped=skipped)
