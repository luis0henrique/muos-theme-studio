"""Lossless INI document model that mirrors the MustardOS frontend's INI parser.

MustardOS reads scheme files with the bundled ``mini`` library
(frontend/vendor/mini/mini.c) and converts values with
frontend/common/config/ini.c.  The behaviour that matters for theme authors:

* A line starting with ``[`` is a section header; only the trailing ``]``
  directly before the newline is stripped, so ``[grid] `` (trailing space)
  produces a section literally named ``grid] ``.
* Every other non-empty line is split at the first ``=``.  The key is trimmed
  of spaces, the value keeps everything after ``=`` (including the leading
  space in ``KEY = value``).
* There is no comment syntax.  ``; text`` or ``# text`` without ``=`` is simply
  ignored because it has no value; with ``=`` it becomes a junk key.
* Section and key names are case-sensitive.
* For duplicate keys inside one section the **first** occurrence wins.
* Numeric conversion uses ``strtol``/``strtoul`` and rejects anything left
  after the number, so ``255 `` (trailing space) is treated as missing and the
  built-in default is used instead.

This module keeps every original line so that files are written back byte for
byte except for the lines that were actually edited.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator

ROOT_SECTION = ""  # keys that appear before the first header


@dataclass
class IniLine:
    """One physical line of an INI file."""

    raw: str                      # line text without the newline
    kind: str                     # "section", "kv", "blank", "other"
    section: str = ROOT_SECTION   # section the line belongs to
    key: str | None = None        # trimmed key for kv lines
    value: str | None = None      # raw value (everything after "=")
    lineno: int = 0               # 1-based, refreshed by renumber()


@dataclass
class IniIssue:
    lineno: int
    severity: str   # "error" | "warning" | "info"
    message: str
    section: str = ""
    key: str = ""


@dataclass
class IniDocument:
    lines: list[IniLine] = field(default_factory=list)
    newline: str = "\n"
    trailing_newline: bool = True
    encoding_bom: bool = False

    # ------------------------------------------------------------------ parsing
    @classmethod
    def parse(cls, text: str) -> "IniDocument":
        doc = cls()
        if text.startswith("﻿"):
            doc.encoding_bom = True
            text = text[1:]
        doc.newline = "\r\n" if "\r\n" in text else "\n"
        doc.trailing_newline = text.endswith("\n") or text == ""
        body = text.replace("\r\n", "\n")
        if body.endswith("\n"):
            body = body[:-1]
        raw_lines = body.split("\n") if body else []
        section = ROOT_SECTION
        for raw in raw_lines:
            line = cls._classify(raw, section)
            if line.kind == "section":
                section = line.section
            doc.lines.append(line)
        doc.renumber()
        return doc

    @classmethod
    def from_bytes(cls, data: bytes) -> "IniDocument":
        return cls.parse(data.decode("utf-8", errors="surrogateescape"))

    @staticmethod
    def _classify(raw: str, section: str) -> IniLine:
        if raw == "" :
            return IniLine(raw, "blank", section)
        if raw.startswith("["):
            name = raw[1:]
            if name.endswith("]"):
                name = name[:-1]
            return IniLine(raw, "section", name)
        if "=" in raw:
            key, value = raw.split("=", 1)
            key = key.strip(" ")
            if key:
                return IniLine(raw, "kv", section, key, value)
        if raw.strip() == "":
            return IniLine(raw, "blank", section)
        return IniLine(raw, "other", section)

    def renumber(self) -> None:
        for i, line in enumerate(self.lines, 1):
            line.lineno = i

    # --------------------------------------------------------------- serialise
    def to_text(self) -> str:
        text = self.newline.join(line.raw for line in self.lines)
        if self.trailing_newline and self.lines:
            text += self.newline
        if self.encoding_bom:
            text = "﻿" + text
        return text

    def to_bytes(self) -> bytes:
        return self.to_text().encode("utf-8", errors="surrogateescape")

    def copy(self) -> "IniDocument":
        return IniDocument.parse(self.to_text())

    # ----------------------------------------------------------------- queries
    def sections(self) -> list[str]:
        seen: list[str] = []
        for line in self.lines:
            if line.kind == "section" and line.section not in seen:
                seen.append(line.section)
        return seen

    def _kv_lines(self, section: str, key: str) -> list[IniLine]:
        return [l for l in self.lines if l.kind == "kv" and l.section == section and l.key == key]

    def get_raw(self, section: str, key: str) -> str | None:
        """Raw value as MustardOS sees it (first occurrence wins)."""
        hits = self._kv_lines(section, key)
        return hits[0].value if hits else None

    def get(self, section: str, key: str) -> str | None:
        """Value with surrounding spaces removed (for display/editing)."""
        raw = self.get_raw(section, key)
        return None if raw is None else raw.strip()

    def has(self, section: str, key: str) -> bool:
        return bool(self._kv_lines(section, key))

    def items(self) -> Iterator[tuple[str, str, str]]:
        """Yield (section, key, value) for effective (first) occurrences."""
        seen: set[tuple[str, str]] = set()
        for line in self.lines:
            if line.kind != "kv":
                continue
            ident = (line.section, line.key or "")
            if ident in seen:
                continue
            seen.add(ident)
            yield line.section, line.key or "", (line.value or "")

    def as_dict(self) -> dict[tuple[str, str], str]:
        return {(s, k): v for s, k, v in self.items()}

    # ---------------------------------------------------------------- mutation
    def _style_for(self, section: str) -> tuple[str, str]:
        """Detect ``KEY = value`` vs ``KEY=value`` spacing used in the file."""
        for line in self.lines:
            if line.kind == "kv":
                m = re.match(r"^(\s*\S.*?)(\s*)=(\s*)", line.raw)
                if m:
                    return m.group(2), m.group(3)
        return " ", " "

    def set(self, section: str, key: str, value: str) -> None:
        """Set a value, preserving formatting of the existing line if present."""
        hits = self._kv_lines(section, key)
        if hits:
            line = hits[0]
            m = re.match(r"^(\s*)(.*?)(\s*)=(\s*)", line.raw)
            prefix = m.group(1) if m else ""
            before = m.group(3) if m else " "
            after = m.group(4) if m else " "
            line.raw = f"{prefix}{line.key}{before}={after}{value}"
            line.value = f"{after}{value}"
            return
        before, after = self._style_for(section)
        new_line = IniLine(f"{key}{before}={after}{value}", "kv", section, key, f"{after}{value}")
        idx = self._section_insert_index(section)
        if idx is None:
            # create the section at the end of the file
            if self.lines and self.lines[-1].kind != "blank":
                self.lines.append(IniLine("", "blank", self.lines[-1].section))
            self.lines.append(IniLine(f"[{section}]", "section", section))
            self.lines.append(new_line)
        else:
            self.lines.insert(idx, new_line)
        self.renumber()

    def _section_insert_index(self, section: str) -> int | None:
        """Index after the last kv line of the first matching section."""
        start = None
        if section == ROOT_SECTION:
            start = -1
        else:
            for i, line in enumerate(self.lines):
                if line.kind == "section" and line.section == section:
                    start = i
                    break
        if start is None:
            return None
        last = start
        for i in range(start + 1, len(self.lines)):
            line = self.lines[i]
            if line.kind == "section":
                break
            if line.kind in ("kv", "other"):
                last = i
        return last + 1

    def remove(self, section: str, key: str) -> bool:
        """Remove every occurrence of the key. Returns True if something changed."""
        before = len(self.lines)
        self.lines = [l for l in self.lines if not (l.kind == "kv" and l.section == section and l.key == key)]
        self.renumber()
        return len(self.lines) != before

    # -------------------------------------------------------------- validation
    def issues(self) -> list[IniIssue]:
        """Report syntax problems that change how MustardOS reads the file."""
        out: list[IniIssue] = []
        seen: dict[tuple[str, str], int] = {}
        for line in self.lines:
            if line.kind == "section":
                if line.raw != line.raw.rstrip() or not line.raw.rstrip().endswith("]"):
                    out.append(IniIssue(line.lineno, "error",
                                        f"Section header '{line.raw}' has trailing characters; MustardOS "
                                        f"will read it as section '{line.section}'", line.section))
            elif line.kind == "kv":
                ident = (line.section, line.key or "")
                if ident in seen:
                    out.append(IniIssue(line.lineno, "warning",
                                        f"Duplicate key '{line.key}' in [{line.section}] - MustardOS uses the first "
                                        f"one (line {seen[ident]}); this line is ignored", line.section, line.key or ""))
                else:
                    seen[ident] = line.lineno
                if line.section == ROOT_SECTION:
                    out.append(IniIssue(line.lineno, "warning",
                                        f"Key '{line.key}' is outside any [section] and is never read",
                                        "", line.key or ""))
                if line.key and not line.key.isascii():
                    out.append(IniIssue(line.lineno, "error",
                                        f"Key '{line.key}' contains non-ASCII characters (look-alike letters?)",
                                        line.section, line.key))
                if line.key and line.key.lstrip().startswith((";", "#")):
                    out.append(IniIssue(line.lineno, "info",
                                        "MustardOS INI files have no comment syntax; this line is read as a key",
                                        line.section, line.key))
            elif line.kind == "other":
                stripped = line.raw.strip()
                if stripped.startswith((";", "#")):
                    out.append(IniIssue(line.lineno, "info",
                                        "Comment-like line (ignored by MustardOS, preserved by the editor)",
                                        line.section))
                else:
                    out.append(IniIssue(line.lineno, "warning",
                                        f"Line has no '=' and is ignored: '{stripped[:60]}'", line.section))
        return out
