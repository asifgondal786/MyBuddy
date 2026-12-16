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

    def say(self, text: str, timeout: float = 20.0) -> tuple[bool, str]:
        """(ok, err) — local TTS se bolo (SAY command). Kuch nahi bolta agar text khali ho."""
        clean = " ".join(str(text or "").split())
        if not clean:
            return True, ""
        res = self.command("SAY " + clean, timeout=timeout)
        if res == "OK":
            return True, ""
        return False, res.removeprefix("ERR ").strip() or "bol nahi saka"

    def set_aliases(self, aliases: list[str]) -> tuple[bool, str]:
        """Wake-word grammar mein aliases daalo (ALIASES a|b|c)."""
        clean = [" ".join(str(a).replace("|", " ").split()) for a in aliases or []]
        clean = [a for a in clean if a]
        if not clean:
            return False, "aliases khali"
        res = self.command("ALIASES " + "|".join(clean), timeout=10)
        if res == "OK":
            return True, ""
        return False, res.removeprefix("ERR ").strip() or "aliases set nahi hue"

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
