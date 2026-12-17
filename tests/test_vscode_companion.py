"""Step 14.4 tests: VS Code companion bridge (fake http + loopback), 3 tools, fix loop hook,
approval source hint, doctor section, extension files."""
import json
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core import fixloop as FL
from core import registry
from core import vscode_bridge as VB
from core.approvals import sources as SRC
from core.config import cfg
from core.executor import execute
from core.models import Action, Risk
from tools import vscode_companion as TVC

KEYS = ("vscode_companion", "deny_read", "fix_loop_enabled", "fix_loop_max_iters", "fix_loop_max_seconds",
        "fix_loop_command_timeout", "fix_loop_test_command", "fixloop_state_file", "fixloop_journal_file",
        "allowed_paths", "backup_dir", "capability_override", "apps_file")
ROOT = Path(__file__).resolve().parent.parent
TOKEN = "a" * 32


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in KEYS}
        cfg.set("deny_read", [])
        cfg.set("vscode_companion", dict(VB.DEFAULTS))
        cfg.set("apps_file", str(self.tmp / "apps.json"))

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cfg_comp(self, **kw):
        d = dict(VB.DEFAULTS)
        d.update(kw)
        cfg.set("vscode_companion", d)
        return d

    def fake(self, payloads, *, endpoint=None, status=200, deny_fn=None, redact_fn=None, cfgd=None):
        calls = []
        ep = endpoint if endpoint is not None else {"ok": True, "port": 5555, "token": TOKEN, "error": ""}

        def http_fn(port, token, path, timeout, max_bytes):
            calls.append((port, token, path, timeout, max_bytes))
            st = status.get(path, 200) if isinstance(status, dict) else status
            if st != 200:
                return st, "", ""
            body = payloads.get(path, {"ok": False, "error": "no payload"})
            if isinstance(body, str):
                return 200, body, ""
            return 200, json.dumps(body), ""

        c = VB.CompanionClient(endpoint_fn=lambda: ep, http_fn=http_fn,
                               deny_fn=deny_fn or (lambda p: False),
                               redact_fn=redact_fn or (lambda s: s),
                               config_fn=lambda: cfgd or VB.companion_config())
        return c, calls


class ConfigTests(Base):
    def test_defaults_present(self):
        self.assertTrue(cfg.get("vscode_companion"))
        d = VB.companion_config()
        for k in ("enabled", "port_file", "token_file", "timeout", "max_selection_chars",
                  "max_diagnostics", "max_message_chars"):
            self.assertIn(k, d)
        self.assertTrue(d["port_file"].endswith("vscode_companion.port"))
        self.assertTrue(d["token_file"].endswith("vscode_companion.token"))
        self.assertIn(".buddy", d["port_file"])
        self.assertTrue(d["enabled"])

    def test_merge_override(self):
        cfg.set("vscode_companion", {"timeout": 3, "enabled": False})
        d = VB.companion_config()
        self.assertEqual(d["timeout"], 3.0)
        self.assertFalse(d["enabled"])
        self.assertEqual(d["port_file"], VB.DEFAULTS["port_file"])

    def test_unknown_keys_ignored(self):
        cfg.set("vscode_companion", {"timeout": 2, "hack": "x"})
        self.assertNotIn("hack", VB.companion_config())

    def test_clamps(self):
        self.cfg_comp(timeout="abc", max_selection_chars=1, max_diagnostics=9999, max_message_chars=1,
                      max_response_bytes=1)
        c = VB.companion_config()
        self.assertEqual(c["timeout"], 1.5)
        self.assertEqual(c["max_selection_chars"], 100)
        self.assertEqual(c["max_diagnostics"], VB.MAX_DIAG)
        self.assertEqual(c["max_message_chars"], 80)
        self.assertEqual(c["max_response_bytes"], 65536)
        self.cfg_comp(timeout=99, max_selection_chars=10 ** 9, max_diagnostics=0, max_message_chars=10 ** 9,
                      max_response_bytes=10 ** 12)
        c2 = VB.companion_config()
        self.assertEqual(c2["timeout"], 10.0)
        self.assertEqual(c2["max_selection_chars"], 20000)
        self.assertEqual(c2["max_diagnostics"], 1)
        self.assertEqual(c2["max_message_chars"], 2000)
        self.assertEqual(c2["max_response_bytes"], 8 * 1024 * 1024)
        self.cfg_comp(timeout=0)
        self.assertEqual(VB.companion_config()["timeout"], 0.2)

    def test_empty_paths_fallback(self):
        self.cfg_comp(port_file="  ", token_file="")
        c = VB.companion_config()
        self.assertEqual(c["port_file"], VB.DEFAULTS["port_file"])
        self.assertEqual(c["token_file"], VB.DEFAULTS["token_file"])

    def test_non_dict_ignored(self):
        cfg.set("vscode_companion", "junk")
        self.assertEqual(VB.companion_config()["timeout"], 1.5)


