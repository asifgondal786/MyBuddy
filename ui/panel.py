"""Buddy control panel — ek window, saare features, terminal ki zaroorat nahi.

Har tab ek kaam ka hai: Tools (koi bhi tool form se chalao), Projects, Routines,
Memory, Voice (mic test + doctor), Settings (config). Home par status aur On/Off.

Tk sirf main thread se chalta hai, is liye jo kaam waqt lete hain (tool chalanا,
health check, mic sunna) wo thread mein jate hain aur result `app._post()` ke
zariye wapas Tk thread par aata hai.
"""
from __future__ import annotations

import contextlib
import io
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from core import registry
from core.config import ROOT, cfg
from core.executor import execute
from core.models import Action
from safety import policy

BG = "#161616"
CARD = "#222222"
FG = "#f4f4f4"
MUTED = "#9a9a9a"
GREEN = "#2f7d46"
RED = "#8a3a36"
AMBER = "#c4922a"
ENTRY = "#2c2c2c"
LINE = "#333333"

RISK_COLOR = {"safe": "#6fae7f", "medium": AMBER, "dangerous": "#e07a76"}


def style_ttk(root) -> None:
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=CARD, foreground=MUTED,
                 padding=(16, 7), borderwidth=0)
    st.map("TNotebook.Tab",
           background=[("selected", BG)],
           foreground=[("selected", AMBER)])
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, foreground=FG)
    st.configure("Muted.TLabel", background=BG, foreground=MUTED)
    st.configure("TButton", background=CARD, foreground=FG, borderwidth=0, padding=(10, 5))
    st.map("TButton", background=[("active", "#2f2f2f")])
    st.configure("TEntry", fieldbackground=ENTRY, foreground=FG, borderwidth=0,
                 insertcolor=FG, padding=4)
    st.configure("TCheckbutton", background=BG, foreground=FG)
    st.map("TCheckbutton", background=[("active", BG)], foreground=[("active", FG)])
    st.configure("TCombobox", fieldbackground=ENTRY, background=CARD, foreground=FG,
                 arrowcolor=MUTED, borderwidth=0)
    st.map("TCombobox", fieldbackground=[("readonly", ENTRY)],
           background=[("readonly", CARD)])
    for orient in ("Vertical", "Horizontal"):
        st.configure(f"{orient}.TScrollbar", background=CARD, troughcolor=BG,
                     bordercolor=BG, arrowcolor=MUTED, darkcolor=CARD, lightcolor=CARD,
                     borderwidth=0, arrowsize=11)
        st.map(f"{orient}.TScrollbar", background=[("active", "#3a3a3a")])


