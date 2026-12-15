"""Repo hygiene: koi secret ya runtime file GitHub par na jaye (Phase 13.0b).

  python scripts/check_repo.py     -> problems ho to exit 1
  --doctor bhi isi ko chalata hai.

Do sawal:
  1. Kya runtime cheezein (backups/, memory/, logs/, *.db, screenshots,
     approval_journal*) git-ignore hain? (problem agar nahi)
  2. Kya koi tracked file secret jaisi lagti hai? (warning — naam ya content)
"""
from __future__ import annotations

import fnmatch
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Ye raaste ignore hone chahiye (git check-ignore se check hote hain).
SAMPLE_IGNORED = [
    "backups/x",
    "memory/buddy.db",
    "memory/capabilities.json",
    "logs/jarvis.log",
    "logs/screenshots/shot.png",
    "memory/approval_journal.jsonl",
    "workspace/scratch.db",
    "Buddy.lnk",
]

SECRET_NAME_GLOBS = [
    "settings.json", "*.env*", ".env*", "*.key", "*.pem", "*.pfx", "*.lnk",
    "id_rsa*", "*.db", "*.sqlite", "credentials*",
]

# In folders mein test fixtures jaan-boojh kar fake tokens rakhte hain.
SCAN_SKIP_PREFIXES = ("tests/", "docs/")
SCAN_SKIP_SUFFIXES = (".png", ".jpg", ".ico", ".zip", ".pdf", ".pyc", ".exe", ".dll")
MAX_SCAN_BYTES = 512_000


@dataclass
class RepoReport:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    tracked: int = 0

    @property
    def ok(self) -> bool:
        return not self.problems


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                              timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None


def tracked_files(root: Path = ROOT) -> list[str]:
    r = _git(root, "ls-files")
    if r is None or r.returncode != 0:
        return []
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def _ignored_by_git(root: Path, path: str) -> bool | None:
    r = _git(root, "check-ignore", "-q", "--no-index", path)
    if r is None:
        return None
    return r.returncode == 0


def _ignored_by_patterns(root: Path, path: str) -> bool:
    """.gitignore ka chhota fallback (git na ho to)."""
    try:
        lines = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for raw in lines:
        pat = raw.strip()
        if not pat or pat.startswith("#") or pat.startswith("!"):
            continue
        pat = pat.rstrip("/")
        if pat.endswith("/*"):
            pat = pat[:-2]
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            sub = "/".join(parts[:i])
            if fnmatch.fnmatch(sub, pat) or fnmatch.fnmatch(parts[i - 1], pat):
                return True
    return False


def ignore_problems(root: Path = ROOT) -> list[str]:
    problems = []
    for sample in SAMPLE_IGNORED:
        res = _ignored_by_git(root, sample)
        if res is None:
            res = _ignored_by_patterns(root, sample)
        if not res:
            problems.append(f"git-ignore nahi: {sample}")
    return problems


def secret_name_problems(files: list[str]) -> list[str]:
    out = []
    for f in files:
        name = f.rsplit("/", 1)[-1]
        if any(fnmatch.fnmatch(name.lower(), g) for g in SECRET_NAME_GLOBS):
            out.append(f"tracked file secret jaisi lagti hai: {f}")
    return out


def secret_content_warnings(files: list[str], root: Path = ROOT) -> list[str]:
    from core.redact import find_secrets

    out = []
    for f in files:
        low = f.lower()
        if low.startswith(SCAN_SKIP_PREFIXES) or low.endswith(SCAN_SKIP_SUFFIXES):
            continue
        p = root / f
        try:
            if p.stat().st_size > MAX_SCAN_BYTES:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits = find_secrets(text)
        if hits:
            kinds = sorted({h.kind for h in hits})
            out.append(f"{f}: {len(hits)} secret-jaisa pattern ({', '.join(kinds[:3])})")
    return out


def check(root: Path = ROOT) -> RepoReport:
    rep = RepoReport()
    files = tracked_files(root)
    rep.tracked = len(files)
    rep.problems += ignore_problems(root)
    rep.problems += secret_name_problems(files)
    rep.warnings += secret_content_warnings(files, root)
    return rep


def main() -> int:
    rep = check()
    print(f"Repo check — {rep.tracked} tracked files")
    if rep.problems:
        print("\nProblems (theek karo):")
        for p in rep.problems:
            print("  [x] " + p)
    else:
        print("  [ok] ignore list theek, koi secret-naam wali file tracked nahi")
    if rep.warnings:
        print("\nWarnings (dhyan do):")
        for w in rep.warnings:
            print("  [!] " + w)
    else:
        print("  [ok] tracked files mein secret-jaisa kuch nahi mila")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.exit(main())
