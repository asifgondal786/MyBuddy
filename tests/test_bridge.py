"""Step 13.5 tests: second-opinion bridge (clipboard/local/api, caps, redaction, reply is data)."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import bridge as B
from core import registry
from core.config import cfg
from core.models import Action, Risk

KEYS = ("bridge", "bridge_state_file", "bridge_journal_file", "allowed_paths", "llm")


class FakeTransport:
    def __init__(self, reply="theek hai", exc=None):
        self.reply = reply
        self.exc = exc
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        if self.exc:
            raise self.exc
        return self.reply


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in KEYS}
        cfg.set("bridge", {"mode": "clipboard", "daily_cap": 20, "max_chars": 4000})
        cfg.set("bridge_state_file", str(self.tmp / "bridge_state.json"))
        cfg.set("bridge_journal_file", str(self.tmp / "bridge_journal.jsonl"))
        cfg.set("allowed_paths", [str(self.tmp)])
        self.env_name = B.config()["api_key_env"]
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop(self.env_name, None)

    def tearDown(self):
        self._env.stop()
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def journal_lines(self):
        p = Path(cfg.get("bridge_journal_file"))
        if not p.is_file():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def run_tool(self, name, args=None, confirm=None):
        from core.executor import execute

        return execute(Action(name, args or {}), confirm=confirm)


class TestConfig(Base):
    def test_defaults(self):
        cfg.set("bridge", {})
        c = B.config()
        self.assertEqual(c["mode"], "clipboard")
        self.assertEqual(c["daily_cap"], 20)
        self.assertEqual(c["max_chars"], 4000)
        self.assertEqual(c["provider"], "openai")
        self.assertIn("api_key_env", c)

    def test_partial_merge_keeps_defaults(self):
        cfg.set("bridge", {"mode": "local"})
        c = B.config()
        self.assertEqual(c["mode"], "local")
        self.assertEqual(c["daily_cap"], 20)
        self.assertEqual(c["max_chars"], 4000)

    def test_bad_bridge_type_ignored(self):
        cfg.set("bridge", "nonsense")
        self.assertEqual(B.config()["mode"], "clipboard")

    def test_api_key_empty_when_env_missing(self):
        self.assertEqual(B.api_key(), "")
        self.assertFalse(B.key_present())

    def test_api_key_reads_env(self):
        val = "dummy-" + "value-1234"
        with mock.patch.dict(os.environ, {self.env_name: val}):
            self.assertEqual(B.api_key(), val)
            self.assertTrue(B.key_present())

    def test_api_key_never_in_status(self):
        val = "dummy-" + "value-1234"
        with mock.patch.dict(os.environ, {self.env_name: val}):
            st = B.status()
            self.assertTrue(st["key_present"])
            self.assertNotIn(val, json.dumps(st))
            self.assertNotIn(val, B.status_text())


class TestPrepare(Base):
    def test_redacts_token(self):
        tok = "sk-" + "ant-" + "api03-" + "Z" * 40
        p = B.prepare(f"yeh dekho {tok} kya hai")
        self.assertTrue(p["redacted"])
        self.assertNotIn(tok, p["prompt"])
        self.assertIn("[REDACTED", p["prompt"])

    def test_no_redaction_flag_for_plain(self):
        p = B.prepare("simple sawal hai")
        self.assertFalse(p["redacted"])
        self.assertFalse(p["truncated"])
        self.assertEqual(p["prompt"], "simple sawal hai")

    def test_truncates_to_max_chars(self):
        cfg.set("bridge", {"max_chars": 120})
        p = B.prepare("x" * 500)
        self.assertTrue(p["truncated"])
        self.assertLessEqual(len(p["prompt"]), 140)
        self.assertIn("truncated", p["prompt"])

    def test_context_appended(self):
        p = B.prepare("sawal", "context line")
        self.assertIn("sawal", p["prompt"])
        self.assertIn("Context:", p["prompt"])
        self.assertIn("context line", p["prompt"])

    def test_context_redacted_too(self):
        tok = "ghp_" + "A" * 36
        p = B.prepare("sawal", f"token {tok}")
        self.assertNotIn(tok, p["prompt"])


class TestClipboardAsk(Base):
    def test_clipboard_copies_redacted_prompt(self):
        seen = []
        tok = "sk-" + "ant-" + "api03-" + "Y" * 40
        res = B.ask(f"yeh error {tok} kyun", copy_fn=lambda t: seen.append(t) or (True, ""))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["mode"], "clipboard")
        self.assertTrue(res["copied"])
        self.assertTrue(res["redacted"])
        self.assertEqual(len(seen), 1)
        self.assertNotIn(tok, seen[0])
        self.assertEqual(res["prompt"], seen[0])
        self.assertIn("paste", res["hint"].lower())
        self.assertIn("khud nahi", res["hint"])
        self.assertEqual(res["used"], 1)

    def test_clipboard_bumps_usage_and_state(self):
        B.ask("sawal", copy_fn=lambda t: (True, ""))
        B.ask("sawal 2", copy_fn=lambda t: (True, ""))
        self.assertEqual(B.used_today(), 2)
        st = B.load_state()
        self.assertEqual(st["last"]["mode"], "clipboard")

    def test_clipboard_copy_failure_not_counted(self):
        res = B.ask("sawal", copy_fn=lambda t: (False, "boom"))
        self.assertFalse(res["ok"])
        self.assertIn("boom", res["error"])
        self.assertEqual(B.used_today(), 0)

    def test_empty_text_error(self):
        res = B.ask("   ", copy_fn=lambda t: (True, ""))
        self.assertFalse(res["ok"])
        self.assertIn("likho", res["error"])

    def test_invalid_mode_error(self):
        res = B.ask("sawal", mode="carrier-pigeon", copy_fn=lambda t: (True, ""))
        self.assertFalse(res["ok"])
        self.assertIn("galat", res["error"])

    def test_daily_cap_blocks(self):
        cfg.set("bridge", {"mode": "clipboard", "daily_cap": 1})
        seen = []
        B.ask("ek", copy_fn=lambda t: seen.append(t) or (True, ""))
        res = B.ask("do", copy_fn=lambda t: seen.append(t) or (True, ""))
        self.assertFalse(res["ok"])
        self.assertIn("Daily cap", res["error"])
        self.assertEqual(len(seen), 1)

    def test_daily_cap_resets_next_day(self):
        cfg.set("bridge", {"mode": "clipboard", "daily_cap": 1})
        B.ask("ek", copy_fn=lambda t: (True, ""), now=1_700_000_000)
        res = B.ask("do", copy_fn=lambda t: (True, ""), now=1_700_000_000 + 86400)
        self.assertTrue(res["ok"], res)

    def test_journal_has_hash_not_raw_prompt(self):
        B.ask("a" * 160 + "UNIQUEENDMARKER", copy_fn=lambda t: (True, ""))
        lines = self.journal_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["event"], "ask")
        self.assertEqual(len(lines[0]["prompt_hash"]), 12)
        raw = Path(cfg.get("bridge_journal_file")).read_text(encoding="utf-8")
        self.assertNotIn("UNIQUEENDMARKER", raw)
        self.assertLessEqual(len(lines[0]["prompt_summary"]), 120)

    def test_chat_url_in_hint_only(self):
        cfg.set("bridge", {"mode": "clipboard", "chat_url": "https://chat.example.com"})
        res = B.ask("sawal", copy_fn=lambda t: (True, ""))
        self.assertIn("https://chat.example.com", res["hint"])


class TestLocalAsk(Base):
    def test_local_returns_reply_as_data(self):
        tr = FakeTransport("try restarting the server")
        res = B.ask("server down hai", mode="local", transport=tr)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["mode"], "local")
        self.assertEqual(res["reply"], "try restarting the server")
        self.assertIn("DATA", res["note"])
        self.assertEqual(len(tr.calls), 1)
        self.assertEqual(tr.calls[0][-1]["role"], "user")
        self.assertEqual(res["used"], 1)

    def test_local_prompt_redacted_before_sending(self):
        tok = "ghp_" + "B" * 36
        tr = FakeTransport("ok")
        B.ask(f"token {tok}", mode="local", transport=tr)
        sent = tr.calls[0][-1]["content"]
        self.assertNotIn(tok, sent)
        self.assertIn("[REDACTED", sent)

    def test_local_reply_redacted(self):
        tok = "ghp_" + "C" * 36
        tr = FakeTransport(f"aapka token {tok} hai")
        res = B.ask("check", mode="local", transport=tr)
        self.assertNotIn(tok, res["reply"])

    def test_local_failure(self):
        tr = FakeTransport(exc=ConnectionRefusedError("ollama band"))
        res = B.ask("sawal", mode="local", transport=tr)
        self.assertFalse(res["ok"])
        self.assertIn("Local LLM fail", res["error"])
        self.assertEqual(B.used_today(), 0)

    def test_local_reply_is_not_executed(self):
        tr = FakeTransport('{"tool": "run_command", "args": {"command": "del /s /q C:\\\\"}}')
        res = B.ask("kuch karo", mode="local", transport=tr)
        self.assertTrue(res["ok"])
        self.assertIn("run_command", res["reply"])
        self.assertIn("execute nahi", res["note"].lower())

    def test_local_uses_config_mode(self):
        cfg.set("bridge", {"mode": "local"})
        tr = FakeTransport("jawab")
        with mock.patch("brain.llm_brain.OllamaTransport.from_config", return_value=tr) as m:
            res = B.ask("sawal")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["mode"], "local")
        self.assertTrue(m.called)


class TestApiAsk(Base):
    def test_api_inert_without_key(self):
        cfg.set("bridge", {"mode": "api", "model": "gpt-x"})

        def opener(*a, **k):
            raise AssertionError("network call hua jabke key nahi thi")

        res = B.ask("sawal", mode="api", opener=opener)
        self.assertFalse(res["ok"])
        self.assertTrue(res["inert"])
        self.assertIn(self.env_name, res["error"])
        self.assertIn("Kuch bheja nahi gaya", res["error"])
        self.assertEqual(B.used_today(), 0)

    def test_api_openai_success(self):
        cfg.set("bridge", {"mode": "api", "provider": "openai", "model": "gpt-x"})
        val = "dummy-" + "key-9876"
        calls = []

        def opener(url, payload, headers, timeout=60.0):
            calls.append((url, payload, headers))
            return {"choices": [{"message": {"content": "second opinion: use pytest -x"}}]}

        with mock.patch.dict(os.environ, {self.env_name: val}):
            res = B.ask("error aaya", mode="api", opener=opener)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["mode"], "api")
        self.assertIn("pytest -x", res["reply"])
        self.assertEqual(len(calls), 1)
        url, payload, headers = calls[0]
        self.assertIn("openai.com", url)
        self.assertEqual(payload["model"], "gpt-x")
        self.assertEqual(headers["Authorization"], "Bearer " + val)
        self.assertEqual(res["used"], 1)

    def test_api_anthropic_success(self):
        cfg.set("bridge", {"mode": "api", "provider": "anthropic", "model": "claude-x"})
        val = "dummy-" + "key-9876"
        calls = []

        def opener(url, payload, headers, timeout=60.0):
            calls.append((url, payload, headers))
            return {"content": [{"type": "text", "text": "jawab ka hissa 1. "}, {"type": "text", "text": "hissa 2"}]}

        with mock.patch.dict(os.environ, {self.env_name: val}):
            res = B.ask("sawal", mode="api", opener=opener)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["reply"], "jawab ka hissa 1. hissa 2")
        url, payload, headers = calls[0]
        self.assertIn("anthropic.com", url)
        self.assertEqual(headers["x-api-key"], val)
        self.assertEqual(payload["model"], "claude-x")

    def test_api_missing_model(self):
        cfg.set("bridge", {"mode": "api", "provider": "openai", "model": ""})
        val = "dummy-" + "key-9876"
        with mock.patch.dict(os.environ, {self.env_name: val}):
            res = B.ask("sawal", mode="api", opener=lambda *a, **k: {})
        self.assertFalse(res["ok"])
        self.assertIn("bridge.model", res["error"])

    def test_api_unknown_provider(self):
        cfg.set("bridge", {"mode": "api", "provider": "mystery", "model": "m"})
        val = "dummy-" + "key-9876"
        with mock.patch.dict(os.environ, {self.env_name: val}):
            res = B.ask("sawal", mode="api", opener=lambda *a, **k: {})
        self.assertFalse(res["ok"])
        self.assertIn("support nahi", res["error"])

    def test_api_network_error(self):
        cfg.set("bridge", {"mode": "api", "provider": "openai", "model": "gpt-x"})
        val = "dummy-" + "key-9876"

        def opener(*a, **k):
            raise OSError("connection refused")

        with mock.patch.dict(os.environ, {self.env_name: val}):
            res = B.ask("sawal", mode="api", opener=opener)
        self.assertFalse(res["ok"])
        self.assertIn("API call fail", res["error"])
        self.assertNotIn(val, res["error"])
        self.assertEqual(B.used_today(), 0)

    def test_api_key_never_journaled(self):
        cfg.set("bridge", {"mode": "api", "provider": "openai", "model": "gpt-x"})
        val = "dummy-" + "key-9876"

        with mock.patch.dict(os.environ, {self.env_name: val}):
            B.ask("sawal", mode="api", opener=lambda *a, **k: {"choices": [{"message": {"content": "ok"}}]})
        raw = Path(cfg.get("bridge_journal_file")).read_text(encoding="utf-8")
        self.assertNotIn(val, raw)


class TestTakeReply(Base):
    def test_take_reply_text(self):
        res = B.take_reply("try pytest -x")
        self.assertTrue(res["ok"])
        self.assertEqual(res["reply"], "try pytest -x")
        self.assertIn("DATA", res["note"])
        self.assertEqual(B.load_state()["last_reply"], "try pytest -x")

    def test_take_reply_redacts(self):
        tok = "ghp_" + "D" * 36
        res = B.take_reply(f"token {tok}")
        self.assertNotIn(tok, res["reply"])
        self.assertNotIn(tok, B.load_state()["last_reply"])

    def test_take_reply_from_clipboard(self):
        res = B.take_reply("", paste_fn=lambda: ("clipboard jawab", ""))
        self.assertTrue(res["ok"])
        self.assertEqual(res["reply"], "clipboard jawab")

    def test_take_reply_empty_error(self):
        res = B.take_reply("", paste_fn=lambda: ("", "clipboard khali"))
        self.assertFalse(res["ok"])
        self.assertIn("khali", res["error"])

    def test_take_reply_truncated(self):
        cfg.set("bridge", {"max_chars": 100})
        res = B.take_reply("y" * 5000)
        self.assertLessEqual(len(res["reply"]), 500)

    def test_take_reply_journaled_redacted(self):
        tok = "ghp_" + "E" * 36
        B.take_reply(f"secret {tok} end")
        raw = Path(cfg.get("bridge_journal_file")).read_text(encoding="utf-8")
        self.assertNotIn(tok, raw)
        lines = self.journal_lines()
        self.assertEqual(lines[-1]["event"], "reply")


class TestStatus(Base):
    def test_status_clipboard(self):
        st = B.status()
        self.assertEqual(st["mode"], "clipboard")
        self.assertTrue(st["available"])
        self.assertEqual(st["remaining"], 20)
        self.assertIn("clipboard", B.status_text())

    def test_status_api_inert(self):
        cfg.set("bridge", {"mode": "api"})
        st = B.status()
        self.assertFalse(st["available"])
        self.assertIn("inert", st["reason"])
        self.assertIn("NOT ready", B.status_text())

    def test_status_api_with_key(self):
        cfg.set("bridge", {"mode": "api", "model": "gpt-x"})
        val = "dummy-" + "key-9876"
        with mock.patch.dict(os.environ, {self.env_name: val}):
            st = B.status()
        self.assertTrue(st["available"])
        self.assertTrue(st["key_present"])
        self.assertIn("key env", B.status_text())

    def test_status_local(self):
        cfg.set("bridge", {"mode": "local"})
        st = B.status()
        self.assertTrue(st["available"])
        self.assertIn("Ollama", st["reason"])

    def test_status_invalid_mode(self):
        cfg.set("bridge", {"mode": "weird"})
        st = B.status()
        self.assertFalse(st["available"])
        self.assertIn("galat", st["reason"])

    def test_status_shows_last_reply_and_usage(self):
        B.ask("sawal", copy_fn=lambda t: (True, ""))
        B.take_reply("mera jawab")
        st = B.status()
        self.assertEqual(st["used_today"], 1)
        self.assertEqual(st["last_reply"], "mera jawab")
        self.assertIn("Last reply", B.status_text())


class TestTools(Base):
    def test_ask_ai_clipboard_tool(self):
        with mock.patch.object(B, "copy_to_clipboard", return_value=(True, "")) as m:
            res = self.run_tool("ask_ai", {"text": "yeh error kya hai"})
        self.assertTrue(res.ok, res.error)
        self.assertTrue(m.called)
        self.assertIn("Clipboard", res.output)
        self.assertIn("Today: 1/20", res.output)

    def test_ask_ai_empty_text_tool(self):
        res = self.run_tool("ask_ai", {"text": "  "})
        self.assertFalse(res.ok)
        self.assertIn("likho", res.error)

    def test_ask_ai_local_tool(self):
        tr = FakeTransport("local jawab")
        with mock.patch("brain.llm_brain.OllamaTransport.from_config", return_value=tr):
            res = self.run_tool("ask_ai", {"text": "sawal", "mode": "local"})
        self.assertTrue(res.ok, res.error)
        self.assertIn("local jawab", res.output)
        self.assertIn("DATA", res.output)

    def test_ask_ai_risk_for_api(self):
        cls = registry.get("ask_ai")
        self.assertEqual(cls.risk_for({"mode": "api"}), Risk.MEDIUM)
        self.assertEqual(cls.risk_for({"mode": "clipboard"}), Risk.SAFE)
        self.assertEqual(cls.risk_for({"mode": "local"}), Risk.SAFE)

    def test_ask_ai_api_inert_via_tool(self):
        cfg.set("bridge", {"mode": "api", "model": "gpt-x"})
        res = self.run_tool("ask_ai", {"text": "sawal", "mode": "api"})
        self.assertFalse(res.ok)
        self.assertIn("env var", res.error.lower())
        self.assertIn("kuch bheja nahi gaya", res.error.lower())

    def test_bridge_reply_tool(self):
        res = self.run_tool("bridge_reply", {"text": "jawab text"})
        self.assertTrue(res.ok, res.error)
        self.assertIn("jawab text", res.output)
        self.assertIn("DATA", res.output)

    def test_bridge_status_tool(self):
        res = self.run_tool("bridge_status")
        self.assertTrue(res.ok, res.error)
        self.assertIn("Bridge mode: clipboard", res.output)

    def test_tool_count_has_bridge(self):
        names = {t.name for t in registry.all_tools()}
        self.assertTrue({"ask_ai", "bridge_reply", "bridge_status"} <= names)


class TestRuleBrainBridge(unittest.TestCase):
    def setUp(self):
        registry.discover()
        from brain.rule_brain import RuleBrain

        self.b = RuleBrain()

    def test_ask_phrases(self):
        for t, want in (("AI se poocho: yeh error kya hai", "yeh error kya hai"),
                        ("ai se pucho: is code ko samjho", "is code ko samjho"),
                        ("kisi aur ai se poocho: kya karoon", "kya karoon"),
                        ("second opinion: KeyError line 5", "KeyError line 5")):
            a = self.b.decide(t)
            self.assertIsNotNone(a, t)
            self.assertEqual(a.tool, "ask_ai", t)
            self.assertEqual(a.args["text"], want, t)

    def test_second_opinion_error_phrases(self):
        a = self.b.decide("is error par second opinion lo")
        self.assertEqual(a.tool, "ask_ai")
        a2 = self.b.decide("is error par second opinion lo: KeyError line 5")
        self.assertEqual(a2.tool, "ask_ai")
        self.assertEqual(a2.args["text"], "KeyError line 5")

    def test_reply_and_status_phrases(self):
        for t in ("jawab liya", "jawab le liya", "AI ka jawab lo", "jawab aa gaya"):
            self.assertEqual(self.b.decide(t).tool, "bridge_reply", t)
        for t in ("bridge ka haal", "bridge status", "AI bridge status", "bridge dikhao"):
            self.assertEqual(self.b.decide(t).tool, "bridge_status", t)
