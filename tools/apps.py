"""App profile tools (Phase 14.1): apps_list, apps_scan, app_profile_add/remove,
app_open, app_focus, app_close, app_type, app_click.

Sensitive app (profile.sensitive) par kuch nahi hota; unknown app -> "kaunsi app?" suggestions.
app_type/app_click 13.2 ke ScreenType/ScreenClick ko reuse karte hain (wahi guards).
"""
from __future__ import annotations

import os
import time

from core import app_scan, guard, win32
from core.apps import (ACTIONS, AppProfile, AppStore, check_action, find_windows, launch_profile,
                       unknown_message)
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg

IS_WIN = os.name == "nt"


def _wins() -> list[dict]:
    if not IS_WIN:
        return []
    return [{"hwnd": w.hwnd, "title": w.title, "process": w.process, "pid": w.pid}
            for w in win32.list_windows()]


def _resolve(app: str) -> tuple[AppProfile | None, Result | None]:
    prof, info = AppStore().resolve(app or "")
    if prof is None:
        return None, Result.failure(unknown_message(app, info), unknown=True,
                                    suggestions=info.get("suggestions", []))
    return prof, None


def _win_guard(win: dict) -> str:
    why = guard.sensitive_reason(win.get("title", ""), win.get("process", ""))
    return f"Sensitive window ({why}): {win.get('title', '')[:50]!r} — refused" if why else ""


def _focus_for(profile: AppProfile) -> tuple[dict | None, str]:
    """Profile ki window dhoondo, sensitive guard lagao, aur foreground lao."""
    wins = find_windows(profile, _wins())
    if not wins:
        return None, (f"'{profile.name or profile.id}' ki koi window khuli nahi — "
                      "pehle 'app_open' se kholo.")
    win = wins[0]
    bad = _win_guard(win)
    if bad:
        return None, bad
    if win["hwnd"] == win32.foreground_window():
        return win, ""
    if not win32.focus_window(win["hwnd"]):
        return None, f"'{win['title'][:40]}' saamne nahi aa saki (Windows ne roka)."
    time.sleep(0.25)
    if win32.foreground_window() != win["hwnd"]:
        return None, f"'{win['title'][:40]}' foreground mein nahi aayi — dobara try karo."
    return win, ""


@register
class AppsList(Tool):
    name = "apps_list"
    description = "App profiles ki list (apps.json): id, naam, sensitive, actions, source."
    risk_level = Risk.SAFE
    args_schema = {"filter": arg("str", "id/naam/alias se filter", default="")}

    def run(self, filter=""):
        store = AppStore()
        profiles, errs = store.load()
        q = (filter or "").strip().lower()
        if q:
            profiles = {k: p for k, p in profiles.items()
                        if q in k or q in p.name.lower() or any(q in a.lower() for a in p.aliases)}
        if not profiles:
            msg = ("Koi app profile nahi — 'apps scan karo' chalao ya 'app add karo <id> <exe>'."
                   if not q else f"'{filter}' jaisi koi app profile nahi.")
            return Result.success(msg, apps=[], errors=errs)
        lines = [f"{'id':<20} {'name':<23} {'flag':<9} {'actions':<12} {'source':<10} target"]
        for p in profiles.values():
            flags = "SENSITIVE" if p.sensitive else ""
            acts = "all" if p.allowed_actions == list(ACTIONS) else (",".join(p.allowed_actions) or "-")
            lines.append(f"{p.id:<20} {(p.name or p.id)[:22]:<23} {flags:<9} {acts:<12} "
                         f"{p.source_hint:<10} {p.exe or p.launch or '-'}")
        head = f"{len(profiles)} app profiles ({store.path}):"
        if errs:
            head += f"  [!] {len(errs)} error: {errs[0]}"
        return Result.success(head + "\n" + "\n".join(lines), apps=list(profiles), errors=errs)


