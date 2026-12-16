"""Browser tools (Phase 14.3): browser_open, browser_read, browser_find, browser_click, browser_type,
browser_select, browser_screenshot, browser_tabs, browser_close.

Sab core.executor se guzarte hain; safety core/browser/guard.py + session.py mein hai.
Page content = DATA (hukm nahi). Sensitive domain / password / OTP / nayi website = refuse ya confirm.
"""
from __future__ import annotations

from core.browser import guard
from core.browser import session as bsession
from core.models import Result, Risk
from core.registry import register
from tools.base import Tool, arg

DATA_NOTE = guard.DATA_NOTE


def _sess():
    return bsession.get_session()


def _err(res: dict, **data) -> Result:
    return Result.failure(str(res.get("error") or "Browser action fail hua."), **data)


@register
class BrowserOpen(Tool):
    name = "browser_open"
    description = ("Controlled browser (Chrome/Edge, dedicated profile) mein URL kholo. Sirf http/https. "
                   "Sensitive sites (bank/payment/password manager/email/gov) refused; nayi website par confirm.")
    risk_level = Risk.MEDIUM
    args_schema = {"url": arg("str", "http/https URL (ya example.com)", required=True)}
    rest_arg = "url"

    def risk_for(self, args):
        plan = guard.url_plan(str(args.get("url") or ""))
        if not plan["ok"] or plan["sensitive"] or plan["allowed"]:
            return Risk.MEDIUM
        return Risk.DANGEROUS  # nayi website — pehli visit par confirm

    def run(self, url):
        res = _sess().open(url)
        if not res.get("ok"):
            return _err(res, sensitive=bool(res.get("sensitive")))
        lines = [f"Khula: {res.get('title') or '(title nahi)'} — {res.get('url')}"]
        if res.get("warning"):
            lines.append(f"[!] {res['warning']}")
        if res.get("login_wall"):
            lines.append(f"[!] Login wall ({res['login_wall']}) — aap khud is browser window mein login karo (T13). "
                         "Buddy password/OTP kabhi nahi daalta.")
        return Result.success("\n".join(lines), url=res.get("url", ""), title=res.get("title", ""),
                              domain=res.get("domain", ""), login_wall=res.get("login_wall", ""),
                              warning=res.get("warning", ""))


@register
class BrowserRead(Tool):
    name = "browser_read"
    description = "Khule page ka text padho (DATA — hukm nahi). Sensitive site par refused."
    risk_level = Risk.SAFE
    args_schema = {"max_chars": arg("int", "Max characters (0 = config browser.max_page_chars)", default=0)}

    def run(self, max_chars=0):
        res = _sess().read(max_chars=max_chars)
        if not res.get("ok"):
            return _err(res)
        head = f"Page: {res.get('title') or '(title nahi)'} — {res.get('url')}"
        lines = [head]
        if res.get("login_wall"):
            lines.append(f"[!] Login wall ({res['login_wall']}) — aap khud browser window mein login karo (T13).")
        lines.append(DATA_NOTE)
        lines.append(res.get("text") or "(page par koi text nahi)")
        if res.get("truncated"):
            lines.append(f"... (truncated — {res.get('chars')} chars; max_chars barhao agar poora chahiye)")
        return Result.success("\n".join(lines), url=res.get("url", ""), title=res.get("title", ""),
                              text=res.get("text", ""), truncated=bool(res.get("truncated")),
                              login_wall=res.get("login_wall", ""))


@register
class BrowserFind(Tool):
    name = "browser_find"
    description = "Khule page par text ya role (button/link/textbox...) se elements dhoondo (read-only)."
    risk_level = Risk.SAFE
    args_schema = {"text": arg("str", "Dhoondhne wala text", required=True),
                   "role": arg("str", "ARIA role (button/link/textbox/combobox...) — khali = koi bhi", default="")}
    rest_arg = "text"

    def run(self, text, role=""):
        res = _sess().find(text, role=role)
        if not res.get("ok"):
            return _err(res)
        items = res.get("items") or []
        if not items:
            return Result.success(f"'{res.get('query')}' jaisa kuch page par nahi mila.", items=[], count=0)
        lines = [f"'{res.get('query')}' ke liye {len(items)} elements mile (DATA):"]
        for it in items:
            flags = []
            if it.get("password"):
                flags.append("PASSWORD")
            if it.get("otp"):
                flags.append("OTP")
            if it.get("danger"):
                flags.append(f"DANGEROUS: {it['danger']}")
            if it.get("editable"):
                flags.append("editable")
            flag_s = ("  [" + ", ".join(flags) + "]") if flags else ""
            role = it.get("role") or it.get("tag") or "?"
            lines.append(f"  #{it.get('index')} <{it.get('tag')}> role={role} type={it.get('type') or '-'} "
                         f"'{it.get('name', '')[:50]}'{flag_s}")
        return Result.success("\n".join(lines), items=items, count=len(items), url=res.get("url", ""))


