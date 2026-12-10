"""Git basics: status / diff / commit / push."""
import subprocess

from core.config import cfg
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg
from tools.shell import truncate


def _git(path, *args, timeout=60):
    p = cfg.user_path(path) if path else cfg.workdir
    if not p.is_dir():
        return None, Result.failure(f"Folder nahi mila: {p}")
    try:
        r = subprocess.run(["git", "-C", str(p), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except FileNotFoundError:
        return None, Result.failure("git install nahi hai ya PATH mein nahi.")
    except subprocess.TimeoutExpired:
        return None, Result.failure("git timeout")
    return r, None


def _out(r) -> Result:
    text = truncate((r.stdout + ("\n" + r.stderr if r.stderr else "")).strip())
    return Result.success(text) if r.returncode == 0 else Result.failure(f"git exit {r.returncode}", output=text)


@register
class GitStatus(Tool):
    name = "git_status"
    description = "Repo ka short status aur branch."
    risk_level = Risk.SAFE
    args_schema = {"path": arg("str", "Repo folder", default=".")}
    rest_arg = "path"

    def run(self, path):
        r, err = _git(path, "status", "--short", "--branch")
        return err or _out(r)


@register
class GitDiff(Tool):
    name = "git_diff"
    description = "Changes ka diff (staged ya unstaged)."
    risk_level = Risk.SAFE
    args_schema = {
        "path": arg("str", "Repo folder", default="."),
        "staged": arg("bool", "Staged changes", default=False),
        "file": arg("str", "Sirf ek file (optional)"),
    }

    def run(self, path, staged, file=None):
        a = ["diff"] + (["--staged"] if staged else []) + (["--", file] if file else [])
        r, err = _git(path, *a)
        return err or _out(r)


@register
class GitCommit(Tool):
    name = "git_commit"
    description = "Commit banata hai (add_all=true to pehle sab add karta hai)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "message": arg("str", "Commit message", required=True),
        "path": arg("str", "Repo folder", default="."),
        "add_all": arg("bool", "git add -A pehle", default=True),
    }
    write_paths = ("path",)

    def run(self, message, path, add_all):
        if add_all:
            r, err = _git(path, "add", "-A")
            if err or r.returncode != 0:
                return err or _out(r)
        r, err = _git(path, "commit", "-m", message)
        return err or _out(r)


@register
class GitPush(Tool):
    name = "git_push"
    description = "Remote par push karta hai."
    risk_level = Risk.DANGEROUS
    args_schema = {"path": arg("str", "Repo folder", default=".")}
    write_paths = ("path",)

    def run(self, path):
        r, err = _git(path, "push", timeout=120)
        return err or _out(r)
