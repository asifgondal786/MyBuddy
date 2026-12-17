"""Bounded Copilot fix loop (Phase 13.6 — experimental, OFF by default).

`fix_loop_enabled=false` (default) ho to kuch nahi hota. On ho to bhi:
- UIA ya OCR layer chahiye (keyboard par refuse), project `allowed_paths` ke andar ho,
- pehle checkpoint (backup) banta hai, phir bounded iterations: tests fail -> prompt ->
  adapter (Copilot chat ya FakeCopilot) -> files badli? -> tests dobara,
- stop conditions: tests pass, koi file nahi badli, max_iters, time limit, user stop,
  adapter error. Har iteration journal mein (redacted).
- `undo()` checkpoint se project wapas laata hai. Reply/prompt AI data hai, command khud nahi banti.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from core import redact
from core.config import ROOT, cfg

IGNORE_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
               ".mypy_cache", ".ruff_cache", "dist", "build", "backups"}
MAX_COPY_BYTES = 2 * 1024 * 1024
MAX_ITERS_CAP = 10


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _path(key: str, default: str) -> Path:
    p = Path(str(cfg.get(key) or default))
    return p if p.is_absolute() else ROOT / p


def state_path() -> Path:
    return _path("fixloop_state_file", "memory/fixloop_state.json")


def journal_path() -> Path:
    return _path("fixloop_journal_file", "memory/fixloop_journal.jsonl")


def backup_root() -> Path:
    p = Path(cfg.backup_dir) / "fixloop"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- state / journal
def _empty_state() -> dict:
    return {"active": False, "stop_requested": False, "run_id": "", "project": "", "checkpoint": "",
            "status": "", "reason": "", "iter": 0, "max_iters": 0, "started_at": "",
            "finished_at": "", "changed": []}


def load_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    out = _empty_state()
    if isinstance(data, dict):
        for k in out:
            if k in data:
                out[k] = data[k]
    return out


def save_state(data: dict) -> dict:
    try:
        p = state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass
    return data


def stop_requested() -> bool:
    return bool(load_state().get("stop_requested"))


def request_stop() -> dict:
    st = load_state()
    st["stop_requested"] = True
    save_state(st)
    journal("stop", run_id=st.get("run_id", ""), active=st.get("active", False))
    return st


def journal(event: str, **fields) -> None:
    rec = {"ts": _now(), "event": event}
    for k, v in fields.items():
        if k in ("output", "reply", "reason"):
            rec[k] = redact.redact(str(v or ""))[:240]
        else:
            rec[k] = v
    try:
        p = journal_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def journal_tail(n: int = 10) -> list[dict]:
    p = journal_path()
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out[-max(0, int(n)):]


# ---------------------------------------------------------------- project / snapshot
def resolve_project(project) -> Path | None:
    raw = str(project or "").strip().strip('"')
    if not raw:
        return None
    p = Path(os.path.expandvars(raw)).expanduser()
    if p.is_dir():
        return p.resolve()
    if not p.is_absolute() and (ROOT / p).is_dir():
        return (ROOT / p).resolve()
    try:
        from core.projects import ProjectRegistry

        pr = ProjectRegistry().get(raw)
        if pr is not None and Path(pr.path).is_dir():
            return Path(pr.path).resolve()
    except Exception:
        pass
    return None


def _inside_allowed(proj: Path) -> bool:
    try:
        rp = proj.resolve()
    except OSError:
        return False
    for root in cfg.allowed_roots:
        try:
            rp.relative_to(Path(root).resolve())
            return True
        except (ValueError, OSError):
            continue
    return False


def _iter_files(root: Path):
    if not root.is_dir():
        return
    for cur, dirs, files in os.walk(root, followlinks=False):
        cp = Path(cur)
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not (cp / d).is_symlink()]
        for fn in files:
            p = cp / fn
            if p.is_symlink():
                continue
            yield p


def snapshot(root: Path) -> dict[str, str]:
    """rel path -> content sha1 (checkpoint ke baad kya badla, yeh pata karne ke liye)."""
    out: dict[str, str] = {}
    for p in _iter_files(root):
        rel = str(p.relative_to(root)).replace("\\", "/")
        try:
            h = hashlib.sha1()
            with open(p, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    h.update(chunk)
            out[rel] = h.hexdigest()
        except OSError:
            continue
    return out


def make_checkpoint(project: Path) -> Path:
    dest = backup_root() / f"fixloop_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    n = 1
    base = dest
    while dest.exists():
        dest = base.with_name(f"{base.name}_{n}")
        n += 1
    dest.mkdir(parents=True)
    for p in _iter_files(project):
        try:
            if p.stat().st_size > MAX_COPY_BYTES:
                continue
        except OSError:
            continue
        rel = p.relative_to(project)
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    return dest


def undo(project=None, checkpoint=None) -> dict:
    """Project ko checkpoint wali halat par wapas lao (nayi files hatao, purani wapas)."""
    st = load_state()
    cp = Path(checkpoint or st.get("checkpoint") or "")
    proj = resolve_project(project) if project else (Path(st.get("project") or "") if st.get("project") else None)
    if not cp or not cp.is_dir():
        return {"ok": False, "error": "Koi checkpoint nahi mila — pehle `fix_loop` chalao."}
    if proj is None or not Path(proj).is_dir():
        return {"ok": False, "error": "Project folder nahi mila (checkpoint: " + str(cp) + ")."}
    proj = Path(proj)
    cp_files = {p.relative_to(cp) for p in _iter_files(cp)}
    restored = removed = 0
    for rel in cp_files:
        dst = proj / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cp / rel, dst)
        restored += 1
    for p in list(_iter_files(proj)):
        if p.relative_to(proj) not in cp_files:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    st.update({"active": False, "stop_requested": False, "status": "undone",
               "reason": "checkpoint se wapas", "finished_at": _now()})
    save_state(st)
    journal("undo", run_id=st.get("run_id", ""), restored=restored, removed=removed)
    return {"ok": True, "restored": restored, "removed": removed, "checkpoint": str(cp),
            "project": str(proj)}


# ---------------------------------------------------------------- test runner
def split_command(command) -> list[str]:
    if isinstance(command, (list, tuple)):
        return [str(x) for x in command]
    raw = str(command or "").strip()
    if not raw:
        return []
    if os.name == "nt":
        toks = shlex.split(raw, posix=False)
        return [t[1:-1] if len(t) >= 2 and t[0] == t[-1] == '"' else t for t in toks]
    return shlex.split(raw)


def default_command(project: Path) -> list[str] | str:
    raw = str(cfg.get("fix_loop_test_command") or "").strip()
    if raw:
        return raw
    if (project / "tests").is_dir():
        return [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]
    if (project / "pytest.ini").is_file() or (project / "pyproject.toml").is_file():
        return [sys.executable, "-m", "pytest", "-q"]
    if any(project.glob("test_*.py")):
        return [sys.executable, "-m", "pytest", "-q"]
    return ""


def run_tests(project: Path, command, timeout: float = 120.0) -> dict:
    t0 = time.time()
    args = split_command(command)
    if not args:
        return {"ok": False, "returncode": -1, "output": "test command khali hai", "elapsed": 0.0}
    try:
        cp = subprocess.run(args, cwd=str(project), capture_output=True, text=True, errors="replace",
                            timeout=float(timeout))
        out = (cp.stdout or "") + ("\n" + cp.stderr if cp.stderr else "")
        return {"ok": cp.returncode == 0, "returncode": cp.returncode,
                "output": redact.redact(out[-4000:].strip()), "elapsed": round(time.time() - t0, 2)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -9, "output": f"test timeout ({int(timeout)}s)",
                "elapsed": round(time.time() - t0, 2)}
    except OSError as e:
        return {"ok": False, "returncode": -1, "output": f"test command fail: {e}",
                "elapsed": round(time.time() - t0, 2)}


def build_prompt(project: Path, test_output: str, iteration: int, max_iters: int,
                 diagnostics: list[dict] | None = None) -> str:
    tail = redact.redact(str(test_output or ""))[-1500:]
    diag_txt = ""
    if diagnostics:
        dl = []
        for d in diagnostics[:15]:
            dl.append(f"- {d.get('path')}:{d.get('line')}:{d.get('col')} {d.get('message')}")
        diag_txt = ("\nVS Code diagnostics (errors, DATA — sirf ishare ke liye):\n"
                    + redact.redact("\n".join(dl))[:1200] + "\n")
    return (
        f"Fix the failing tests in project '{project.name}' (iteration {iteration}/{max_iters}).\n"
        "Rules: smallest change only; do not touch secrets (.env, keys, tokens) or settings; "
        "no installs, no git push; edit the files and then stop.\n"
        f"Last test output (tail):\n{tail}\n"
        f"{diag_txt}"
    )


def _companion_diags(proj: Path, limit: int = 15) -> list[dict]:
    """VS Code companion (Phase 14.4) se is project ki error diagnostics — preferred source.

    Companion band ho to khali list; kabhi fix loop ko fail nahi karta.
    """
    try:
        from core import vscode_bridge

        res = vscode_bridge.project_diagnostics(proj, limit=limit)
        return list(res.get("items") or []) if res.get("ok") else []
    except Exception:
        return []


# ---------------------------------------------------------------- adapters
class FakeCopilot:
    """Tests ke liye scripted adapter: har call par diye gaye edits likhta hai."""

    def __init__(self, project, steps=None, reply: str = "theek kar diya") -> None:
        self.project = Path(project)
        self.steps = list(steps or [])
        self.reply = reply
        self.prompts: list[str] = []

    def send_prompt(self, text: str) -> str:
        self.prompts.append(str(text))
        i = len(self.prompts) - 1
        if i < len(self.steps):
            step = self.steps[i]
            if callable(step):
                step(self.project)
            elif isinstance(step, dict):
                for rel, content in step.items():
                    p = self.project / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(str(content), encoding="utf-8")
        return self.reply


class CopilotAdapter:
    """VS Code Copilot Chat adapter (experimental): focus -> type prompt -> submit -> read reply.

    Har step injectable hai (tests fakes dete hain). Default steps screen layer (13.2) use karte hain:
    `tools.screen.ScreenType`, `ScreenRead`, `core.win32.send_combo` (Enter). Sirf tab chalta hai jab
    `fix_loop_enabled=true` aur UIA/OCR layer ho. Reply text DATA hai.
    """

    def __init__(self, focus_fn=None, type_fn=None, submit_fn=None, read_fn=None, sleep_fn=None,
                 wait: float = 3.0, max_wait: float = 60.0, poll: float = 2.0) -> None:
        self.focus_fn = focus_fn or self._default_focus
        self.type_fn = type_fn or self._default_type
        self.submit_fn = submit_fn or self._default_submit
        self.read_fn = read_fn or self._default_read
        self.sleep_fn = sleep_fn or time.sleep
        self.wait = float(wait)
        self.max_wait = float(max_wait)
        self.poll = float(poll)

    @staticmethod
    def _default_focus():
        from core import win32

        w = win32.find_window("Visual Studio Code")
        if w is None:
            return False, "VS Code window nahi mili"
        if not win32.focus_window(w.hwnd):
            return False, "VS Code focus fail"
        return True, ""

    @staticmethod
    def _default_type(text: str):
        from tools.screen import ScreenType

        res = ScreenType().run(text=text)
        return bool(res.ok), (res.error or "")

    @staticmethod
    def _default_submit():
        from core import win32

        err = win32.send_combo("enter")
        return (not err), (err or "")

    @staticmethod
    def _default_read():
        from tools.screen import ScreenRead

        res = ScreenRead().run()
        return (res.output if res.ok else ""), ("" if res.ok else (res.error or ""))

    def send_prompt(self, text: str) -> str:
        for name, fn, arg in (("focus", self.focus_fn, None), ("type", self.type_fn, text),
                              ("submit", self.submit_fn, None)):
            ok, err = fn() if arg is None else fn(arg)
            if not ok:
                raise RuntimeError(f"{name} fail: {err or 'unknown'}")
        self.sleep_fn(self.wait)
        deadline = time.monotonic() + self.max_wait
        prev, stable = None, 0
        last = ""
        while True:
            got, err = self.read_fn()
            if err:
                raise RuntimeError(f"read fail: {err}")
            last = str(got or "")
            if last and last == prev:
                stable += 1
                if stable >= 1:
                    return last
            else:
                stable = 0
            prev = last
            if time.monotonic() >= deadline:
                return last
            self.sleep_fn(self.poll)


# ---------------------------------------------------------------- loop
def run(project, command=None, max_iters=None, adapter=None, timeout=None, max_seconds=None,
        now_fn=None, diag_fn=None) -> dict:
    """Bounded fix loop chalao. Kabhi bhi reply ko command ki tarah execute nahi karta."""
    now = now_fn or time.time
    if not cfg.get("fix_loop_enabled"):
        return {"ok": False, "status": "disabled",
                "error": "Fix loop OFF hai (fix_loop_enabled=false). Experimental hai — config.json mein "
                         "true karke hi chalao."}
    proj = resolve_project(project)
    if proj is None:
        return {"ok": False, "status": "error",
                "error": f"Project nahi mila: {project!r} — path do ya projects.json mein add karo."}
    from core import capabilities

    layer = capabilities.current_layer()
    if layer not in ("uia", "ocr"):
        return {"ok": False, "status": "no_layer",
                "error": f"Fix loop ke liye UIA ya OCR layer chahiye (abhi: {layer}). Pehle `--probe` se "
                         f"reader theek karo."}
    if not _inside_allowed(proj):
        return {"ok": False, "status": "blocked",
                "error": f"Project allowed_paths ke bahar hai: {proj}"}
    cmd = command if command else default_command(proj)
    if not split_command(cmd):
        return {"ok": False, "status": "error",
                "error": "Test command nahi mila — `command` do (jaise 'py -3.11 -m unittest discover -s tests -q')."}
    mi = int(max_iters if max_iters else (cfg.get("fix_loop_max_iters", 5) or 5))
    mi = max(1, min(mi, MAX_ITERS_CAP))
    secs = float(max_seconds if max_seconds is not None else (cfg.get("fix_loop_max_seconds", 600) or 600))
    tmo = float(timeout if timeout is not None else (cfg.get("fix_loop_command_timeout", 120) or 120))
    ad = adapter or CopilotAdapter()
    if not hasattr(ad, "send_prompt"):
        return {"ok": False, "status": "error", "error": "Adapter mein send_prompt(text) nahi hai."}
    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + str(int(now()) % 10000)
    start = now()

    first = run_tests(proj, cmd, tmo)
    if first["ok"]:
        return {"ok": True, "status": "already_green", "run_id": run_id, "project": str(proj),
                "iterations": 0, "max_iters": mi, "changed": [], "test_ok": True, "diagnostics": 0,
                "reason": "Tests pehle se pass hain — kuch nahi kiya.", "output": first["output"]}

    try:
        cp = make_checkpoint(proj)
    except OSError as e:
        return {"ok": False, "status": "error", "error": f"Checkpoint fail: {e}"}

    state = _empty_state()
    state.update({"active": True, "run_id": run_id, "project": str(proj), "checkpoint": str(cp),
                  "status": "running", "max_iters": mi, "started_at": _now()})
    save_state(state)
    journal("start", run_id=run_id, project=str(proj), checkpoint=str(cp), max_iters=mi,
            command=str(cmd))

    last = first
    status, reason = "max_iters", f"{mi} iterations ke baad bhi tests fail."
    changed_all: list[str] = []
    iterations = 0
    diag_used = 0
    try:
        for i in range(1, mi + 1):
            if stop_requested():
                status, reason = "stopped", "User ne rok diya (fix_loop_stop)."
                break
            if now() - start > secs:
                status, reason = "timeout", f"Time limit ({int(secs)}s) cross ho gaya."
                break
            iterations = i
            before = snapshot(proj)
            try:
                diags = list((diag_fn or _companion_diags)(proj) or [])
            except Exception:
                diags = []
            diag_used = max(diag_used, len(diags))
            prompt = build_prompt(proj, last.get("output", ""), i, mi, diagnostics=diags)
            try:
                reply = ad.send_prompt(prompt)
            except Exception as e:
                status, reason = "adapter_error", f"Adapter fail: {type(e).__name__}: {e}"
                break
            after = snapshot(proj)
            changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            if not changed:
                status, reason = "no_change", "Copilot ne koi file nahi badli — loop rok diya."
                journal("iter", run_id=run_id, iter=i, changed=[], test_ok=False, reply=reply,
                        reason="no change", companion_diag=len(diags))
                break
            changed_all.extend(changed)
            last = run_tests(proj, cmd, tmo)
            journal("iter", run_id=run_id, iter=i, changed=changed, test_ok=last["ok"],
                    output=last.get("output", ""), reply=reply, companion_diag=len(diags))
            # progress save — external stop_requested ko overwrite na karo
            state.update({"iter": i, "changed": sorted(set(changed_all))})
            state["stop_requested"] = stop_requested()
            save_state(state)
            if last["ok"]:
                status, reason = "fixed", f"Tests pass ho gaye (iteration {i})."
                break
    except Exception as e:  # loop kabhi app na giraye — state band karo
        status, reason = "error", f"{type(e).__name__}: {e}"
    finally:
        state.update({"active": False, "stop_requested": False, "status": status, "reason": reason,
                      "iter": iterations, "changed": sorted(set(changed_all)), "finished_at": _now()})
        save_state(state)

    journal("done", run_id=run_id, status=status, reason=reason, iterations=iterations,
            test_ok=bool(last.get("ok")), changed=sorted(set(changed_all)))
    return {"ok": status == "fixed", "status": status, "reason": reason, "run_id": run_id,
            "project": str(proj), "checkpoint": str(cp), "iterations": iterations, "max_iters": mi,
            "changed": sorted(set(changed_all)), "test_ok": bool(last.get("ok")),
            "diagnostics": diag_used, "output": last.get("output", "")}


# ---------------------------------------------------------------- status
def status() -> dict:
    from core import capabilities

    st = load_state()
    try:
        layer = capabilities.current_layer()
    except Exception:
        layer = "keyboard"
    cp = st.get("checkpoint") or ""
    return {"enabled": bool(cfg.get("fix_loop_enabled")), "layer": layer,
            "layer_ok": layer in ("uia", "ocr"), "active": bool(st.get("active")),
            "stop_requested": bool(st.get("stop_requested")), "status": st.get("status", ""),
            "reason": st.get("reason", ""), "run_id": st.get("run_id", ""),
            "project": st.get("project", ""), "checkpoint": cp,
            "checkpoint_exists": bool(cp and Path(cp).is_dir()),
            "iter": int(st.get("iter", 0) or 0), "max_iters": int(st.get("max_iters", 0) or 0),
            "changed": st.get("changed") or [], "started_at": st.get("started_at", ""),
            "finished_at": st.get("finished_at", ""),
            "max_iters_config": int(cfg.get("fix_loop_max_iters", 5) or 5),
            "journal": str(journal_path())}


def status_text() -> str:
    st = status()
    lines = [
        f"Fix loop: {'ON' if st['enabled'] else 'OFF (default) — fix_loop_enabled=false'} | "
        f"layer: {st['layer']} ({'theek' if st['layer_ok'] else 'UIA/OCR chahiye'})",
        f"State: {st['status'] or 'kabhi nahi chala'}"
        + (f" — {st['reason']}" if st["reason"] else "")
        + (f" | iter {st['iter']}/{st['max_iters']}" if st["max_iters"] else ""),
    ]
    if st["active"]:
        lines.append("ABHI CHAL RAHA HAI" + (" — stop request bheja hua hai" if st["stop_requested"] else ""))
    if st["project"]:
        lines.append(f"Project: {st['project']}")
    if st["checkpoint"]:
        lines.append(f"Checkpoint: {st['checkpoint']} ({'maujood' if st['checkpoint_exists'] else 'gayab'})")
    if st["changed"]:
        lines.append(f"Changed files ({len(st['changed'])}): " + ", ".join(st["changed"][:8]))
    lines.append(f"Limits: max_iters {st['max_iters_config']} (cap {MAX_ITERS_CAP}) | journal: {st['journal']}")
    return "\n".join(lines)
