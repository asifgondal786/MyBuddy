"""Local Buddy window. On, off, password, and Windows startup live here."""
from __future__ import annotations

import os
import queue
import tkinter as tk
from tkinter import messagebox, simpledialog

from core.config import cfg
from ui.auth import check_password, has_password, set_password
from ui.hotkey import Hotkey, pretty as hotkey_pretty
from ui.service import BuddyService
from ui.startup import ensure_startup_default, set_startup, startup_enabled
from ui.tray import Tray
from voice.local_ear import split_heard

BG = "#161616"
CARD = "#222222"
FG = "#f4f4f4"
MUTED = "#9a9a9a"
GREEN = "#2f7d46"
RED = "#8a3a36"
AMBER = "#c4922a"
ENTRY = "#2c2c2c"


class BuddyApp:
    def __init__(self) -> None:
        self.service = BuddyService()
        self.root = tk.Tk()
        self.root.title("Buddy")
        self.root.geometry("480x700")
        self.root.minsize(420, 560)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._ui_q: queue.Queue = queue.Queue()
        self._tray: Tray | None = None
        self._hotkey: Hotkey | None = None
        self._hotkey_spec = str(cfg.get("hotkey") or "")
        err = ensure_startup_default()
        self._startup_note = err or ""
        self.status_var = tk.StringVar(value="Locked")
        self.startup_var = tk.BooleanVar(value=startup_enabled())
        self._build()
        if has_password():
            self._show_lock(setup=False)
        else:
            self._show_lock(setup=True)
        self._start_tray()
        self._start_hotkey()
        self.hint_label.configure(text=self._hint_text())
        self.root.after(120, self._poll)

    def run(self) -> None:
        self.root.mainloop()

    def _build(self) -> None:
        self.lock = tk.Frame(self.root, bg=BG)
        self.main = tk.Frame(self.root, bg=BG)
        self._build_lock()
        self._build_main()

    def _build_lock(self) -> None:
        f = self.lock
        tk.Label(f, text="BUDDY", bg=BG, fg=AMBER, font=("Segoe UI", 28, "bold")).pack(pady=(48, 4))
        self.lock_hint = tk.Label(f, text="", bg=BG, fg=MUTED, font=("Segoe UI", 11), wraplength=400)
        self.lock_hint.pack(pady=(0, 24))
        box = tk.Frame(f, bg=CARD, padx=20, pady=20)
        box.pack(padx=28, fill="x")
        tk.Label(box, text="Password", bg=CARD, fg=FG, font=("Segoe UI", 10)).pack(anchor="w")
        self.pw = tk.Entry(box, show="*", bg=ENTRY, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 12))
        self.pw.pack(fill="x", pady=(4, 10), ipady=6)
        self.pw.bind("<Return>", lambda _e: self._submit_password())
        self.confirm_label = tk.Label(box, text="Password dobara", bg=CARD, fg=FG, font=("Segoe UI", 10))
        self.confirm = tk.Entry(box, show="*", bg=ENTRY, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 12))
        self.confirm.bind("<Return>", lambda _e: self._submit_password())
        self.lock_error = tk.Label(box, text="", bg=CARD, fg="#e07a76", font=("Segoe UI", 10), wraplength=360)
        self.lock_button = tk.Button(
            box, text="Unlock", command=self._submit_password,
            bg=GREEN, fg="white", activebackground=GREEN, activeforeground="white",
            relief="flat", font=("Segoe UI", 12, "bold"), padx=12, pady=8, cursor="hand2",
        )
        # confirm + error + button ka order _show_lock mein set hota hai.

    def _build_main(self) -> None:
        f = self.main
        head = tk.Frame(f, bg=BG)
        head.pack(fill="x", padx=20, pady=(18, 0))
        tk.Label(head, text="BUDDY", bg=BG, fg=AMBER, font=("Segoe UI", 20, "bold")).pack(side="left")
        tk.Label(head, text="local PC", bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(8, 0), pady=(8, 0))
        self.status_label = tk.Label(
            f, textvariable=self.status_var, bg=BG, fg=FG, font=("Segoe UI", 16, "bold"), anchor="w"
        )
        self.status_label.pack(fill="x", padx=20, pady=(12, 0))
        tk.Label(
            f, text="BUDDY kehte hi kaam shuru. Us se pehle standby.",
            bg=BG, fg=MUTED, font=("Segoe UI", 10), anchor="w",
        ).pack(fill="x", padx=20, pady=(2, 2))
        self.hint_label = tk.Label(
            f, text=self._hint_text(), bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="w",
        )
        self.hint_label.pack(fill="x", padx=20, pady=(0, 10))

        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", padx=20)
        self.on_btn = tk.Button(
            row, text="On", command=self.turn_on, bg=GREEN, fg="white",
            activebackground=GREEN, activeforeground="white", relief="flat",
            font=("Segoe UI", 12, "bold"), padx=18, pady=8, cursor="hand2",
        )
        self.on_btn.pack(side="left")
        self.off_btn = tk.Button(
            row, text="Off", command=self.turn_off, bg=RED, fg="white",
            activebackground=RED, activeforeground="white", relief="flat",
            font=("Segoe UI", 12, "bold"), padx=18, pady=8, cursor="hand2",
        )
        self.off_btn.pack(side="left", padx=(8, 0))
        tk.Button(
            row, text="Lock", command=self.lock_again, bg=CARD, fg=FG,
            activebackground=CARD, activeforeground=FG, relief="flat",
            font=("Segoe UI", 11), padx=14, pady=8, cursor="hand2",
        ).pack(side="right")

        tk.Checkbutton(
            f, text="Windows start hote hi ye window kholo",
            variable=self.startup_var, command=self._toggle_startup,
            bg=BG, fg=FG, selectcolor=CARD, activebackground=BG, activeforeground=FG,
            font=("Segoe UI", 10),
        ).pack(anchor="w", padx=18, pady=(12, 4))

        self.log = tk.Text(
            f, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
            font=("Consolas", 10), wrap="word", height=16, padx=10, pady=10,
        )
        self.log.pack(fill="both", expand=True, padx=20, pady=(4, 8))
        self.log.configure(state="disabled")

        type_row = tk.Frame(f, bg=BG)
        type_row.pack(fill="x", padx=20, pady=(0, 8))
        self.typed = tk.Entry(
            type_row, bg=ENTRY, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 11)
        )
        self.typed.pack(side="left", fill="x", expand=True, ipady=6)
        self.typed.bind("<Return>", lambda _e: self._send_typed())
        tk.Button(
            type_row, text="Send", command=self._send_typed, bg=AMBER, fg="#1a1a1a",
            activebackground=AMBER, relief="flat", font=("Segoe UI", 10, "bold"),
            padx=12, pady=6, cursor="hand2",
        ).pack(side="left", padx=(8, 0))

        foot = tk.Frame(f, bg=BG)
        foot.pack(fill="x", padx=20, pady=(0, 16))
        tk.Button(
            foot, text="Password badlo", command=self.change_password, bg=CARD, fg=FG,
            activebackground=CARD, activeforeground=FG, relief="flat", font=("Segoe UI", 10),
            padx=10, pady=6, cursor="hand2",
        ).pack(side="left")
        tk.Button(
            foot, text="Quit", command=self.quit, bg=CARD, fg=FG,
            activebackground=CARD, activeforeground=FG, relief="flat", font=("Segoe UI", 10),
            padx=10, pady=6, cursor="hand2",
        ).pack(side="right")

    def _show_lock(self, setup: bool) -> None:
        self._setup = setup
        self.main.pack_forget()
        self.lock.pack(fill="both", expand=True)
        self.pw.delete(0, "end")
        self.confirm.delete(0, "end")
        self.lock_error.configure(text="")
        if setup:
            self.lock_hint.configure(text="Pehli dafa password set karo. Ye sirf is PC pe rehta hai.")
            self.confirm_label.pack(anchor="w", pady=(0, 0))
            self.confirm.pack(fill="x", pady=(4, 0), ipady=6)
            self.lock_button.configure(text="Password set karo")
        else:
            self.lock_hint.configure(text="Password do. Uske baad sunna shuru ho jayega.")
            self.confirm.pack_forget()
            self.confirm_label.pack_forget()
            self.lock_button.configure(text="Unlock")
        # Pack order = screen order. Dobara pack karne se widget neeche chala jata hai.
        self.lock_error.pack(anchor="w", pady=(8, 0))
        self.lock_button.pack(fill="x", pady=(12, 0))
        self.pw.focus_set()

    def _show_main(self) -> None:
        self.lock.pack_forget()
        self.main.pack(fill="both", expand=True)
        self._refresh_status()
        if self._startup_note:
            self._write(self._startup_note)
            self._startup_note = ""

    def _submit_password(self) -> None:
        password = self.pw.get()
        try:
            if self._setup:
                if password != self.confirm.get():
                    self.lock_error.configure(text="Dono passwords same nahi.")
                    return
                set_password(password)
                note = set_startup(True)
                self.startup_var.set(startup_enabled())
                if note:
                    self._startup_note = note
            elif not check_password(password):
                self.lock_error.configure(text="Password galat hai.")
                return
        except ValueError as exc:
            self.lock_error.configure(text=str(exc))
            return
        self.pw.delete(0, "end")
        self.confirm.delete(0, "end")
        self._show_main()
        self.turn_on()

    def turn_on(self) -> None:
        self.status_var.set("Mic shuru ho raha hai...")
        self.root.update_idletasks()
        err = self.service.start()
        self._refresh_status()
        self._write("On. Standby pe hai. BUDDY kaho, phir kaam bolo.")
        self._write("Type bhi chalega: buddy echo salam")
        recap = self.service.recap(3)
        if recap:
            self._write("Pichhli dafa: " + " | ".join(recap))
        from core.routines import RoutineStore

        active = [r for r in RoutineStore().all() if r.enabled]
        if active:
            self._write(f"Routines: {len(active)} active — 'routines dikhao' se list.")
        if err:
            self._write("Mic: " + err)

    def turn_off(self) -> None:
        self.service.stop()
        self._refresh_status()
        self._write("Off. Mic band.")

    def lock_again(self) -> None:
        self.service.stop()
        self._show_lock(setup=False)

    def _hint_text(self) -> str:
        spec = hotkey_pretty(self._hotkey_spec) if self._hotkey else ""
        if spec and self._tray:
            return f"{spec} — kahin se bhi jagao. Window band karo to tray mein."
        if spec:
            return f"{spec} — kahin se bhi jagao."
        if self._tray:
            return "Window band karo to tray mein chala jayega."
        return "Window band karo to Buddy band ho jayega."

    # ---------- tray + global hotkey ----------
    def _post(self, fn) -> None:
        """Tray/hotkey thread se Tk thread par callback bhejo."""
        self._ui_q.put(fn)

    def _start_tray(self) -> None:
        if os.name != "nt" or not cfg.get("tray"):
            return
        items = [
            ("Kholo", self._show_window),
            ("On", self.turn_on),
            ("Off", self.turn_off),
            ("Lock", self.lock_again),
            ("-", None),
            ("Quit", self.quit),
        ]
        tray = Tray(items=items, post=self._post, on_left_click=self._show_window)
        err = tray.start()
        if err:
            self._write("Tray: " + err)
            return
        self._tray = tray

    def _start_hotkey(self) -> None:
        if os.name != "nt" or not self._hotkey_spec:
            return
        try:
            hk = Hotkey(self._hotkey_spec, on_press=lambda: self._post(self._hotkey_pressed))
        except ValueError as e:
            self._write(f"Hotkey: {e}")
            return
        err = hk.start()
        if err:
            self._write("Hotkey: " + err)
            return
        self._hotkey = hk

    def _hotkey_pressed(self) -> None:
        self._show_window()
        if not self.service.listening:
            self.turn_on()

    def _show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))
        if self.lock.winfo_ismapped():
            self.pw.focus_set()

    def _on_close(self) -> None:
        """Bina tray ke band karna hi hoga; tray ho to chhup jao aur chalta raho."""
        if not self._tray:
            self.quit()
            return
        self.root.withdraw()
        back = hotkey_pretty(self._hotkey_spec) if self._hotkey else "tray icon"
        self._tray.notify("Buddy", f"Chalta rahega. Wapas: {back}.")

    def quit(self) -> None:
        if self._hotkey:
            self._hotkey.stop()
            self._hotkey = None
        if self._tray:
            self._tray.stop()
            self._tray = None
        self.service.stop()
        self.root.destroy()

    def _toggle_startup(self) -> None:
        err = set_startup(bool(self.startup_var.get()))
        self.startup_var.set(startup_enabled())
        if err:
            self._write("Startup shortcut: " + err)
        elif self.startup_var.get():
            self._write("Windows start pe window khulegi.")
        else:
            self._write("Windows start pe nahi khulegi.")

    def _send_typed(self) -> None:
        text = self.typed.get().strip()
        self.typed.delete(0, "end")
        if not text:
            return
        self._write("> " + text)
        for line in self.service.handle_text(text, src="kb", confirm=self._confirm):
            self._write(line)
        self.service.poke_mode()
        self._refresh_status()

    def _poll(self) -> None:
        while True:
            try:
                fn = self._ui_q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except tk.TclError:
                return
            except Exception as exc:  # tray/hotkey se aaya callback kharab ho to window na mare
                self._write(f"UI callback: {type(exc).__name__}: {exc}")
        if self.service.listening:
            for payload in self.service.drain_mic():
                self._on_mic(payload)
            for line in self.service.drain_routines():
                self._write(line)
        try:
            self.root.after(120, self._poll)
        except tk.TclError:
            return

    def _on_mic(self, payload: str) -> None:
        if not self.service.listening:
            return
        if payload == "TIMEOUT":
            self.service.poke_mode()
            return
        if payload.startswith("ERR"):
            self.service.mic_ok = False
            self._write(payload.removeprefix("ERR ").strip() or "Mic band ho gaya.")
            self._refresh_status()
            return
        if not payload.startswith("HEARD "):
            return
        conf, text = split_heard(payload)
        if not text:
            return
        self._write("Suna: " + text + (f"   [shak {conf:.2f}]" if 0 <= conf < 0.5 else ""))
        for line in self.service.handle_text(text, src="mic", confirm=self._confirm):
            self._write(line)
        self.service.poke_mode()
        self._refresh_status()

    def _confirm(self, tool, args, risk) -> bool:
        return messagebox.askyesno(
            "Buddy",
            f"{risk.value.upper()} action\n{tool.name} {args}\n\nAllow?",
            parent=self.root,
        )

    def change_password(self) -> None:
        old = simpledialog.askstring("Buddy", "Purana password", show="*", parent=self.root)
        if old is None:
            return
        if not check_password(old):
            messagebox.showerror("Buddy", "Purana password galat hai.", parent=self.root)
            return
        new = simpledialog.askstring("Buddy", "Naya password", show="*", parent=self.root)
        if new is None:
            return
        again = simpledialog.askstring("Buddy", "Naya password dobara", show="*", parent=self.root)
        if again is None:
            return
        if new != again:
            messagebox.showerror("Buddy", "Dono naye passwords same nahi.", parent=self.root)
            return
        try:
            set_password(new)
        except ValueError as exc:
            messagebox.showerror("Buddy", str(exc), parent=self.root)
            return
        self._write("Password badal gaya.")

    def _refresh_status(self) -> None:
        self.status_var.set(self.service.status())

    def _write(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if len(text) > 4000:
            text = text[:4000] + "\n…"
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
