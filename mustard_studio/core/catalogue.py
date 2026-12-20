"""Catalogue artwork checks: muOS system names and SVG features the device can draw.

MustardOS picks a picture for a content folder by the folder's own name first, then by the name of the system the
folder is assigned to, then ``default`` (frontend ``common/ui/grid.c`` + ``common/content/catalogue.c``).  The
system names come from MustardOS/internal ``share/info/manifest/core.json`` (``catalogue`` field), refreshed by
``tools/sync_frontend.py`` into ``data/catalogue_systems.json``; nothing here is typed by hand.

SVGs are drawn on the device by PlutoSVG (frontend ``vendor/plutosvg``), which knows only the elements in
``PLUTOSVG_ELEMENTS``.  Anything else (text, filters, masks, patterns, CSS ``<style>`` blocks) is skipped there,
while Qt draws some of it, so the preview can look better than the device.
"""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .constants import THEME_CATALOGUES

_DATA = Path(__file__).with_name("data") / "catalogue_systems.json"

# vendor/plutosvg/source/plutosvg.c element table
PLUTOSVG_ELEMENTS = {"circle", "clipPath", "defs", "ellipse", "g", "image", "line", "linearGradient", "path",
                     "polygon", "polyline", "radialGradient", "rect", "stop", "svg", "symbol", "use"}
# harmless elements that carry no drawing
_IGNORABLE = {"title", "desc", "metadata"}
_SVG_NS = "{http://www.w3.org/2000/svg}"


# ------------------------------------------------------------------ system names
# Bundled: data/catalogue_systems.json (refreshed by tools/sync_frontend.py).  The user can add lists of their own
# (a core.json, a text file with one name per line, or a MUOS/info/catalogue folder) and single custom systems;
# those are kept in systems.json in the settings folder and survive updates of the program.

def _settings_dir() -> Path:
    custom = os.environ.get("MTS_SYSTEMS_FILE")
    if custom:
        return Path(custom).parent
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "MustardOS Theme Studio"


def user_systems_file() -> Path:
    custom = os.environ.get("MTS_SYSTEMS_FILE")
    return Path(custom) if custom else _settings_dir() / "systems.json"


def parse_core_json(core_json: dict) -> dict[str, list[str]]:
    """{system name: [recognised folder names]} from a MustardOS core.json (``catalogue`` and ``friendly``)."""
    out: dict[str, list[str]] = {}
    for v in core_json.values():
        if not isinstance(v, dict):
            continue
        name = str(v.get("catalogue", "") or "").strip()
        if not name:
            continue
        friendly = [str(f).strip().lower() for f in v.get("friendly", []) if str(f).strip()]
        out.setdefault(name, [])
        out[name].extend(f for f in friendly if f not in out[name])
    return out


