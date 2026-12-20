"""Presentation helpers for scheme keys: readable names and a logical order.

Nothing here changes a key, a value or a file: the INI identifiers stay the
single source of truth and are always shown in tooltips.
"""
from __future__ import annotations

import re

from .scheme_schema import GROUP_LABELS, SchemeField

# Kept upper-case (technical terms and button letters).
ACRONYMS = {"OSK", "RGB", "SDL", "UI", "ID", "OS", "CPU", "GPU", "RAM", "LED", "TTF", "USB", "HDMI", "IP", "URL",
            "SSID", "RTC", "FPS", "HEX", "BMP", "PNG", "LVGL", "X", "Y", "Z", "A", "B", "C", "L", "R", "L1", "L2",
            "R1", "R2", "LR", "UD"}
EXPANSIONS = {"PAD": "Padding", "POS": "Position", "MSG": "Message", "OPA": "Opacity", "NAV": "Navigation",
              "DATETIME": "Date/Time", "LR": "Left/Right", "UD": "Up/Down", "MUX": "Mux", "ANTIALIASING": "Antialiasing"}
STATES = {"DEFAULT": "Default state", "FOCUS": "Focused", "DISABLED": "Disabled", "CURRENT": "Current item",
          "ACTIVE": "Active", "NORMAL": "Normal", "LOW": "Low level", "SELECTED": "Selected", "STATIC": "Static",
          "ANIMATED": "Animated", "SUCCESS": "Success", "WARNING": "Warning", "ERROR": "Error"}

_POSITION = {"X", "Y", "POS", "POSITION", "LOCATION", "ALIGN", "ALIGNMENT", "OFFSET", "TOP", "BOTTOM", "LEFT",
             "RIGHT"}
_SIZE = {"WIDTH", "HEIGHT", "SIZE", "COLUMN", "ROW", "COUNT"}
_SPACING = {"BORDER", "RADIUS", "PAD", "PADDING", "SPACING", "GAP", "SIDE", "CORNER"}
_COLOUR = {"BACKGROUND", "GRADIENT", "TEXT", "FOREGROUND", "COLOUR", "COLOR", "INDICATOR", "RECOLOUR", "GLOW",
           "SEPARATOR", "TITLE", "CONTENT"}

# Category order inside one subgroup.
GENERAL, POSITION, SIZE, COLOURS, SPACING, SHADOW = range(6)
CATEGORY_LABELS = {GENERAL: "General", POSITION: "Position and alignment", SIZE: "Size",
                   COLOURS: "Colours and opacity", SPACING: "Borders, radius and spacing", SHADOW: "Shadow"}


def _word(tok: str) -> str:
    if tok in EXPANSIONS:
        return EXPANSIONS[tok]
    if tok in ACRONYMS or re.fullmatch(r"[A-Z]?\d+[A-Z]?", tok):
        return tok
    return tok.capitalize()


def friendly_name(key: str) -> str:
    """HELP_BACKGROUND_ALPHA -> 'Help Background Alpha'; OSK_ITEM_RADIUS -> 'OSK Item Radius'."""
    return " ".join(_word(t) for t in key.split("_") if t)


def base_key(key: str) -> str:
    """The key an opacity/alpha key belongs to (LIST_TEXT_ALPHA -> LIST_TEXT)."""
    for suffix in ("_ALPHA", "_OPA", "_OPACITY"):
        if key.endswith(suffix):
            return key[: -len(suffix)]
    return key


def state_of(key: str) -> str:
    """The interface state a key belongs to ('' for general settings)."""
    for tok in key.split("_"):
        if tok in STATES:
            return tok
    return ""


def category_of(f: SchemeField, schema=None) -> int:
    toks = set(base_key(f.key).split("_"))
    if "SHADOW" in toks:
        return SHADOW
    if toks & _SPACING:
        return SPACING
    if "ROTATE" in toks or "PERSPECTIVE" in toks:
        return GENERAL
    if toks & _POSITION:
        return POSITION
    if toks & _SIZE and not f.is_colour:
        return SIZE
    base = base_key(f.key)
    bf = schema.get(f.section, base) if schema is not None and base != f.key else None
    if f.is_colour or (bf is not None and bf.is_colour) or (toks & _COLOUR and (f.is_alpha or f.is_colour)):
        return COLOURS
    if "GRADIENT" in toks or f.is_alpha:
        return COLOURS                 # gradient settings and any opacity sit with the colours
    return GENERAL