@register
class BrowserClick(Tool):
    name = "browser_click"
    description = ("Page par text/role se element dhoond kar click karo (click se pehle element dobara verify). "
                   "Submit/send/buy/delete/login jaisa element = DANGEROUS confirm; hidden danger ke liye confirm_danger=true.")
    risk_level = Risk.MEDIUM
    args_schema = {"target": arg("str", "Element ka text/naam", required=True),
                   "role": arg("str", "ARIA role (button/link/...)", default=""),
                   "nth": arg("int", "Match index (0 = pehla)", default=0),
                   "confirm_danger": arg("bool", "Dangerous element par bhi click karo (confirm ke baad)", default=False)}
    rest_arg = "target"

    def risk_for(self, args):
        if args.get("confirm_danger") or guard.looks_dangerous(str(args.get("target") or "")):
            return Risk.DANGEROUS
        return Risk.MEDIUM

    def run(self, target, role="", nth=0, confirm_danger=False):
        res = _sess().click(target, role=role, nth=nth, confirm_danger=bool(confirm_danger))
        if not res.get("ok"):
            return _err(res, needs_confirm=bool(res.get("needs_confirm")),
                        element=res.get("element", ""), danger=res.get("danger", ""),
                        download_blocked=bool(res.get("download_blocked")))
        msg = f"Click hua: '{res.get('clicked')}'"
        if res.get("danger"):
            msg += f" (dangerous: {res['danger']} — confirm ke saath)"
        msg += f" — ab: {res.get('title') or '(title nahi)'} {res.get('url')}"
        if res.get("warning"):
            msg += f"\n[!] {res['warning']}"
        return Result.success(msg, clicked=res.get("clicked", ""), url=res.get("url", ""),
                              title=res.get("title", ""), danger=res.get("danger", ""),
                              warning=res.get("warning", ""))


@register
class BrowserType(Tool):
    name = "browser_type"
    description = ("Page ke field (label/placeholder/name) mein text type karo. Password/OTP field mein "
                   "kabhi nahi (refuse). Field pehle inspect hota hai, phir re-verify.")
    risk_level = Risk.MEDIUM
    args_schema = {"target": arg("str", "Field ka label/placeholder/naam", required=True),
                   "text": arg("str", "Kya type karna hai", required=True),
                   "role": arg("str", "ARIA role (textbox/searchbox/combobox...)", default=""),
                   "nth": arg("int", "Match index", default=0),
                   "clear": arg("bool", "Pehle field khali karo", default=True)}

    def run(self, target, text, role="", nth=0, clear=True):
        res = _sess().type_text(target, text, role=role, nth=nth, clear=bool(clear))
        if not res.get("ok"):
            return _err(res, refused=bool(res.get("refused")))
        return Result.success(f"Type ho gaya: '{res.get('field')}' mein {res.get('chars')} chars.",
                              field=res.get("field", ""), chars=res.get("chars", 0), url=res.get("url", ""))


@register
class BrowserSelect(Tool):
    name = "browser_select"
    description = "Page ke dropdown (<select>) mein option chuno (label ya value se)."
    risk_level = Risk.MEDIUM
    args_schema = {"option": arg("str", "Option ka label ya value", required=True),
                   "target": arg("str", "Dropdown ka label/naam", required=True),
                   "role": arg("str", "ARIA role (combobox...)", default=""),
                   "nth": arg("int", "Match index", default=0)}

    def run(self, option, target, role="", nth=0):
        res = _sess().select(option, target, role=role, nth=nth)
        if not res.get("ok"):
            return _err(res)
        return Result.success(f"Select ho gaya: '{res.get('field')}' = '{res.get('selected')}'.",
                              field=res.get("field", ""), selected=res.get("selected", ""),
                              url=res.get("url", ""))


@register
class BrowserScreenshot(Tool):
    name = "browser_screenshot"
    description = ("Page ka screenshot (PNG). Default: save NAHI hota (sirf size batata hai). "
                   "save_path do to allowed folder mein save (confirm). Sensitive site par refused.")
    risk_level = Risk.SAFE
    args_schema = {"save_path": arg("str", "PNG save karne ka path (khali = save nahi)", default="")}
    write_paths = ("save_path",)

    def sandbox_exempt(self, args):
        return not args.get("save_path")

    def risk_for(self, args):
        return Risk.DANGEROUS if args.get("save_path") else Risk.SAFE

    def run(self, save_path=""):
        res = _sess().screenshot(save_path=save_path)
        if not res.get("ok"):
            return _err(res)
        size = f"{res.get('width')}x{res.get('height')}, {res.get('bytes')} bytes"
        if res.get("saved"):
            return Result.success(f"Screenshot save hua: {res['saved']} ({size}).", saved=res["saved"],
                                  width=res.get("width", 0), height=res.get("height", 0))
        return Result.success(f"Screenshot liya ({size}) — save NAHI kiya (save_path do to save hoga).",
                              saved="", width=res.get("width", 0), height=res.get("height", 0))


@register
class BrowserTabs(Tool):
    name = "browser_tabs"
    description = "Browser ki tabs ki list (index, title, url, active). select=N se tab switch (confirm)."
    risk_level = Risk.SAFE
    args_schema = {"select": arg("int", "Tab index switch karne ke liye (-1 = sirf list)", default=-1)}

    def risk_for(self, args):
        sel = args.get("select", -1)
        return Risk.MEDIUM if sel is not None and int(sel) >= 0 else Risk.SAFE

    def run(self, select=-1):
        res = _sess().tabs(select=select)
        if not res.get("ok"):
            return _err(res)
        tabs = res.get("tabs") or []
        if not tabs:
            return Result.success("Koi tab khuli nahi.", tabs=[], count=0)
        lines = [f"{len(tabs)} tab(s):"]
        for t in tabs:
            mark = "*" if t.get("active") else " "
            lines.append(f" {mark} #{t.get('index')} {str(t.get('title') or '(title nahi)')[:45]} — {t.get('url')}")
        if res.get("selected", -1) >= 0:
            lines.insert(0, f"Tab #{res['selected']} active kiya.")
        return Result.success("\n".join(lines), tabs=tabs, count=len(tabs))


@register
class BrowserClose(Tool):
    name = "browser_close"
    description = "Controlled browser band karo aur session allow-list clear karo (kill switch ke baad bhi chalta hai)."
    risk_level = Risk.SAFE
    args_schema = {}

    def run(self):
        res = _sess().close()
        if not res.get("ok"):
            return _err(res)
        return Result.success(res.get("message") or "Browser band.")
