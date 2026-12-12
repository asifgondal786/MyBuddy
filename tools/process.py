"""Process manager: servers background mein chalana, PID track karna, logs padhna.

State memory/processes.json mein rehti hai, is liye Jarvis restart ho to bhi
chalte hue servers ka pata rehta hai.
"""
import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path

from core.config import cfg
from core.models import Result, Risk
from core.registry import register
from safety import policy
from tools.base import Tool, arg

try:
    import psutil  # optional, behtar kaam karta hai
except ImportError:  # pragma: no cover
    psutil = None

IS_WIN = os.name == "nt"


def _state_file() -> Path:
    return cfg.data_dir / "processes.json"


def _load() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    _state_file().write_text(json.dumps(d, indent=2), encoding="utf-8")


def pid_alive(pid: int) -> bool:
    if psutil:
        try:
            p = psutil.Process(pid)
            return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False
    if IS_WIN:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)  # agar hamara child ho to reap karo
        if done == pid:
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_tree(pid: int) -> None:
    if psutil:
        try:
            parent = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return
        procs = parent.children(recursive=True) + [parent]
        for p in procs:
            try:
                p.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(procs, timeout=5)
        for p in alive:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        return
    if IS_WIN:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    try:
        pgid = os.getpgid(pid)
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(50):
        if not pid_alive(pid):
            return
        time.sleep(0.1)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _fmt_age(sec: float) -> str:
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def _settle(proc: subprocess.Popen, grace: float) -> None:
    """Process ko thoda waqt do. Windows par cmd+python ka startup hi 0.5s le leta hai,
    is liye foran marta hua process bhi der se pata chalta hai."""
    deadline = time.time() + max(0.2, grace)
    while time.time() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.05)


@register
class ProcessStart(Tool):
    name = "process_start"
    description = "Command ko background process ki tarah chalata hai (PID save, logs file mein)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "name": arg("str", "Process ka naam, jaise tajir-backend", required=True),
        "command": arg("str", "Chalane wali command", required=True),
        "cwd": arg("str", "Working folder"),
        "port": arg("int", "Is port par chalega (conflict check ke liye)"),
    }
    write_paths = ("cwd",)
    command_args = ("command",)

    def risk_for(self, args):
        return policy.command_risk(args["command"], Risk.MEDIUM)

    def run(self, name, command, cwd=None, port=None):
        state = _load()
        old = state.get(name)
        if old and pid_alive(old["pid"]):
            return Result.failure(f"'{name}' pehle se chal raha hai (PID {old['pid']}). Pehle process_stop karo.")
        if port and port_in_use(port):
            return Result.failure(f"Port {port} pehle se busy hai. Koi aur port do ya us service ko band karo.")
        wd = cfg.user_path(cwd) if cwd else cfg.workdir
        if not wd.is_dir():
            return Result.failure(f"Folder nahi mila: {wd}")

        logdir = cfg.log_dir / "proc"
        logdir.mkdir(parents=True, exist_ok=True)
        logfile = logdir / f"{name}.log"
        kwargs = {}
        if IS_WIN:
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True
        with open(logfile, "ab") as lf:
            lf.write(f"\n=== {time.strftime('%F %T')} start: {command} ===\n".encode())
            lf.flush()
            proc = subprocess.Popen(command, shell=True, cwd=str(wd), stdout=lf, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, **kwargs)
        _settle(proc, float(cfg.get("process_start_grace", 2.0)))
        if proc.poll() is not None:
            tail = _tail(logfile, 15)
            return Result.failure(f"Process foran band ho gaya (exit {proc.returncode}).", output=tail)
        state[name] = {"pid": proc.pid, "command": command, "cwd": str(wd), "port": port,
                       "log": str(logfile), "started": time.time()}
        _save(state)
        return Result.success(f"'{name}' start ho gaya, PID {proc.pid}. Logs: {logfile}", pid=proc.pid, log=str(logfile))


@register
class ProcessStop(Tool):
    name = "process_stop"
    description = "Background process (aur uske child processes) band karta hai."
    risk_level = Risk.MEDIUM
    args_schema = {"name": arg("str", "Process ka naam", required=True)}
    rest_arg = "name"

    def run(self, name):
        state = _load()
        info = state.get(name)
        if not info:
            return Result.failure(f"'{name}' naam ka koi process register nahi.")
        if pid_alive(info["pid"]):
            kill_tree(info["pid"])
            msg = f"'{name}' band kar diya (PID {info['pid']})."
        else:
            msg = f"'{name}' pehle se band tha."
        del state[name]
        _save(state)
        return Result.success(msg)


@register
class ProcessStatus(Tool):
    name = "process_status"
    description = "Tracked processes ki halat (running/stopped, PID, uptime, port)."
    risk_level = Risk.SAFE
    args_schema = {"name": arg("str", "Sirf ek process (optional)")}
    rest_arg = "name"

    def run(self, name=None):
        state = _load()
        if name:
            state = {k: v for k, v in state.items() if k == name}
            if not state:
                return Result.failure(f"'{name}' register nahi.")
        if not state:
            return Result.success("Koi tracked process nahi.", processes=[])
        rows, lst = [], []
        for n, i in state.items():
            alive = pid_alive(i["pid"])
            up = _fmt_age(time.time() - i["started"]) if alive else "-"
            port = ""
            if i.get("port"):
                port = f" port {i['port']} {'LISTENING' if port_in_use(i['port']) else 'band'}"
            rows.append(f"{n:<20} {'RUNNING' if alive else 'STOPPED':<8} PID {i['pid']:<7} up {up}{port}")
            lst.append({"name": n, "pid": i["pid"], "running": alive})
        return Result.success("\n".join(rows), processes=lst)


def _tail(path: Path, lines: int) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 200_000))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    return "\n".join(data.splitlines()[-lines:])


@register
class ProcessLogs(Tool):
    name = "process_logs"
    description = "Process ke aakhri log lines dikhata hai."
    risk_level = Risk.SAFE
    args_schema = {
        "name": arg("str", "Process ka naam", required=True),
        "lines": arg("int", "Kitni lines", default=50),
    }

    def run(self, name, lines):
        info = _load().get(name)
        log = Path(info["log"]) if info else cfg.log_dir / "proc" / f"{name}.log"
        if not log.exists():
            return Result.failure(f"'{name}' ka koi log nahi mila.")
        return Result.success(_tail(log, lines) or "(log khali hai)", log=str(log))
