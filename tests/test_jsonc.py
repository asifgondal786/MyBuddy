"""core/jsonc.py tests — reader + minimal patcher (comments/CRLF/BOM/trailing commas)."""
import unittest

from core import jsonc
from core.jsonc import JsoncError

SAMPLE = (
    "// top comment\r\n"
    "{\r\n"
    "  // editor settings\r\n"
    '  "editor.fontSize": 14,\r\n'
    '  "files.autoSave": "afterDelay", // inline comment\r\n'
    "  /* block\r\n"
    "     comment */\r\n"
    '  "chat.tools.terminal.autoApprove": {\r\n'
    '    "pytest": true,\r\n'
    "  },\r\n"
    "}\r\n"
)

TEXT = '{\n  "a": 1,\n  "b": 2,\n  "c": 3\n}\n'


class TestParse(unittest.TestCase):
    def test_comments_trailing_commas_crlf(self):
        data = jsonc.parse(SAMPLE)
        self.assertEqual(data["editor.fontSize"], 14)
        self.assertEqual(data["chat.tools.terminal.autoApprove"], {"pytest": True})

    def test_bom(self):
        self.assertEqual(jsonc.parse('\ufeff{"a": 1}'), {"a": 1})

    def test_empty_and_comment_only(self):
        self.assertEqual(jsonc.parse(""), {})
        self.assertEqual(jsonc.parse("   \n"), {})
        self.assertEqual(jsonc.parse("// sirf comment\n/* aur yeh */\n"), {})

    def test_duplicate_keys_last_wins(self):
        self.assertEqual(jsonc.parse('{"a": 1, "a": 2}'), {"a": 2})

    def test_comment_markers_inside_strings_safe(self):
        data = jsonc.parse('{"url": "https://x//y", "s": "/* not comment */", "b": "a\\"b"}')
        self.assertEqual(data["url"], "https://x//y")
        self.assertEqual(data["s"], "/* not comment */")
        self.assertEqual(data["b"], 'a"b')

    def test_errors(self):
        for bad in ('{"a": "x}', '{"a" 1}', '{"a": /* x', '{"a": 1', '{"a": 1} garbage', '{"a": }'):
            with self.assertRaises(JsoncError, msg=bad):
                jsonc.parse(bad)

    def test_large_file(self):
        big = "{\n" + ",\n".join(f'  "k{i}": {i}' for i in range(3000)) + "\n}\n"
        self.assertEqual(len(jsonc.parse(big)), 3000)
        out = jsonc.set_values(big, {"k2999": 7, "naya": True})
        data = jsonc.parse(out)
        self.assertEqual((data["k2999"], data["naya"]), (7, True))
        self.assertIn('  "k0": 0,', out)


class TestSetValues(unittest.TestCase):
    def test_existing_key_only_value_changes(self):
        out = jsonc.set_values(SAMPLE, {"chat.tools.terminal.autoApprove": {"pytest": True, "git status": True}})
        self.assertIn('    "pytest": true,\r\n    "git status": true\r\n  },\r\n', out)
        for c in ("// top comment", "// editor settings", "// inline comment", "/* block", "comment */"):
            self.assertIn(c, out)
        self.assertNotIn("\n\n", out.replace("\r\n", ""))  # CRLF file mein LF mix nahi
        self.assertEqual(out.count("\r\n"), out.count("\n"))
        self.assertIn('"editor.fontSize": 14,\r\n', out)

    def test_new_key_keeps_trailing_comma_style(self):
        out = jsonc.set_values(SAMPLE, {"chat.tools.urls.autoApprove": {"https://localhost/**": True}})
        self.assertIn('  "chat.tools.urls.autoApprove": {\r\n    "https://localhost/**": true\r\n  },\r\n}\r\n', out)
        self.assertEqual(jsonc.parse(out)["chat.tools.urls.autoApprove"], {"https://localhost/**": True})

    def test_new_key_no_trailing_comma(self):
        out = jsonc.set_values(TEXT, {"d": "x"})
        self.assertEqual(out, '{\n  "a": 1,\n  "b": 2,\n  "c": 3,\n  "d": "x"\n}\n')

    def test_no_change_returns_same_text(self):
        self.assertEqual(jsonc.set_values(SAMPLE, {"editor.fontSize": 14}), SAMPLE)

    def test_duplicate_key_sab_occurrences_update(self):
        out = jsonc.set_values('{"a": 1, "a": 2}', {"a": 3})
        self.assertEqual(out, '{"a": 3, "a": 3}')
        self.assertEqual(jsonc.parse(out), {"a": 3})

    def test_empty_file(self):
        out = jsonc.set_values("", {"k": {"a": True}})
        self.assertEqual(out, '{\n  "k": {\n    "a": true\n  }\n}\n')
        self.assertEqual(jsonc.parse(out), {"k": {"a": True}})

    def test_comment_only_file(self):
        out = jsonc.set_values("// meri settings\n", {"k": 1})
        self.assertEqual(out, '// meri settings\n{\n  "k": 1\n}\n')
        self.assertEqual(jsonc.parse(out), {"k": 1})

    def test_empty_object_variants(self):
        self.assertEqual(jsonc.set_values("{}", {"k": 1}), '{\n  "k": 1\n}')
        self.assertEqual(jsonc.set_values("{ }", {"k": 1}), '{\n  "k": 1\n}')
        self.assertEqual(jsonc.set_values("{\n}", {"k": 1}), '{\n  "k": 1\n}')
        self.assertEqual(jsonc.set_values("{\n  // keep\n}", {"k": 1}), '{\n  // keep\n  "k": 1\n}')
        self.assertEqual(jsonc.set_values("{ /* c */ }", {"k": 1}), '{ /* c */ \n  "k": 1\n}')

    def test_bom_and_indent_preserved(self):
        src = '\ufeff{\n\t"a": 1\n}\n'
        out = jsonc.set_values(src, {"a": 2, "b": [1, 2]})
        self.assertTrue(out.startswith("\ufeff{"))
        self.assertEqual(out, '\ufeff{\n\t"a": 2,\n\t"b": [1, 2]\n}\n')
        self.assertEqual(jsonc.members(src)[0].key_start, 4)

    def test_existing_multiline_to_scalar(self):
        out = jsonc.set_values(SAMPLE, {"chat.tools.terminal.autoApprove": ["pytest"]})
        self.assertIn('  "chat.tools.terminal.autoApprove": ["pytest"],\r\n', out)
        self.assertNotIn('"pytest": true', out)

    def test_detect_unit(self):
        self.assertEqual(jsonc.detect_unit(TEXT), "  ")
        self.assertEqual(jsonc.detect_unit('{\n    "a": 1\n}'), "    ")
        self.assertEqual(jsonc.detect_unit(""), "  ")


