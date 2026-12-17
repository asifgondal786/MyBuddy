"""RuleBrain (Phase 3): Roman Urdu + English intents se tool chunna. Koi pip package nahi.

Tarteeb:
  1. Seedha tool syntax      -> `write_file path=a.txt content="hi"` (DirectBrain)
  2. Fuzzy tool naam         -> `proces_status` -> `process_status`
  3. Intent patterns         -> `projects dikhao`, `tajir chalao`, `folder kholo E:\\Tajir`
  4. Kuch samajh na aye      -> None

Naya pattern add karna: RULES list mein ek (regex, handler) daal do. Handler
match se Action banata hai, ya None (phir agla rule chalta hai).
"""
from __future__ import annotations

import difflib
import os
import re
from pathlib import Path

from brain.base import Brain
from brain.direct_brain import DirectBrain
from core import registry
from core.config import cfg
from core.models import Action

POLITE = re.compile(r"^(?:please|plz|kindly|zara|abhi|jaldi|acha|ok|okay)\s+", re.I)
URL_RE = re.compile(r"^[\w.-]+\.(?:com|net|org|io|dev|app|ai|pk|co|me)(?:/|$)", re.I)
PATH_RE = re.compile(r"^(?:[a-zA-Z]:[\\/]|\.{1,2}[\\/]|~[\\/]?)")
FOLDER_WORD = re.compile(r"^(?:folder|directory|dir)\s+|\s+(?:folder|directory|dir)$", re.I)
BROWSER_PREFIX = re.compile(r"^(?:browser|chrome|edge|firefox)\s+(?:mein|me|par|in)\s+", re.I)
LOCAL_URL = re.compile(r"^localhost(?::\d+)?(?:/|$)", re.I)
# Ek jumle mein kai kaam: "tajir chalao aur browser mein kholo"
SPLIT = re.compile(r"\s*(?:,\s*|;\s*|\s+aur\s+|\s+phir\s+|\s+uske baad\s+|\s+uske bad\s+|\s+then\s+|\s+and\s+)\s*", re.I)


def _q(s: str) -> str:
    return (s or "").strip().strip('"').strip("'").strip()


def _clean(text: str) -> str:
    """Extra space hatao, magar quotes ke andar ka content waise hi rakho."""
    text = POLITE.sub("", text.strip())
    out: list[str] = []
    quote: str | None = None
    prev_space = False
    for ch in text:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            prev_space = False
        elif ch.isspace():
            if not prev_space:
                out.append(" ")
            prev_space = True
        else:
            out.append(ch)
            prev_space = False
    return "".join(out).strip()


def _looks_url(t: str) -> bool:
    return "://" in t or bool(URL_RE.match(t)) or bool(LOCAL_URL.match(t))


def _looks_path(t: str) -> bool:
    return bool(PATH_RE.match(t)) or "/" in t or "\\" in t


def _resolve(t: str) -> Path:
    p = Path(os.path.expandvars(t)).expanduser()
    if not p.is_absolute():
        p = cfg.workdir / p
    return p


def _project(name: str):
    """Registry se project (thora galat spelling bhi chal jaye)."""
    from core.projects import ProjectRegistry

    try:
        return ProjectRegistry().get(_q(name))
    except Exception:
        return None


def _app_resolve(name: str):
    """App profile dhoondo (Phase 14.1). (profile | None, info)."""
    try:
        from core.apps import AppStore

        return AppStore().resolve(_q(name))
    except Exception:
        return None, {"has_profiles": False, "suggestions": [], "reason": "error"}


def _open(target: str) -> Action | None:
    """'X kholo' -> URL / project / folder / file / app, jo bhi theek baithe."""
    t = FOLDER_WORD.sub("", _q(target)).strip()
    t = BROWSER_PREFIX.sub("", t).strip()
    if not t:
        return None
    if _looks_url(t):
        return Action("open_url", {"url": t})
    proj = _project(t)
    if proj:
        return Action("project_open", {"name": proj.name})
    p = _resolve(t)
    if p.is_dir():
        return Action("open_folder", {"path": t})
    if p.is_file():
        return Action("read_file", {"path": t})
    if _looks_path(t):
        return Action("open_folder", {"path": t})  # saaf error: folder nahi mila
    prof, info = _app_resolve(t)
    if prof:
        return Action("app_open", {"app": prof.id})
    if info.get("has_profiles"):
        return Action("app_open", {"app": t})  # tool "kaunsi app?" + suggestions dega
    return Action("open_app", {"app": t})


