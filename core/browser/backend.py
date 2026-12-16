"""Playwright backend (Phase 14.3) — optional package, installed Chrome/Edge channel, dedicated profile.

Sync Playwright ek hi worker thread mein chalta hai (tools alag-alag threads se aate hain).
Koi browser download nahi: system ka Chrome ya Edge `channel` se use hota hai.
Interface (fake backend tests mein bhi yahi): start, info, open, read, find, inspect, click, type_text,
select, screenshot, tabs, select_tab, close — sab dict return karte hain ({ok, error, ...}).
"""
from __future__ import annotations

import os
import queue
import re
import threading
from pathlib import Path

from core.browser import guard
from core.config import ROOT

_INFO_JS = r"""(el) => {
  const t = (el.tagName || '').toLowerCase();
  const attr = (n) => (el.getAttribute && el.getAttribute(n)) || '';
  const txt = (el.innerText || '').trim();
  const type = (attr('type') || '').toLowerCase();
  const labelTxt = (el.labels && el.labels[0] && el.labels[0].innerText) ? el.labels[0].innerText.trim() : '';
  const inlineTxt = ['input', 'select', 'textarea'].includes(t) ? '' : txt;
  const val = (typeof el.value === 'string') ? el.value : '';
  const labelVal = (t === 'input' && ['button', 'submit', 'reset'].includes(type)) ? val : '';
  const name = (attr('aria-label') || labelTxt || inlineTxt || labelVal || attr('placeholder') || attr('name')
    || attr('id') || '').trim().slice(0, 120);
  const meta = [attr('name'), attr('id'), attr('placeholder'), attr('aria-label'), attr('autocomplete')]
    .join(' ').toLowerCase();
  const password = type === 'password' || /current-password|new-password/.test(meta);
  const otp = /one-time-code/.test(meta) ||
    /(^|[^a-z])(otp|one[- ]time|2fa|two[- ]factor|(verification|security|auth|confirmation|sms|email)[ _-]?code|6[- ]digit|cvv|cvc|pin)([^a-z]|$)/.test(meta);
  const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const disabled = !!el.disabled || attr('aria-disabled') === 'true';
  const editable = ((t === 'input' && !['submit', 'button', 'checkbox', 'radio', 'hidden', 'file', 'image'].includes(type))
    || t === 'textarea' || !!el.isContentEditable);
  return {tag: t, type, role: attr('role') || '', name, text: txt.slice(0, 200), id: attr('id'),
          href: attr('href').slice(0, 300), password, otp, visible, disabled, editable};
}"""

_OPTIONS_JS = r"""(el) => Array.from(el.options || []).map((o, i) => ({index: i, value: o.value,
  label: (o.label || o.text || '').trim()}))"""

_CHANNEL_PATHS = {
    "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
               os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")],
    "msedge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
               r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
}


def installed_channels() -> list[str]:
    """Is PC par installed channels (chrome/msedge) — sirf files check, kuch launch nahi."""
    return [ch for ch, paths in _CHANNEL_PATHS.items() if any(p and Path(p).exists() for p in paths)]


def _safe_title(page) -> str:
    try:
        return page.title() or ""
    except Exception:
        return ""


