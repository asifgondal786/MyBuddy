"""run_command: shell command timeout aur output capture ke saath."""
import locale
import subprocess

from core.config import cfg
from core.models import Result, Risk
from core.registry import register
from safety import policy
from tools.base import Tool, arg


def truncate(s: str, limit: int | None = None) -> str:
    limit = limit or int(cfg.get("max_output_chars", 20000))
    if len(s) <= limit:
        return s
    half = limit // 2
    return s[:half] + f"\n...[{len(s) - limit} chars cut]...\n" + s[-half:]


@register
class RunCommand(Tool):
    name = "run_command"
    description = "Shell command chalata hai (timeout ke saath, output capture)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "command": arg("str", "Chalane wali command", required=True),
        "cwd": arg("str", "Working folder (default: workspace)"),
        "timeout": arg("int", "Seconds (default config se)"),
    }
    write_paths = ("cwd",)
    command_args = ("command",)
    rest_arg = "command"

    def risk_for(self, args):
        return policy.command_risk(args["command"], Risk.MEDIUM)

    def run(self, command, cwd=None, timeout=None):
        wd = cfg.user_path(cwd) if cwd else cfg.workdir
        if not wd.is_dir():
            return Result.failure(f"Folder nahi mila: {wd}")
        timeout = timeout or int(cfg.get("command_timeout", 60))
        enc = locale.getpreferredencoding(False)
        try:
            p = subprocess.run(command, shell=True, cwd=str(wd), capture_output=True,
                               text=True, encoding=enc, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired as e:
            def _s(x):
                return x.decode(enc, "replace") if isinstance(x, bytes) else (x or "")
            return Result.failure(f"Timeout ({timeout}s)", output=truncate(_s(e.stdout) + _s(e.stderr)))
        out = p.stdout
        if p.stderr:
            out += ("\n" if out else "") + "[stderr]\n" + p.stderr
        out = truncate(out.strip())
        if p.returncode != 0:
            return Result.failure(f"Exit code {p.returncode}", output=out, returncode=p.returncode)
        return Result.success(out, returncode=0)
