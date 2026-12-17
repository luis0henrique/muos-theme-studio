"""Lossless editing of theme.json-style files (theme.json, alternative .json).

The counterpart of :mod:`ini_document`: the original text is kept and every edit
replaces, inserts or deletes only the characters of the value that changed, so a
file loaded and saved without edits is byte-identical, and an edit touches one
line.  New groups follow the file's own indentation and newline style (two spaces
and ``\\n`` like the official MustardOS theme when the file gives no hint).

Scheme keys are mapped to JSON paths the way the frontend reads them
(``common/display/theme_json.c``): see :func:`find_scheme_path` and
:func:`new_scheme_path`.

Write targets that point into a screen's section are written
``<file>#modules/<screen>`` (see :func:`split_target`).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from json.decoder import scanstring
from pathlib import Path

from .theme_json import _PREFIXES, _stripped

MODULE_MARK = "#modules/"
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][-+]?\d+)?")
_WS = " \t\r\n"


# --------------------------------------------------------------------- targets
def split_target(target: str) -> tuple[str, str | None]:
    """``"720x720/theme.json#modules/muxlaunch"`` -> ``("720x720/theme.json", "muxlaunch")``."""
    if MODULE_MARK in target:
        rel, module = target.split(MODULE_MARK, 1)
        return rel, module or None
    return target, None


def screen_target(rel: str, module: str) -> str:
    return f"{rel}{MODULE_MARK}{module}"


def is_json_target(target: str) -> bool:
    return split_target(target)[0].lower().endswith(".json")


# ---------------------------------------------------------------------- parser
@dataclass
class Node:
    start: int
    end: int                      # exclusive
    kind: str                     # object | array | scalar
    value: object = None          # python value for scalars
    members: list["Member"] = field(default_factory=list)   # objects
    items: list["Node"] = field(default_factory=list)       # arrays

    def get(self, key: str) -> "Member | None":
        """First member with this key, as json_object_get() in the frontend."""
        return next((m for m in self.members if m.key == key), None)


@dataclass
class Member:
    key: str
    key_start: int
    value: Node


class _Parser:
    def __init__(self, text: str):
        self.s = text
        self.i = 0

    def ws(self) -> None:
        s, i = self.s, self.i
        while i < len(s) and s[i] in _WS:
            i += 1
        self.i = i

    def fail(self, what: str) -> ValueError:
        line = self.s.count("\n", 0, self.i) + 1
        return ValueError(f"line {line}: {what}")

    def value(self) -> Node:
        self.ws()
        if self.i >= len(self.s):
            raise self.fail("unexpected end of file")
        c = self.s[self.i]
        start = self.i
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c == '"':
            text, self.i = scanstring(self.s, self.i + 1)
            return Node(start, self.i, "scalar", text)
        for word, val in (("true", True), ("false", False), ("null", None)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return Node(start, self.i, "scalar", val)
        m = _NUMBER.match(self.s, self.i)
        if not m:
            raise self.fail(f"unexpected character {c!r}")
        self.i = m.end()
        return Node(start, self.i, "scalar", json.loads(m.group()))

    def obj(self) -> Node:
        node = Node(self.i, 0, "object")
        self.i += 1
        self.ws()
        if self.s.startswith("}", self.i):
            self.i += 1
            node.end = self.i
            return node
        while True:
            self.ws()
            if not self.s.startswith('"', self.i):
                raise self.fail("expected a key")
            key_start = self.i
            key, self.i = scanstring(self.s, self.i + 1)
            self.ws()
            if not self.s.startswith(":", self.i):
                raise self.fail("expected ':'")
            self.i += 1
            node.members.append(Member(key, key_start, self.value()))
            self.ws()
            if self.s.startswith(",", self.i):
                self.i += 1
                continue
            if self.s.startswith("}", self.i):
                self.i += 1
                node.end = self.i
                return node
            raise self.fail("expected ',' or '}'")

    def arr(self) -> Node:
        node = Node(self.i, 0, "array")
        self.i += 1
        self.ws()
        if self.s.startswith("]", self.i):
            self.i += 1
            node.end = self.i
            return node
        while True:
            node.items.append(self.value())
            self.ws()
            if self.s.startswith(",", self.i):
                self.i += 1
                continue
            if self.s.startswith("]", self.i):
                self.i += 1
                node.end = self.i
                return node
            raise self.fail("expected ',' or ']'")


def parse(text: str) -> Node:
    p = _Parser(text)
    root = p.value()
    p.ws()
    if p.i != len(text):
        raise p.fail("unexpected text after the end of the document")
    return root


def _plain(node: Node):
    if node.kind == "object":
        out = {}
        for m in node.members:
            out.setdefault(m.key, _plain(m.value))      # first duplicate wins, like the frontend
        return out
    if node.kind == "array":
        return [_plain(n) for n in node.items]
    return node.value


# -------------------------------------------------------------------- document
class JsonDocument:
    """A JSON file kept as text. Raises ValueError for invalid JSON (MustardOS ignores such a file)."""

    def __init__(self, text: str = "{}\n", bom: bool = False):
        self.bom = bom
        self.text = text
        self.root = parse(text)
        if self.root.kind != "object":
            raise ValueError("the file must contain a JSON object")
        self.newline = "\r\n" if "\r\n" in text else "\n"
        self.unit = self._detect_unit()

    @classmethod
    def from_bytes(cls, data: bytes) -> "JsonDocument":
        bom = data.startswith(b"\xef\xbb\xbf")
        return cls(data[3 if bom else 0:].decode("utf-8"), bom)

    def to_bytes(self) -> bytes:
        return (b"\xef\xbb\xbf" if self.bom else b"") + self.text.encode("utf-8")

    def data(self) -> dict:
        return _plain(self.root)

    # ------------------------------------------------------------- inspection
    def _detect_unit(self) -> str:
        for m in self.root.members:
            ind = self._indent_before(m.key_start)
            if ind:
                return ind
        return "  "

    def _line_start(self, pos: int) -> int:
        return self.text.rfind("\n", 0, pos) + 1

    def _indent_before(self, pos: int) -> str | None:
        """Whitespace from the start of the line to pos, or None when other text precedes pos on the line."""
        before = self.text[self._line_start(pos):pos]
        return before if before.strip(" \t") == "" else None

    def node(self, path: list[str]) -> Node | None:
        node = self.root
        for key in path:
            if node.kind != "object":
                return None
            m = node.get(key)
            if m is None:
                return None
            node = m.value
        return node

    def get(self, path: list[str]):
        n = self.node(path)
        return None if n is None else _plain(n)

    # ---------------------------------------------------------------- editing
    def _splice(self, start: int, end: int, new: str) -> None:
        self.text = self.text[:start] + new + self.text[end:]
        self.root = parse(self.text)

    def _render(self, value, indent: str) -> str:
        """JSON text for value, nested objects laid out like the file (one member per line)."""
        if isinstance(value, dict) and value:
            inner = indent + self.unit
            parts = [f"{inner}{json.dumps(k, ensure_ascii=False)}: {self._render(v, inner)}" for k, v in value.items()]
            return "{" + self.newline + ("," + self.newline).join(parts) + self.newline + indent + "}"
        return json.dumps(value, ensure_ascii=False)

    def set(self, path: list[str], value) -> bool:
        """Set the value at path, creating missing groups. Returns True when the text changed."""
        if not path:
            raise ValueError("empty path")
        node = self.root
        for depth, key in enumerate(path):
            m = node.get(key)
            last = depth == len(path) - 1
            if m is not None and (last or m.value.kind == "object"):
                if last:
                    new = self._render(value, self._member_indent(node, m))
                    if self.text[m.value.start:m.value.end] == new:
                        return False
                    self._splice(m.value.start, m.value.end, new)
                    return True
                node = m.value
                continue
            if m is not None:                    # a scalar where a group is needed: replace it
                rest: object = value
                for k in reversed(path[depth + 1:]):
                    rest = {k: rest}
                new = self._render(rest, self._member_indent(node, m))
                self._splice(m.value.start, m.value.end, new)
                return True
            rest = value
            for k in reversed(path[depth + 1:]):
                rest = {k: rest}
            self._insert(node, key, rest)
            return True
        return False

    def _member_indent(self, obj: Node, member: Member) -> str:
        ind = self._indent_before(member.key_start)
        return ind if ind is not None else self._close_indent(obj)

    def _close_indent(self, obj: Node) -> str:
        """Indentation of the line holding the object's opening brace."""
        start = self._line_start(obj.start)
        line = self.text[start:obj.start]
        return line[:len(line) - len(line.lstrip(" \t"))]

    def _insert(self, obj: Node, key: str, value) -> None:
        nl = self.newline
        if obj.members:
            last = obj.members[-1]
            ind = self._indent_before(last.key_start)
            if ind is None:                       # compact object written on one line
                text = f", {json.dumps(key, ensure_ascii=False)}: {self._render(value, '')}"
            else:
                text = f",{nl}{ind}{json.dumps(key, ensure_ascii=False)}: {self._render(value, ind)}"
            self._splice(last.value.end, last.value.end, text)
            return
        outer = self._close_indent(obj)
        ind = outer + self.unit
        text = f"{nl}{ind}{json.dumps(key, ensure_ascii=False)}: {self._render(value, ind)}{nl}{outer}"
        self._splice(obj.start + 1, obj.end - 1, text)

    def remove(self, path: list[str], prune: bool = True) -> bool:
        """Remove the member at path; with prune, groups left empty are removed too (never the root)."""
        if not path:
            return False
        parent = self.node(path[:-1])
        if parent is None or parent.kind != "object":
            return False
        idx = next((i for i, m in enumerate(parent.members) if m.key == path[-1]), None)
        if idx is None:
            return False
        members = parent.members
        m = members[idx]
        if len(members) == 1:
            self._splice(parent.start + 1, parent.end - 1, "")
        elif idx > 0:
            self._splice(members[idx - 1].value.end, m.value.end, "")
        else:
            self._splice(self._line_start(m.key_start) if self._indent_before(m.key_start) is not None
                         else m.key_start,
                         self._line_start(members[1].key_start)
                         if self._indent_before(members[1].key_start) is not None else members[1].key_start, "")
        if prune and len(path) > 1:
            group = self.node(path[:-1])
            if group is not None and group.kind == "object" and not group.members:
                self.remove(path[:-1], prune=True)
        return True

    # ---------------------------------------------------------- scheme values
    def scheme_root(self, module: str | None = None) -> list[str]:
        return ["modules", module, "scheme"] if module else ["scheme"]

    def scheme_path(self, section: str, key: str, module: str | None = None) -> list[str] | None:
        """Path of the member the frontend would read for [section] KEY, or None."""
        base = self.scheme_root(module)
        group = self.node(base + [section])
        if group is None or group.kind != "object":
            return None
        sub = find_scheme_path(group, section, key)
        return base + [section] + sub if sub else None

    def set_scheme(self, section: str, key: str, text: str, typ: str, module: str | None = None) -> bool:
        """Write an INI-style value (``"05A3E6"``, ``"12"``) where theme.json would read it."""
        path = self.scheme_path(section, key, module)
        old = self.get(path) if path else None
        value = json_value(text, typ, old)
        if path is None:
            base = self.scheme_root(module) + [section]
            group = self.node(base)
            path = base + new_scheme_path(group if group is not None and group.kind == "object" else None,
                                          section, key)
        return self.set(path, value)

    def remove_scheme(self, section: str, key: str, module: str | None = None) -> bool:
        path = self.scheme_path(section, key, module)
        return self.remove(path) if path else False


