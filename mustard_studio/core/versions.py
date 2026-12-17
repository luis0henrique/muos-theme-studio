"""MustardOS versions a theme can target (``version.txt``) and features that need a newer one.

MustardOS loads a theme only when its version.txt is a prefix of the system version or of a line in
``/opt/muos/share/conf/theme.compat`` (frontend ``common/display/theme_base.c``); otherwise the device falls
back to its built-in theme.  As of 2026-12-17 that file lists 2606.0, 2601.x and 2508.x, and the official
theme says 2612 (the version in development).
"""
from __future__ import annotations

import json
import re

NEWEST = "2612"
# (version, plain-language description), newest first
VERSIONS = [
    ("2612", "Newest MustardOS (in development)"),
    ("2606", "MustardOS 2606"),
    ("2601", "MustardOS 2601"),
    ("2508", "MustardOS 2508"),
]
KNOWN = [v for v, _ in VERSIONS]


def family(version: str) -> str:
    """'2601.1' -> '2601'."""
    return version.strip().split(".")[0]


def is_known(version: str) -> bool:
    return family(version) in KNOWN


def theme_version(project) -> str:
    text = project.get_text("version.txt")
    return text.strip().splitlines()[0].strip() if text and text.strip() else ""


def newer_features(project) -> list[tuple[str, str]]:
    """[(feature, file)] the theme uses that only MustardOS 2612 reads."""
    files = project.list_files()
    out: list[tuple[str, str]] = []
    scheme_ini = [f for f in files if f.lower().endswith(".ini") and "/scheme/" in f"/{f.lower()}"]
    theme_json = [f for f in files if f.lower().endswith("theme.json")]
    if theme_json and not scheme_ini:
        out.append(("Colours and layout kept only in theme.json", theme_json[0]))
    layouts = [f for f in files if f.lower().endswith(".json") and "layout/" in f.lower()]
    if layouts:
        out.append(("Free layout (layout/<screen>.json)", layouts[0]))
    for f in scheme_ini + [f for f in files if f.lower().startswith("alternate/") and f.lower().endswith(".ini")]:
        text = project.get_text(f) or ""
        if re.search(r"^\s*MENU_STYLE_NAME\s*=\s*\S", text, re.M):
            out.append(("Menu style (MENU_STYLE_NAME)", f))
            break
    for f in theme_json + [f for f in files if f.lower().startswith("alternate/") and f.lower().endswith(".json")]:
        try:
            data = json.loads(project.get_text(f) or "{}")
        except ValueError:
            continue
        text = json.dumps(data).lower()
        if '"menu_style_name"' in text or '"style_name"' in text:
            out.append(("Menu style (MENU_STYLE_NAME)", f))
        mods = data.get("modules") if isinstance(data, dict) else None
        if isinstance(mods, dict) and any(isinstance(m, dict) and "styles" in m for m in mods.values()):
            out.append(("Menu style tweaks (\"styles\" in theme.json)", f))
    menu_art = [f for f in files if f.lower().startswith("image/menu/") or "/image/menu/" in f.lower()]
    if menu_art:
        out.append(("Menu cell art (image/menu/)", menu_art[0]))
    seen, unique = set(), []
    for name, f in out:
        if name not in seen:
            seen.add(name)
            unique.append((name, f))
    return unique
