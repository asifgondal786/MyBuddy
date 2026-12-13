"""Windows System.Speech listener. Audio stays on this PC."""
from __future__ import annotations

import queue
import subprocess
import threading
from pathlib import Path

_SCRIPT = Path(__file__).with_name("ear.ps1")


def split_heard(payload: str) -> tuple[float, str]:
    """'HEARD 0.87\\tprojects dikhao' -> (0.87, 'projects dikhao').

    Purana format ('HEARD text') bhi chalta hai — confidence -1 (maloom nahi).
    """
    body = payload[6:] if payload.startswith("HEARD ") else payload
    conf_s, tab, text = body.partition("\t")
    if not tab:
        return -1.0, body.strip()
    try:
        return float(conf_s), text.strip()
    except ValueError:
        return -1.0, body.strip()


class LocalEar:
    def __init__(self) -> None:
        self.proc: subprocess.Popen[str] | None = None
        self.lines: queue.Queue[str] = queue.Queue()

    def start(self) -> tuple[bool, str]:
        if not _SCRIPT.exists():
            return False, "ear.ps1 missing"
        self.proc = subprocess.Popen(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(_SCRIPT),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        threading.Thread(target=self._pump, daemon=True).start()
        try:
            line = self.lines.get(timeout=20)
        except queue.Empty:
            self.close()
            return False, "Speech engine ne jawab nahi diya"
        if line == "READY":
            return True, ""
        self.close()
        return False, line.removeprefix("ERR ").strip() or line

    def command(self, cmd: str, timeout: float = 25) -> str:
        if self.proc is None or self.proc.stdin is None or self.proc.poll() is not None:
            return "ERR ear band hai"
        self.proc.stdin.write(cmd + "\n")
        self.proc.stdin.flush()
        try:
            return self.lines.get(timeout=timeout)
        except queue.Empty:
            self.close()
            return "ERR ear hung"

    def close(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.stdin and proc.poll() is None:
                proc.stdin.write("QUIT\n")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass

    def _pump(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            self.lines.put(line.strip())