# ------------------------------------------------------------ key <-> path
def _leaves(node: Node, prefix: list[str], depth: int, out: list) -> list:
    for m in node.members:
        if m.value.kind == "object":
            _leaves(m.value, prefix + [m.key], depth + 1, out)
        else:
            out.append(("_".join(prefix + [m.key]), depth, prefix + [m.key]))
    return out


def find_scheme_path(group: Node, section: str, key: str) -> list[str] | None:
    """The member theme_json_index_lookup() returns: an exact top-level key, else the flattened
    lower-case name without the section prefix, shallowest first."""
    leaves = _leaves(group, [], 0, [])
    for name, depth, path in leaves:
        if depth == 0 and name == key:
            return path
    want = _stripped(section, key)
    hits = [(depth, i, path) for i, (name, depth, path) in enumerate(leaves) if name == want]
    return min(hits)[2] if hits else None


@lru_cache(maxsize=1)
def _conventions() -> dict[str, list[str]]:
    p = Path(__file__).resolve().parent / "data" / "theme_json_paths.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def new_scheme_path(group: Node | None, section: str, key: str) -> list[str]:
    """Where a new [section] KEY goes inside the section group.

    The official MustardOS theme's layout is followed when it has the key; otherwise
    existing groups are reused (``list.default.background`` style) and the rest of the
    name stays one flat key.  Both read back to the same key in the frontend."""
    conv = _conventions().get(f"{section}/{key}")
    if conv:
        return list(conv)
    tokens = _stripped(section, key).split("_")
    path: list[str] = []
    node = group
    while node is not None and len(tokens) > 1:
        for n in range(len(tokens) - 1, 0, -1):
            m = node.get("_".join(tokens[:n]))
            if m is not None and m.value.kind == "object":
                path.append(m.key)
                tokens = tokens[n:]
                node = m.value
                break
        else:
            break
    return path + ["_".join(tokens)]