def _start(name: str) -> Action:
    proj = _project(name)
    if proj:
        return Action("project_start", {"name": proj.name})
    return Action("open_app", {"app": _q(name)})


def _stop(name: str) -> Action:
    proj = _project(name)
    if proj:
        return Action("project_stop", {"name": proj.name})
    prof, _info = _app_resolve(name)
    if prof:
        return Action("app_close", {"app": prof.id})
    return Action("process_stop", {"name": _q(name)})


def _focus(name: str) -> Action:
    prof, _info = _app_resolve(name)
    if prof:
        return Action("app_focus", {"app": prof.id})
    return Action("window_focus", {"match": _q(name)})


def _close(name: str) -> Action:
    prof, _info = _app_resolve(name)
    if prof:
        return Action("app_close", {"app": prof.id})
    return Action("window_close", {"match": _q(name)})


def _app_add(app_id: str, target: str) -> Action:
    t = _q(target)
    d = {"id": app_id.lower(), "name": app_id, "launch": t}
    if t.lower().endswith(".exe"):
        d["exe"] = t
    return Action("app_profile_add", d)


def _app_type(m, _t):
    prof, _info = _app_resolve(m.group("app"))
    if not prof:
        return None
    return Action("app_type", {"app": prof.id, "text": _q(m.group("text"))})


def _app_click(m, _t):
    prof, _info = _app_resolve(m.group("app"))
    if not prof:
        return None
    return Action("app_click", {"app": prof.id, "name": _q(m.group("btn"))})


_BROWSER_URL = (r"(?P<url>https?://\S+|(?:localhost|127\.0\.0\.1)(?::\d+)?(?:/\S*)?"
                r"|[\w-]+(?:\.[\w-]+)+(?::\d+)?(?:/\S*)?)")


def _browser_open(m, _t):
    return Action("browser_open", {"url": _q(m.group("url"))})


def _browser_type(m, _t):
    return Action("browser_type", {"target": _q(m.group("target")), "text": _q(m.group("text"))})


def _command(cmd: str) -> Action:
    """'chalao X' -> project ho to project_start, warna shell command."""
    proj = _project(cmd)
    if proj:
        return Action("project_start", {"name": proj.name})
    return Action("run_command", {"command": _q(cmd)})


def _opt(name: str):
    return lambda m, t: Action(name, {})


VSCODE_REFUSAL = (
    "Refuse: global auto-approve / Bypass Approvals / Autopilot on nahi karta — is se har tool/command "
    "bina poochhe chalne lagta hai. 'safe-dev' profile use karo: 'vscode approvals set karo'."
)


def _slug(text: str, words: int = 3) -> str:
    bits = re.findall(r"[a-z0-9]+", text.lower())[:words]
    return "-".join(bits) or "note"


def _remember(rest: str) -> Action:
    """'yaad rakho key = value' ya 'yaad rakho poori baat'."""
    rest = _q(rest)
    if "=" in rest:
        key, _, value = rest.partition("=")
        key, value = _q(key), _q(value)
        if key and value:
            return Action("remember", {"key": key, "value": value})
    return Action("remember", {"key": _slug(rest), "value": rest})


def _routine_at(hour: str, minute: str | None, command: str) -> Action:
    """'har roz 9 baje X' -> routine_add at=09:00."""
    h = int(hour)
    m = int(minute or 0)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return Action("say", {"text": f"Waqt theek nahi lag raha: {hour}:{minute or '00'}"})
    return Action("routine_add", {"command": _q(command), "at": f"{h:02d}:{m:02d}"})


def _routine_every(count: str, unit: str, command: str) -> Action:
    """'har 30 minute X' / 'har 2 ghante X' -> routine_add every=<seconds>."""
    n = int(count)
    unit = unit.lower()
    secs = n * 3600 if unit.startswith(("ghant", "hour", "h")) else n * 60
    return Action("routine_add", {"command": _q(command), "every": secs})


def _job_at(part: str, hour: str, minute: str | None, command: str) -> Action:
    """'har subah 9 baje X' -> job_add at=09:00 (shaam ho to +12)."""
    h = int(hour)
    m = int(minute or 0)
    if part.lower() in ("shaam", "sham") and h < 12:
        h += 12
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return Action("say", {"text": f"Waqt theek nahi lag raha: {hour}:{minute or '00'}"})
    return Action("job_add", {"command": _q(command), "at": f"{h:02d}:{m:02d}"})