class TestRemoveKeys(unittest.TestCase):
    def test_middle_last_first(self):
        self.assertEqual(jsonc.remove_keys(TEXT, ["b"]), '{\n  "a": 1,\n  "c": 3\n}\n')
        self.assertEqual(jsonc.remove_keys(TEXT, ["c"]), '{\n  "a": 1,\n  "b": 2\n}\n')
        self.assertEqual(jsonc.remove_keys(TEXT, ["a"]), '{\n  "b": 2,\n  "c": 3\n}\n')

    def test_multiple_and_all(self):
        self.assertEqual(jsonc.remove_keys(TEXT, ["a", "c"]), '{\n  "b": 2\n}\n')
        self.assertEqual(jsonc.remove_keys(TEXT, ["a", "b", "c"]), "{\n}\n")
        self.assertEqual(jsonc.parse(jsonc.remove_keys(TEXT, ["a", "b", "c"])), {})

    def test_missing_key_noop(self):
        self.assertEqual(jsonc.remove_keys(TEXT, ["zzz"]), TEXT)
        self.assertEqual(jsonc.remove_keys(TEXT, []), TEXT)

    def test_trailing_comma_style_kept(self):
        t = '{\n  "a": 1,\n  "b": 2,\n}\n'
        self.assertEqual(jsonc.remove_keys(t, ["b"]), '{\n  "a": 1,\n}\n')

    def test_comments_kept(self):
        t = '{\n  // pehla\n  "a": 1,\n  // doosra\n  "b": 2\n}\n'
        out = jsonc.remove_keys(t, ["b"])
        self.assertEqual(out, '{\n  // pehla\n  "a": 1\n  // doosra\n}\n')
        self.assertEqual(jsonc.parse(out), {"a": 1})

    def test_inline_object(self):
        self.assertEqual(jsonc.remove_keys('{"a": 1, "b": 2}', ["a"]), '{ "b": 2}')
        self.assertEqual(jsonc.parse(jsonc.remove_keys('{"a": 1, "b": 2}', ["b"])), {"a": 1})

    def test_crlf_and_bom(self):
        t = '\ufeff{\r\n  "a": 1,\r\n  "b": 2\r\n}\r\n'
        out = jsonc.remove_keys(t, ["b"])
        self.assertEqual(out, '\ufeff{\r\n  "a": 1\r\n}\r\n')

    def test_multiline_value_member(self):
        out = jsonc.remove_keys(SAMPLE, ["chat.tools.terminal.autoApprove"])
        self.assertNotIn("pytest", out)
        self.assertEqual(jsonc.parse(out)["editor.fontSize"], 14)
        self.assertIn("/* block", out)

    def test_set_then_remove_roundtrip(self):
        out = jsonc.set_values(SAMPLE, {"chat.tools.urls.autoApprove": {"https://localhost/**": True}})
        out2 = jsonc.remove_keys(out, ["chat.tools.urls.autoApprove"])
        self.assertEqual(out2, SAMPLE)


if __name__ == "__main__":
    unittest.main()
