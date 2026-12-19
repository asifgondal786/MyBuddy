"""Step 14.0 tests: ledger parser, doctor 'Ab kya karna baqi hai', ask/deny/default rules."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import ledger
from core.approvals import rules as R

ROOT = Path(__file__).resolve().parent.parent

SAMPLE = """# USER TODO

## Open items

### T1 — Secrets rotate karo (zaroori)
- **Kaam:** tokens rotate karo
  aur settings se hatao.
- **Kyun:** plaintext hain.
- **Status:** open

### T9 — Index review (behtar)
- **Kaam:** roots dekho
- **Status:** open — agent ne roots set kiye

### T15 — Ollama (optional)
- **Kaam:** chhota model pull karo
- **Status:** open

### T7 — Rules (behtar)
- **Kaam:** allow rules add karo
- **Status:** done

### T8 — Live test (ajeeb)
- **Kaam:** journal dekho
- **Status:** open

## Done

### T2 — Hotkey — **DONE**
- **Status:** done
"""


class LedgerParseTests(unittest.TestCase):
    def setUp(self):
        self.items = ledger.parse(SAMPLE)
        self.by_id = {it.id: it for it in self.items}

    def test_all_headings_parsed(self):
        self.assertEqual([it.id for it in self.items], ["T1", "T9", "T15", "T7", "T8"])

    def test_title_priority_stripped(self):
        self.assertEqual(self.by_id["T1"].title, "Secrets rotate karo")
        self.assertEqual(self.by_id["T1"].priority, "zaroori")
        self.assertEqual(self.by_id["T9"].priority, "behtar")
        self.assertEqual(self.by_id["T15"].priority, "optional")

    def test_unknown_priority_defaults_behtar(self):
        self.assertEqual(self.by_id["T8"].priority, "behtar")
        self.assertEqual(self.by_id["T8"].title, "Live test (ajeeb)")

    def test_kaam_continuation_joined(self):
        self.assertEqual(self.by_id["T1"].kaam, "tokens rotate karo aur settings se hatao.")

    def test_status_parsed(self):
        self.assertTrue(self.by_id["T9"].status.startswith("open — agent"))
        self.assertEqual(self.by_id["T15"].status, "open")

    def test_done_section_ignored(self):
        self.assertNotIn("T2", self.by_id)

    def test_is_open(self):
        self.assertTrue(self.by_id["T1"].is_open)
        self.assertFalse(self.by_id["T7"].is_open)

    def test_open_items_sorted_by_priority_stable(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "todo.md"
            p.write_text(SAMPLE, encoding="utf-8")
            opened = ledger.open_items(p)
        self.assertEqual([it.id for it in opened], ["T1", "T9", "T8", "T15"])

    def test_counts(self):
        c = ledger.counts(self.items)
        self.assertEqual(c, {"zaroori": 1, "behtar": 3, "optional": 1})

    def test_summary_lines(self):
        lines = ledger.summary_lines(self.items[:2])
        self.assertEqual(lines[0], "[zaroori] T1 — Secrets rotate karo — tokens rotate karo aur settings se hatao.")
        self.assertTrue(lines[1].startswith("[behtar] T9 — Index review — roots dekho"))

    def test_short_kaam_truncated(self):
        it = ledger.LedgerItem(id="T1", title="x", kaam="word " * 50)
        self.assertLessEqual(len(it.short_kaam), 80)
        self.assertTrue(it.short_kaam.endswith("..."))

    def test_short_kaam_whitespace_collapsed(self):
        it = ledger.LedgerItem(id="T1", title="x", kaam="a\n  b\t c")
        self.assertEqual(it.short_kaam, "a b c")


class LedgerEdgeTests(unittest.TestCase):
    def test_no_open_section(self):
        self.assertEqual(ledger.parse("# TODO\n## Done\n### T1 — x (zaroori)\n"), [])

    def test_empty_text(self):
        self.assertEqual(ledger.parse(""), [])

    def test_open_section_to_eof_without_done(self):
        text = "## Open items\n### T3 — A (optional)\n- **Status:** open\n"
        items = ledger.parse(text)
        self.assertEqual([(i.id, i.priority) for i in items], [("T3", "optional")])

    def test_status_missing_defaults_open(self):
        items = ledger.parse("## Open items\n### T4 — B (behtar)\n- **Kaam:** kuch\n")
        self.assertEqual(items[0].status, "open")
        self.assertTrue(items[0].is_open)

    def test_missing_file_returns_empty(self):
        self.assertEqual(ledger.load(Path(tempfile.gettempdir()) / "nope_xyz_123" / "todo.md"), [])
        self.assertEqual(ledger.open_items(Path(tempfile.gettempdir()) / "nope_xyz_123" / "todo.md"), [])

    def test_load_real_file(self):
        p = ROOT / "docs" / "USER_TODO.md"
        self.assertTrue(p.exists())
        items = ledger.load()
        ids = [it.id for it in items]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith("T") and i[1:].isdigit() for i in ids))
        opened = ledger.open_items()
        ranks = [ledger.PRIORITY_ORDER.index(it.priority) for it in opened]
        self.assertEqual(ranks, sorted(ranks))

    def test_real_file_has_phase14_items(self):
        text = (ROOT / "docs" / "USER_TODO.md").read_text(encoding="utf-8")
        for tid in ("T12", "T13", "T14", "T15", "T16", "T17"):
            self.assertIn(tid, text)


class DoctorTodoSectionTests(unittest.TestCase):
    def _run(self, text: str):
        from ui import doctor

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "USER_TODO.md"
            p.write_text(text, encoding="utf-8")
            with mock.patch("core.ledger.todo_path", return_value=p):
                return doctor.todo_section()

    def test_zaroori_open_sets_warning(self):
        ok, label, detail, lines = self._run(SAMPLE)
        self.assertIsNone(ok)
        self.assertEqual(label, "user todo")
        self.assertIn("zaroori 1", detail)
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[0].startswith("[zaroori] T1"))

    def test_only_behtar_ok(self):
        text = "## Open items\n### T9 — A (behtar)\n- **Status:** open\n"
        ok, _, detail, lines = self._run(text)
        self.assertIs(ok, True)
        self.assertIn("behtar 1", detail)
        self.assertEqual(len(lines), 1)

    def test_empty_ledger_says_done(self):
        ok, _, detail, lines = self._run("# TODO\n## Open items\n\n## Done\n")
        self.assertIs(ok, True)
        self.assertIn("sab done", detail)
        self.assertEqual(lines, [])

    def test_doctor_source_has_section_and_ollama_hint(self):
        src = (ROOT / "ui" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn("Ab kya karna baqi hai", src)
        self.assertIn("USER_TODO T15", src)
        self.assertIn("koi masla nahi", src)


class AskRuleTests(unittest.TestCase):
    def test_validate_ask_rule_ok(self):
        self.assertEqual(R.validate_rule({"id": "ask-git-commit", "action": "ask",
                                          "command": r"\bgit commit\b"}), [])

    def test_validate_ask_needs_command_or_prompt(self):
        errs = R.validate_rule({"id": "ask-x", "action": "ask"})
        self.assertTrue(any("command ya prompt" in e for e in errs))

    def test_validate_ask_bad_regex(self):
        errs = R.validate_rule({"id": "ask-x", "action": "ask", "command": "("})
        self.assertTrue(any("regex" in e for e in errs))

    def test_validate_unknown_action_still_invalid(self):
        errs = R.validate_rule({"id": "x", "action": "maybe", "command": r"^pytest\b"})
        self.assertTrue(any("action" in e for e in errs))

    def test_ask_overrides_allow(self):
        rl = [R.parse_rule({"id": "allow-pytest", "action": "allow", "command": r"^pytest\b"}),
              R.parse_rule({"id": "ask-pytest", "action": "ask", "command": r"^pytest\b"})]
        d = R.evaluate(rl, "pytest -q")
        self.assertEqual((d.action, d.rule_id), ("ask", "ask-pytest"))

    def test_deny_beats_ask(self):
        rl = [R.parse_rule({"id": "ask-push", "action": "ask", "command": r"\bgit push\b"}),
              R.parse_rule({"id": "deny-push", "action": "deny", "command": r"\bgit push\b"})]
        d = R.evaluate(rl, "git push origin main")
        self.assertEqual((d.action, d.rule_id), ("deny", "deny-push"))

    def test_ask_without_allow_still_ask(self):
        rl = [R.parse_rule({"id": "ask-commit", "action": "ask", "command": r"\bgit commit\b"})]
        d = R.evaluate(rl, "git commit -m x")
        self.assertEqual(d.action, "ask")
        self.assertEqual(d.rule_id, "ask-commit")

    def test_chain_with_ask_part_is_ask(self):
        rl = [R.parse_rule({"id": "allow-pytest", "action": "allow", "command": r"^pytest\b"}),
              R.parse_rule({"id": "ask-commit", "action": "ask", "command": r"\bgit commit\b"})]
        d = R.evaluate(rl, "pytest -q && git commit -m x")
        self.assertEqual(d.action, "ask")

    def test_prompt_only_ask_rule(self):
        rl = [R.parse_rule({"id": "ask-anything", "action": "ask", "prompt": r"run this command\?"})]
        d = R.evaluate(rl, "Run this command?")
        self.assertEqual((d.action, d.rule_id), ("ask", "ask-anything"))

    def test_ask_rule_source_filter(self):
        rl = [R.parse_rule({"id": "ask-copilot", "action": "ask", "command": r"\bgit commit\b",
                            "source": ["copilot"]})]
        self.assertEqual(R.evaluate(rl, "git commit -m x", "copilot").action, "ask")
        self.assertEqual(R.evaluate(rl, "git commit -m x", "cline").rule_id, "")

    def test_lint_ask_rule_clean(self):
        self.assertEqual(R.lint_rule(R.parse_rule({"id": "a", "action": "ask", "command": r"\bgit commit\b"})), [])


class DefaultPolicyTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.p = Path(self.td.name) / "rules.json"

    def tearDown(self):
        self.td.cleanup()

    def _load(self, doc: dict):
        self.p.write_text(json.dumps(doc), encoding="utf-8")
        return R.load_rules(self.p)

    def test_default_ask_accepted(self):
        rl, errs = self._load({"version": 1, "default": "ask", "rules": [
            {"id": "d", "action": "deny", "command": r"\bgit push\b"}]})
        self.assertEqual((len(rl), errs), (1, []))

    def test_default_allow_is_error_and_ignored(self):
        rl, errs = self._load({"version": 1, "default": "allow", "rules": [
            {"id": "a", "action": "allow", "command": r"^pytest\b"}]})
        self.assertEqual(len(rl), 1)
        self.assertTrue(any("default" in e for e in errs))
        # default "allow" kabhi apply nahi hota: bina rule match ke ask hi rehta hai
        self.assertEqual(R.evaluate(rl, "ruff check").action, "ask")

    def test_default_other_value_is_error(self):
        _, errs = self._load({"version": 1, "default": "deny", "rules": []})
        self.assertTrue(any("default" in e for e in errs))

    def test_default_ask_only_ask_deny_file(self):
        rl, errs = self._load({"version": 1, "default": "ask", "rules": [
            {"id": "ask-c", "action": "ask", "command": r"\bgit commit\b"},
            {"id": "deny-p", "action": "deny", "command": r"\bgit push\b"}]})
        self.assertEqual(errs, [])
        self.assertEqual(sorted(r.action for r in rl), ["ask", "deny"])
        self.assertEqual(R.evaluate(rl, "pytest -q").action, "ask")
        self.assertEqual(R.evaluate(rl, "git push").action, "deny")
        self.assertEqual(R.evaluate(rl, "git commit -m x").action, "ask")

    def test_add_rule_ask_roundtrip(self):
        R.add_rule({"id": "ask-c", "action": "ask", "command": r"\bgit commit\b"}, self.p)
        rl, errs = R.load_rules(self.p)
        self.assertEqual(errs, [])
        self.assertEqual(rl[0].action, "ask")


class NAStatusTests(unittest.TestCase):
    def test_na_status_open_nahi(self):
        for st in ("N/A", "N/A — local-only", "n/a", "not applicable", "skip"):
            self.assertFalse(ledger.LedgerItem(id="T1", title="x", status=st).is_open, st)
        for st in ("open", "open — baqi", ""):
            self.assertTrue(ledger.LedgerItem(id="T4", title="x", status=st).is_open, st)

    def test_na_item_open_section_mein_bhi_open_nahi(self):
        text = "## Open items\n### T1 — Secrets (zaroori)\n- **Status:** N/A — local-only\n"
        items = ledger.parse(text)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0].is_open)


class RealLedgerT1Tests(unittest.TestCase):
    def test_t1_open_items_mein_nahi(self):
        opened = ledger.open_items()
        ids = [it.id for it in opened]
        self.assertNotIn("T1", ids)
        self.assertNotIn("zaroori", [it.priority for it in opened])
        self.assertEqual(len(opened), 13)

    def test_t1_done_na_section_mein(self):
        text = (ROOT / "docs" / "USER_TODO.md").read_text(encoding="utf-8")
        self.assertIn("## Done / N/A", text)
        done = text.split("## Done / N/A", 1)[1]
        self.assertIn("### T1", done)
        self.assertIn("N/A — user ke paas koi API key nahi, local-only setup", done)

    def test_t1_kahin_zaroori_ya_pehle_karo_nahi(self):
        text = (ROOT / "docs" / "USER_TODO.md").read_text(encoding="utf-8")
        self.assertNotIn("T1 (zaroori)", text)
        self.assertNotIn("T1 ke baad", text)

    def test_doctor_todo_section_mein_t1_nahi(self):
        from ui import doctor

        ok, _, detail, lines = doctor.todo_section()
        self.assertIs(ok, True)
        self.assertNotIn("zaroori", detail)
        self.assertIn("behtar 11", detail)
        import re

        self.assertFalse(any(re.search(r"\bT1\b", ln) for ln in lines))

    def test_doctor_repo_placeholders_line(self):
        src = (ROOT / "ui" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn("known_placeholders", src)
        self.assertIn("placeholders", src)


if __name__ == "__main__":
    unittest.main()
