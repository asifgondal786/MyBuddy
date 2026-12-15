"""JSONC (JSON with comments) reader + minimal text patcher (Phase 13.1).

VS Code ki `settings.json` mein comments, trailing commas, BOM aur CRLF ho sakte hain.

- **Padhna:** comments ko spaces se badal kar (positions barqarar) `json.loads`.
- **Likhna:** kabhi `json.dump` nahi. Sirf managed keys ka value span badalta hai
  (ya nayi key closing brace se pehle daalta hai) — baqi text (comments, order,
  indentation, CRLF, BOM) waise ka waisa rehta hai.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable


class JsoncError(ValueError):
    """JSONC padha ya likha nahi ja saka."""


@dataclass(frozen=True)
class Member:
    """Root object ka ek top-level member (offsets text ke andar)."""

    key: str
    key_start: int
    key_end: int
    value_start: int
    value_end: int
    comma: int | None = None


def _split_bom(text: str) -> tuple[str, str]:
    return ("\ufeff", text[1:]) if text.startswith("\ufeff") else ("", text)


def _skip_string(s: str, i: int) -> int:
    """s[i] == '"' — closing quote ke baad ka index."""
    i += 1
    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
        elif c == '"':
            return i + 1
        else:
            i += 1
    raise JsoncError("string band nahi hui")


def _skip_ws(s: str, i: int) -> int:
    """Whitespace + line/block comments skip karo."""
    n = len(s)
    while i < n:
        c = s[i]
        if c in " \t\r\n":
            i += 1
        elif c == "/" and i + 1 < n and s[i + 1] == "/":
            j = s.find("\n", i)
            i = n if j < 0 else j
        elif c == "/" and i + 1 < n and s[i + 1] == "*":
            j = s.find("*/", i + 2)
            if j < 0:
                raise JsoncError("block comment band nahi hua")
            i = j + 2
        else:
            break
    return i


def strip_comments(text: str) -> str:
    """Comments ko spaces se badlo (newlines aur positions waise hi rehte hain)."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i = _skip_string(text, i)
        elif c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                if out[k] != "\r":
                    out[k] = " "
            i = j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            if j < 0:
                raise JsoncError("block comment band nahi hua")
            for k in range(i, j + 2):
                if out[k] not in "\r\n":
                    out[k] = " "
            i = j + 2
        else:
            i += 1
    return "".join(out)


def _drop_trailing_commas(s: str) -> str:
    out = list(s)
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '"':
            i = _skip_string(s, i)
        elif c == ",":
            j = i + 1
            while j < n and s[j] in " \t\r\n":
                j += 1
            if j < n and s[j] in "}]":
                out[i] = " "
            i += 1
        else:
            i += 1
    return "".join(out)


def parse(text: str) -> Any:
    """JSONC ko Python value mein padho (khali / sirf-comments file = {})."""
    if not isinstance(text, str):
        raise JsoncError("text str hona chahiye")
    _, body = _split_bom(text)
    s = _drop_trailing_commas(strip_comments(body))
    if not s.strip():
        return {}
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise JsoncError(f"JSONC galat hai (line {e.lineno}, col {e.colno}): {e.msg}") from None


def _value_end(s: str, i: int) -> int:
    """Value ka end index (string / object / array / primitive)."""
    n = len(s)
    if i >= n:
        raise JsoncError("value missing hai")
    c = s[i]
    if c == '"':
        return _skip_string(s, i)
    if c in "{[":
        depth = 0
        while i < n:
            c = s[i]
            if c == '"':
                i = _skip_string(s, i)
                continue
            if c == "/" and i + 1 < n and s[i + 1] == "/":
                j = s.find("\n", i)
                i = n if j < 0 else j
                continue
            if c == "/" and i + 1 < n and s[i + 1] == "*":
                j = s.find("*/", i + 2)
                if j < 0:
                    raise JsoncError("block comment band nahi hua")
                i = j + 2
                continue
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        raise JsoncError("object/array band nahi hua")
    start = i
    while i < n and s[i] not in ",}]\r\n \t":
        if s[i] == "/" and i + 1 < n and s[i + 1] in "/*":
            break
        i += 1
    if i == start:
        raise JsoncError(f"value expected (offset {start})")
    return i


def _scan(body: str) -> tuple[list[Member], int, int]:
    """Root object ke members + opening/closing brace ke offsets (BOM ke bagair)."""
    n = len(body)
    i = _skip_ws(body, 0)
    if i >= n:
        return [], -1, -1
    if body[i] != "{":
        raise JsoncError(f"root '{{' nahi mili (offset {i})")
    root_open = i
    i += 1
    out: list[Member] = []
    while True:
        i = _skip_ws(body, i)
        if i >= n:
            raise JsoncError("root object band nahi hua")
        c = body[i]
        if c == "}":
            return out, root_open, i
        if c == ",":
            i += 1
            continue
        if c != '"':
            raise JsoncError(f"key expected (offset {i})")
        ks = i
        ke = _skip_string(body, i)
        key = json.loads(body[ks:ke])
        i = _skip_ws(body, ke)
        if i >= n or body[i] != ":":
            raise JsoncError(f"'{key}' ke baad ':' nahi mila")
        i = _skip_ws(body, i + 1)
        vs = i
        ve = _value_end(body, i)
        j = _skip_ws(body, ve)
        if j < n and body[j] == ",":
            out.append(Member(key, ks, ke, vs, ve, j))
            i = j + 1
        else:
            out.append(Member(key, ks, ke, vs, ve, None))
            i = ve


