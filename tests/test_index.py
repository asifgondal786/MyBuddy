"""Step 13.4 tests: file index (FTS5 + LIKE fallback), deny-list, incremental, watcher, tools, RuleBrain."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from core import index as IX
from core import registry
from core.config import cfg
from core.models import Action

KEYS = ("index_db", "index_state_file", "index_roots", "index_deny", "index_max_file_kb",
        "index_extensions", "index_pause_on_battery", "index_poll_seconds", "index_max_files",
        "deny_read", "allowed_paths")


class Base(unittest.TestCase):
    def setUp(self):
        registry.discover()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.old = {k: cfg.get(k) for k in KEYS}
        self.db = self.tmp / "index.db"
        cfg.set("index_db", str(self.db))
        cfg.set("index_state_file", str(self.tmp / "index_state.json"))
        cfg.set("index_roots", [])
        cfg.set("index_deny", [])
        cfg.set("index_max_file_kb", 512)
        cfg.set("index_extensions", [])
        cfg.set("index_pause_on_battery", False)
        cfg.set("index_max_files", 20000)
        cfg.set("deny_read", [])
        cfg.set("allowed_paths", [str(self.tmp)])
        self.root = self.tmp / "proj"
        self.root.mkdir()

    def tearDown(self):
        for k, v in self.old.items():
            cfg.set(k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, text, root=None):
        p = (root or self.root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text, encoding="utf-8")
        return p

    def make_tree(self):
        self.a = self.write("a.py", "def hello():\n    return 'pytest magicword'\n")
        self.notes = self.write("notes.md", "# Guide\nUnicode: नमस्ते दुनिया\n")
        self.sub = self.write("sub/b.txt", "needle in sub folder\n")
        self.write(".env", "MY_TOKEN=magicword\n")
        self.write("id_rsa", "magicword key material\n")
        self.write(".ssh/config", "Host x\n  magicword\n")
        self.write("settings.json", '{"x": "magicword"}')
        self.write("key.pem", "magicword pem")
        self.write("secret_notes.txt", "magicword secret")
        self.write("AppData/Local/Google/Chrome/User Data/Default/Cookies", "magicword cookie")
        self.write("node_modules/pkg/index.js", "magicword dep")
        self.write(".git/config", "magicword git")
        self.write("big.txt", "x" * 600 * 1024)
        self.write("bin.txt", b"\x00\x01magicword")
        self.write("data.xyz", "magicword other ext")

    def run_tool(self, name, args=None, confirm=None):
        from core.executor import execute

        return execute(Action(name, args or {}), confirm=confirm)

    def rows(self, db=None):
        conn = sqlite3.connect(str(db or self.db))
        try:
            return [r[0] for r in conn.execute("SELECT path FROM files").fetchall()]
        finally:
            conn.close()


class TestConfig(Base):
    def test_defaults_extensions(self):
        exts = IX.extensions()
        self.assertIn(".py", exts)
        self.assertIn(".md", exts)

    def test_extra_extensions_override(self):
        cfg.set("index_extensions", [".LOG", "xyz"])
        self.assertEqual(IX.extensions(), (".log", ".xyz"))

    def test_deny_globs_defaults_and_extra(self):
        g = IX.deny_globs()
        self.assertIn("**/User Data/**", g)
        self.assertIn("node_modules/**", g)
        cfg.set("index_deny", ["*.log"])
        self.assertIn("*.log", IX.deny_globs())

    def test_denied_by_cases(self):
        for p in (".env", ".env.local", "id_rsa", "key.pem", "a/b/.ssh/config", "settings.json",
                  "x/secret.txt", "x/password.txt", "AppData/Local/Google/Chrome/User Data/Default/Cookies",
                  "proj/node_modules/a.js", "proj/.git/config", "x.db", "Cookies", "Local State"):
            self.assertTrue(IX.is_denied(p), p)
        for p in ("a.py", "src/app/main.ts", "docs/readme.md"):
            self.assertFalse(IX.is_denied(p), p)

    def test_denied_by_respects_deny_read_extra(self):
        cfg.set("deny_read", ["*.vault"])
        self.assertTrue(IX.is_denied("x/thing.vault"))

    def test_roots_from_config_skips_missing_and_expands_env(self):
        cfg.set("index_roots", [str(self.root), str(self.tmp / "nope")])
        self.assertEqual(IX.roots_from_config(), [self.root.resolve()])
        with mock.patch.dict(os.environ, {"BUDDY_IDX_ROOT": str(self.root)}):
            cfg.set("index_roots", ["$BUDDY_IDX_ROOT"])
            self.assertEqual(IX.roots_from_config(), [self.root.resolve()])

    def test_roots_from_config_accepts_string(self):
        cfg.set("index_roots", str(self.root))
        self.assertEqual(IX.roots_from_config(), [self.root.resolve()])

    def test_roots_dedupe(self):
        cfg.set("index_roots", [str(self.root), str(self.root)])
        self.assertEqual(len(IX.roots_from_config()), 1)

    def test_status_defaults(self):
        st = IX.status()
        self.assertFalse(st["exists"])
        self.assertEqual(st["files"], 0)
        self.assertEqual(st["roots"], [])
        self.assertFalse(st["paused"])
        self.assertIn("db", st)

    def test_on_battery_no_psutil(self):
        with mock.patch.dict(sys.modules, {"psutil": None}):
            self.assertFalse(IX.on_battery())

    def test_on_battery_fake(self):
        fake = types.SimpleNamespace(sensors_battery=lambda: types.SimpleNamespace(power_plugged=False))
        with mock.patch.dict(sys.modules, {"psutil": fake}):
            self.assertTrue(IX.on_battery())
        fake2 = types.SimpleNamespace(sensors_battery=lambda: types.SimpleNamespace(power_plugged=True))
        with mock.patch.dict(sys.modules, {"psutil": fake2}):
            self.assertFalse(IX.on_battery())

    def test_on_battery_none_battery(self):
        fake = types.SimpleNamespace(sensors_battery=lambda: None)
        with mock.patch.dict(sys.modules, {"psutil": fake}):
            self.assertFalse(IX.on_battery())


class TestBuild(Base):
    def test_build_no_roots(self):
        st = IX.build()
        self.assertEqual(st["roots"], [])
        self.assertEqual(st["indexed"], 0)
        self.assertIn("index_roots", st["reason"])

    def test_build_planted_secrets_never_indexed(self):
        self.make_tree()
        st = IX.build(roots=[self.root])
        self.assertGreaterEqual(st["skipped_denied"], 5)
        self.assertEqual(st["skipped_big"], 1)
        self.assertEqual(st["skipped_binary"], 1)
        self.assertEqual(st["skipped_ext"], 1)
        self.assertEqual(st["indexed"], 3)
        stored = self.rows()
        names = {Path(p).name for p in stored}
        self.assertEqual(names, {"a.py", "notes.md", "b.txt"})
        for p in stored:
            self.assertFalse(IX.is_denied(p), p)

    def test_build_never_returns_planted_secret_in_search(self):
        self.make_tree()
        IX.build(roots=[self.root])
        hits = IX.search("magicword")
        self.assertEqual([Path(h["path"]).name for h in hits], ["a.py"])

    def test_planted_secrets_absent_from_db_content(self):
        self.make_tree()
        IX.build(roots=[self.root])
        conn = sqlite3.connect(str(self.db))
        try:
            paths = [r[0] for r in conn.execute("SELECT path FROM files").fetchall()]
            bodies = [r[0] for r in conn.execute("SELECT body FROM files").fetchall()]
        finally:
            conn.close()
        for bad in (".env", "id_rsa", "settings.json", "Cookies", "config", "secret_notes", "key.pem"):
            self.assertFalse(any(bad in p.lower() for p in paths), bad)
        self.assertFalse(any("MY_TOKEN" in b for b in bodies))

    def test_build_incremental_unchanged(self):
        self.make_tree()
        first = IX.build(roots=[self.root])
        second = IX.build(roots=[self.root])
        self.assertEqual(first["indexed"], 3)
        self.assertEqual(second["indexed"], 0)
        self.assertEqual(second["unchanged"], 3)

    def test_build_incremental_reindex_changed(self):
        self.make_tree()
        IX.build(roots=[self.root])
        self.a.write_text("def hello():\n    return 'changedword'\n", encoding="utf-8")
        os.utime(self.a, (self.a.stat().st_atime, self.a.stat().st_mtime + 10))
        st = IX.build(roots=[self.root])
        self.assertEqual(st["indexed"], 1)
        self.assertEqual(st["unchanged"], 2)
        self.assertEqual(len(IX.search("changedword")), 1)
        self.assertEqual(IX.search("magicword"), [])

    def test_build_incremental_removes_deleted(self):
        self.make_tree()
        IX.build(roots=[self.root])
        self.notes.unlink()
        st = IX.build(roots=[self.root])
        self.assertEqual(st["removed"], 1)
        self.assertEqual(IX.search("Unicode"), [])
        self.assertEqual(len(self.rows()), 2)

    def test_build_force_reindexes_all(self):
        self.make_tree()
        IX.build(roots=[self.root])
        st = IX.build(roots=[self.root], force=True)
        self.assertEqual(st["indexed"], 3)
        self.assertEqual(st["unchanged"], 0)

    def test_build_custom_deny_glob(self):
        self.write("debug.log", "magicword log")
        cfg.set("index_deny", ["*.log"])
        st = IX.build(roots=[self.root])
        self.assertEqual(st["skipped_denied"], 1)
        self.assertEqual(IX.search("magicword"), [])

    def test_build_custom_max_kb(self):
        self.write("mid.txt", "y" * 2048)
        cfg.set("index_max_file_kb", 1)
        st = IX.build(roots=[self.root])
        self.assertEqual(st["skipped_big"], 1)

    def test_build_custom_extensions_only(self):
        self.write("code.py", "magicword py")
        self.write("other.md", "magicword md")
        cfg.set("index_extensions", [".md"])
        st = IX.build(roots=[self.root])
        self.assertEqual(st["skipped_ext"], 1)
        hits = IX.search("magicword")
        self.assertEqual([Path(h["path"]).name for h in hits], ["other.md"])

    def test_build_unicode_search(self):
        self.write("hindi.txt", "नमस्ते दुनिया magicword")
        IX.build(roots=[self.root])
        hits = IX.search("नमस्ते")
        self.assertEqual(len(hits), 1)
        self.assertEqual(Path(hits[0]["path"]).name, "hindi.txt")

    def test_build_missing_root_counts_error(self):
        st = IX.build(roots=[self.tmp / "nope"])
        self.assertEqual(st["errors"], 1)
        self.assertEqual(st["indexed"], 0)

    def test_build_truncated_max_files(self):
        for i in range(4):
            self.write(f"f{i}.txt", f"word{i} content")
        st = IX.build(roots=[self.root], max_files=2)
        self.assertTrue(st["truncated"])
        self.assertLessEqual(st["indexed"] + st["unchanged"], 2)

    def test_build_redacts_body_and_snippet(self):
        tok = "sk-" + "ant-" + "api03-" + "Q" * 40
        self.write("leak.py", f"leakword = '{tok}'\n")
        IX.build(roots=[self.root])
        conn = sqlite3.connect(str(self.db))
        try:
            body = conn.execute("SELECT body FROM files").fetchone()[0]
        finally:
            conn.close()
        self.assertNotIn(tok, body)
        self.assertIn("[REDACTED", body)
        hits = IX.search("leakword")
        self.assertEqual(len(hits), 1)
        self.assertNotIn(tok, hits[0]["snippet"])
        self.assertNotIn("api03", hits[0]["snippet"])

    def test_build_symlink_loop_safe(self):
        self.write("sub/x.txt", "loopword")
        try:
            os.symlink(self.root / "sub", self.root / "sub" / "loop", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink not allowed on this machine")
        st = IX.build(roots=[self.root])
        self.assertEqual(st["indexed"], 1)
        self.assertEqual(st["errors"], 0)

    def test_build_symlink_file_skipped(self):
        real = self.write("real.txt", "symword")
        try:
            os.symlink(real, self.root / "link.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlink not allowed on this machine")
        st = IX.build(roots=[self.root])
        self.assertEqual(st["indexed"], 1)
        self.assertEqual([Path(p).name for p in self.rows()], ["real.txt"])

    def test_build_skips_symlinked_dir(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "o.txt").write_text("outsideword", encoding="utf-8")
        try:
            os.symlink(outside, self.root / "ext", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink not allowed on this machine")
        st = IX.build(roots=[self.root])
        self.assertEqual(st["indexed"], 0)

    def test_build_empty_file_ok(self):
        self.write("empty.txt", "")
        st = IX.build(roots=[self.root])
        self.assertEqual(st["indexed"], 1)

    def test_build_records_last_build_in_state(self):
        self.write("a.txt", "hello")
        IX.build(roots=[self.root])
        st = IX.load_state()
        self.assertIn("at", st["last_build"])
        self.assertEqual(st["last_build"]["stats"]["indexed"], 1)

    def test_build_uses_config_roots(self):
        self.write("a.txt", "cfgrootword")
        cfg.set("index_roots", [str(self.root)])
        st = IX.build()
        self.assertEqual(st["indexed"], 1)
        self.assertEqual(len(IX.search("cfgrootword")), 1)

    def test_build_db_explicit_path(self):
        self.write("a.txt", "explicitword")
        other = self.tmp / "other.db"
        st = IX.build(roots=[self.root], db=other)
        self.assertEqual(st["indexed"], 1)
        self.assertTrue(other.is_file())
        self.assertFalse(self.db.exists())


class TestSearch(Base):
    def setUp(self):
        super().setUp()
        self.write("a.py", "def run_pytest():\n    return 'alpha beta'\n")
        self.write("b.md", "# Notes\nAlpha appears here too.\n")
        self.write("c.txt", "gamma only\n")
        self.write("sub/d.txt", "alpha in sub\n")
        IX.build(roots=[self.root])

    def test_search_missing_db(self):
        self.assertEqual(IX.search("alpha", db=self.tmp / "nope.db"), [])

    def test_search_empty_query(self):
        self.assertEqual(IX.search(""), [])
        self.assertEqual(IX.search("   "), [])

    def test_search_basic(self):
        hits = IX.search("alpha")
        self.assertEqual(len(hits), 3)
        for h in hits:
            self.assertEqual(set(h), {"path", "name", "snippet", "score"})

    def test_search_prefix(self):
        hits = IX.search("alph")
        self.assertEqual(len(hits), 3)

    def test_search_multi_token_and(self):
        hits = IX.search("alpha beta")
        self.assertEqual(len(hits), 1)
        self.assertEqual(Path(hits[0]["path"]).name, "a.py")

    def test_search_no_hit(self):
        self.assertEqual(IX.search("zzzznope"), [])

    def test_search_limit(self):
        hits = IX.search("alpha", limit=1)
        self.assertEqual(len(hits), 1)

    def test_search_root_filter(self):
        hits = IX.search("alpha", root=str(self.root / "sub"))
        self.assertEqual([Path(h["path"]).name for h in hits], ["d.txt"])

    def test_search_snippet_has_brackets(self):
        hits = IX.search("gamma")
        self.assertIn("[gamma]", hits[0]["snippet"])

    def test_search_escapes_like_wildcards(self):
        self.write("pct.txt", "100% done")
        IX.build(roots=[self.root])
        hits = IX.search("100%")
        self.assertEqual(len(hits), 1)

    def test_search_quotes_and_symbols_safe(self):
        self.assertEqual(IX.search('" OR "'), [])
        self.assertEqual(IX.search("a* AND (b"), [])

    def test_like_fallback_search(self):
        db2 = self.tmp / "like.db"
        IX.build(roots=[self.root], db=db2, fts=False)
        self.assertFalse(IX.status(db=db2)["fts"])
        hits = IX.search("alpha", db=db2)
        self.assertEqual(len(hits), 3)
        self.assertIn("[alpha]", hits[0]["snippet"].lower())

    def test_like_fallback_unicode(self):
        self.write("h.txt", "नमस्ते दुनिया")
        db2 = self.tmp / "like.db"
        IX.build(roots=[self.root], db=db2, fts=False)
        hits = IX.search("नमस्ते", db=db2)
        self.assertEqual(len(hits), 1)

    def test_search_denied_recheck(self):
        # stale/manual row for a denied file kabhi wapas na aaye
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute("INSERT OR REPLACE INTO files(path, name, body, mtime, size, root, indexed_at) "
                         "VALUES (?, ?, ?, 0, 0, ?, 0)",
                         (str(self.root / "id_rsa"), "id_rsa", "alpha topsecret", str(self.root)))
            conn.execute("INSERT INTO files_fts(path, name, body) VALUES (?, ?, ?)",
                         (str(self.root / "id_rsa"), "id_rsa", "alpha topsecret"))
            conn.commit()
        finally:
            conn.close()
        hits = IX.search("topsecret")
        self.assertEqual(hits, [])

    def test_search_many_hits_skips_denied_before_limit(self):
        conn = sqlite3.connect(str(self.db))
        try:
            for i in range(5):
                p = str(self.root / f".env{i}")
                conn.execute("INSERT OR REPLACE INTO files(path, name, body, mtime, size, root, indexed_at) "
                             "VALUES (?, ?, ?, 0, 0, ?, 0)", (p, ".env", "omegaword", str(self.root)))
                conn.execute("INSERT INTO files_fts(path, name, body) VALUES (?, ?, ?)", (p, ".env", "omegaword"))
            conn.commit()
        finally:
            conn.close()
        hits = IX.search("omegaword", limit=3)
        self.assertTrue(all(not IX.is_denied(h["path"]) for h in hits))


class TestForgetWipePause(Base):
    def setUp(self):
        super().setUp()
        self.f1 = self.write("a.py", "alpha one")
        self.f2 = self.write("sub/b.txt", "alpha two")
        self.f3 = self.write("sub/deep/c.txt", "alpha three")
        IX.build(roots=[self.root])

    def test_forget_file(self):
        self.assertEqual(IX.forget(str(self.f1)), 1)
        self.assertEqual(len(IX.search("alpha")), 2)
        self.assertTrue(self.f1.exists())

    def test_forget_folder(self):
        self.assertEqual(IX.forget(str(self.root / "sub")), 2)
        self.assertEqual([Path(h["path"]).name for h in IX.search("alpha")], ["a.py"])

    def test_forget_forward_slashes(self):
        self.assertEqual(IX.forget(str(self.f1).replace("\\", "/")), 1)

    def test_forget_relative_path(self):
        self.assertEqual(IX.forget("sub"), 2)

    def test_forget_unknown_zero(self):
        self.assertEqual(IX.forget(str(self.tmp / "nope")), 0)
        self.assertEqual(IX.forget(""), 0)

    def test_forget_no_db(self):
        self.db.unlink()
        self.assertEqual(IX.forget(str(self.f1)), 0)

    def test_forget_removes_from_fts_too(self):
        IX.forget(str(self.f1))
        hits = IX.search("alpha")
        self.assertFalse(any(Path(h["path"]).name == "a.py" for h in hits))

    def test_wipe(self):
        self.assertTrue(IX.wipe())
        self.assertFalse(self.db.exists())
        self.assertFalse(IX.wipe())
        self.assertFalse(IX.status()["exists"])

    def test_pause_resume(self):
        IX.pause("testing")
        self.assertTrue(IX.paused())
        self.assertEqual(IX.pause_reason(), "testing")
        st = IX.build(roots=[self.root])
        self.assertTrue(st["paused"])
        self.assertEqual(st["reason"], "testing")
        IX.resume()
        self.assertFalse(IX.paused())
        st = IX.build(roots=[self.root], force=True)
        self.assertFalse(st["paused"])
        self.assertEqual(st["indexed"], 3)

    def test_pause_idempotent(self):
        IX.pause("first")
        st = IX.pause("second")
        self.assertEqual(st["reason"], "first")

    def test_battery_pause_reason(self):
        cfg.set("index_pause_on_battery", True)
        with mock.patch.object(IX, "on_battery", return_value=True):
            self.assertEqual(IX.pause_reason(), "battery")
            st = IX.build(roots=[self.root])
            self.assertTrue(st["paused"])
            self.assertEqual(st["reason"], "battery")

    def test_battery_pause_disabled(self):
        cfg.set("index_pause_on_battery", False)
        with mock.patch.object(IX, "on_battery", return_value=True):
            self.assertEqual(IX.pause_reason(), "")
            st = IX.build(roots=[self.root])
            self.assertFalse(st["paused"])

    def test_paused_wins_over_battery(self):
        cfg.set("index_pause_on_battery", True)
        IX.pause("user")
        with mock.patch.object(IX, "on_battery", return_value=True):
            self.assertEqual(IX.pause_reason(), "user")

    def test_state_file_corrupt(self):
        Path(cfg.get("index_state_file")).write_text("{bad json", encoding="utf-8")
        self.assertFalse(IX.paused())
        self.assertEqual(IX.load_state()["reason"], "")

    def test_status_after_build(self):
        st = IX.status()
        self.assertTrue(st["exists"])
        self.assertEqual(st["files"], 3)
        self.assertTrue(st["fts"])
        self.assertGreater(st["size_kb"], 0)


class TestWatcher(Base):
    def test_tick_no_roots_skipped(self):
        w = IX.IndexWatcher(interval=5)
        self.assertEqual(w.tick(), {"skipped": "no roots"})

    def test_tick_paused_skipped(self):
        cfg.set("index_roots", [str(self.root)])
        IX.pause("user")
        w = IX.IndexWatcher(interval=5)
        self.assertEqual(w.tick(), {"skipped": "user"})

    def test_tick_battery_skipped(self):
        cfg.set("index_roots", [str(self.root)])
        cfg.set("index_pause_on_battery", True)
        w = IX.IndexWatcher(interval=5)
        with mock.patch.object(IX, "on_battery", return_value=True):
            self.assertEqual(w.tick(), {"skipped": "battery"})

    def test_tick_calls_build(self):
        self.write("a.txt", "watchword")
        cfg.set("index_roots", [str(self.root)])
        w = IX.IndexWatcher(interval=5)
        st = w.tick()
        self.assertEqual(st["indexed"], 1)
        self.assertEqual(len(IX.search("watchword")), 1)

    def test_tick_fake_build(self):
        seen = []
        w = IX.IndexWatcher(interval=5, build_fn=lambda force=False: seen.append(force) or {"ok": 1},
                            roots_fn=lambda: [self.root])
        self.assertEqual(w.tick(), {"ok": 1})
        self.assertEqual(seen, [False])

    def test_interval_min_clamped(self):
        self.assertEqual(IX.IndexWatcher(interval=1).interval, 5.0)
        self.assertEqual(IX.IndexWatcher(interval=60).interval, 60.0)

    def test_watcher_tick_swallows_errors_in_loop(self):
        calls = []

        def boom(force=False):
            calls.append(1)
            raise RuntimeError("boom")

        w = IX.IndexWatcher(interval=5, build_fn=boom, roots_fn=lambda: [self.root])
        with mock.patch.object(w._stop, "wait", side_effect=lambda t: w._stop.set()):
            w._loop()
        self.assertEqual(calls, [1])


class TestTools(Base):
    def test_tool_build_no_roots(self):
        res = self.run_tool("index_build")
        self.assertFalse(res.ok)
        self.assertIn("index_roots", res.error)

    def test_tool_build_and_search(self):
        self.write("a.py", "def magicneedle():\n    pass\n")
        cfg.set("index_roots", [str(self.root)])
        res = self.run_tool("index_build")
        self.assertTrue(res.ok, res.error)
        self.assertIn("1 indexed", res.output)
        res2 = self.run_tool("index_search", {"query": "magicneedle"})
        self.assertTrue(res2.ok, res2.error)
        self.assertEqual(res2.data["count"], 1)
        self.assertIn("a.py", res2.output)

    def test_tool_search_empty_index(self):
        res = self.run_tool("index_search", {"query": "x"})
        self.assertFalse(res.ok)
        self.assertIn("Index khali", res.error)

    def test_tool_search_no_hit(self):
        self.write("a.txt", "hello")
        IX.build(roots=[self.root])
        res = self.run_tool("index_search", {"query": "nothing"})
        self.assertTrue(res.ok)
        self.assertEqual(res.data["count"], 0)
        self.assertIn("Kuch nahi mila", res.output)

    def test_tool_status(self):
        self.write("a.txt", "hello")
        cfg.set("index_roots", [str(self.root)])
        IX.build(roots=[self.root])
        res = self.run_tool("index_status")
        self.assertTrue(res.ok)
        self.assertIn("Index DB", res.output)
        self.assertIn("1 files", res.output)
        self.assertIn("Roots (1)", res.output)

    def test_tool_status_paused(self):
        IX.pause("user")
        res = self.run_tool("index_status")
        self.assertIn("PAUSED", res.output)

    def test_tool_forget(self):
        self.write("a.txt", "hello")
        IX.build(roots=[self.root])
        res = self.run_tool("index_forget", {"path": str(self.root / "a.txt")}, confirm=True)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.data["removed"], 1)
        res2 = self.run_tool("index_forget", {"path": "nope"}, confirm=True)
        self.assertFalse(res2.ok)

    def test_tool_wipe(self):
        self.write("a.txt", "hello")
        IX.build(roots=[self.root])
        res = self.run_tool("index_wipe", {}, confirm=True)
        self.assertTrue(res.ok, res.error)
        self.assertFalse(self.db.exists())
        res2 = self.run_tool("index_wipe", {}, confirm=True)
        self.assertTrue(res2.ok)
        self.assertFalse(res2.data["removed"])

    def test_tool_pause_resume(self):
        res = self.run_tool("index_pause")
        self.assertTrue(res.ok)
        self.assertTrue(IX.paused())
        res2 = self.run_tool("index_resume")
        self.assertTrue(res2.ok)
        self.assertFalse(IX.paused())

    def test_tool_build_paused(self):
        cfg.set("index_roots", [str(self.root)])
        IX.pause("user")
        res = self.run_tool("index_build")
        self.assertFalse(res.ok)
        self.assertIn("paused", res.error.lower())


class TestRuleBrainIndex(unittest.TestCase):
    def setUp(self):
        registry.discover()
        from brain.rule_brain import RuleBrain

        self.b = RuleBrain()

    def test_phrases(self):
        cases = {
            "index banao": ("index_build", {}),
            "files index karo": ("index_build", {}),
            "index build karo": ("index_build", {}),
            "index mein pytest dhoondo": ("index_search", {"query": "pytest"}),
            "index se 'config' dhundo": ("index_search", {"query": "config"}),
            "index search karo main.py": ("index_search", {"query": "main.py"}),
            "index status": ("index_status", {}),
            "index ka haal": ("index_status", {}),
            "index pause": ("index_pause", {"reason": "user"}),
            "index resume": ("index_resume", {}),
            "index chalu karo": ("index_resume", {}),
            "index wipe karo": ("index_wipe", {}),
            "index saaf karo": ("index_wipe", {}),
            "index se hatao E:/x/a.py": ("index_forget", {"path": "E:/x/a.py"}),
        }
        for text, (tool, args) in cases.items():
            a = self.b.decide(text)
            self.assertIsNotNone(a, text)
            self.assertEqual(a.tool, tool, text)
            self.assertEqual(a.args, args, text)