@register
class AppsScan(Tool):
    name = "apps_scan"
    description = ("Start Menu + App Paths + registered projects se app profiles dhoondo (read-only). "
                   "save=true par confirm ke baad naye profiles apps.json mein save hote hain.")
    risk_level = Risk.SAFE
    args_schema = {
        "save": arg("bool", "Naye proposals apps.json mein save karo (confirm)", default=False),
        "max_items": arg("int", "Max proposals", default=150),
    }

    def risk_for(self, args):
        return Risk.DANGEROUS if args.get("save") else Risk.SAFE

    def run(self, save=False, max_items=150):
        limit = max(1, min(int(max_items or 150), app_scan.MAX_SCAN))
        props = app_scan.scan_all(max_items=limit)
        if not props:
            return Result.failure("Kuch app proposals nahi mile (Start Menu khali?).", proposals=0)
        sens = sum(1 for c in props if c.get("sensitive"))
        new = sum(1 for c in props if not c.get("known"))
        if save:
            added, skipped = app_scan.save_proposals(props)
            head = (f"{len(added)} naye app profiles save hue, {len(skipped)} skip "
                    f"(pehle se the) — sensitive: {sens}")
            data = {"added": added, "skipped": skipped, "saved": True}
        else:
            head = (f"{len(props)} proposals ({new} naye, {sens} likely-sensitive) — kuch save nahi hua. "
                    "Save karne ke liye: 'apps scan karo' → confirm, ya apps_scan save=true.")
            added, data = [], {"saved": False}
        shown = props[:40]
        lines = [app_scan.format_proposal(c) for c in shown]
        if len(props) > len(shown):
            lines.append(f"... aur {len(props) - len(shown)} (total {len(props)})")
        return Result.success(head + "\n" + "\n".join(lines), proposals=len(props), sensitive=sens,
                              new=new, **data)


@register
class AppProfileAdd(Tool):
    name = "app_profile_add"
    description = "App profile add karo: id, exe ya launch (baqi aliases/process/title auto)."
    risk_level = Risk.MEDIUM
    args_schema = {
        "id": arg("str", "App id (a-z, 0-9, - _ .), jaise vscode", required=True),
        "name": arg("str", "Display naam", default=""),
        "exe": arg("str", "Exe ka poora path", default=""),
        "launch": arg("str", "Launch command/Start Menu naam (exe na ho to)", default=""),
        "aliases": arg("list", "Aliases (comma ya list)", default=None),
        "process": arg("list", "Process names, jaise Code.exe", default=None),
        "titles": arg("list", "Window title patterns, jaise *Visual Studio Code*", default=None),
        "working_folder": arg("str", "Default working folder", default=""),
        "sensitive": arg("bool", "Sensitive app? (khali = auto detect)", default=None),
        "actions": arg("list", "Allowed actions (khali = sab)", default=None),
    }

    def run(self, id, name="", exe="", launch="", aliases=None, process=None, titles=None,
            working_folder="", sensitive=None, actions=None):
        store = AppStore()
        d = {"id": id, "name": name or id, "exe": exe, "launch": launch, "aliases": aliases,
             "process": process, "window_title_patterns": titles, "working_folder": working_folder,
             "sensitive": sensitive, "allowed_actions": actions, "source_hint": "manual"}
        try:
            prof = store.add({k: v for k, v in d.items() if v is not None})
        except ValueError as e:
            return Result.failure(f"App profile add nahi hua: {e}")
        tag = "SENSITIVE" if prof.sensitive else "normal"
        return Result.success(f"App profile add: {prof.id} ({prof.name}) [{tag}] — {store.path}",
                              app=prof.id, sensitive=prof.sensitive)


@register
class AppProfileRemove(Tool):
    name = "app_profile_remove"
    description = "App profile apps.json se hatao."
    risk_level = Risk.MEDIUM
    args_schema = {"id": arg("str", "App id", required=True)}
    rest_arg = "id"

    def run(self, id):
        try:
            ok = AppStore().remove(id)
        except ValueError as e:
            return Result.failure(str(e))
        if not ok:
            return Result.failure(f"App profile '{id}' nahi mili.")
        return Result.success(f"App profile hata diya: {id}", app=id)


@register
class AppOpen(Tool):
    name = "app_open"
    description = "App profile se app kholo (exe/launch + default_args + working_folder). Sensitive app refuse."
    risk_level = Risk.MEDIUM
    args_schema = {
        "app": arg("str", "App ka naam/alias/id, jaise vscode, chrome, notepad", required=True),
        "extra_args": arg("str", "Extra arguments (space se)", default=""),
    }
    rest_arg = "app"

    def run(self, app, extra_args=""):
        prof, bad = _resolve(app)
        if bad:
            return bad
        why = check_action(prof, "open")
        if why:
            return Result.failure(why, app=prof.id, refused=True)
        extra = [x for x in (extra_args or "").split() if x]
        res = launch_profile(prof, extra)
        if not res.get("ok"):
            return Result.failure(f"'{prof.name or prof.id}' khul nahi saki: {res.get('error')}",
                                  app=prof.id)
        return Result.success(f"Khol diya: {prof.name or prof.id} ({prof.id}) [{res.get('method')}]",
                              app=prof.id, method=res.get("method", ""))