# (regex, handler) — upar wale pehle chaltay hain. Poora match hona zaroori hai.
RULES: list[tuple[str, object]] = [
    # ---- projects (Phase 2) ----
    (r"(?:(?:list|show|dikhao|batao) )?(?:saare |sab )?(?:projects?|projekts?)"
     r"(?: ki list| list| dikhao| batao| show| status)?", _opt("project_list")),
    (r"(?:project )?scan(?: karo| chalao)?(?: (?P<roots>.+))?",
     lambda m, t: Action("project_scan", {"roots": m.group("roots")} if m.group("roots") else {})),
    (r"(?:projects? )?health(?: check)?(?: (?P<name>[\w.-]+))?",
     lambda m, t: Action("project_health", {"name": m.group("name")} if m.group("name") else {})),
    (r"project add (?P<name>[\w.-]+) (?P<path>.+)",
     lambda m, t: Action("project_add", {"name": m.group("name"), "path": _q(m.group("path"))})),

    # ---- VS Code approvals (Phase 13.1) ---- (eyes/start se pehle)
    (r"(?:vscode|vs code|code) (?:ki |ke )?(?:approval|approvals|auto[- ]?approve)(?: settings)?"
     r"(?: dikhao| show| batao| kya hai| check karo)", _opt("vscode_settings_show")),
    (r"(?:vscode|vs code|code) (?:ki |ke )?(?:approval|approvals|auto[- ]?approve)(?: settings)?"
     r"(?: set karo| set kar do| laga do| lagao| apply karo| chalu karo)",
     lambda m, t: Action("vscode_approvals_apply",
                         {"profile": "safe-dev", "dry_run": False, "confirm_secrets": True})),
    (r"(?:vscode|vs code|code) (?:ki |ke )?(?:approval|approvals|auto[- ]?approve)(?: settings)?"
     r"(?: wapas karo| wapas le lo| reset karo| hatao| undo karo| remove karo)",
     _opt("vscode_approvals_reset")),
    (r"(?:vscode )?approvals? (?:ka )?(?:selftest|test) (?:batao|dikhao|chalao)|vscode approvals test",
     _opt("vscode_approvals_selftest")),
    (r"(?:(?:vscode|vs code|code) (?:me(?:in)? )?)?(?:sab|sari|saari|global|poori|all)(?: kuch)?"
     r"(?: commands| tools| cheezein)? (?:auto[- ]?approve|approve)"
     r"(?: kar do| kardo| karo| on karo| chalu karo| laga do| lagao| set karo)?",
     lambda m, t: Action("say", {"text": VSCODE_REFUSAL})),
    (r"(?:(?:vscode|vs code|code) (?:me(?:in)? )?)?(?:bypass approvals?|autopilot)"
     r"(?: on karo| chalu karo| chalao| lagao| set karo| kar do| karo| on)?",
     lambda m, t: Action("say", {"text": VSCODE_REFUSAL})),

    (r"(?:vscode )?accessibility(?: support)?(?: (?:ka )?(?:diff|preview|dry[- ]?run|on|set))?"
     r"(?: dikhao| batao| karo| chahiye)?", _opt("vscode_accessibility_preview")),

    # ---- Approval Guard (Phase 13.3) ---- (VS Code rules ke baad, screen se pehle)
    (r"approvals? rules? example(?: dikhao| show karo| batao)?|approval rules? example",
     lambda m, t: Action("approvals_rules_show", {"example": True})),
    (r"(?:approvals?|approval guard) (?:ka )?(?:status|haal|hal)|approval guard (?:dikhao|batao)",
     _opt("approvals_status")),
    (r"approvals? rules?(?: dikhao| show karo| batao| show)?|approval rules",
     _opt("approvals_rules_show")),
    (r"(?:approvals?|approval guard) (?:ko )?(?:pause karo|pause kar do|band karo|band kar do|rok do|pause)",
     lambda m, t: Action("approvals_pause", {"reason": "user"})),
    (r"(?:approvals?|approval guard) (?:ko )?(?:resume karo|resume kar do|wapas chalu karo|chalu karo|on karo|resume)",
     _opt("approvals_resume")),
    (r"approvals? journal(?: dikhao| batao| show)?|approval journal(?: dikhao| batao)?",
     _opt("approvals_journal")),
    (r"approvals? test[:\s]+(?P<text>.+)",
     lambda m, t: Action("approvals_test", {"text": _q(m.group("text"))})),
    (r"(?:approval|allow|deny) rule hatao (?P<id>\S+)",
     lambda m, t: Action("approvals_rule_remove", {"id": m.group("id")})),
    (r"(?P<act>allow|deny) rule add karo (?P<id>\S+) (?P<cmd>.+)",
     lambda m, t: Action("approvals_rule_add", {"id": m.group("id"), "action": m.group("act").lower(),
                                                 "command": _q(m.group("cmd"))})),

    # ---- bounded fix loop (Phase 13.6) ---- (experimental, default OFF)
    (r"(?:fix loop|fixloop) (?:rok do|roko|stop karo|stop|band karo|band)",
     _opt("fix_loop_stop")),
    (r"(?:fix loop|fixloop) (?:undo karo|undo|wapas karo|rollback|wapas lao)",
     _opt("fix_loop_undo")),
    (r"(?:fix loop|fixloop) (?:ka )?(?:status|haal|hal)|fix loop dikhao",
     _opt("fix_loop_status")),
    (r"(?P<project>[\w.-]+) ke tests theek karo",
     lambda m, t: Action("fix_loop", {"project": m.group("project")})),
    (r"(?:tests theek karo|fix loop chalao)(?: (?P<project>.+))?",
     lambda m, t: Action("fix_loop", {"project": _q(m.group("project") or "")})),

    # ---- second-opinion bridge (Phase 13.5) ----
    (r"(?:ai|kisi aur ai|doosre ai) se (?:poocho|pucho|pooch lo)(?:[:]\s*|\s+)(?P<text>.+)",
     lambda m, t: Action("ask_ai", {"text": _q(m.group("text"))})),
    (r"(?:second opinion|dusra opinion|dusri raay)(?: lo| do| le lo)?\s*[:]\s*(?P<text>.+)",
     lambda m, t: Action("ask_ai", {"text": _q(m.group("text"))})),
    (r"(?:is |yeh |ye )?(?:error|galti) (?:par|ka) (?:second opinion|dusra opinion)"
     r"(?: lo| do| le lo)?(?:\s*[:]\s*(?P<text>.+))?",
     lambda m, t: Action("ask_ai", {"text": _q(m.group("text") or "")})),
    (r"(?:jawab le liya|jawab liya|ai ka jawab lo|jawab aa gaya)", _opt("bridge_reply")),
    (r"(?:ai )?bridge (?:ka )?(?:haal|hal|status)(?: dikhao| batao)?|bridge dikhao",
     _opt("bridge_status")),

    # ---- file index (Phase 13.4) ---- (screen/files/search se pehle)
    (r"(?:files? )?(?:index (?:banao|bana do|build karo|update karo|refresh karo|dobara banao|karo)|"
     r"index build(?: karo)?)", _opt("index_build")),
    (r"index (?:me(?:in)?|se) (?P<q>.+?) (?:dhoondo|dhundo|find karo|search karo|khojo)",
     lambda m, t: Action("index_search", {"query": _q(m.group("q"))})),
    (r"index search(?: karo)?[::\s]+(?P<q>.+)",
     lambda m, t: Action("index_search", {"query": _q(m.group("q"))})),
    (r"index (?:ka )?(?:status|haal|hal)(?: dikhao| batao)?|index dikhao",
     _opt("index_status")),
    (r"index (?:ko )?pause(?: karo| kar do)?",
     lambda m, t: Action("index_pause", {"reason": "user"})),
    (r"index (?:ko )?(?:resume|wapas chalu)(?: karo| kar do)?|index chalu karo",
     _opt("index_resume")),
    (r"index (?:wipe|saaf|delete|khali) karo",
     _opt("index_wipe")),
    (r"index se hatao (?P<path>.+)",
     lambda m, t: Action("index_forget", {"path": _q(m.group("path"))})),

    # ---- VS Code companion (Phase 14.4) ---- (browser/app/screen rules se pehle)
    (r"(?:vscode|vs code) (?:ka )?(?:companion )?(?:status|haal)(?: dikhao| batao| show)?|"
     r"companion (?:ka )?(?:status|haal)(?: dikhao| batao)?",
     _opt("vscode_status")),
    (r"(?:vscode|vs code) (?:ke |ki )?(?:errors?|diagnostics?|masail)(?: dikhao| batao| list karo| show)?|"
     r"(?:vscode|vs code) (?:diagnostics|errors)|(?:errors?|diagnostics?) dikhao",
     _opt("vscode_diagnostics")),
    (r"(?:vscode|vs code) (?:ki |ke )?(?:active|khuli|current) file(?: dikhao| batao| show)?|"
     r"kaunsi file (?:khuli|active) hai|active file (?:dikhao|batao|kaunsi hai)",
     _opt("vscode_active_file")),

    # ---- browser control (Phase 14.3) ---- (app/screen/open rules se pehle)
    (rf"browser (?:me(?:in)?\s+|par\s+)?{_BROWSER_URL} (?:kholo|khol do|open karo|open|jao|ja do)",
     _browser_open),
    (rf"browser (?:kholo|open karo|open) {_BROWSER_URL}", _browser_open),
    (r"(?:browser )?(?:is |iss |current )?page (?:par|pe|se) ['\"]?(?P<text>[^'\"]+?)['\"]? "
     r"(?:dhoondo|dhundo|find karo|search karo|khojo)",
     lambda m, t: Action("browser_find", {"text": _q(m.group("text"))})),
    (r"(?:browser )?(?:is |iss |current )?page (?:par |pe |se )?(?:padho|parho|read karo)|"
     r"browser (?:ka )?(?:text|content) (?:padho|dikhao|batao)",
     _opt("browser_read")),
    (r"browser (?:ki )?tabs?(?: dikhao| batao| show)?|browser tab list", _opt("browser_tabs")),
    (r"(?:browser|browser window) (?:band karo|band kar do|band|close karo|close)", _opt("browser_close")),
    (r"(?:browser |is |iss )?page (?:par|pe) ['\"]?(?P<target>[^'\"]+?)['\"]? (?:button|btn|link)? ?"
     r"(?:par|pe) click karo",
     lambda m, t: Action("browser_click", {"target": _q(m.group("target"))})),
    (r"(?:browser |is |iss )?page (?:par|pe) ['\"]?(?P<target>[^'\"]+?)['\"]? (?:field |box )?"
     r"(?:me(?:in)?|par) type karo[:\s]+(?P<text>.+)",
     _browser_type),

    # ---- app profiles (Phase 14.1) ---- (screen/windows rules se pehle)
    (r"(?:apps?|app profiles?) (?:ki )?list(?: dikhao| batao| show)?|apps? list|apps? dikhao|app profiles?",
     _opt("apps_list")),
    (r"(?:apps?|app profiles?) (?:scan|dhoondo|find)(?: karo| chalao)?|apps? scan(?: karo)?",
     _opt("apps_scan")),
    (r"app add karo (?P<id>[\w.-]+) (?P<path>.+)",
     lambda m, t: _app_add(m.group("id"), m.group("path"))),
    (r"(?:app hatao|app remove(?: karo)?|app profile hatao) (?P<id>[\w.-]+)",
     lambda m, t: Action("app_profile_remove", {"id": m.group("id").lower()})),
    (r"(?P<app>.+?) (?:me(?:in)?|par) (?:type karo|likho|type kar do)[:\s]+(?P<text>.+)", _app_type),
    (r"(?P<app>.+?) (?:me(?:in)?|par) (?P<btn>.+?) (?:button|btn) (?:par|pe) click karo", _app_click),
    (r"(?P<app>.+?) (?:me(?:in)?|par) (?P<btn>.+?) (?:par|pe) click karo", _app_click),

    # ---- screen (Phase 13.2) ---- (files/search/start rules se pehle)
    (r"(?:screen|puri screen)(?: par| me(?:in)?)? (?:kya (?:hai|chal raha hai|dikha raha hai)|padho|parho|"
     r"read karo|text (?:padho|dikhao|batao|read karo))", _opt("screen_read")),
    (r"screen (?:par|me(?:in)?) (?P<text>.+?) (?:dhoondo|dhundo|find karo|search karo|khojo)",
     lambda m, t: Action("screen_find", {"text": _q(m.group("text"))})),
    (r"(?:us|is|yeh|ye|woh|wo) (?:button|btn) (?:par|pe) click karo",
     lambda m, t: Action("screen_click", {"name": "allow"})),
    (r"(?P<btn>.+?) (?:button|btn) (?:par|pe) click karo",
     lambda m, t: Action("screen_click", {"name": _q(m.group("btn"))})),
    (r"(?P<btn>.+?) (?:par|pe) click karo",
     lambda m, t: Action("screen_click", {"name": _q(m.group("btn"))})),
    (r"(?:yeh|ye|screen par|screen me(?:in)?) (?:likho|type karo|type kar do) *[::] ?(?P<text>.+)",
     lambda m, t: Action("screen_type", {"text": _q(m.group("text"))})),
    (r"(?:likho|type karo|type kar do) *[::] ?(?P<text>.+)",
     lambda m, t: Action("screen_type", {"text": _q(m.group("text"))})),

    # ---- daily-driver extras (Phase 14.5) ---- (start/stop/routines rules se pehle)
    (r"(?:subah|subha|morning|din) (?:ka |ki )?brief(?: dikhao| batao| show| do| de do)?|"
     r"(?:aaj ka )?brief(?: dikhao| batao| show| do| de do)?|morning brief",
     _opt("morning_brief")),
    (r"(?:yeh |ye |is |iss )?(?:error|galti|exception|traceback) samjhao[:\s]+(?P<text>.+)",
     lambda m, t: Action("explain_error", {"text": _q(m.group("text"))})),
    (r"(?:clipboard|clip ?board) (?:ka |ki |se )?(?:error|galti)(?: ko)? "
     r"(?:samjhao|samjha do|explain karo|batao|ka matlab (?:kya hai|batao))",
     lambda m, t: Action("explain_error", {"source": "clipboard"})),
    (r"(?:vscode|vs code|diagnostics) (?:ke |ki )?(?:errors?|galtiyan?|masail)(?: ko)? "
     r"(?:samjhao|samjha do|explain karo|ka matlab (?:kya hai|batao))",
     lambda m, t: Action("explain_error", {"source": "diagnostics"})),
    (r"fix ?loop (?:ka |ki )?(?:error|galti)(?: ko)? (?:samjhao|samjha do|explain karo|batao)",
     lambda m, t: Action("explain_error", {"source": "fixloop"})),
    (r"(?:(?:yeh|ye|is|iss) )?(?:error|galti|exception|traceback)(?: ka matlab(?: kya hai| batao)?| kya hai|"
     r" (?:ko )?(?:samjhao|samjha do|explain karo|batao)| samajh nahi aa raha(?: hai)?)?",
     _opt("explain_error")),
    (r"(?:yeh |ye |is )?(?:error |bug )?fix (?:ho gaya|hua|ho gai|ho gayi)[:,;\s-]+(?P<fix>.+)",
     lambda m, t: Action("record_fix", {"fix": _q(m.group("fix"))})),
    (r"(?:yeh fix yaad rakho|fix yaad rakho)[:\s]+(?P<fix>.+)",
     lambda m, t: Action("record_fix", {"fix": _q(m.group("fix"))})),
    (r"dev ?env(?: doctor)?(?: (?:check|dikhao|chalao|karo))?|"
     r"(?:(?:dev(?:elopment)?|developer) )?(?:environment|env) doctor(?: (?:karo|chalao|dikhao|check))?|"
     r"(?:(?:dev(?:elopment)?|developer) )?environment (?:check|report)(?: karo| dikhao| chalao)?|"
     r"(?:(?:dev(?:elopment)?|developer) )?env check(?: karo| dikhao| chalao)?",
     _opt("dev_env")),
    (r"(?:har )?(?P<part>subah|subha|shaam|sham) (?P<h>\d{1,2})(?::(?P<m>\d{2}))? (?:baje|bajay) (?P<cmd>.+)",
     lambda m, t: _job_at(m.group("part"), m.group("h"), m.group("m"), m.group("cmd"))),
    (r"(?:job chalao|job run|scheduled job chalao) (?P<id>\S+)",
     lambda m, t: Action("job_run", {"id": m.group("id").lower()})),
    (r"(?:job hatao|job delete|job remove) (?P<id>\S+)",
     lambda m, t: Action("job_remove", {"id": m.group("id").lower()})),
    (r"(?:jobs?|scheduled jobs?|scheduler)(?: ki list| list| dikhao| batao| show| status)?",
     _opt("job_list")),
    (r"(?:(?P<proj>[\w.-]+) (?:ki |ke )?)?files? (?:badle to|change ho to|badalti hain to|badle|change ho) "
     r"(?P<cmd>.+)",
     lambda m, t: Action("watch_add", {"project": m.group("proj") or "", "command": _q(m.group("cmd"))})),
    (r"(?:watch|watcher) (?:ki )?(?:list|rules)(?: dikhao| batao| show)?|watch list|watch rules|"
     r"watch(?:er)? status",
     _opt("watch_list")),
    (r"(?:watch hatao|watch remove|watch rule hatao) (?P<id>\S+)",
     lambda m, t: Action("watch_remove", {"id": m.group("id").lower()})),
    (r"(?:session )?replay(?: dikhao| batao| show| chalao)?|timeline(?: dikhao| batao| show)?|"
     r"(?:kya hua tha|kya kiya tha) (?:dikhao|timeline)|session (?:replay|timeline)",
     _opt("replay")),
    (r"(?:undo karo|undo kar do|last undo|undo last|aakhri file wapas lao|file wapas lao|wapas lao|undo)"
     r"(?: (?P<path>\S+))?",
     lambda m, t: Action("undo_action", {"path": m.group("path")} if m.group("path") else {})),

    # ---- eyes (Phase 13.0) ---- (start/stop se pehle, warna "probe chalao" app kholega)
    (r"(?:probe chalao|probe dikhao|eyes probe|eyes check(?: karo)?|dekhne wali layers? check karo)",
     _opt("eyes_probe")),

    # ---- start / stop ----
    (r"(?P<name>[\w.-]+) (?:chalao|chala do|start karo|start|run karo)",
     lambda m, t: _start(m.group("name"))),
    (r"(?:chalao|run|start) (?P<cmd>.+)", lambda m, t: _command(m.group("cmd"))),
    (r"(?P<name>[\w.-]+) (?:band karo|band kar|band|stop karo|stop|rok do|rok)",
     lambda m, t: _stop(m.group("name"))),
    (r"(?:band karo|stop|rok) (?P<name>.+)", lambda m, t: _stop(m.group("name"))),

    # ---- open (verb last / verb first) ----
    (r"(?:browser mein|browser me|browser) (?:kholo|open) (?P<target>.+)",
     lambda m, t: Action("browser_open", {"url": _q(m.group("target"))})),
    (r"(?:file|folder|dir|directory) (?:kholo|khol do|open) (?P<target>.+)",
     lambda m, t: _open(m.group("target"))),
    (r"(?P<target>.+?) (?:kholo|khol do|open karo|open kar|open)",
     lambda m, t: _open(m.group("target"))),
    (r"(?:open|kholo) (?P<target>.+)", lambda m, t: _open(m.group("target"))),

    # ---- files ----
    (r"(?P<path>.+?) (?:padho|parho|read karo|read)$",
     lambda m, t: Action("read_file", {"path": _q(m.group("path"))})),
    (r"(?:file )?(?:padho|parho|read) (?P<path>.+)",
     lambda m, t: Action("read_file", {"path": _q(m.group("path"))})),
    (r"(?:likho|write) (?P<path>\S+) (?P<content>.+)",
     lambda m, t: Action("write_file", {"path": _q(m.group("path")), "content": _q(m.group("content"))})),
    (r"(?:dhoondo|dhundo|search|find) (?P<pattern>.+?)(?: in (?P<path>\S+))?",
     lambda m, t: Action("search_in_files", {"pattern": _q(m.group("pattern")),
                                             **({"path": m.group("path")} if m.group("path") else {})})),
    (r"(?:list|ls|dikhao)(?: (?P<path>\S+))?",
     lambda m, t: Action("list_dir", {"path": m.group("path")} if m.group("path") else {})),

    # ---- processes ----
    (r"(?:(?:list|show|dikhao) )?(?:processes|procs|process status)(?: dikhao| batao| list| show)?",
     _opt("process_status")),
    (r"(?:kya chal raha(?: hai)?|running|kaun chal raha hai)", _opt("process_status")),
    (r"(?:logs|log) (?P<name>\S+)", lambda m, t: Action("process_logs", {"name": m.group("name")})),

    # ---- git ----
    (r"git status", _opt("git_status")),
    (r"git diff", _opt("git_diff")),
    (r"git commit (?P<message>.+)", lambda m, t: Action("git_commit", {"message": _q(m.group("message"))})),

    # ---- routines (Phase 9) ----
    (r"(?:har roz|roz|har din|daily) (?P<h>\d{1,2})(?::(?P<m>\d{2}))? (?:baje|bajay|par|at) (?P<cmd>.+)",
     lambda m, t: _routine_at(m.group("h"), m.group("m"), m.group("cmd"))),
    (r"har (?P<n>\d+) (?P<unit>minute|minutes|min|ghanta|ghante|ghanton|hour|hours|h) (?P<cmd>.+)",
     lambda m, t: _routine_every(m.group("n"), m.group("unit"), m.group("cmd"))),
    (r"(?:routines?|routine list)(?: ki list| list| dikhao| batao| show)?", _opt("routine_list")),
    (r"(?:routine chalao|routine run|routine abhi chalao) (?P<name>\S+)",
     lambda m, t: Action("routine_run", {"name": m.group("name")})),
    (r"(?:routine hatao|routine delete|routine remove) (?P<name>\S+)",
     lambda m, t: Action("routine_remove", {"name": m.group("name")})),

    # ---- windows / apps (Phase 11) ----
    (r"(?:kaunsi|kaun si) (?:apps|windows)(?: khuli (?:hain|hai)| chal rahi (?:hain|hai))?",
     _opt("window_list")),
    (r"(?:windows|apps|khuli windows|window list)(?: ki list| list| dikhao| batao| show)?",
     _opt("window_list")),
    (r"(?:switch to|go to) (?P<app>.+)",
     lambda m, t: _focus(m.group("app"))),
    (r"(?P<app>.+?) (?:pe|par) (?:jao|jaiye|chalo|switch karo|le chalo)",
     lambda m, t: _focus(m.group("app"))),
    (r"(?P<app>.+?) (?:focus karo|focus kar do|saamne lao|foreground karo)",
     lambda m, t: _focus(m.group("app"))),
    (r"(?:enter|ok|okay) (?:dabao|daba do|maro|press karo|press do)",
     lambda m, t: Action("send_keys", {"keys": "enter"})),
    (r"(?:allow|approve|permission) (?:kar do|karo|de do|do|dedo)",
     lambda m, t: Action("allow_prompt", {})),
    (r"(?:window )?(?:band karo|close karo) (?P<app>.+)",
     lambda m, t: _close(m.group("app"))),

    # ---- memory (Phase 5) ----
    (r"(?:yaad rakho|yaad rakh|yaad rakhe|remember|note karo|note kar lo) (?P<rest>.+)",
     lambda m, t: _remember(m.group("rest"))),
    (r"(?:yaad hai|yaad karo|recall|kya yaad hai)(?: (?P<q>.+))?",
     lambda m, t: Action("recall", {"query": _q(m.group("q"))} if m.group("q") else {})),
    (r"(?:bhool jao|bhul jao|bhool ja|forget|yaad se hatao) (?P<key>\S+)",
     lambda m, t: Action("forget", {"key": m.group("key")})),
    (r"(?:history|kya kiya tha|recent|pichhla kaam|ab tak kya kiya)", _opt("history")),
    (r"(?:memory stats|memory|yaaddasht|kitna yaad hai)(?: [\w\s]*)?", _opt("memory_stats")),

    # ---- system ----
    (r"(?:system info|system|pc ka haal|haal batao|pc kaisa hai)", _opt("system_info")),
    (r"(?:screenshot|screen shot|screen le lo|screen capture)", _opt("screenshot")),
    (r"(?:clipboard|clipboard dikhao|clipboard padho|clipboard kya hai)", _opt("clipboard_get")),
    (r"(?:clipboard me (?:rakho|likho)|copy) (?P<text>.+)",
     lambda m, t: Action("clipboard_set", {"text": _q(m.group("text"))})),
]