class EndpointTests(Base):
    def setUp(self):
        super().setUp()
        self.pf = self.tmp / "c.port"
        self.tf = self.tmp / "c.token"
        self.cfg_comp(port_file=str(self.pf), token_file=str(self.tf))

    def test_disabled(self):
        self.cfg_comp(enabled=False, port_file=str(self.pf), token_file=str(self.tf))
        ep = VB.read_endpoint()
        self.assertFalse(ep["ok"])
        self.assertIn("disabled", ep["error"])

    def test_missing_port_file(self):
        ep = VB.read_endpoint()
        self.assertFalse(ep["ok"])
        self.assertIn("companion band hai", ep["error"])
        self.assertEqual(ep["port_file"], str(self.pf))

    def test_port_not_int(self):
        self.pf.write_text("abc", encoding="utf-8")
        self.assertIn("kharab", VB.read_endpoint()["error"])

    def test_port_out_of_range(self):
        for bad in ("0", "70000", "-5"):
            self.pf.write_text(bad, encoding="utf-8")
            self.assertIn("galat port", VB.read_endpoint()["error"])

    def test_token_missing(self):
        self.pf.write_text("51234", encoding="utf-8")
        self.assertIn("token file nahi mili", VB.read_endpoint()["error"])

    def test_token_short_or_space(self):
        self.pf.write_text("51234", encoding="utf-8")
        for bad in ("abc", "x" * 16 + " " + "y" * 16, "short token here!!"):
            self.tf.write_text(bad, encoding="utf-8")
            self.assertIn("kharab", VB.read_endpoint()["error"])

    def test_ok_with_whitespace(self):
        self.pf.write_text(" 51234\n", encoding="utf-8")
        self.tf.write_text(TOKEN + "\n", encoding="utf-8")
        ep = VB.read_endpoint()
        self.assertTrue(ep["ok"], ep)
        self.assertEqual(ep["port"], 51234)
        self.assertEqual(ep["token"], TOKEN)


class TransportTests(Base):
    def test_health_ok(self):
        c, calls = self.fake({"/health": {"ok": True, "version": "0.1.0", "vscode": "1.151.0",
                                          "pid": 42, "terminal_supported": True}})
        res = c.health()
        self.assertTrue(res["ok"])
        self.assertEqual(res["version"], "0.1.0")
        self.assertEqual(res["vscode"], "1.151.0")
        self.assertEqual(res["pid"], 42)
        self.assertTrue(res["terminal_supported"])
        self.assertEqual(calls[0][0], 5555)
        self.assertEqual(calls[0][1], TOKEN)
        self.assertEqual(calls[0][2], "/health")

    def test_health_minimal_fields(self):
        c, _ = self.fake({"/health": {"ok": True}})
        res = c.health()
        self.assertEqual((res["version"], res["vscode"], res["pid"], res["terminal_supported"]),
                         ("", "", 0, False))

    def test_401(self):
        c, _ = self.fake({}, status=401)
        self.assertIn("token galat", c.health()["error"])

    def test_404(self):
        c, _ = self.fake({}, status=404)
        self.assertIn("endpoint nahi mila", c.health()["error"])

    def test_500(self):
        c, _ = self.fake({}, status=500)
        self.assertIn("HTTP 500", c.health()["error"])

    def test_connect_error(self):
        c = VB.CompanionClient(endpoint_fn=lambda: {"ok": True, "port": 1, "token": TOKEN},
                               http_fn=lambda *a: (0, "", "connect fail"),
                               config_fn=VB.companion_config)
        self.assertIn("connect fail", c.health()["error"])

    def test_invalid_json(self):
        c, _ = self.fake({"/health": "not json"})
        self.assertIn("JSON nahi", c.health()["error"])

    def test_json_not_object(self):
        c, _ = self.fake({"/health": "[1,2]"})
        self.assertIn("object nahi", c.health()["error"])

    def test_body_ok_false(self):
        c, _ = self.fake({"/health": {"ok": False, "error": "boom"}})
        self.assertEqual(c.health()["error"], "boom")

    def test_http_fn_raises(self):
        def boom(*a):
            raise OSError("nope")

        c = VB.CompanionClient(endpoint_fn=lambda: {"ok": True, "port": 1, "token": TOKEN},
                               http_fn=boom, config_fn=VB.companion_config)
        self.assertIn("request fail", c.health()["error"])

    def test_endpoint_not_ok(self):
        c, calls = self.fake({}, endpoint={"ok": False, "error": "port file nahi"})
        self.assertEqual(c.health()["error"], "port file nahi")
        self.assertEqual(calls, [])

    def test_disabled_no_http(self):
        self.cfg_comp(enabled=False)
        c, calls = self.fake({})
        self.assertIn("disabled", c.health()["error"])
        self.assertEqual(calls, [])

    def test_route_not_allowed(self):
        c, calls = self.fake({})
        res = c._get("/exec")
        self.assertFalse(res["ok"])
        self.assertIn("allowed nahi", res["error"])
        self.assertEqual(calls, [])

    def test_status_error_propagates(self):
        c, _ = self.fake({}, status=401)
        res = c.status()
        self.assertFalse(res["ok"])
        self.assertIn("token galat", res["error"])