class PlaywrightBackend:
    def __init__(self, channel: str | None = None, profile_dir: str | None = None,
                 allow_downloads: bool | None = None, headless: bool = False) -> None:
        bc = guard.browser_config()
        self.channel = (channel or bc["channel"] or "auto").strip().lower()
        raw = profile_dir or bc["profile_dir"]
        p = Path(raw)
        self.profile_dir = p if p.is_absolute() else ROOT / p
        self.allow_downloads = bc["allow_downloads"] if allow_downloads is None else bool(allow_downloads)
        self.headless = headless
        self.channel_used = ""
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._pw = None
        self._ctx = None
        self._page = None

    # ---- worker thread (Playwright sync API sirf isi thread mein) ----
    def _alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                break
            fn, box, ev = item
            try:
                box["value"] = fn()
            except Exception as e:  # worker kabhi na mare
                box["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            finally:
                ev.set()
        for closer in (lambda: self._ctx and self._ctx.close(), lambda: self._pw and self._pw.stop()):
            try:
                closer()
            except Exception:
                pass

    def _call(self, fn, timeout: float = 30.0):
        if not self._alive():
            raise RuntimeError("browser worker band hai")
        box: dict = {}
        ev = threading.Event()
        self._q.put((fn, box, ev))
        if not ev.wait(timeout):
            raise TimeoutError("browser timeout")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box.get("value")

    def _stop_worker(self) -> None:
        if self._alive():
            self._q.put(None)
            self._thread.join(timeout=8.0)  # type: ignore[union-attr]
        self._thread = None
        self._pw = self._ctx = self._page = None

    # ---- lifecycle ----
    def start(self) -> tuple[bool, str]:
        if self._alive() and self._ctx is not None:
            return True, ""
        try:
            from playwright.sync_api import sync_playwright  # lazy: idle RAM friendly
        except Exception:
            return False, ("playwright package nahi mila — install karo: py -3.11 -m pip install playwright "
                           "(browser download ki zaroorat nahi; Chrome/Edge use hoga).")
        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return False, f"Browser profile folder nahi bana ({self.profile_dir}): {e}"
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name="buddy-browser", daemon=True)
        self._thread.start()

        def _launch():
            self._pw = sync_playwright().start()
            chans = ["chrome", "msedge"] if self.channel in ("auto", "", None) else [self.channel]
            last = ""
            for ch in chans:
                try:
                    self._ctx = self._pw.chromium.launch_persistent_context(
                        str(self.profile_dir), channel=ch, headless=self.headless,
                        accept_downloads=self.allow_downloads, args=["--no-first-run", "--no-default-browser-check"])
                    self.channel_used = ch
                    self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
                    return ch
                except Exception as e:
                    last = f"{type(e).__name__}: {str(e)[:160]}"
            raise RuntimeError(last or "channel nahi mila")

        try:
            self._call(_launch, timeout=60.0)
        except Exception as e:
            self._stop_worker()
            return False, (f"Browser launch nahi hua ({e}). Chrome ya Edge installed hona chahiye "
                           f"(config browser.channel: {self.channel}).")
        return True, ""

    def close(self) -> dict:
        self._stop_worker()
        return {"ok": True}

    # ---- helpers (worker thread ke andar chalte hain) ----
    def _active_page(self):
        pages = list(self._ctx.pages) if self._ctx else []
        if self._page is not None and not self._page.is_closed() and self._page in pages:
            return self._page
        self._page = pages[-1] if pages else self._ctx.new_page()
        return self._page

    @staticmethod
    def _locator(page, target: str, role: str = "", kind: str = "click"):
        target = (target or "").strip()
        rx = re.compile(re.escape(target), re.I) if target else None
        if role:
            return page.get_by_role(role, name=rx) if rx else page.get_by_role(role)
        if kind == "field":
            cands = [page.get_by_label(rx) if rx else None, page.get_by_placeholder(rx) if rx else None,
                     page.get_by_role("textbox", name=rx) if rx else None,
                     page.get_by_role("searchbox", name=rx) if rx else None,
                     page.get_by_role("combobox", name=rx) if rx else None]
            for c in cands:
                if c is not None and c.count() > 0:
                    return c
            return page.locator("input:not([type=hidden]), textarea, [contenteditable=true]")
        if kind == "select":
            for c in (page.get_by_label(rx) if rx else None, page.get_by_role("combobox", name=rx) if rx else None):
                if c is not None and c.count() > 0:
                    return c
            return page.locator("select")
        cand = page.get_by_text(target, exact=False)
        if cand.count() > 0:
            return cand
        for r in ("button", "link"):
            c = page.get_by_role(r, name=rx)
            if c.count() > 0:
                return c
        return cand

    @staticmethod
    def _find_nth(page, target: str, role: str, kind: str, nth: int):
        loc = PlaywrightBackend._locator(page, target, role, kind)
        n = loc.count()
        if nth < 0 or nth >= n:
            return None, loc, n
        return loc.nth(nth), loc, n

    # ---- public API (dicts) ----
    def info(self) -> dict:
        def _do():
            page = self._active_page()
            return {"ok": True, "url": page.url or "", "title": _safe_title(page)}
        try:
            return self._call(_do, timeout=15.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open(self, url: str) -> dict:
        def _do():
            page = self._active_page()
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            try:
                page.wait_for_timeout(300)
            except Exception:
                pass
            pw_field = page.locator("input[type=password]").count() > 0
            return {"ok": True, "url": page.url or url, "title": _safe_title(page), "password_field": pw_field}
        try:
            return self._call(_do, timeout=35.0)
        except Exception as e:
            return {"ok": False, "error": f"Page khula nahi: {str(e)[:200]}"}

    def read(self, max_chars: int = 6000) -> dict:
        def _do():
            page = self._active_page()
            try:
                text = page.inner_text("body", timeout=5000)
            except Exception:
                text = ""
            pw_field = page.locator("input[type=password]").count() > 0
            return {"ok": True, "url": page.url or "", "title": _safe_title(page),
                    "text": (text or "").strip()[:max_chars + 1], "password_field": pw_field}
        try:
            return self._call(_do, timeout=20.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def find(self, query: str, role: str = "", limit: int = 20) -> dict:
        def _do():
            page = self._active_page()
            loc = self._locator(page, query, role, "click")
            n = min(loc.count(), 60)
            items: list[dict] = []
            for i in range(n):
                try:
                    info = loc.nth(i).evaluate(_INFO_JS)
                except Exception:
                    continue
                if not info.get("visible"):
                    continue
                info["index"] = len(items)
                items.append(info)
                if len(items) >= limit:
                    break
            return {"ok": True, "items": items, "url": page.url or ""}
        try:
            return self._call(_do, timeout=20.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def inspect(self, target: str, role: str = "", nth: int = 0) -> dict:
        def _do():
            page = self._active_page()
            el, _loc, n = self._find_nth(page, target, role, "click", nth)
            if el is None:
                return {"ok": False, "error": f"Element nahi mila: '{target}' (mile: {n})"}
            return {"ok": True, "element": el.evaluate(_INFO_JS), "url": page.url or ""}
        try:
            return self._call(_do, timeout=15.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def click(self, target: str, role: str = "", nth: int = 0) -> dict:
        def _do():
            page = self._active_page()
            el, _loc, n = self._find_nth(page, target, role, "click", nth)
            if el is None:
                return {"ok": False, "error": f"Element nahi mila: '{target}' (mile: {n})"}
            info = el.evaluate(_INFO_JS)
            if not info.get("visible"):
                return {"ok": False, "error": f"Element chhupa hua hai: '{info.get('name')}'"}
            if info.get("disabled"):
                return {"ok": False, "error": f"Element disabled hai: '{info.get('name')}'"}
            try:
                el.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            info2 = el.evaluate(_INFO_JS)  # click se theek pehle dobara verify
            try:
                el.click(timeout=8000)
            except Exception as e:
                if "download" in str(e).lower():
                    return {"ok": False, "download_blocked": True, "clicked": info2,
                            "error": "Download block hai (browser.allow_downloads false)."}
                raise
            try:
                page.wait_for_timeout(400)
            except Exception:
                pass
            return {"ok": True, "clicked": info2, "url": page.url or "", "title": _safe_title(page)}
        try:
            return self._call(_do, timeout=30.0)
        except Exception as e:
            return {"ok": False, "error": f"Click nahi hua: {str(e)[:200]}"}

    def type_text(self, target: str, text: str, role: str = "", nth: int = 0, clear: bool = True) -> dict:
        def _do():
            page = self._active_page()
            el, _loc, n = self._find_nth(page, target, role, "field", nth)
            if el is None:
                return {"ok": False, "error": f"Field nahi mila: '{target}' (mile: {n})"}
            info = el.evaluate(_INFO_JS)
            if info.get("password") or info.get("otp"):
                return {"ok": False, "refused": "password" if info.get("password") else "otp", "field": info,
                        "error": "Password/OTP field — Buddy yahan type nahi karta. Aap khud type karo."}
            if info.get("disabled"):
                return {"ok": False, "field": info, "error": "Field disabled hai."}
            if not info.get("editable"):
                return {"ok": False, "field": info, "error": "Yeh field editable nahi — type nahi ho sakta."}
            el.click(timeout=5000)
            if clear:
                try:
                    el.fill("", timeout=3000)
                except Exception:
                    pass
            el.type(text, delay=10)
            return {"ok": True, "field": el.evaluate(_INFO_JS), "url": page.url or ""}
        try:
            return self._call(_do, timeout=30.0)
        except Exception as e:
            return {"ok": False, "error": f"Type nahi hua: {str(e)[:200]}"}

    def select(self, option: str, target: str, role: str = "", nth: int = 0) -> dict:
        def _do():
            page = self._active_page()
            el, _loc, n = self._find_nth(page, target, role, "select", nth)
            if el is None:
                return {"ok": False, "error": f"Dropdown nahi mila: '{target}' (mile: {n})"}
            info = el.evaluate(_INFO_JS)
            if info.get("tag") != "select":
                return {"ok": False, "field": info, "error": "Yeh <select> dropdown nahi hai."}
            opts = el.evaluate(_OPTIONS_JS) or []
            want = (option or "").strip().lower()
            pick = next((o for o in opts if o["label"].lower() == want or str(o["value"]).lower() == want), None)
            if pick is None:
                pick = next((o for o in opts if want and want in o["label"].lower()), None)
            if pick is None:
                avail = ", ".join(o["label"][:24] for o in opts[:10]) or "(khali)"
                return {"ok": False, "field": info, "error": f"Option '{option}' nahi mila. Available: {avail}"}
            el.select_option(index=pick["index"], timeout=5000)
            return {"ok": True, "field": info, "selected": pick, "url": page.url or ""}
        try:
            return self._call(_do, timeout=20.0)
        except Exception as e:
            return {"ok": False, "error": f"Select nahi hua: {str(e)[:200]}"}

    def screenshot(self) -> dict:
        def _do():
            page = self._active_page()
            png = page.screenshot(type="png", full_page=False)
            w = int.from_bytes(png[16:20], "big") if len(png) >= 24 else 0
            h = int.from_bytes(png[20:24], "big") if len(png) >= 24 else 0
            return {"ok": True, "png": png, "width": w, "height": h, "url": page.url or ""}
        try:
            return self._call(_do, timeout=20.0)
        except Exception as e:
            return {"ok": False, "error": f"Screenshot nahi hua: {str(e)[:200]}"}

    def tabs(self) -> dict:
        def _do():
            pages = list(self._ctx.pages) if self._ctx else []
            active = self._active_page()
            return {"ok": True, "tabs": [{"index": i, "title": _safe_title(p), "url": p.url or "",
                                          "active": p is active} for i, p in enumerate(pages)]}
        try:
            return self._call(_do, timeout=15.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def select_tab(self, index: int) -> dict:
        def _do():
            pages = list(self._ctx.pages) if self._ctx else []
            if index < 0 or index >= len(pages):
                return {"ok": False, "error": f"Tab {index} nahi hai (total {len(pages)})."}
            self._page = pages[index]
            try:
                self._page.bring_to_front()
            except Exception:
                pass
            return {"ok": True, "url": self._page.url or "", "title": _safe_title(self._page)}
        try:
            return self._call(_do, timeout=15.0)
        except Exception as e:
            return {"ok": False, "error": str(e)}