def ordered(fields: list[SchemeField], schema=None) -> list[tuple[str, SchemeField]]:
    """Fields in a logical order, each with the name of its subgroup ('' if none).

    Subgroups are the interface states (default, focused, disabled...) in the
    order the section first uses them; inside a subgroup: general, position,
    size, colours (each opacity right after its colour), borders/spacing, shadow.
    Ties keep the original order.
    """
    index = {f.key: i for i, f in enumerate(fields)}
    state_order: dict[str, int] = {"": -1}
    for f in fields:
        state_order.setdefault(state_of(f.key), len(state_order))

    def sort_key(f: SchemeField):
        base = base_key(f.key)
        anchor = index.get(base, index[f.key])
        return (state_order[state_of(f.key)], category_of(f, schema), anchor, base != f.key, index[f.key])

    out = []
    for f in sorted(fields, key=sort_key):
        st = state_of(f.key)
        out.append((STATES.get(st, ""), f))
    return out


def display_names(fields: list[SchemeField]) -> dict[tuple[str, str], str]:
    """Readable names that stay unique within one list.

    Names that would collide (the same key in two sections, shown in one mixed
    list) get the section label appended; as a last resort the INI key.
    """
    names = {f.ident: friendly_name(f.key) for f in fields}
    seen: dict[str, list[tuple[str, str]]] = {}
    for ident, n in names.items():
        seen.setdefault(n.lower(), []).append(ident)
    for n, idents in seen.items():
        if len(idents) < 2:
            continue
        sections = {sec for sec, _k in idents}
        for ident in idents:
            sec, key = ident
            if len(sections) == len(idents):
                names[ident] = f"{names[ident]} ({GROUP_LABELS.get(sec, sec)})"
            else:
                names[ident] = f"{names[ident]} [{key}]"
    return names


def matches(f: SchemeField, needle: str) -> bool:
    """Search over the readable name, the INI key, the section and the description."""
    n = needle.lower().strip()
    if not n:
        return True
    hay = " ".join((friendly_name(f.key), f.key, f.key.replace("_", " "), f.section,
                    f"{f.section}.{f.key}", GROUP_LABELS.get(f.section, ""), f.description)).lower()
    return all(part in hay for part in n.split())


# ------------------------------------------------------------------ compact names (display only)
# Shorter words for terms that repeat on almost every row. Only what is shown changes: keys, files and
# tooltips keep the original names.
ABBREVIATIONS = {"BACKGROUND": "BG", "PROGRESS": "Prog", "PADDING": "Pad", "PAD": "Pad", "ALIGNMENT": "Align",
                 "DIRECTION": "Dir", "POSITION": "Pos", "POS": "Pos"}


def section_prefix(keys: list[str]) -> str:
    """The first word most keys of a section share (LIST in [list], OSK in [keyboard]); '' when none."""
    if not keys:
        return ""
    counts: dict[str, int] = {}
    for k in keys:
        first = k.split("_", 1)[0]
        counts[first] = counts.get(first, 0) + 1
    word, n = max(counts.items(), key=lambda kv: kv[1])
    return word if n >= 0.6 * len(keys) and n > 1 else ""


def compact_name(key: str, prefix: str = "", drop_state: bool = False) -> str:
    """LIST_DEFAULT_BACKGROUND_ALPHA in [list] under a "Default state" heading -> 'BG Alpha'."""
    toks = [t for t in key.split("_") if t]
    if prefix and len(toks) > 1 and toks[0] == prefix:
        toks = toks[1:]
    if drop_state:
        st = state_of(key)
        rest = [t for t in toks if t != st]
        if rest:
            toks = rest
    words = [ABBREVIATIONS.get(t) or _word(t) for t in toks]
    return " ".join(words) or friendly_name(key)
