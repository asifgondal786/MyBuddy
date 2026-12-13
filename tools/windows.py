"""Windows/app control: kaunsi windows khuli hain, focus, keys, aur Allow dialogs."""
from __future__ import annotations

from core import win32
from core.config import cfg
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg


def _patterns() -> tuple[str, ...]:
    raw = cfg.get("allow_titles")
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(x).lower() for x in raw)
    return win32.ALLOW_PATTERNS


@register
class WindowList(Tool):
    name = "window_list"
    description = "Khuli windows/apps: title, app, PID (upar wali pehle)."
    risk_level = Risk.SAFE
    args_schema = {"match": arg("str", "Title ya app ke naam mein dhoondo")}

    def run(self, match=None):
        wins = win32.list_windows(match or "")
        if not wins:
            return Result.success(
                f"'{match}' jaisi koi window nahi mili." if match else "Koi window khuli nahi."
            )
        lines = [w.line() for w in wins]
        return Result.success("\n".join(lines), windows=[w.title for w in wins])


@register
class WindowFocus(Tool):
    name = "window_focus"
    description = "Kisi khuli app ko saamne lao (title ya app ke naam se)."
    risk_level = Risk.MEDIUM
    args_schema = {"match": arg("str", "Title ya app ka naam, jaise vscode", required=True)}
    rest_arg = "match"

    def run(self, match):
        win = win32.find_window(match)
        if not win:
            return Result.failure(f"'{match}' jaisi koi khuli window nahi. 'window_list' dekho.")
        if not win32.focus_window(win.hwnd):
            return Result.failure(f"'{win.title}' saamne nahi aa saki (Windows ne roka).")
        return Result.success(f"Saamne aa gayi: {win.title}  ({win.process})", window=win.title)


@register
class SendKeys(Tool):
    name = "send_keys"
    description = "Jo window saamne hai usme keys bhejo (enter, alt+y, ctrl+s...)."
    risk_level = Risk.MEDIUM
    args_schema = {"keys": arg("str", "Key combo, jaise enter ya alt+y", required=True)}
    rest_arg = "keys"

    def run(self, keys):
        fg = win32.foreground_window()
        title = next((w.title for w in win32.list_windows() if w.hwnd == fg), "")
        err = win32.send_combo(keys)
        if err:
            return Result.failure(err)
        return Result.success(f"{keys} bheja" + (f" — {title}" if title else ""))


@register
class WindowClose(Tool):
    name = "window_close"
    description = "Window band karo (app se poochhta hai: save karna hai?)."
    risk_level = Risk.DANGEROUS
    args_schema = {"match": arg("str", "Title ya app ka naam", required=True)}
    rest_arg = "match"

    def run(self, match):
        win = win32.find_window(match)
        if not win:
            return Result.failure(f"'{match}' jaisi koi khuli window nahi.")
        if not win32.close_window(win.hwnd):
            return Result.failure(f"'{win.title}' ko close nahi bhej saka.")
        return Result.success(f"Close bhej diya: {win.title}")


@register
class AllowPrompt(Tool):
    name = "allow_prompt"
    description = "Allow/Permission dialog dhoond kar haan kar do (Enter/Alt+Y)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "keys": arg("str", "Kaunsi key dabani hai", default="enter"),
        "match": arg("str", "Apna title filter (khali = default patterns)"),
    }

    def run(self, keys="enter", match=None):
        if match:
            win = win32.find_window(match)
        else:
            win = win32.find_allow_dialog(_patterns())
        if not win:
            top = win32.list_windows()[:3]
            hint = " | ".join(w.title[:30] for w in top) or "koi window nahi"
            return Result.success(f"Koi allow dialog nahi mila. Abhi saamne: {hint}")
        win32.focus_window(win.hwnd)
        err = win32.send_combo(keys or "enter")
        if err:
            return Result.failure(err)
        return Result.success(
            f"Allow kiya: {win.title}  ({win.process})  [{keys or 'enter'}]",
            window=win.title,
        )