class Panel(tk.Frame):
    def __init__(self, app) -> None:
        # Master app.main hai — root nahi. Warna panel root par pack ho kar
        # header ke upar aa jata hai (pack order root ke bachon ka hota hai).
        super().__init__(app.main, bg=BG)
        self.app = app
        style_ttk(app.root)
        self._ear = None
        self._mic_stop = threading.Event()
        self._form_vars: dict[str, tuple] = {}
        self._tool_index: list = []

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.tabs: dict[str, tk.Frame] = {}
        for name, build in (
            ("Home", self._home),
            ("Tools", self._tools),
            ("Projects", self._projects),
            ("Routines", self._routines),
            ("Memory", self._memory),
            ("Voice", self._voice),
            ("Eyes", self._eyes),
            ("Settings", self._settings),
        ):
            frame = tk.Frame(self.nb, bg=BG)
            self.nb.add(frame, text=f" {name} ")
            build(frame)
            self.tabs[name] = frame
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self.refresh())

    # ---------- chhote helpers ----------
    def _btn(self, parent, text, cmd, color=CARD, fg=FG, bold=False):
        b = tk.Button(parent, text=text, command=cmd, bg=color, fg=fg, relief="flat",
                      font=("Segoe UI", 10, "bold" if bold else "normal"),
                      padx=12, pady=5, cursor="hand2",
                      activebackground=color, activeforeground=fg)
        return b

    def _text(self, parent, height=8) -> tk.Text:
        t = tk.Text(parent, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
                    font=("Consolas", 9), wrap="word", height=height, padx=8, pady=6,
                    highlightthickness=0)
        t.configure(state="disabled")
        return t

    @staticmethod
    def _show(widget: tk.Text, text: str, append: bool = False) -> None:
        widget.configure(state="normal")
        if not append:
            widget.delete("1.0", "end")
        widget.insert("end", text.rstrip() + "\n")
        widget.see("end")
        widget.configure(state="disabled")

    def _listbox(self, parent, width=36) -> tk.Listbox:
        lb = tk.Listbox(parent, bg=CARD, fg=FG, relief="flat", width=width,
                        font=("Consolas", 9), selectbackground=GREEN, selectforeground="white",
                        highlightthickness=0, activestyle="none", exportselection=False)
        return lb

    def _scroll_list(self, parent, width=36) -> tuple[tk.Frame, tk.Listbox]:
        """Listbox + patli scrollbar (48 tools hain, wheel ke bagair bhi chale)."""
        wrap = tk.Frame(parent, bg=BG)
        lb = self._listbox(wrap, width=width)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        return wrap, lb

    def _scroll_text(self, parent, height=8) -> tuple[tk.Frame, tk.Text]:
        wrap = tk.Frame(parent, bg=BG)
        t = self._text(wrap, height=height)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        return wrap, t

    def _run(self, fn, done=None) -> None:
        """Waqt lene wala kaam thread mein; result Tk thread par."""

        def work():
            try:
                res = fn()
            except Exception as e:  # UI na mare
                res = e
            if done:
                self.app._post(lambda: done(res))

        threading.Thread(target=work, daemon=True).start()

    def exec_action(self, action: Action, out: tk.Text) -> None:
        """Tool ko safety ke saath chalao (confirm Tk thread par poochhta hai)."""
        tool = registry.get(action.tool)
        if tool is None:
            self._show(out, f"Unknown tool: {action.tool}")
            return
        try:
            args = tool.validate(dict(action.args))
        except ValueError as e:
            self._show(out, str(e))
            return
        risk = tool.risk_for(args)
        decision = policy.decide(tool, args, risk)
        if not decision.allowed:
            self._show(out, f"BLOCKED: {decision.reason}")
            return
        if decision.needs_confirm and not self.app._confirm(tool, args, risk):
            self._show(out, "Cancel kiya.")
            return
        self._show(out, f"{tool.name} chal raha hai...")
        self._run(
            lambda: execute(Action(tool.name, args), confirm=lambda *_: True),
            lambda res: self._show_result(out, res),
        )

    def _show_result(self, out: tk.Text, res) -> None:
        from core.redact import redact

        if isinstance(res, Exception):
            self._show(out, redact(f"ERROR: {type(res).__name__}: {res}"))
            return
        if res.ok:
            self._show(out, redact(res.output or "[OK]"))
            return
        body = redact(res.output or "")
        self._show(out, (body + "\n" if body else "") + f"[ERR] {redact(str(res.error))}")

    def refresh(self) -> None:
        name = self._tab_name()
        try:
            if name == "Projects":
                self._fill_projects()
            elif name == "Routines":
                self._fill_routines()
            elif name == "Memory":
                self._fill_memory()
            elif name == "Home":
                self._fill_home()
            elif name == "Settings":
                self._fill_hotkey_state()
            elif name == "Eyes":
                self._eyes_refresh_label()
        except Exception:
            pass

    def _tab_name(self) -> str:
        try:
            return self.nb.tab(self.nb.select(), "text").strip()
        except tk.TclError:
            return ""

    # ================= Home =================
    def _home(self, parent):
        self.home_status = tk.Label(parent, text="", bg=BG, fg=FG,
                                    font=("Segoe UI", 18, "bold"), anchor="w")
        self.home_status.pack(fill="x", padx=16, pady=(16, 2))
        self.home_sub = tk.Label(parent, text="", bg=BG, fg=MUTED, font=("Segoe UI", 10), anchor="w")
        self.home_sub.pack(fill="x", padx=16)

        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(row, "On", self.app.turn_on, GREEN, "white", True).pack(side="left")
        self._btn(row, "Off", self.app.turn_off, RED, "white", True).pack(side="left", padx=(8, 0))
        self._btn(row, "Lock", self.app.lock_again).pack(side="left", padx=(8, 0))
        self._btn(row, "Kill switch", self._kill_switch, RED, "white", True).pack(side="left", padx=(8, 0))
        self._btn(row, "Mic test", lambda: self._jump("Voice")).pack(side="right")
        self._btn(row, "Doctor", lambda: self._jump("Voice")).pack(side="right", padx=(0, 8))

        tk.Label(parent, text="Aakhri 5", bg=BG, fg=AMBER,
                 font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(12, 4))
        self.home_recent = self._text(parent, height=6)
        self.home_recent.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        tk.Label(parent, text="Ab kya karna baqi hai", bg=BG, fg=AMBER,
                 font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(4, 4))
        self.home_todo = self._text(parent, height=5)
        self.home_todo.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        quick = tk.Frame(parent, bg=BG)
        quick.pack(fill="x", padx=16, pady=(0, 14))
        tk.Label(quick, text="Seedha jao:", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        for label in ("Tools", "Projects", "Routines", "Memory", "Settings"):
            self._btn(quick, label, lambda n=label: self._jump(n)).pack(side="left", padx=(6, 0))

    def _jump(self, name: str) -> None:
        frame = self.tabs.get(name)
        if frame is not None:
            self.nb.select(frame)
            self.refresh()

    def _fill_home(self) -> None:
        self.update_status()
        from core.memory import safe_memory

        mem = safe_memory()
        lines = mem.recap(5) if mem else []
        self._show(self.home_recent, "\n".join(lines) or "Abhi tak kuch nahi kiya.")
        try:
            from core import ledger

            todo = ledger.summary_lines()
        except Exception:
            todo = []
        self._show(self.home_todo, "\n".join(todo) or "Sab done — kuch baqi nahi.")

    def _kill_switch(self) -> None:
        """One-click kill switch: Approval Guard foran pause + auto behaviour band (journal hota hai)."""
        try:
            from core.approvals import KillSwitch

            KillSwitch().trigger()
            self.app._write("KILL SWITCH: Approval Guard paused — auto behaviour band. "
                            "'approvals resume' se wapas chalu karo.")
        except Exception as e:
            self.app._write(f"Kill switch fail: {type(e).__name__}: {e}")
        self.update_status()

    def update_status(self) -> None:
        """Status line (On/Off/mic) — har refresh par."""
        try:
            self.home_status.configure(text=self.app.service.status())
            self.home_sub.configure(text=self.app._hint_text())
        except tk.TclError:
            pass

    # ================= Tools =================
    def _tools(self, parent):
        left = tk.Frame(parent, bg=BG)
        left.pack(side="left", fill="y", padx=(16, 10), pady=14)
        tk.Label(left, text="Tool dhoondo", bg=BG, fg=MUTED, font=("Segoe UI", 9),
                 anchor="w").pack(fill="x")
        self.tool_search = tk.Entry(left, bg=ENTRY, fg=FG, insertbackground=FG, relief="flat")
        self.tool_search.pack(fill="x", ipady=4, pady=(2, 6))
        self.tool_search.bind("<KeyRelease>", lambda _e: self._fill_tools(self.tool_search.get()))
        wrap, self.tool_list = self._scroll_list(left, width=34)
        wrap.pack(fill="both", expand=True)
        self.tool_list.bind("<<ListboxSelect>>", self._tool_selected)

        right = tk.Frame(parent, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(0, 16), pady=14)
        self.tool_title = tk.Label(right, text="", bg=BG, fg=AMBER,
                                   font=("Segoe UI", 11, "bold"), anchor="w")
        self.tool_title.pack(fill="x")
        self.tool_desc = tk.Label(right, text="", bg=BG, fg=MUTED, anchor="w",
                                  justify="left", wraplength=560, font=("Segoe UI", 9))
        self.tool_desc.pack(fill="x", pady=(2, 8))
        self.form = tk.Frame(right, bg=BG)
        self.form.pack(fill="x")
        self._btn(right, "Chalao", self._run_selected, GREEN, "white", True).pack(anchor="w", pady=(10, 6))
        out_wrap, self.tool_out = self._scroll_text(right, height=10)
        out_wrap.pack(fill="both", expand=True)
        self._fill_tools("")

    def _fill_tools(self, query: str) -> None:
        q = (query or "").strip().lower()
        self._tool_index = [t for t in registry.all_tools()
                            if not q or q in t.name.lower() or q in t.description.lower()]
        self.tool_list.delete(0, "end")
        for t in self._tool_index:
            self.tool_list.insert("end", f"{t.name:<22}{t.risk_level.value}")

    def _selected_tool(self):
        sel = self.tool_list.curselection()
        if not sel or sel[0] >= len(self._tool_index):
            return None
        return self._tool_index[sel[0]]

    def _tool_selected(self, _e=None) -> None:
        tool = self._selected_tool()
        if tool is None:
            return
        self.tool_title.configure(text=f"{tool.name}   [{tool.risk_level.value}]")
        self.tool_desc.configure(text=tool.description)
        for w in self.form.winfo_children():
            w.destroy()
        self._form_vars = {}
        if not tool.args_schema:
            tk.Label(self.form, text="Koi argument nahi — seedha Chalao.", bg=BG, fg=MUTED,
                     font=("Segoe UI", 9), anchor="w").pack(fill="x")
            return
        for key, spec in tool.args_schema.items():
            row = tk.Frame(self.form, bg=BG)
            row.pack(fill="x", pady=2)
            label = key + (" *" if spec.get("required") else "")
            tk.Label(row, text=label, bg=BG, fg=FG, width=14, anchor="w",
                     font=("Consolas", 9)).pack(side="left")
            typ = spec.get("type", "str")
            if typ == "bool":
                var = tk.BooleanVar(value=bool(spec.get("default")))
                tk.Checkbutton(row, variable=var, bg=BG, fg=FG, selectcolor=CARD,
                               activebackground=BG, activeforeground=FG,
                               highlightthickness=0, bd=0).pack(side="left")
                self._form_vars[key] = ("bool", var, spec)
            else:
                var = tk.StringVar(value="" if spec.get("default") is None else str(spec.get("default")))
                e = tk.Entry(row, textvariable=var, bg=ENTRY, fg=FG, insertbackground=FG,
                             relief="flat", font=("Consolas", 9))
                e.pack(side="left", fill="x", expand=True, ipady=3)
                tk.Label(row, text=spec.get("desc", ""), bg=BG, fg=MUTED,
                         font=("Segoe UI", 8)).pack(side="left", padx=(8, 0))
                self._form_vars[key] = ("str", var, spec)

    def _run_selected(self) -> None:
        tool = self._selected_tool()
        if tool is None:
            self._show(self.tool_out, "Pehle list se koi tool chuno.")
            return
        args: dict = {}
        for key, (kind, var, spec) in self._form_vars.items():
            if kind == "bool":
                args[key] = bool(var.get())
                continue
            raw = var.get().strip()
            if raw == "":
                continue
            args[key] = raw
        self.exec_action(Action(tool.name, args), self.tool_out)

    # ================= Projects =================
    def _projects(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(bar, "Refresh", self._fill_projects).pack(side="left")
        self._btn(bar, "Start", lambda: self._project_action("project_start", True)).pack(side="left", padx=(6, 0))
        self._btn(bar, "Stop", lambda: self._project_action("project_stop", True)).pack(side="left", padx=(6, 0))
        self._btn(bar, "Open folder", lambda: self._project_action("project_open", True)).pack(side="left", padx=(6, 0))
        self._btn(bar, "Health (sab)", lambda: self._project_action("project_health", False)).pack(side="left", padx=(6, 0))

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        list_wrap, self.proj_list = self._scroll_list(body, width=44)
        list_wrap.pack(side="left", fill="both")
        out_wrap, self.proj_out = self._scroll_text(body, height=10)
        out_wrap.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self._fill_projects()

    def _fill_projects(self) -> None:
        from core.projects import ProjectRegistry

        try:
            items = ProjectRegistry().all()
        except Exception as e:
            self._show(self.proj_out, f"Registry nahi parh saka: {e}")
            return
        self.proj_list.delete(0, "end")
        for p in items:
            port = f":{p.port}" if p.port else ""
            self.proj_list.insert("end", f"{p.name[:26]:<28}{p.kind:<8}{port}")

    def _project_action(self, tool: str, needs_selection: bool) -> None:
        name = ""
        sel = self.proj_list.curselection()
        if sel:
            name = self.proj_list.get(sel[0]).split()[0]
        if needs_selection and not name:
            self._show(self.proj_out, "Pehle list se project chuno.")
            return
        args = {"name": name} if name else {}
        self.exec_action(Action(tool, args), self.proj_out)

    # ================= Routines =================
    def _routines(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(bar, "Refresh", self._fill_routines).pack(side="left")
        self._btn(bar, "Abhi chalao", self._routine_run).pack(side="left", padx=(6, 0))
        self._btn(bar, "Edit", self._routine_edit, AMBER, "white").pack(side="left", padx=(6, 0))
        self._btn(bar, "Hatao", self._routine_delete, RED, "white").pack(side="left", padx=(6, 0))
        self._edit_routine: str | None = None

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=16)
        list_wrap, self.rout_list = self._scroll_list(body, width=52)
        list_wrap.pack(side="left", fill="both", expand=True)
        out_wrap, self.rout_out = self._scroll_text(body, height=8)
        out_wrap.pack(side="left", fill="both", expand=True, padx=(10, 0))

        add = tk.Frame(parent, bg=CARD, padx=10, pady=10)
        add.pack(fill="x", padx=16, pady=14)
        tk.Label(add, text="Naya routine", bg=CARD, fg=AMBER,
                 font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=6, sticky="w")
        self.r_cmd = self._entry(add, "Kaam (jaise projects health)", 1, 0, 34)
        self.r_at = self._entry(add, "Roz kis waqt (09:00)", 1, 2, 12)
        self.r_every = self._entry(add, "Ya har kitne minute", 1, 4, 12)
        self._btn(add, "Add", self._routine_add, GREEN, "white", True).grid(row=1, column=6, padx=(8, 0))
        self._btn(add, "Save edit", self._routine_save_edit).grid(row=1, column=7, padx=(8, 0))
        self._fill_routines()

    def _entry(self, parent, label, row, col, width) -> tk.Entry:
        tk.Label(parent, text=label, bg=CARD, fg=MUTED, font=("Segoe UI", 8)).grid(
            row=row, column=col, sticky="w", padx=(0, 4))
        e = tk.Entry(parent, bg=ENTRY, fg=FG, insertbackground=FG, relief="flat",
                     width=width, font=("Consolas", 9))
        e.grid(row=row + 1, column=col, sticky="w", ipady=3, padx=(0, 10))
        return e

    def _fill_routines(self) -> None:
        from core.routines import RoutineStore, fmt_next

        try:
            items = RoutineStore().all()
        except Exception as e:
            self._show(self.rout_out, f"Routines nahi parh saka: {e}")
            return
        self.rout_list.delete(0, "end")
        for r in items:
            last = "-" if not r.last_ok else ("ok" if r.last_ok else "ERR")
            self.rout_list.insert(
                "end", f"{r.name[:16]:<18}{r.schedule_text():<16}{fmt_next(r.next_run()):<8}{last:<5}{r.command[:30]}")

    def _routine_add(self) -> None:
        cmd = self.r_cmd.get().strip()
        at = self.r_at.get().strip() or None
        every_raw = self.r_every.get().strip()
        if not cmd:
            self._show(self.rout_out, "Kaam likho (jaise 'projects health').")
            return
        if not at and not every_raw:
            self._show(self.rout_out, "Waqt do: roz ka waqt ya 'har kitne minute'.")
            return
        args = {"command": cmd}
        if at:
            args["at"] = at
        if every_raw:
            try:
                args["every"] = int(float(every_raw) * 60)
            except ValueError:
                self._show(self.rout_out, "Minutes ka number theek likho.")
                return
        self.exec_action(Action("routine_add", args), self.rout_out)
        self.app.root.after(600, self._fill_routines)

    def _routine_edit(self) -> None:
        """Chuni hui routine form mein bhar do — badlo, phir 'Save edit'."""
        from core.routines import RoutineStore

        name = self._routine_selected()
        if not name:
            self._show(self.rout_out, "Pehle routine chuno.")
            return
        r = RoutineStore().get(name)
        if not r:
            self._show(self.rout_out, f"'{name}' routine nahi mila.")
            return
        self._edit_routine = r.name
        every_txt = ""
        if r.every:
            every_txt = str(r.every // 60) if r.every % 60 == 0 else str(r.every)
        for ent, val in ((self.r_cmd, r.command), (self.r_at, r.at or ""), (self.r_every, every_txt)):
            ent.delete(0, "end")
            ent.insert(0, val)
        self._show(self.rout_out, f"Editing: {r.name} — form mein badlo, phir 'Save edit' dabao.")

    def _routine_save_edit(self) -> None:
        name = self._edit_routine or self._routine_selected()
        if not name:
            self._show(self.rout_out, "Pehle routine chuno aur 'Edit' dabao.")
            return
        args: dict = {"name": name}
        cmd = self.r_cmd.get().strip()
        at = self.r_at.get().strip()
        every_raw = self.r_every.get().strip()
        if cmd:
            args["command"] = cmd
        if at:
            args["at"] = at
        if every_raw:
            try:
                args["every"] = int(float(every_raw) * 60)
            except ValueError:
                self._show(self.rout_out, "Minutes ka number theek likho.")
                return
        if len(args) == 1:
            self._show(self.rout_out, "Kuch badalne ke liye command ya waqt likho.")
            return
        self.exec_action(Action("routine_update", args), self.rout_out)
        self._edit_routine = None
        self.app.root.after(600, self._fill_routines)

    def _routine_selected(self) -> str:
        sel = self.rout_list.curselection()
        return self.rout_list.get(sel[0]).split()[0] if sel else ""

    def _routine_run(self) -> None:
        name = self._routine_selected()
        if not name:
            self._show(self.rout_out, "Pehle routine chuno.")
            return
        self.exec_action(Action("routine_run", {"name": name}), self.rout_out)
        self.app.root.after(800, self._fill_routines)

    def _routine_delete(self) -> None:
        name = self._routine_selected()
        if not name:
            self._show(self.rout_out, "Pehle routine chuno.")
            return
        if not messagebox.askyesno("Buddy", f"'{name}' routine hata dein?", parent=self.app.root):
            return
        self.exec_action(Action("routine_remove", {"name": name}), self.rout_out)
        self.app.root.after(500, self._fill_routines)

    # ================= Memory =================
    def _memory(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(bar, "Refresh", self._fill_memory).pack(side="left")
        self._btn(bar, "Bhool jao", self._forget).pack(side="left", padx=(6, 0))
        self.mem_stats = tk.Label(bar, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.mem_stats.pack(side="right")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True, padx=16)
        list_wrap, self.fact_list = self._scroll_list(body, width=44)
        list_wrap.pack(side="left", fill="both", expand=True)
        out_wrap, self.hist_out = self._scroll_text(body, height=12)
        out_wrap.pack(side="left", fill="both", expand=True, padx=(10, 0))

        add = tk.Frame(parent, bg=CARD, padx=10, pady=10)
        add.pack(fill="x", padx=16, pady=14)
        tk.Label(add, text="Nayi yaad", bg=CARD, fg=AMBER,
                 font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=4, sticky="w")
        self.m_key = self._entry(add, "Key", 1, 0, 18)
        self.m_val = self._entry(add, "Value", 1, 2, 40)
        self._btn(add, "Yaad rakho", self._remember, GREEN, "white", True).grid(row=1, column=4, padx=(8, 0))
        self._fill_memory()

    def _fill_memory(self) -> None:
        from core.memory import safe_memory

        mem = safe_memory()
        self.fact_list.delete(0, "end")
        if not mem:
            self.mem_stats.configure(text="Memory band hai")
            return
        try:
            facts = mem.recall("", limit=200)
            stats = mem.stats()
            rows = mem.recent(30)
        except Exception as e:
            self._show(self.hist_out, f"Memory nahi parh saki: {e}")
            return
        for f in facts:
            self.fact_list.insert("end", f"{f['key'][:22]:<24}{str(f['value'])[:40]}")
        self.mem_stats.configure(
            text=f"{stats.get('facts', 0)} facts · {stats.get('history', 0)} history")
        lines = []
        for r in reversed(rows):
            ts = time.strftime("%d %b %H:%M", time.localtime(r["ts"]))
            what = r.get("tool") or (r.get("text") or "")[:44]
            flag = "ok " if r.get("ok") else "err"
            lines.append(f"{ts}  {flag}  {what}")
        self._show(self.hist_out, "\n".join(lines) or "History khali hai.")

    def _remember(self) -> None:
        key = self.m_key.get().strip()
        val = self.m_val.get().strip()
        if not val:
            self._show(self.hist_out, "Value likho.")
            return
        args = {"key": key or val, "value": val}
        self.exec_action(Action("remember", args), self.hist_out)
        self.app.root.after(500, self._fill_memory)

    def _forget(self) -> None:
        sel = self.fact_list.curselection()
        if not sel:
            self._show(self.hist_out, "Pehle koi yaad chuno.")
            return
        key = self.fact_list.get(sel[0]).split()[0]
        self.exec_action(Action("forget", {"key": key}), self.hist_out)
        self.app.root.after(500, self._fill_memory)

    # ================= Voice =================
    def _voice(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(bar, "Mic test shuru", self._mic_start, GREEN, "white", True).pack(side="left")
        self._btn(bar, "Band karo", self._mic_stop_now).pack(side="left", padx=(6, 0))
        self._btn(bar, "Doctor", self._doctor).pack(side="left", padx=(6, 0))
        self.voice_state = tk.Label(bar, text="mic band", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.voice_state.pack(side="right")

        self.voice_out = self._text(parent, height=18)
        self.voice_out.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self._show(self.voice_out,
                   "Mic test: 'buddy' bolo, phir kaam (jaise 'projects dikhao').\n"
                   "Yahan sirf dikhta hai ke suna kya — kuch chalta nahi.\n"
                   "Doctor: mic, engine, brain, memory, tray, hotkey sab check karta hai.")

    def _mic_start(self) -> None:
        if self._ear is not None:
            return
        from voice.local_ear import LocalEar

        ear = LocalEar()
        ok, err = ear.start()
        if not ok:
            self._show(self.voice_out, f"Mic start nahi hua: {err}", append=True)
            return
        self._ear = ear
        self._mic_stop.clear()
        self.voice_state.configure(text="sun raha hoon", fg=AMBER)
        self._show(self.voice_out, "— mic chalu —", append=True)
        threading.Thread(target=self._mic_loop, args=(ear,), daemon=True).start()

    def _mic_stop_now(self) -> None:
        self._mic_stop.set()
        ear, self._ear = self._ear, None
        if ear:
            ear.close()
        self.voice_state.configure(text="mic band", fg=MUTED)

    def _mic_loop(self, ear) -> None:
        from voice.local_ear import split_heard
        from voice.wake import VoiceStats, WakeMatcher, voice_config

        mode = "WAKE"
        matcher = WakeMatcher.from_config()
        stats = VoiceStats()
        try:
            ear.set_aliases(voice_config()["wake_aliases"])
        except Exception:
            pass
        while not self._mic_stop.is_set():
            payload = ear.command("WAKE" if mode == "WAKE" else "TASK", timeout=15)
            if self._mic_stop.is_set():
                break
            if payload.startswith("ERR"):
                self.app._post(lambda p=payload: self._mic_line(p))
                break
            if payload == "TIMEOUT":
                continue
            conf, text = split_heard(payload)
            if not text:
                continue
            conf_txt = f"  ({conf:.2f})" if conf >= 0 else ""
            if mode == "WAKE":
                res = matcher.judge(text, conf)
                kind = "wake" if res.kind == "wake" else ("confirm" if res.kind == "confirm" else "ignored")
                try:
                    stats.record(text, conf, kind, res.alias)
                except Exception:
                    pass
                hit = res.kind == "wake"
                tail = "" if hit else ("   (" + res.message + ")" if res.kind == "confirm" else "   (wake word nahi)")
                self.app._post(lambda t=text, c=conf_txt, x=tail: self._mic_line(f"[wake] suna: {t}{c}{x}"))
                if hit:
                    mode = "TASK"
            else:
                self.app._post(lambda t=text, c=conf_txt: self._mic_line(f"[kaam] suna: {t}{c}"))
                self.app._post(lambda t=text: self._mic_preview(t))
                mode = "WAKE"
        self.app._post(lambda: self.voice_state.configure(text="mic band", fg=MUTED))

    def _mic_line(self, text: str) -> None:
        self._show(self.voice_out, text, append=True)

    def _mic_preview(self, text: str) -> None:
        from brain import make_brain

        try:
            actions = make_brain().plan(text)
        except Exception as e:
            self._show(self.voice_out, f"        brain fail: {e}", append=True)
            return
        if not actions:
            self._show(self.voice_out, "        samajh nahi aya", append=True)
            return
        for a in actions[:5]:
            args = ", ".join(f"{k}={v}" for k, v in a.args.items())
            self._show(self.voice_out, f"        -> {a.tool}({args})" if args else f"        -> {a.tool}",
                       append=True)

    def _doctor(self) -> None:
        from ui.doctor import doctor

        self._show(self.voice_out, "Check chal raha hai...", append=True)

        def run():
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                try:
                    doctor()
                except Exception as e:
                    print(f"Doctor fail: {e}")
            return buf.getvalue()

        self._run(run, lambda text: self._show(self.voice_out, text if isinstance(text, str) else str(text)))

    # ================= Eyes (Phase 13.3 Approval Guard) =================
    def _eyes(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        self._btn(bar, "Status", self._eyes_status, GREEN, "white", True).pack(side="left")
        self._btn(bar, "Pause", lambda: self._eyes_do("approvals_pause", {"reason": "panel"})).pack(side="left", padx=(6, 0))
        self._btn(bar, "Resume", lambda: self._eyes_do("approvals_resume", {})).pack(side="left", padx=(6, 0))
        self._btn(bar, "Journal", self._eyes_journal).pack(side="left", padx=(6, 0))
        self._btn(bar, "Rules", lambda: self._eyes_do("approvals_rules_show", {})).pack(side="left", padx=(6, 0))
        self.eyes_state = tk.Label(bar, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.eyes_state.pack(side="right")

        self.eyes_out = self._text(parent, height=18)
        self.eyes_out.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self._show(self.eyes_out,
                   "Approval Guard (13.3): prompt text padh kar rules se match karta hai; default ASK (kuch click nahi).\n"
                   "Kill switch hotkey guard ko foran pause karta hai (config: kill_switch_hotkey).\n"
                   "Status | Pause | Resume | Journal | Rules")
        self._eyes_refresh_label()

    def _eyes_status(self) -> None:
        from core.approvals import status_text
        self._show(self.eyes_out, status_text())
        self._eyes_refresh_label()

    def _eyes_journal(self) -> None:
        from core.approvals import journal
        self._show(self.eyes_out, journal.format_tail(20))

    def _eyes_do(self, tool: str, args: dict) -> None:
        self.exec_action(Action(tool, args), self.eyes_out)
        self._eyes_refresh_label()

    def _eyes_refresh_label(self) -> None:
        try:
            from core.approvals import status
            st = status()
            state = ("paused: " + (st["paused_reason"] or "haan")) if st["paused"] else "chal raha hai (ask default)"
            self.eyes_state.configure(
                text=f"{state} | rules: {st['rules_count']} | legacy_allow: {'on' if st['legacy_allow'] else 'off'}")
        except Exception as e:
            try:
                self.eyes_state.configure(text=f"status fail: {e}")
            except Exception:
                pass

    # ================= Settings =================
    def _settings(self, parent):
        wrap = tk.Frame(parent, bg=BG)
        wrap.pack(fill="both", expand=True, padx=16, pady=14)

        def field(label, key, hint="", width=34):
            row = tk.Frame(wrap, bg=BG)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=label, bg=BG, fg=FG, width=18, anchor="w",
                     font=("Segoe UI", 9)).pack(side="left")
            val = cfg.get(key)
            if isinstance(val, (list, tuple)):
                val = ", ".join(str(x) for x in val)
            var = tk.StringVar(value="" if val is None else str(val))
            e = tk.Entry(row, textvariable=var, bg=ENTRY, fg=FG, insertbackground=FG,
                         relief="flat", width=width, font=("Consolas", 9))
            e.pack(side="left", ipady=3)
            if hint:
                tk.Label(row, text=hint, bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="left", padx=(8, 0))
            return var

        self.set_hotkey = field("Hotkey", "hotkey", "khali = band")
        self.hotkey_state = tk.Label(wrap, text="", bg=BG, fg=MUTED, anchor="w",
                                     justify="left", wraplength=760, font=("Segoe UI", 8))
        self.hotkey_state.pack(fill="x", pady=(0, 6))
        self._fill_hotkey_state()
        self.set_paths = field("Allowed paths", "allowed_paths", "comma se alag")
        self.set_titles = field("Allow titles", "allow_titles", "comma se alag, khali = default")

        row = tk.Frame(wrap, bg=BG)
        row.pack(fill="x", pady=(8, 4))
        tk.Label(row, text="Brain", bg=BG, fg=FG, width=18, anchor="w",
                 font=("Segoe UI", 9)).pack(side="left")
        self.set_brain = tk.StringVar(value=str(cfg.get("brain", "rule")))
        ttk.Combobox(row, textvariable=self.set_brain, values=("rule", "direct", "llm", "hybrid"),
                     state="readonly", width=12).pack(side="left")

        self.set_tray = tk.BooleanVar(value=bool(cfg.get("tray")))
        self.set_allow = tk.BooleanVar(value=bool(cfg.get("auto_allow")))
        self.set_confirm = tk.BooleanVar(value=bool(cfg.get("confirm_medium")))
        for text, var in (("Tray icon (window band karo to tray mein)", self.set_tray),
                          ("Allow dialogs khud continue karo (auto_allow)", self.set_allow),
                          ("Medium risk par bhi poochho", self.set_confirm)):
            tk.Checkbutton(wrap, text=text, variable=var, bg=BG, fg=FG, selectcolor=CARD,
                           activebackground=BG, activeforeground=FG, anchor="w",
                           highlightthickness=0, font=("Segoe UI", 9)).pack(fill="x", pady=1)

        btns = tk.Frame(wrap, bg=BG)
        btns.pack(fill="x", pady=(14, 0))
        self._btn(btns, "Save karo", self._save_settings, GREEN, "white", True).pack(side="left")
        self._btn(btns, "config.json kholo", self._open_config).pack(side="left", padx=(8, 0))
        self._btn(btns, "Desktop icon", self._desktop_icon).pack(side="left", padx=(8, 0))
        self.set_note = tk.Label(wrap, text="Hotkey aur tray badalne ke baad Buddy dobara kholna hoga.",
                                 bg=BG, fg=MUTED, font=("Segoe UI", 8), anchor="w")
        self.set_note.pack(fill="x", pady=(10, 0))

    def _fill_hotkey_state(self) -> None:
        """Settings tab: hotkey chal raha hai ya kisi aur app ne pakra hua hai."""
        from core.keys import pretty

        spec = str(getattr(self.app, "_hotkey_spec", "") or "")
        if not spec:
            self.hotkey_state.configure(text="Hotkey band hai (config.json: 'hotkey').", fg=MUTED)
            return
        hk = getattr(self.app, "_hotkey", None)
        if hk is None:
            self.hotkey_state.configure(
                text=(f"{pretty(spec)} — register nahi hua. Kisi aur app ne isay pakra hua hai. "
                      "config.json mein 'hotkey' badlo, ya check karo: "
                      "python main.py --hotkey-check ctrl+alt+j"),
                fg="#e07a76")
            return
        self.hotkey_state.configure(text=f"{pretty(spec)} — chal raha hai.", fg="#6fae7f")

    @staticmethod
    def _csv(value: str) -> list[str]:
        return [x.strip() for x in (value or "").split(",") if x.strip()]

    def _save_settings(self) -> None:
        hotkey = self.set_hotkey.get().strip()
        if hotkey:
            from core.keys import parse

            try:
                parse(hotkey)
            except ValueError as e:
                messagebox.showerror("Buddy", str(e), parent=self.app.root)
                return
        paths = self._csv(self.set_paths.get())
        if not paths:
            messagebox.showerror("Buddy", "Allowed paths khali nahi ho sakte.", parent=self.app.root)
            return
        cfg.set("hotkey", hotkey)
        cfg.set("allowed_paths", paths)
        cfg.set("allow_titles", self._csv(self.set_titles.get()))
        cfg.set("brain", self.set_brain.get() or "rule")
        cfg.set("tray", bool(self.set_tray.get()))
        cfg.set("auto_allow", bool(self.set_allow.get()))
        cfg.set("confirm_medium", bool(self.set_confirm.get()))
        try:
            path = cfg.save()
        except OSError as e:
            messagebox.showerror("Buddy", f"Save nahi hua: {e}", parent=self.app.root)
            return
        self.set_note.configure(text=f"Save ho gaya: {path}")
        self.app._write(f"Settings save: {path}")

    def _open_config(self) -> None:
        import os

        try:
            os.startfile(str(ROOT / "config.json"))  # noqa: S606 - apni hi file
        except OSError as e:
            messagebox.showerror("Buddy", f"Khul nahi saka: {e}", parent=self.app.root)

    def _desktop_icon(self) -> None:
        """Desktop par Buddy ka icon banao (dubara bhi)."""
        from ui.startup import desktop_shortcut_path, set_desktop_shortcut

        err = set_desktop_shortcut(True)
        if err:
            self.set_note.configure(text=f"Desktop icon: {err}")
            return
        link = desktop_shortcut_path()
        self.set_note.configure(text=f"Desktop icon taiyar: {link}")
        self.app._write(f"Desktop icon: {link}")
