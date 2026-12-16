"""Control panel (ui/panel.py) — bina asli window khole, Tk ke saath.

Panel har tab bana leta hai; ye tests sirf ye dekhte hain ke tab bane, tool form
theek bhare, aur galat input par saaf message aaye. Asli tool chalana (thread)
yahan nahi test hota — wo tests/test_core.py ka kaam hai.
"""
import tkinter as tk
import unittest
from unittest import mock

from core import registry
from ui.panel import Panel


class FakeService:
    listening = False
    mic_ok = False

    def status(self) -> str:
        return "Off"


class FakeApp:
    """BuddyApp jitna hi chehra — Panel ko isi ki zaroorat hai."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.main = tk.Frame(root)
        self.main.pack(fill="both", expand=True)
        self.service = FakeService()
        self.written: list[str] = []
        self.posted: list = []
        self.confirm_answer = True
        self.confirmed: list = []

    def _post(self, fn) -> None:
        self.posted.append(fn)

    def drain(self) -> None:
        while self.posted:
            self.posted.pop(0)()

    def _confirm(self, tool, args, risk) -> bool:
        self.confirmed.append((tool.name, args, risk))
        return self.confirm_answer

    def _write(self, text: str) -> None:
        self.written.append(text)

    def _hint_text(self) -> str:
        return "Ctrl+Alt+B — kahin se bhi jagao."

    # Home tab ke buttons inhi ko bulate hain.
    def turn_on(self) -> None:
        self.written.append("on")

    def turn_off(self) -> None:
        self.written.append("off")

    def lock_again(self) -> None:
        self.written.append("lock")


class PanelCase(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:  # display na ho to skip
            raise unittest.SkipTest(f"Tk nahi chala: {e}")
        self.root.withdraw()
        self.app = FakeApp(self.root)
        self._patches = [
            mock.patch.object(Panel, "_fill_projects", lambda self: None),
            mock.patch.object(Panel, "_fill_routines", lambda self: None),
            mock.patch.object(Panel, "_fill_memory", lambda self: None),
        ]
        for p in self._patches:
            p.start()
        self.panel = Panel(self.app)

    def tearDown(self):
        for p in self._patches:
            p.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _wait(self, cond, timeout: float = 5.0) -> bool:
        """Thread se aaya result drain karo jab tak cond sach na ho."""
        import time

        end = time.time() + timeout
        while time.time() < end:
            self.app.drain()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def _select(self, name: str) -> None:
        """List se tool chuno (jaise user click karta hai)."""
        self.panel._fill_tools(name)
        for i, tool in enumerate(self.panel._tool_index):
            if tool.name == name:
                self.panel.tool_list.selection_clear(0, "end")
                self.panel.tool_list.selection_set(i)
                self.panel._tool_selected()
                return
        self.fail(f"{name} list mein nahi mila")


class TestTabs(PanelCase):
    def test_all_tabs_bane(self):
        self.assertEqual(
            list(self.panel.tabs),
            ["Home", "Tools", "Projects", "Routines", "Memory", "Voice", "Eyes", "Settings"],
        )

    def test_eyes_tab_status(self):
        self.panel._eyes_status()
        self.assertIn("Approval Guard", self.panel.eyes_out.get("1.0", "end"))
        self.assertIn("legacy_allow", self.panel.eyes_state.cget("text"))

    def test_eyes_journal(self):
        from core.approvals import journal

        with mock.patch.object(journal, "format_tail", return_value="(test journal)"):
            self.panel._eyes_journal()
        self.assertIn("(test journal)", self.panel.eyes_out.get("1.0", "end"))

    def test_jump_tab_badalti_hai(self):
        self.panel._jump("Memory")
        self.assertEqual(self.panel._tab_name(), "Memory")

    def test_update_status_label_bharta_hai(self):
        self.panel.update_status()
        self.assertEqual(self.panel.home_status.cget("text"), "Off")
        self.assertIn("Ctrl+Alt+B", self.panel.home_sub.cget("text"))


class TestToolForm(PanelCase):
    def test_list_khali_query_par_sab_tools(self):
        self.panel._fill_tools("")
        self.assertEqual(len(self.panel._tool_index), len(registry.all_tools()))

    def test_filter_sirf_matching_tools(self):
        self.panel._fill_tools("window")
        self.assertTrue(self.panel._tool_index)
        for t in self.panel._tool_index:
            haystack = (t.name + " " + t.description).lower()
            self.assertIn("window", haystack)

    def test_required_arg_form_mein_aata_hai(self):
        self._select("send_keys")
        self.assertIn("keys", self.panel._form_vars)
        kind, var, spec = self.panel._form_vars["keys"]
        self.assertEqual(kind, "str")
        self.assertTrue(spec.get("required"))

    def test_khali_required_arg_par_saaf_error(self):
        self._select("send_keys")
        self.panel._run_selected()
        out = self.panel.tool_out.get("1.0", "end")
        self.assertIn("keys", out)
        self.assertEqual(self.app.posted, [])  # kuch chala hi nahi

    def test_bool_arg_checkbox_banta_hai(self):
        bools = [t for t in registry.all_tools()
                 if any(s.get("type") == "bool" for s in t.args_schema.values())]
        if not bools:
            self.skipTest("koi bool arg wala tool nahi")
        tool = bools[0]
        self._select(tool.name)
        kinds = {k: v[0] for k, v in self.panel._form_vars.items()}
        self.assertIn("bool", kinds.values())

    def test_unknown_tool_saaf_message(self):
        from core.models import Action

        self.panel.exec_action(Action("aisa-koi-tool-nahi", {}), self.panel.tool_out)
        self.assertIn("Unknown tool", self.panel.tool_out.get("1.0", "end"))


class TestActionPath(PanelCase):
    def test_echo_chalta_hai_aur_output_dikhta_hai(self):
        from core.models import Action

        self.panel.exec_action(Action("echo", {"text": "salam buddy"}), self.panel.tool_out)
        box = self.panel.tool_out
        self.assertTrue(self._wait(lambda: "salam buddy" in box.get("1.0", "end")))

    def test_cancel_par_kuch_nahi_chalta(self):
        from core.models import Action

        self.app.confirm_answer = False
        # dangerous tool: policy poochhe gi, hum "nahi" kehte hain
        self.panel.exec_action(Action("window_close", {"match": "Buddy"}), self.panel.tool_out)
        self.app.drain()
        out = self.panel.tool_out.get("1.0", "end")
        self.assertIn("Cancel", out)
        self.assertEqual(len(self.app.confirmed), 1)


class TestHelpers(PanelCase):
    def test_csv_safai(self):
        self.assertEqual(Panel._csv(" a, b ,,c "), ["a", "b", "c"])
        self.assertEqual(Panel._csv(""), [])

    def test_show_append_versus_replace(self):
        box = self.panel.tool_out
        Panel._show(box, "pehla")
        Panel._show(box, "dusra", append=True)
        text = box.get("1.0", "end").strip().splitlines()
        self.assertEqual(text, ["pehla", "dusra"])
        Panel._show(box, "naya")
        self.assertEqual(box.get("1.0", "end").strip(), "naya")

    def test_show_result_ok_aur_error(self):
        from core.models import Result

        box = self.panel.tool_out
        self.panel._show_result(box, Result(ok=True, output="ho gaya"))
        self.assertIn("ho gaya", box.get("1.0", "end"))
        self.panel._show_result(box, Result(ok=False, output="", error="phat gaya"))
        self.assertIn("[ERR] phat gaya", box.get("1.0", "end"))
        self.panel._show_result(box, RuntimeError("boom"))
        self.assertIn("RuntimeError: boom", box.get("1.0", "end"))


if __name__ == "__main__":
    unittest.main()
