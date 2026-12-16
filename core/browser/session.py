"""Browser session (Phase 14.3): safety-guarded wrapper around a browser backend.

Har action se pehle: kill switch check, rate limit (mutating actions), page guard (sensitive domain
refuse, nayi domain par session allow-list), element re-verify. Backend injectable (tests fake use karte hain).
"""
from __future__ import annotations

import threading

from core.approvals.rate import RateLimiter
from core.browser import guard
from core.config import cfg

RATE_LIMIT = 40
RATE_WINDOW = 60.0


def kill_reason() -> str:
    """Kill switch / paused guard = sab browser actions band."""
    try:
        from core.approvals import state as approval_state

        if approval_state.is_paused():
            st = approval_state.load_state()
            return f"Kill switch/paused hai ({st.get('reason') or 'paused'}) — browser actions band."
    except Exception:
        pass
    return ""


def _first_line(text: str, n: int = 120) -> str:
    s = " ".join(str(text or "").split())
    return s[:n] + ("..." if len(s) > n else "")


class BrowserSession:
    def __init__(self, backend=None, limiter: RateLimiter | None = None) -> None:
        self._backend = backend
        self._limiter = limiter or RateLimiter(limit=RATE_LIMIT, window=RATE_WINDOW)
        self._started = False

    # ---- backend / preflight ----
    def backend(self):
        if self._backend is None:
            from core.browser.backend import PlaywrightBackend

            self._backend = PlaywrightBackend()
        return self._backend

    def _ensure(self) -> str:
        if self._started:
            return ""
        try:
            ok, err = self.backend().start()
        except Exception as e:
            return f"Browser start nahi hua: {e}"
        if not ok:
            return err or "Browser start nahi hua."
        self._started = True
        return ""

    def _preflight(self, count: bool = True) -> str:
        why = kill_reason()
        if why:
            return why
        if count and not self._limiter.hit():
            return f"Rate limit khatam ({RATE_LIMIT}/min) — thodi der ruko, phir try karo."
        return ""

    def _page_guard(self) -> tuple[dict | None, str]:
        """Current page allowed domain par hai? Sensitive / nayi domain → refuse."""
        info = self.backend().info()
        if not info.get("ok"):
            return None, info.get("error") or "Koi page khula nahi — pehle 'browser mein <url> kholo'."
        url = info.get("url") or ""
        if not url or url == "about:blank":
            return None, "Koi page khula nahi — pehle 'browser mein <url> kholo'."
        plan = guard.url_plan(url)
        if not plan["ok"]:
            return None, f"Page ka URL theek nahi ({url[:60]}): {plan['error']}"
        if plan["sensitive"]:
            return None, f"Sensitive site ({plan['reason']}: {plan['host']}) — refused."
        if not plan["allowed"]:
            return None, (f"Nayi website ({plan['host']}) — pehle 'browser mein {plan['host']} kholo' "
                          "se confirm karo (session allow-list).")
        return info, ""

    @staticmethod
    def _wall(res: dict) -> str:
        wall = guard.login_wall(res.get("url", ""), res.get("title", ""), "")
        if wall:
            return wall
        return "password field (login/signup form)" if res.get("password_field") else ""

    # ---- actions ----
    def open(self, url: str) -> dict:
        plan = guard.url_plan(url)
        if not plan["ok"]:
            return {"ok": False, "error": plan["error"]}
        if plan["sensitive"]:
            return {"ok": False, "sensitive": True,
                    "error": f"Sensitive site ({plan['reason']}: {plan['host']}) — refused. Yahan Buddy kuch nahi karega."}
        why = self._preflight()
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        try:
            res = self.backend().open(plan["url"])
        except Exception as e:
            return {"ok": False, "error": f"Browser error: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Page khula nahi."}
        final_url = res.get("url") or plan["url"]
        final = guard.url_plan(final_url)
        warn = ""
        if final["ok"]:
            if final["sensitive"]:
                warn = (f"Page sensitive site ({final['reason']}: {final['host']}) par pahunch gaya — "
                        "aage kuch nahi karunga.")
            else:
                guard.allow_domain(final["host"])
        wall = self._wall({**res, "url": final_url})
        return {"ok": True, "url": final_url, "title": res.get("title", ""), "host": final.get("host", plan["host"]),
                "domain": final.get("domain", plan["domain"]), "login_wall": wall, "warning": warn}

    def read(self, max_chars: int = 0) -> dict:
        why = self._preflight(count=False)
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        limit = int(max_chars or 0) or guard.browser_config()["max_page_chars"]
        limit = max(200, min(50000, limit))
        try:
            res = self.backend().read(limit)
        except Exception as e:
            return {"ok": False, "error": f"Page read nahi hua: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Page read nahi hua."}
        text = str(res.get("text") or "")
        truncated = len(text) > limit
        wall = self._wall(res)
        return {"ok": True, "url": res.get("url", ""), "title": res.get("title", ""),
                "text": text[:limit], "truncated": truncated, "chars": min(len(text), limit),
                "login_wall": wall}

    def find(self, query: str, role: str = "") -> dict:
        why = self._preflight(count=False)
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        q = (query or "").strip()
        if not q and not (role or "").strip():
            q = ""  # khali query = page ke saare elements (read-only list, max 20)
        try:
            res = self.backend().find(q, role=(role or "").strip(), limit=20)
        except Exception as e:
            return {"ok": False, "error": f"Find nahi hua: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Find nahi hua."}
        items = []
        for it in res.get("items") or []:
            items.append({"index": it.get("index", len(items)), "role": it.get("role", ""),
                          "name": str(it.get("name") or "")[:80], "tag": it.get("tag", ""),
                          "type": it.get("type", ""), "href": str(it.get("href") or "")[:120],
                          "password": bool(it.get("password")), "otp": bool(it.get("otp")),
                          "danger": guard.element_danger(it), "editable": bool(it.get("editable"))})
        return {"ok": True, "query": q, "role": role or "", "items": items, "url": res.get("url", "")}

    def click(self, target: str, role: str = "", nth: int = 0, confirm_danger: bool = False) -> dict:
        why = self._preflight()
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        t = (target or "").strip()
        if not t and not role:
            return {"ok": False, "error": "Kis element par click karna hai? Naam/role do."}
        b = self.backend()
        try:
            info = b.inspect(t, role=role, nth=int(nth))
        except Exception as e:
            return {"ok": False, "error": f"Element inspect nahi hua: {e}"}
        el = info.get("element") or {} if info.get("ok") else {}
        if el:
            if el.get("password") or el.get("otp"):
                return {"ok": False, "error": f"Password/OTP field ({el.get('name')}) par click refused."}
            danger = guard.element_danger(el)
            pre = guard.looks_dangerous(t)
            if danger and not (pre or confirm_danger):
                return {"ok": False, "needs_confirm": True, "element": str(el.get("name") or t)[:80],
                        "danger": danger,
                        "error": (f"Yeh element '{str(el.get('name') or t)[:60]}' dangerous lag raha hai "
                                  f"({danger}) — confirm ke bagair click nahi. Confirm karo (confirm_danger=true).")}
        try:
            res = b.click(t, role=role, nth=int(nth))
        except Exception as e:
            return {"ok": False, "error": f"Click nahi hua: {e}"}
        if not res.get("ok"):
            if res.get("download_blocked"):
                return {"ok": False, "download_blocked": True,
                        "error": "Download block hai (browser.allow_downloads false) — download nahi hoga."}
            return {"ok": False, "error": res.get("error") or "Click nahi hua."}
        clicked = res.get("clicked") or el or {}
        final_url = res.get("url") or ""
        warn = ""
        final = guard.url_plan(final_url) if final_url else {"ok": False}
        if final.get("ok") and final.get("sensitive"):
            warn = (f"Page sensitive site ({final['reason']}: {final['host']}) par chala gaya — "
                    "aage kuch nahi karunga.")
        return {"ok": True, "clicked": str(clicked.get("name") or t)[:80], "url": final_url,
                "title": res.get("title", ""), "danger": guard.element_danger(clicked) or guard.looks_dangerous(t),
                "warning": warn}

    def type_text(self, target: str, text: str, role: str = "", nth: int = 0, clear: bool = True) -> dict:
        why = self._preflight()
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        if not str(text):
            return {"ok": False, "error": "Text khali hai — kya type karna hai?"}
        t = (target or "").strip()
        b = self.backend()
        try:
            info = b.inspect(t, role=role, nth=int(nth))
        except Exception as e:
            return {"ok": False, "error": f"Field inspect nahi hua: {e}"}
        el = info.get("element") or {} if info.get("ok") else {}
        if el and (el.get("password") or el.get("otp") or guard.is_otp_field(el)):
            return {"ok": False, "refused": True,
                    "error": "Password/OTP field — Buddy yahan type nahi karta. Aap khud type karo."}
        try:
            res = b.type_text(t, str(text), role=role, nth=int(nth), clear=bool(clear))
        except Exception as e:
            return {"ok": False, "error": f"Type nahi hua: {e}"}
        if not res.get("ok"):
            return {"ok": False, "refused": bool(res.get("refused")), "field": res.get("field") or {},
                    "error": res.get("error") or "Type nahi hua."}
        field = res.get("field") or {}
        return {"ok": True, "field": str(field.get("name") or t)[:80], "chars": len(str(text)),
                "url": res.get("url", "")}

    def select(self, option: str, target: str, role: str = "", nth: int = 0) -> dict:
        why = self._preflight()
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        try:
            res = self.backend().select(str(option or ""), (target or "").strip(), role=role, nth=int(nth))
        except Exception as e:
            return {"ok": False, "error": f"Select nahi hua: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Select nahi hua."}
        sel = res.get("selected") or {}
        return {"ok": True, "field": str((res.get("field") or {}).get("name") or target)[:80],
                "selected": str(sel.get("label") or sel.get("value") or option)[:80], "url": res.get("url", "")}

    def screenshot(self, save_path: str = "") -> dict:
        why = self._preflight(count=False)
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        _page, bad = self._page_guard()
        if bad:
            return {"ok": False, "error": bad}
        dest = None
        if save_path:
            dest = cfg.user_path(save_path)
            if not cfg.is_within_allowed(dest):
                return {"ok": False, "error": f"Path allowed folders ke bahar hai: {dest}"}
        try:
            res = self.backend().screenshot()
        except Exception as e:
            return {"ok": False, "error": f"Screenshot nahi hua: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Screenshot nahi hua."}
        png = res.get("png") or b""
        out = {"ok": True, "width": res.get("width", 0), "height": res.get("height", 0), "bytes": len(png),
               "saved": "", "url": res.get("url", "")}
        if dest is not None:
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(png)
            except OSError as e:
                return {"ok": False, "error": f"Screenshot save nahi hua: {e}"}
            out["saved"] = str(dest)
        return out

    def tabs(self, select: int = -1) -> dict:
        why = self._preflight(count=False)
        if why:
            return {"ok": False, "error": why}
        err = self._ensure()
        if err:
            return {"ok": False, "error": err}
        b = self.backend()
        sel = -1 if select is None else int(select)
        if sel >= 0:
            rwhy = self._preflight()
            if rwhy:
                return {"ok": False, "error": rwhy}
            try:
                res = b.select_tab(sel)
            except Exception as e:
                return {"ok": False, "error": f"Tab switch nahi hua: {e}"}
            if not res.get("ok"):
                return {"ok": False, "error": res.get("error") or "Tab switch nahi hua."}
        try:
            res = b.tabs()
        except Exception as e:
            return {"ok": False, "error": f"Tabs nahi mile: {e}"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Tabs nahi mile."}
        return {"ok": True, "tabs": res.get("tabs") or [], "selected": sel}

    def close(self) -> dict:
        guard.clear_session_allowed()
        if self._backend is None or not self._started:
            return {"ok": True, "message": "Browser khula nahi tha — session allow-list clear."}
        try:
            res = self._backend.close()
        except Exception as e:
            res = {"ok": False, "error": str(e)}
        self._started = False
        if not res.get("ok", True):
            return {"ok": False, "error": res.get("error") or "Browser band nahi hua."}
        return {"ok": True, "message": "Browser band — session allow-list clear."}


_SESSION: BrowserSession | None = None
_LOCK = threading.Lock()


def get_session() -> BrowserSession:
    global _SESSION
    with _LOCK:
        if _SESSION is None:
            _SESSION = BrowserSession()
        return _SESSION


def set_session(sess: BrowserSession | None) -> None:
    """Tests / DI: session set karo (None = reset)."""
    global _SESSION
    with _LOCK:
        _SESSION = sess


def reset_session() -> None:
    global _SESSION
    with _LOCK:
        _SESSION = None
    guard.clear_session_allowed()