def read_system_list(path: Path) -> dict[str, list[str]]:
    """System names from a core.json, a text file (one name per line) or a folder (its subfolder names, as in
    MUOS/info/catalogue). Raises ValueError when nothing usable is found."""
    path = Path(path)
    if path.is_dir():
        names = {p.name: [] for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")}
    else:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if path.suffix.lower() == ".json" or text.lstrip().startswith("{"):
            try:
                names = parse_core_json(json.loads(text))
            except ValueError as e:
                raise ValueError(f"{path.name} is not valid JSON: {e}") from None
        else:
            names = {line.strip(): [] for line in text.splitlines()
                     if line.strip() and not line.strip().startswith(("#", ";"))}
    if not names:
        raise ValueError(f"No system names found in {path.name}.")
    return names


class SystemDatabase:
    """Every system name the editor knows, where it came from, and the folder names MustardOS links to it."""

    def __init__(self):
        self.bundled: dict[str, list[str]] = {}
        self.bundled_source = ""
        self.imported: list[dict] = []        # [{"source": path, "systems": {name: [friendly...]}}]
        self.custom: list[str] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(_DATA.read_text(encoding="utf-8"))
            friendly = data.get("friendly", {})
            self.bundled = {n: list(friendly.get(n, [])) for n in data.get("systems", [])}
            self.bundled_source = data.get("source", "")
        except (OSError, ValueError):
            self.bundled, self.bundled_source = {}, ""
        try:
            user = json.loads(user_systems_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            user = {}
        self.imported = [i for i in user.get("imported", []) if isinstance(i, dict) and isinstance(i.get("systems"), dict)]
        self.custom = [str(c) for c in user.get("custom", []) if str(c).strip()]

    def save(self) -> None:
        f = user_systems_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"imported": self.imported, "custom": self.custom}, indent=1, ensure_ascii=False),
                     encoding="utf-8")
        system_names.cache_clear()

    # --------------------------------------------------------------- editing
    def import_list(self, path: Path) -> int:
        systems = read_system_list(path)
        src = str(path)
        self.imported = [i for i in self.imported if i.get("source") != src]
        self.imported.append({"source": src, "systems": systems})
        self.save()
        return len(systems)

    def remove_import(self, source: str) -> None:
        self.imported = [i for i in self.imported if i.get("source") != source]
        self.save()

    def add_custom(self, name: str) -> bool:
        name = name.strip()
        if not name or name.lower() in {n.lower() for n in self.names()}:
            return False
        self.custom.append(name)
        self.save()
        return True

    def remove_custom(self, name: str) -> None:
        self.custom = [c for c in self.custom if c != name]
        self.save()

    # --------------------------------------------------------------- queries
    def entries(self) -> dict[str, tuple[list[str], str]]:
        """{name: (recognised folder names, source)}; the first source that names a system wins."""
        out: dict[str, tuple[list[str], str]] = {}
        for n, fr in self.bundled.items():
            out[n] = (list(fr), "MustardOS (bundled)")
        for imp in self.imported:
            for n, fr in imp["systems"].items():
                key = next((k for k in out if k.lower() == n.lower()), None)
                if key is None:
                    out[n] = (list(fr), imp["source"])
                else:
                    out[key][0].extend(f for f in fr if f not in out[key][0])
        for n in self.custom:
            if not any(k.lower() == n.lower() for k in out):
                out[n] = ([], "custom")
        return out

    def names(self) -> list[str]:
        return sorted(self.entries(), key=str.lower)

    def suggest(self, stem: str, own_folders: list[str] | None = None) -> str | None:
        """The recognised name a picture called ``stem`` most likely means, or None.

        Tried in order: the same name ignoring spaces, dashes and case; a folder name MustardOS links to a
        system (core.json ``friendly``, e.g. "gba" or "Nintendo - Game Boy Advance"); one of the user's own
        folders; the closest spelling."""
        k = _key(stem)
        if not k:
            return None
        entries = self.entries()
        for n in entries:
            if _key(n) == k:
                return n
        # Libretro-style "Maker - System - Other name": also try "Maker System" and each part on its own
        parts = [p for p in re.split(r"\s+-\s+", stem) if p.strip()]
        variants = [k] + [_key(" ".join(parts[:i])) for i in range(len(parts) - 1, 1, -1)] + [_key(p) for p in parts[1:]]
        for v in variants:
            for n, (fr, _src) in entries.items():
                if v and (v in fr or _key(n) == v):
                    return n
        for f in own_folders or []:
            if _key(f) == k:
                return f
        import difflib
        pool = {_key(n): n for n in entries}
        pool.update({_key(f): f for f in own_folders or []})
        hit = difflib.get_close_matches(k, list(pool), n=1, cutoff=0.8)
        return pool[hit[0]] if hit else None


@lru_cache(maxsize=1)
def system_names() -> list[str]:
    """Every known muOS system (catalogue) name: bundled, imported and custom."""
    return SystemDatabase().names()