class ActiveFileTests(Base):
    def payload(self, **kw):
        af = {"path": "E:/proj/main.py", "language": "python", "dirty": True, "line": 3, "col": 5,
              "selection": {"text": "x = 1", "empty": False, "start": {"line": 2, "col": 1},
                            "end": {"line": 3, "col": 6}}}
        af.update(kw)
        return {"/active_file": {"ok": True, "active_file": af}}

    def test_no_file(self):
        c, _ = self.fake({"/active_file": {"ok": True, "active_file": None}})
        res = c.active_file()
        self.assertTrue(res["ok"])
        self.assertIsNone(res["file"])

    def test_basic(self):
        c, _ = self.fake(self.payload())
        res = c.active_file()
        self.assertEqual(res["file"], "E:/proj/main.py")
        self.assertEqual(res["language"], "python")
        self.assertTrue(res["dirty"])
        self.assertEqual((res["line"], res["col"]), (3, 5))
        self.assertEqual(res["selection"], "x = 1")
        self.assertEqual(res["sel_start"], [2, 1])
        self.assertEqual(res["sel_end"], [3, 6])
        self.assertFalse(res["denied"])
        self.assertFalse(res["selection_empty"])

    def test_redacted(self):
        c, _ = self.fake(self.payload(selection={"text": "key=SECRET123", "empty": False}),
                         redact_fn=lambda s: s.replace("SECRET123", "***"))
        res = c.active_file()
        self.assertNotIn("SECRET123", json.dumps(res))
        self.assertEqual(res["selection"], "key=***")

    def test_truncated(self):
        c, _ = self.fake(self.payload(selection={"text": "y" * 500, "empty": False}),
                         cfgd={**VB.DEFAULTS, "max_selection_chars": 100})
        res = c.active_file()
        self.assertTrue(res["truncated"])
        self.assertEqual(len(res["selection"]), 100)

    def test_include_selection_false(self):
        c, _ = self.fake(self.payload())
        res = c.active_file(include_selection=False)
        self.assertEqual(res["selection"], "")
        self.assertFalse(res["selection_empty"])

    def test_denied_file(self):
        c, _ = self.fake(self.payload(path="E:/proj/.env", selection={"text": "TOKEN=abcd", "empty": False}),
                         deny_fn=lambda p: p.endswith(".env"))
        res = c.active_file()
        self.assertTrue(res["denied"])
        self.assertEqual(res["selection"], "")
        self.assertIn("deny_read", res["selection_note"])
        self.assertNotIn("TOKEN=abcd", json.dumps(res))

    def test_empty_selection(self):
        c, _ = self.fake(self.payload(selection={"text": "", "empty": True}))
        res = c.active_file()
        self.assertEqual(res["selection"], "")
        self.assertTrue(res["selection_empty"])

    def test_error(self):
        c, _ = self.fake({}, status=404)
        self.assertFalse(c.active_file()["ok"])


class DiagnosticsTests(Base):
    def diag(self, path="E:/proj/a.py", sev="error", msg="bad", line=1, col=2, **kw):
        d = {"path": path, "severity": sev, "line": line, "col": col, "message": msg,
             "source": "pylance", "code": "E1"}
        d.update(kw)
        return d

    def test_default_error_only(self):
        items = [self.diag(msg="e1"), self.diag(sev="warning", msg="w1"), self.diag(sev="info", msg="i1"),
                 self.diag(sev="hint", msg="h1")]
        c, calls = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        res = c.diagnostics()
        self.assertTrue(res["ok"])
        self.assertEqual([x["message"] for x in res["items"]], ["e1"])
        self.assertEqual(res["counts"], {"error": 1, "warning": 1, "info": 1, "hint": 1})
        self.assertEqual(res["total"], 1)
        self.assertEqual(calls[0][2], "/diagnostics")

    def test_severity_all_and_warning(self):
        items = [self.diag(msg="e1"), self.diag(sev="warning", msg="w1")]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        self.assertEqual(len(c.diagnostics(severity="all")["items"]), 2)
        w = c.diagnostics(severity="warning")
        self.assertEqual([x["message"] for x in w["items"]], ["w1"])
        self.assertEqual(w["counts"]["error"], 1)

    def test_invalid_severity(self):
        c, calls = self.fake({})
        res = c.diagnostics(severity="fatal")
        self.assertFalse(res["ok"])
        self.assertIn("severity", res["error"])
        self.assertEqual(calls, [])

    def test_path_filter(self):
        items = [self.diag(path="E:/proj/src/calc.py", msg="a"), self.diag(path="E:/proj/src/util.py", msg="b")]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        res = c.diagnostics(path_filter="SRC\\CALC")
        self.assertEqual([x["message"] for x in res["items"]], ["a"])
        self.assertEqual(res["counts"]["error"], 1)

    def test_denied_skipped(self):
        items = [self.diag(path="E:/proj/.env", msg="secret TOKEN=xyz"), self.diag(path="E:/proj/a.py", msg="ok")]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}},
                         deny_fn=lambda p: p.endswith(".env"))
        res = c.diagnostics()
        self.assertEqual(res["skipped_denied"], 1)
        self.assertEqual([x["message"] for x in res["items"]], ["ok"])
        self.assertNotIn("TOKEN=xyz", json.dumps(res))

    def test_redact_and_truncate_message(self):
        long_msg = "pw=SECRET999 " + "z" * 400
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": [self.diag(msg=long_msg)]}},
                         redact_fn=lambda s: s.replace("SECRET999", "***"),
                         cfgd={**VB.DEFAULTS, "max_message_chars": 80})
        item = c.diagnostics()["items"][0]
        self.assertNotIn("SECRET999", item["message"])
        self.assertLessEqual(len(item["message"]), 80)

    def test_limit_truncated(self):
        items = [self.diag(msg=f"e{i}") for i in range(5)]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        res = c.diagnostics(limit=2)
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(res["total"], 5)
        self.assertTrue(res["truncated"])

    def test_config_limit(self):
        items = [self.diag(msg=f"e{i}") for i in range(5)]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}},
                         cfgd={**VB.DEFAULTS, "max_diagnostics": 2})
        res = c.diagnostics()
        self.assertEqual(len(res["items"]), 2)
        self.assertTrue(res["truncated"])

    def test_junk_entries_skipped(self):
        items = [self.diag(sev="weird", msg="x"), {"message": "no path"}, "junk", None]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        res = c.diagnostics(severity="all")
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["severity"], "info")

    def test_empty(self):
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": []}})
        res = c.diagnostics()
        self.assertEqual((res["total"], res["items"], res["truncated"]), (0, [], False))

    def test_error(self):
        c, _ = self.fake({}, status=500)
        self.assertFalse(c.diagnostics()["ok"])