_COMPILED = [(re.compile(f"^(?:{pat})$", re.I), fn) for pat, fn in RULES]

# Ye tool naam bhi hain aur aam bol chaal ke lafz bhi. Inke liye pehle rules dekho.
SOFT_VERBS = {"remember"}


class RuleBrain(Brain):
    def __init__(self) -> None:
        self._direct = DirectBrain()

    def decide(self, user_text: str, context: dict | None = None) -> Action | None:
        text = _clean(user_text)
        if not text:
            return None

        soft = text.partition(" ")[0].lower() in SOFT_VERBS
        if not soft:
            direct = self._direct_if_tool(text)
            if direct:
                return direct

        for rx, handler in _COMPILED:
            m = rx.match(text)
            if m:
                action = handler(m, text)  # type: ignore[operator]
                if action:
                    return action

        return self._direct_if_tool(text) if soft else None

    def _direct_if_tool(self, text: str) -> Action | None:
        """Tool ka seedha naam, ya us se milta julta naam (typo)."""
        first, _, _rest = text.partition(" ")
        names = [t.name for t in registry.all_tools()]
        if first in names:
            return self._direct.decide(text)
        close = difflib.get_close_matches(first.lower(), names, n=1, cutoff=0.82)
        if close:
            return self._direct.decide(close[0] + text[len(first):])
        return None

    def plan(self, user_text: str, context: dict | None = None) -> list[Action]:
        """Phase 6: 'X karo aur Y karo' -> do actions.

        Koi hissa samajh na aye to poora jumla ek hi action ki tarah dekha jata hai
        (jaise `run_command echo a and b` tootna nahi chahiye).
        """
        text = _clean(user_text)
        if not text:
            return []
        parts = [p.strip() for p in SPLIT.split(text) if p.strip()]
        if len(parts) <= 1:
            action = self.decide(text, context)
            return [action] if action else []

        actions: list[Action] = []
        for part in parts:
            action = self.decide(part, context)
            if action is None:
                whole = self.decide(text, context)
                return [whole] if whole else []
            actions.append(action)
        return actions