def systems_source() -> str:
    try:
        return json.loads(_DATA.read_text(encoding="utf-8")).get("source", "")
    except (OSError, ValueError):
        return ""


def _key(name: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", name.lower())


def closest_system(name: str) -> str | None:
    """The system name that differs only in spaces, dashes, punctuation or letter case (``Atari - 2600``)."""
    k = _key(name)
    return next((s for s in system_names() if _key(s) == k), None) if k else None


def folder_pictures(files: list[str]) -> list[dict]:
    """Every Folder picture of the theme, grouped by name: ``{"name", "files": [paths], "focused": [paths]}``.
    box/ and grid/, root and resolution folders; ``default`` is left out (it is the fallback, not a system)."""
    groups: dict[str, dict] = {}
    for f in files:
        parts = f.split("/")
        if len(parts) < 4 or parts[0].lower() != "catalogue" or parts[1].lower() != "folder" \
                or parts[2].lower() not in ("box", "grid") or "." not in parts[-1]:
            continue
        stem = parts[-1].rsplit(".", 1)[0]
        focused = stem.lower().endswith("_focused")
        base = stem[:-len("_focused")] if focused else stem
        if base.lower() == "default":
            continue
        g = groups.setdefault(base.lower(), {"name": base, "files": [], "focused": []})
        g["focused" if focused else "files"].append(f)
    return sorted(groups.values(), key=lambda g: g["name"].lower())


def renamed_path(path: str, new_name: str) -> str:
    """``catalogue/Folder/grid/Portmaster.svg`` + ``Ports`` -> ``catalogue/Folder/grid/Ports.svg`` (keeps _focused)."""
    folder, _, file = path.rpartition("/")
    stem, dot, ext = file.rpartition(".")
    suffix = "_focused" if stem.lower().endswith("_focused") else ""
    return f"{folder}/{new_name}{suffix}{dot}{ext}"


def catalogue_art_names(files: list[str]) -> dict[str, list[tuple[str, str]]]:
    """``{catalogue: [(path, item name), ...]}`` for the grid pictures a theme ships (focused ones excluded)."""
    out: dict[str, list[tuple[str, str]]] = {}
    for f in files:
        parts = f.split("/")
        if len(parts) < 4 or parts[0].lower() != "catalogue" or parts[2].lower() != "grid":
            continue
        cat = next((c for c in THEME_CATALOGUES if c.lower() == parts[1].lower()), None)
        if not cat or "." not in parts[-1]:
            continue
        stem = parts[-1].rsplit(".", 1)[0]
        if stem.lower().endswith("_focused") or stem.lower() in ("default", "default_focused"):
            continue
        out.setdefault(cat, []).append((f, stem))
    return out


def unknown_folder_art(files: list[str]) -> list[tuple[str, str, str | None]]:
    """Folder pictures whose name is no muOS system name: ``(path, name, closest system name or None)``.

    Such a picture still works for a content folder with exactly that name, so this is a notice, not an error."""
    known = {s.lower() for s in system_names()}
    if not known:
        return []
    return [(f, stem, closest_system(stem)) for f, stem in catalogue_art_names(files).get("Folder", [])
            if stem.lower() not in known]


def svg_unsupported(data: bytes) -> list[str]:
    """Elements in an SVG that MustardOS's SVG renderer ignores (sorted, without namespace)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return ["(not valid XML)"]
    found = set()
    for el in root.iter():
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag.startswith(_SVG_NS):
            name = tag[len(_SVG_NS):]
        elif tag.startswith("{"):
            continue                          # editor namespaces (Inkscape, sodipodi, ...) carry no drawing
        else:
            name = tag
        if name and name not in PLUTOSVG_ELEMENTS and name not in _IGNORABLE:
            found.add(name)
        if el.get("filter") or "filter:" in (el.get("style") or ""):
            found.add("filter")
        if el.get("mask"):
            found.add("mask")
    return sorted(found)