class MiscMethodsTests(Base):
    def test_editors(self):
        eds = [{"path": "E:/a.py", "active": True, "dirty": False, "pinned": True},
               {"path": "E:/b.py", "active": False, "dirty": True}, {"nope": 1}, "junk"]
        c, _ = self.fake({"/editors": {"ok": True, "editors": eds}},
                         deny_fn=lambda p: p.endswith("b.py"))
        res = c.editors()
        self.assertEqual(len(res["editors"]), 2)
        self.assertTrue(res["editors"][0]["active"])
        self.assertFalse(res["editors"][0]["denied"])
        self.assertTrue(res["editors"][1]["denied"])

    def test_workspace(self):
        c, _ = self.fake({"/workspace": {"ok": True, "folders": [{"name": "proj", "path": "E:/proj"}]}})
        res = c.workspace()
        self.assertEqual(res["folders"], [{"name": "proj", "path": "E:/proj"}])

    def test_terminal_redacted(self):
        items = [{"command": "curl -H token=SECRET1", "exit_code": 1, "output_tail": "oops SECRET1"},
                 "junk"]
        c, _ = self.fake({"/terminal": {"ok": True, "supported": True, "items": items}},
                         redact_fn=lambda s: s.replace("SECRET1", "***"))
        res = c.terminal()
        self.assertTrue(res["supported"])
        self.assertEqual(len(res["items"]), 1)
        self.assertNotIn("SECRET1", json.dumps(res))
        self.assertEqual(res["items"][0]["exit_code"], 1)

    def test_agents_valid_and_invalid_source(self):
        c, _ = self.fake({"/agents": {"ok": True, "source": "copilot", "agents": [
            {"id": "github.copilot-chat", "name": "Copilot", "active": True, "source": "copilot"}]}})
        res = c.agents()
        self.assertEqual(res["source"], "copilot")
        self.assertEqual(len(res["agents"]), 1)
        self.assertEqual(c.agent_source(), "copilot")
        c2, _ = self.fake({"/agents": {"ok": True, "source": "hacker", "agents": []}})
        self.assertEqual(c2.agents()["source"], "")
        self.assertEqual(c2.agent_source(), "")

    def test_agent_source_failure(self):
        c, _ = self.fake({}, status=500)
        self.assertEqual(c.agent_source(), "")

    def test_status_combined(self):
        body = {"ok": True, "version": "0.1.0", "vscode": "1.151.0",
                "active_file": {"path": "E:/p/main.py", "language": "python", "line": 1, "col": 2,
                                "selection": {"text": "SECRET", "empty": False}},
                "editors": [{"path": "E:/p/main.py", "dirty": True}, {"path": "E:/p/b.py", "dirty": False}],
                "folders": [{"name": "p", "path": "E:/p"}],
                "diagnostics_counts": {"error": 2, "warning": 1}, "diagnostics_total": 3,
                "terminal_supported": True, "source": "cline"}
        c, _ = self.fake({"/state": body})
        res = c.status()
        self.assertTrue(res["ok"])
        self.assertEqual(res["active_file"], "E:/p/main.py")
        self.assertEqual((res["editors"], res["dirty_editors"]), (2, 1))
        self.assertEqual(res["counts"], {"error": 2, "warning": 1, "info": 0, "hint": 0})
        self.assertEqual(res["folders"], [{"name": "p", "path": "E:/p"}])
        self.assertTrue(res["terminal_supported"])
        self.assertEqual(res["source"], "cline")
        self.assertNotIn("SECRET", json.dumps(res))

    def test_status_no_file(self):
        c, _ = self.fake({"/state": {"ok": True, "active_file": None}})
        res = c.status()
        self.assertEqual(res["active_file"], "")
        self.assertEqual(res["counts"], {"error": 0, "warning": 0, "info": 0, "hint": 0})
        self.assertEqual(res["source"], "")