def members(text: str) -> list[Member]:
    """Top-level members (BOM ho to offsets usay count karte hain)."""
    if not isinstance(text, str):
        raise JsoncError("text str hona chahiye")
    bom, body = _split_bom(text)
    shift = len(bom)
    mems, _, _ = _scan(body)
    if not shift:
        return mems
    return [Member(m.key, m.key_start + shift, m.key_end + shift, m.value_start + shift,
                   m.value_end + shift, None if m.comma is None else m.comma + shift)
            for m in mems]


def get(text: str, key: str, default: Any = None) -> Any:
    data = parse(text)
    return data.get(key, default) if isinstance(data, dict) else default


def line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _key_indent(body: str, pos: int) -> str:
    ls = body.rfind("\n", 0, pos) + 1
    pre = body[ls:pos]
    return pre if pre.strip() == "" else ""


def detect_unit(text: str) -> str:
    """File ka indentation (pehli indented member line se; warna 2 spaces)."""
    _, body = _split_bom(text)
    try:
        mems, _, _ = _scan(body)
    except JsoncError:
        mems = []
    for m in mems:
        ind = _key_indent(body, m.key_start)
        if ind:
            return ind
    m = re.search(r"(?m)^([ \t]+)\S", body)
    return m.group(1) if m else "  "


def format_value(value: Any, unit: str = "  ", base: str = "", le: str = "\n") -> str:
    """Scalar / scalar-list ek line; nested object/array multi-line (base indent ke saath)."""
    nested = (isinstance(value, dict) and bool(value)) or (
        isinstance(value, list) and any(isinstance(x, (dict, list)) for x in value))
    if not nested:
        return json.dumps(value, ensure_ascii=False)
    lines = json.dumps(value, indent=unit, ensure_ascii=False).split("\n")
    text = lines[0] + "\n" + "\n".join(base + ln for ln in lines[1:])
    return text if le == "\n" else text.replace("\n", le)


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def set_values(text: str, updates: dict[str, Any], *, unit: str | None = None) -> str:
    """Sirf `updates` wali top-level keys set karo; baqi file waise hi."""
    if not isinstance(text, str):
        raise JsoncError("text str hona chahiye")
    if not updates:
        return text
    bom, body = _split_bom(text)
    le = line_ending(body)
    unit = detect_unit(body) if unit is None else unit
    mems, root_open, root_close = _scan(body)
    try:
        current = parse(body)
    except JsoncError:
        current = None
    if not isinstance(current, dict):
        current = None

    if root_open < 0:  # khali ya sirf comments wali file
        base = "" if not body.strip() else (body if body.endswith("\n") else body + le)
        rows = [f'{unit}"{k}": {format_value(v, unit, unit, le)}' for k, v in updates.items()]
        return bom + base + "{" + le + ("," + le).join(rows) + le + "}" + le

    edits: list[tuple[int, int, str]] = []
    fresh: list[tuple[str, Any]] = []
    for k, v in updates.items():
        if current is not None and k in current and _same(current[k], v):
            continue
        occ = [m for m in mems if m.key == k]
        if occ:
            for m in occ:
                base = _key_indent(body, m.key_start)
                edits.append((m.value_start, m.value_end, format_value(v, unit, base, le)))
        else:
            fresh.append((k, v))

    if fresh:
        close_indent = _key_indent(body, root_close)
        base = close_indent + unit
        rows = [f'{base}"{k}": {format_value(v, unit, base, le)}' for k, v in fresh]
        if mems:
            last = mems[-1]
            has_comma = last.comma is not None
            at = last.comma + 1 if has_comma else last.value_end
            parts: list[str] = []
            for idx, row in enumerate(rows):
                parts.append(le + row)
                if idx < len(rows) - 1 or has_comma:
                    parts.append(",")
            edits.append((at, at, ("" if has_comma else ",") + "".join(parts)))
        else:
            inner = body[root_open + 1:root_close]
            ls = body.rfind("\n", 0, root_close) + 1
            own_line = "\n" in inner and body[ls:root_close].strip() == ""
            if own_line:
                edits.append((ls, ls, "".join(row + le for row in rows)))
            elif inner.strip() == "":
                edits.append((root_open + 1, root_close, le + ("," + le).join(rows) + le + close_indent))
            else:  # inline comment hai — usay chhode bagair closing brace se pehle daalo
                edits.append((root_close, root_close, le + ("," + le).join(rows) + le + close_indent))

    if not edits:
        return text
    out = body
    for s, e, rep in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:s] + rep + out[e:]
    return bom + out


def remove_keys(text: str, keys: Iterable[str]) -> str:
    """Top-level members hatao (sirf wahi; baqi comments/text waise hi)."""
    if not isinstance(text, str):
        raise JsoncError("text str hona chahiye")
    wanted = set(keys)
    if not wanted:
        return text
    bom, body = _split_bom(text)
    mems, root_open, _ = _scan(body)
    if root_open < 0 or not mems:
        return text
    last = mems[-1]
    edits: list[tuple[int, int]] = []
    removed_last_plain = False
    for m in mems:
        if m.key not in wanted:
            continue
        ls = body.rfind("\n", 0, m.key_start) + 1
        start = ls if body[ls:m.key_start].strip() == "" else m.key_start
        end = m.comma + 1 if m.comma is not None else m.value_end
        j = end
        while j < len(body) and body[j] in " \t":
            j += 1
        if body.startswith("\r\n", j):
            end = j + 2
        elif j < len(body) and body[j] == "\n":
            end = j + 1
        edits.append((start, end))
        if m is last and m.comma is None:
            removed_last_plain = True
    if not edits:
        return text
    out = body
    for s, e in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:s] + out[e:]
    if removed_last_plain:
        try:
            left, _, _ = _scan(out)
        except JsoncError:
            left = []
        if left and left[-1].comma is not None:
            c = left[-1].comma
            out = out[:c] + out[c + 1:]
    return bom + out