def json_value(text: str, typ: str, old=None):
    """JSON value for an INI-style text value, keeping the style of the value it replaces."""
    text = text.strip() if typ != "str" else text
    if typ == "hex":
        digits = text[1:] if text.startswith("#") else text
        digits = digits.upper()
        if isinstance(old, (int, float)) and not isinstance(old, bool):
            try:
                return int(digits, 16)
            except ValueError:
                pass
        if isinstance(old, str) and old.lower().startswith("0x"):
            return "0x" + digits
        return "#" + digits
    if typ in ("int", "uint"):
        try:
            return int(text)
        except ValueError:
            return text
    if typ == "float":
        try:
            num = float(text)
            return int(num) if num.is_integer() and "." not in text else num
        except ValueError:
            return text
    return text


def build_conventions(theme_json: dict, schema) -> dict[str, list[str]]:
    """Map each scheme key to its path in a reference theme.json (tools/sync_frontend.py helper)."""
    doc = JsonDocument(json.dumps(theme_json))
    out: dict[str, list[str]] = {}
    for f in schema.fields:
        path = doc.scheme_path(f.section, f.key)
        if path:
            out[f"{f.section}/{f.key}"] = path[2:]
    return out


__all__ = ["JsonDocument", "split_target", "screen_target", "is_json_target", "find_scheme_path",
           "new_scheme_path", "json_value", "build_conventions", "MODULE_MARK", "_PREFIXES"]