class ProjectDiagTests(Base):
    def test_filters_project_only(self):
        base = str(self.tmp / "proj").replace("\\", "/")
        sib = str(self.tmp / "proj2").replace("\\", "/")
        items = [{"path": f"{base}/a.py", "severity": "error", "line": 1, "col": 1, "message": "a"},
                 {"path": f"{sib}/b.py", "severity": "error", "line": 1, "col": 1, "message": "b"},
                 {"path": f"{base}/sub/c.py", "severity": "error", "line": 1, "col": 1, "message": "c"}]
        c, _ = self.fake({"/diagnostics": {"ok": True, "diagnostics": items}})
        res = VB.project_diagnostics(self.tmp / "proj", limit=1, client=c)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["items"]), 1)
        res2 = VB.project_diagnostics(self.tmp / "proj", limit=15, client=c)
        self.assertEqual([d["message"] for d in res2["items"]], ["a", "c"])

    def test_failure(self):
        c, _ = self.fake({}, status=500)
        res = VB.project_diagnostics(self.tmp, client=c)
        self.assertFalse(res["ok"])
        self.assertEqual(res["items"], [])


class _Handler(BaseHTTPRequestHandler):
    token = TOKEN
    body = b'{"ok": true, "version": "0.1.0", "vscode": "1.151.0", "pid": 7}'
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Handler.seen.append((self.path, self.headers.get("X-Buddy-Token"), self.headers.get("Host")))
        if self.headers.get("X-Buddy-Token") != _Handler.token:
            self.send_response(401)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        if self.path == "/big":
            data = b"x" * 70000
        elif self.path == "/notjson":
            data = b"hello"
        else:
            data = _Handler.body
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class LoopbackTests(Base):
    def setUp(self):
        super().setUp()
        try:
            self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        except OSError as e:
            self.skipTest(f"loopback bind nahi hua: {e}")
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.th.start()
        self.pf, self.tf = self.tmp / "c.port", self.tmp / "c.token"
        self.pf.write_text(str(self.port), encoding="utf-8")
        self.tf.write_text(TOKEN, encoding="utf-8")
        self.cfg_comp(port_file=str(self.pf), token_file=str(self.tf), timeout=1.0)
        _Handler.seen.clear()

    def tearDown(self):
        if self.srv is not None:
            try:
                self.srv.shutdown()
                self.srv.server_close()
            except Exception:
                pass
        super().tearDown()

    def test_health_real_http(self):
        res = VB.CompanionClient().health()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["version"], "0.1.0")
        self.assertEqual(res["pid"], 7)
        path, tok, host = _Handler.seen[0]
        self.assertEqual((path, tok, host), ("/health", TOKEN, f"127.0.0.1:{self.port}"))

    def test_wrong_token_real_http(self):
        self.tf.write_text("b" * 32, encoding="utf-8")
        res = VB.CompanionClient().health()
        self.assertFalse(res["ok"])
        self.assertIn("token galat", res["error"])

    def test_big_response_refused(self):
        self.cfg_comp(port_file=str(self.pf), token_file=str(self.tf), timeout=1.0,
                      max_response_bytes=65536)
        c = VB.CompanionClient()
        res = c._get("/health") if False else VB.http_get(self.port, TOKEN, "/big", 1.0, 65536)
        self.assertEqual(res[0], 200)
        self.assertEqual(res[1], "")
        self.assertIn("bohat bara", res[2])

    def test_not_json_real_http(self):
        st, body, err = VB.http_get(self.port, TOKEN, "/notjson", 1.0)
        self.assertEqual((st, err), (200, ""))
        self.assertEqual(body, "hello")

    def test_server_down_connect_error(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.srv = None
        res = VB.CompanionClient().health()
        self.assertFalse(res["ok"])
        self.assertIn("connect nahi hua", res["error"])


class ToolTests(Base):
    def run_tool(self, tool, args=None, client=None):
        seen = []
        with mock.patch.object(TVC, "_client", return_value=client):
            res = execute(Action(tool, args or {}), confirm=lambda t, a, r: seen.append((t, a, r)) or True)
        return res, seen

    def test_tools_registered(self):
        names = {t.name for t in registry.all_tools()}
        for n in ("vscode_status", "vscode_diagnostics", "vscode_active_file"):
            self.assertIn(n, names)

    def test_risks_safe(self):
        tools = {t.name: t for t in registry.all_tools()}
        for n in ("vscode_status", "vscode_diagnostics", "vscode_active_file"):
            self.assertEqual(tools[n].risk_level, Risk.SAFE)
            self.assertEqual(tools[n].risk_for({}), Risk.SAFE)

    def test_status_failure(self):
        fake = mock.Mock()
        fake.status.return_value = {"ok": False, "error": "companion band hai"}
        res, _ = self.run_tool("vscode_status", {}, fake)
        self.assertFalse(res.ok)
        self.assertIn("companion band hai", res.error)
        self.assertFalse(res.data["companion"])

    def test_status_ok(self):
        fake = mock.Mock()
        fake.status.return_value = {"ok": True, "version": "0.1.0", "vscode": "1.151.0",
                                    "active_file": "E:/p/main.py", "active_denied": False, "language": "python",
                                    "line": 4, "col": 2, "editors": 3, "dirty_editors": 1,
                                    "counts": {"error": 2, "warning": 1, "info": 0, "hint": 0},
                                    "folders": [{"name": "p", "path": "E:/p"}], "terminal_supported": True,
                                    "source": "copilot"}
        res, _ = self.run_tool("vscode_status", {}, fake)
        self.assertTrue(res.ok, res.error)
        out = res.output
        for want in ("chal raha hai", "VS Code 1.151.0", "Active file: E:/p/main.py", "line 4:2",
                     "Open editors: 3 (1 dirty)", "error 2, warning 1", "Workspace: p",
                     "Terminal capture: supported", "copilot (single active)"):
            self.assertIn(want, out)
        self.assertTrue(res.data["companion"])
        self.assertEqual(res.data["source"], "copilot")

    def test_status_no_file_and_denied(self):
        fake = mock.Mock()
        fake.status.return_value = {"ok": True, "vscode": "1.151.0", "version": "0.1.0", "active_file": "",
                                    "active_denied": False, "counts": {}, "editors": 0, "dirty_editors": 0,
                                    "folders": [], "terminal_supported": False, "source": ""}
        res, _ = self.run_tool("vscode_status", {}, fake)
        self.assertIn("Active file: koi nahi", res.output)
        self.assertIn("Terminal capture: is VS Code mein nahi", res.output)
        self.assertIn("approval source hint: unknown", res.output)
        fake.status.return_value = {"ok": True, "vscode": "1.151.0", "active_file": "E:/p/.env",
                                    "active_denied": True, "counts": {}, "folders": [],
                                    "terminal_supported": True, "source": "cline", "editors": 1,
                                    "dirty_editors": 0}
        res2, _ = self.run_tool("vscode_status", {}, fake)
        self.assertIn("deny_read — content nahi", res2.output)
        self.assertIn("cline (single active)", res2.output)

    def test_diagnostics_tool_ok(self):
        fake = mock.Mock()
        fake.diagnostics.return_value = {"ok": True, "items": [
            {"path": "E:/p/a.py", "severity": "error", "line": 3, "col": 5, "message": "undefined name",
             "source": "pylance", "code": "E1"}],
            "counts": {"error": 1, "warning": 2, "info": 0, "hint": 0}, "total": 1, "truncated": False,
            "skipped_denied": 1, "severity": "error"}
        res, _ = self.run_tool("vscode_diagnostics", {}, fake)
        self.assertTrue(res.ok, res.error)
        self.assertIn("E:/p/a.py:3:5 [error] undefined name (pylance)", res.output)
        self.assertIn("DATA", res.output)
        self.assertIn("1 denied files", res.output)
        self.assertEqual(res.data["items"][0]["message"], "undefined name")
        fake.diagnostics.assert_called_with(path_filter="", severity="error", limit=None)

    def test_diagnostics_tool_args_and_truncation(self):
        fake = mock.Mock()
        fake.diagnostics.return_value = {"ok": True, "items": [
            {"path": "E:/p/a.py", "severity": "error", "line": 1, "col": 1, "message": "m", "source": ""}],
            "counts": {"error": 5, "warning": 0, "info": 0, "hint": 0}, "total": 5, "truncated": True,
            "skipped_denied": 0, "severity": "error"}
        res, _ = self.run_tool("vscode_diagnostics", {"path": "src", "severity": "ALL", "limit": 2}, fake)
        fake.diagnostics.assert_called_with(path_filter="src", severity="all", limit=2)
        self.assertIn("4 aur hain", res.output)

    def test_diagnostics_tool_empty_and_invalid(self):
        fake = mock.Mock()
        fake.diagnostics.return_value = {"ok": True, "items": [], "counts": {}, "total": 0,
                                         "truncated": False, "skipped_denied": 0}
        res, _ = self.run_tool("vscode_diagnostics", {}, fake)
        self.assertIn("koi diagnostic nahi mila", res.output)
        fake2 = mock.Mock()
        fake2.diagnostics.return_value = {"ok": False, "error": "severity 'fatal' galat — allowed: ..."}
        res2, _ = self.run_tool("vscode_diagnostics", {"severity": "fatal"}, fake2)
        self.assertFalse(res2.ok)
        self.assertIn("severity", res2.error)

    def test_active_file_tool(self):
        fake = mock.Mock()
        fake.active_file.return_value = {"ok": True, "file": None}
        res, _ = self.run_tool("vscode_active_file", {}, fake)
        self.assertIn("Koi active file nahi", res.output)
        fake.active_file.return_value = {"ok": True, "file": "E:/p/a.py", "language": "python", "line": 2,
                                         "col": 1, "dirty": True, "selection": "abc", "denied": False,
                                         "truncated": False, "sel_start": [1, 1], "sel_end": [2, 1]}
        res2, _ = self.run_tool("vscode_active_file", {}, fake)
        self.assertIn("Active file: E:/p/a.py", res2.output)
        self.assertIn("Selection (1:1 - 2:1):", res2.output)
        self.assertIn("abc", res2.output)
        self.assertEqual(res2.data["selection"], "abc")
        fake.active_file.return_value = {"ok": True, "file": "E:/p/.env", "language": "dotenv", "line": 1,
                                         "col": 1, "dirty": False, "selection": "", "denied": True,
                                         "truncated": False}
        res3, _ = self.run_tool("vscode_active_file", {}, fake)
        self.assertIn("deny_read", res3.output)
        self.assertTrue(res3.data["denied"])
        self.assertEqual(res3.data["selection"], "")
        res4, _ = self.run_tool("vscode_active_file", {"include_selection": False}, fake)
        fake.active_file.assert_called_with(include_selection=False)

    def test_active_file_tool_failure(self):
        fake = mock.Mock()
        fake.active_file.return_value = {"ok": False, "error": "companion band hai"}
        res, _ = self.run_tool("vscode_active_file", {}, fake)
        self.assertFalse(res.ok)
        self.assertIn("companion band hai", res.error)


class BrainTests(Base):
    @classmethod
    def setUpClass(cls):
        registry.discover()
        from brain.rule_brain import RuleBrain

        cls.brain = RuleBrain()

    def test_routes(self):
        cases = {
            "vscode status": "vscode_status",
            "vscode ka status dikhao": "vscode_status",
            "companion ka status batao": "vscode_status",
            "vscode errors dikhao": "vscode_diagnostics",
            "vscode diagnostics": "vscode_diagnostics",
            "errors dikhao": "vscode_diagnostics",
            "vscode ki active file dikhao": "vscode_active_file",
            "kaunsi file khuli hai": "vscode_active_file",
            "active file batao": "vscode_active_file",
        }
        for text, tool in cases.items():
            a = self.brain.decide(text)
            self.assertIsNotNone(a, text)
            self.assertEqual(a.tool, tool, text)

    def test_no_conflict_with_apps(self):
        self.assertIn(self.brain.decide("vscode kholo").tool, ("app_open", "open_app"))
        self.assertEqual(self.brain.decide("vscode approvals dikhao").tool, "vscode_settings_show")


class FixLoopHookTests(Base):
    def setUp(self):
        super().setUp()
        cfg.set("fix_loop_enabled", True)
        cfg.set("fix_loop_max_iters", 2)
        cfg.set("fix_loop_max_seconds", 120)
        cfg.set("fix_loop_command_timeout", 60)
        cfg.set("fix_loop_test_command", "")
        import sys

        cfg.set("fix_loop_test_command",
                f'"{sys.executable}" -c "import calc, sys; sys.exit(0 if calc.add(2, 3) == 5 else 1)"')
        cfg.set("fixloop_state_file", str(self.tmp / "state.json"))
        cfg.set("fixloop_journal_file", str(self.tmp / "journal.jsonl"))
        cfg.set("backup_dir", str(self.tmp / "bak"))
        cfg.set("capability_override", "uia")
        cfg.set("allowed_paths", [str(self.tmp)])
        self.proj = self.tmp / "proj"
        (self.proj / "tests").mkdir(parents=True)
        (self.proj / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (self.proj / "tests" / "test_calc.py").write_text(
            "import unittest\nfrom calc import add\n\nclass T(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n", encoding="utf-8")

    def test_build_prompt_with_diagnostics(self):
        d = [{"path": "E:/p/calc.py", "line": 2, "col": 12, "message": "api_key=SECRET42VALUE bad return"}]
        p = FL.build_prompt(self.proj, "fail", 1, 3, diagnostics=d)
        self.assertIn("VS Code diagnostics", p)
        self.assertIn("E:/p/calc.py:2:12", p)
        self.assertNotIn("SECRET42VALUE", p)
        self.assertIn("REDACTED", p)

    def test_build_prompt_without_diagnostics_unchanged(self):
        p = FL.build_prompt(self.proj, "fail", 1, 3)
        self.assertNotIn("VS Code diagnostics", p)

    def test_run_uses_diag_fn(self):
        class Fix:
            def __init__(self, project):
                self.project = project
                self.prompts = []

            def send_prompt(self, text):
                self.prompts.append(text)
                (self.project / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
                return "fixed"

        ad = Fix(self.proj)
        diag = [{"path": str(self.proj / "calc.py"), "line": 2, "col": 1, "message": "hint: use +"}]
        res = FL.run(self.proj, adapter=ad, diag_fn=lambda p: diag)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["diagnostics"], 1)
        self.assertIn("VS Code diagnostics", ad.prompts[0])
        self.assertIn("hint: use +", ad.prompts[0])
        lines = [json.loads(x) for x in Path(cfg.get("fixloop_journal_file")).read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(e.get("event") == "iter" and e.get("companion_diag") == 1 for e in lines))

    def test_run_diag_fn_raises_is_safe(self):
        class Fix:
            def __init__(self, project):
                self.project = project

            def send_prompt(self, text):
                (self.project / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
                return "ok"

        def boom(p):
            raise RuntimeError("companion down")

        res = FL.run(self.proj, adapter=Fix(self.proj), diag_fn=boom)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["diagnostics"], 0)

    def test_default_diags_when_companion_absent(self):
        self.cfg_comp(port_file=str(self.tmp / "nope.port"), token_file=str(self.tmp / "nope.token"))
        self.assertEqual(FL._companion_diags(self.proj), [])


class SourceHintTests(Base):
    def test_companion_hint_for_vscode(self):
        self.assertEqual(SRC.detect_source("Code - main.py", "Code.exe", companion_fn=lambda: "copilot"), "copilot")
        self.assertEqual(SRC.detect_source("main.py - Visual Studio Code", "Code.exe",
                                           companion_fn=lambda: "cline"), "cline")

    def test_non_vscode_never_asks_companion(self):
        calls = []
        self.assertEqual(SRC.detect_source("Notepad", "notepad.exe",
                                           companion_fn=lambda: calls.append(1) or "copilot"), "unknown")
        self.assertEqual(calls, [])

    def test_companion_junk_or_raises(self):
        self.assertEqual(SRC.detect_source("Code - x", "Code.exe", companion_fn=lambda: "weird"), "unknown")
        def boom():
            raise RuntimeError("x")
        self.assertEqual(SRC.detect_source("Code - x", "Code.exe", companion_fn=boom), "unknown")

    def test_explicit_title_wins(self):
        def boom():
            raise AssertionError("companion nahi poochhna chahiye")

        self.assertEqual(SRC.detect_source("Claude Code", "Code.exe", companion_fn=boom), "claude-code")
        self.assertEqual(SRC.detect_source("GitHub Copilot", "Code.exe", companion_fn=boom), "copilot")

    def test_looks_like_vscode(self):
        self.assertTrue(SRC._looks_like_vscode("Code - main.py", "Code.exe"))
        self.assertTrue(SRC._looks_like_vscode("main.py - Visual Studio Code", "Code.exe"))
        self.assertFalse(SRC._looks_like_vscode("Notepad", "notepad.exe"))
        self.assertFalse(SRC._looks_like_vscode("", ""))


class DoctorTests(Base):
    def test_disabled(self):
        from ui import doctor

        self.cfg_comp(enabled=False)
        rows = doctor.companion_section()
        self.assertEqual(rows[0][0], None)
        self.assertIn("disabled", rows[0][2])

    def test_port_missing(self):
        from ui import doctor

        self.cfg_comp(port_file=str(self.tmp / "no.port"), token_file=str(self.tmp / "no.token"))
        rows = doctor.companion_section()
        self.assertTrue(any("band hai" in r[2] for r in rows))

    def test_live_ok(self):
        from ui import doctor

        self.cfg_comp(port_file=str(self.tmp / "p"), token_file=str(self.tmp / "t"))
        ep = {"ok": True, "port": 5555, "token": TOKEN, "port_file": "p", "token_file": "t", "error": ""}
        st = {"ok": True, "version": "0.1.0", "vscode": "1.151.0", "active_file": "E:/p/a.py",
              "counts": {"error": 2, "warning": 1}, "editors": 4, "terminal_supported": True, "source": "cline"}
        with mock.patch.object(VB, "read_endpoint", return_value=ep), \
                mock.patch.object(VB.CompanionClient, "status", return_value=st):
            rows = doctor.companion_section()
        labels = {r[1]: r[2] for r in rows}
        self.assertIn("127.0.0.1:5555", labels["endpoint"])
        self.assertIn("VS Code 1.151.0", labels["live"])
        self.assertEqual(labels["active file"], "E:/p/a.py")
        self.assertIn("error 2", labels["diagnostics"])
        self.assertIn("supported", labels["terminal capture"])
        self.assertEqual(labels["agents"], "cline")

    def test_live_fail(self):
        from ui import doctor

        self.cfg_comp(port_file=str(self.tmp / "p"), token_file=str(self.tmp / "t"))
        ep = {"ok": True, "port": 5555, "token": TOKEN, "port_file": "p", "token_file": "t", "error": ""}
        with mock.patch.object(VB, "read_endpoint", return_value=ep), \
                mock.patch.object(VB.CompanionClient, "status", return_value={"ok": False, "error": "connect fail"}):
            rows = doctor.companion_section()
        self.assertTrue(any("connect nahi hua" in r[2] for r in rows))


class ExtensionFilesTests(unittest.TestCase):
    def test_package_json(self):
        pkg = json.loads((ROOT / "vscode_companion" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["name"], "buddy-companion")
        self.assertEqual(pkg["main"], "./extension.js")
        self.assertIn("onStartupFinished", pkg["activationEvents"])
        self.assertNotIn("configuration", pkg.get("contributes", {}))
        cmds = [c["command"] for c in pkg["contributes"]["commands"]]
        self.assertEqual(cmds, ["buddyCompanion.status", "buddyCompanion.restart"])

    def test_extension_safety_static(self):
        js = (ROOT / "vscode_companion" / "extension.js").read_text(encoding="utf-8")
        for want in ("127.0.0.1", "timingSafeEqual", "x-buddy-token", "method !== 'GET'",
                     "onDidEndTerminalShellExecution", "/diagnostics", "/active_file", "/agents"):
            self.assertIn(want, js)
        for bad in ("child_process", "sendText", "applyEdit", "workspace.fs.writeFile", "eval(",
                    "execSync", "exec("):
            self.assertNotIn(bad, js)

    def test_extension_files_only(self):
        names = sorted(p.name for p in (ROOT / "vscode_companion").iterdir())
        self.assertEqual(names, ["README.md", "extension.js", "package.json"])

    def test_docs_exist(self):
        doc = (ROOT / "docs" / "VSCODE_COMPANION.md").read_text(encoding="utf-8")
        for want in ("127.0.0.1", "X-Buddy-Token", "/diagnostics", "T14", "read-only"):
            self.assertIn(want, doc)


if __name__ == "__main__":
    unittest.main()