@register
class AppFocus(Tool):
    name = "app_focus"
    description = "App profile ki khuli window saamne lao (process/title pattern se)."
    risk_level = Risk.MEDIUM
    args_schema = {"app": arg("str", "App ka naam/alias/id", required=True)}
    rest_arg = "app"

    def run(self, app):
        prof, bad = _resolve(app)
        if bad:
            return bad
        why = check_action(prof, "focus")
        if why:
            return Result.failure(why, app=prof.id, refused=True)
        wins = find_windows(prof, _wins())
        if not wins:
            return Result.failure(f"'{prof.name or prof.id}' ki koi window khuli nahi — "
                                  "pehle 'app_open' se kholo.", app=prof.id)
        win = wins[0]
        g = _win_guard(win)
        if g:
            return Result.failure(g, app=prof.id, refused=True)
        if win["hwnd"] == win32.foreground_window():
            return Result.success(f"Pehle se saamne hai: {win['title']}", window=win["title"], app=prof.id)
        if not win32.focus_window(win["hwnd"]):
            return Result.failure(f"'{win['title'][:40]}' saamne nahi aa saki (Windows ne roka).", app=prof.id)
        return Result.success(f"Saamne aa gayi: {win['title']}  ({win['process']})",
                              window=win["title"], app=prof.id)


@register
class AppClose(Tool):
    name = "app_close"
    description = "App profile ki window band karo (WM_CLOSE — unsaved kaam ho to app khud poochega)."
    risk_level = Risk.DANGEROUS
    args_schema = {"app": arg("str", "App ka naam/alias/id", required=True)}
    rest_arg = "app"

    def run(self, app):
        prof, bad = _resolve(app)
        if bad:
            return bad
        why = check_action(prof, "close")
        if why:
            return Result.failure(why, app=prof.id, refused=True)
        wins = find_windows(prof, _wins())
        if not wins:
            return Result.failure(f"'{prof.name or prof.id}' ki koi window khuli nahi.", app=prof.id)
        closed = []
        for w in wins[:5]:
            g = _win_guard(w)
            if g:
                return Result.failure(g, app=prof.id, refused=True)
            if win32.close_window(w["hwnd"]):
                closed.append(w["title"])
        if not closed:
            return Result.failure(f"'{prof.name or prof.id}' ko close nahi bhej saka.", app=prof.id)
        return Result.success(
            f"Close bhej diya: {', '.join(closed)} — agar unsaved kaam hai to app khud poochega (save?).",
            app=prof.id, windows=closed)


def _screen_tool(profile: AppProfile, action: str) -> tuple[dict | None, str]:
    why = check_action(profile, action)
    if why:
        return None, why
    if not IS_WIN:
        return None, "Yeh sirf Windows par chalta hai"
    return _focus_for(profile)


@register
class AppType(Tool):
    name = "app_type"
    description = "App profile ki window (foreground) mein text type karo — ScreenType reuse, sensitive refuse."
    risk_level = Risk.MEDIUM
    args_schema = {
        "app": arg("str", "App ka naam/alias/id", required=True),
        "text": arg("str", "Kya likhna hai", required=True),
    }

    def run(self, app, text):
        prof, bad = _resolve(app)
        if bad:
            return bad
        win, err = _screen_tool(prof, "type")
        if err:
            return Result.failure(err, app=prof.id, refused=("Sensitive" in err or "allowed nahi" in err))
        from tools.screen import ScreenType

        res = ScreenType().run(text=text, window="")
        if not res.ok:
            return res
        return Result.success(f"[{prof.id}] {res.output}", app=prof.id, **res.data)


@register
class AppClick(Tool):
    name = "app_click"
    description = "App profile ki window mein naam/text se click karo — ScreenClick reuse, sensitive refuse."
    risk_level = Risk.MEDIUM
    args_schema = {
        "app": arg("str", "App ka naam/alias/id", required=True),
        "name": arg("str", "Button/control ka naam", default=""),
        "text": arg("str", "Screen par dikhne wala text", default=""),
        "exact": arg("bool", "Exact match", default=False),
    }

    def run(self, app, name="", text="", exact=False):
        if not (name or "").strip() and not (text or "").strip():
            return Result.failure("name ya text do (kya click karna hai)")
        prof, bad = _resolve(app)
        if bad:
            return bad
        win, err = _screen_tool(prof, "click")
        if err:
            return Result.failure(err, app=prof.id, refused=("Sensitive" in err or "allowed nahi" in err))
        from tools.screen import ScreenClick

        res = ScreenClick().run(name=name, text=text, window="", exact=exact)
        if not res.ok:
            return res
        return Result.success(f"[{prof.id}] {res.output}", app=prof.id, **res.data)


__all__ = ["AppsList", "AppsScan", "AppProfileAdd", "AppProfileRemove", "AppOpen", "AppFocus",
           "AppClose", "AppType", "AppClick", "ACTIONS"]
