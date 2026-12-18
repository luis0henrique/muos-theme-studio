"""Free layouts: ``layout/<screen>.json`` (MustardOS 2612, frontend common/ui/nav/grid_layout.c).

A free layout places grid cells one by one. It is used only while the screen is a grid (both [grid] counts > 0):

* lookup, first found wins: ``<alt base>/<res>/layout/<screen>.json``, ``<alt base>/layout/<screen>.json``,
  ``<theme>/<res>/layout/<screen>.json``, ``<theme>/layout/<screen>.json``, then ``"modules"."<screen>"."layout"``
  in the theme.json the device reads (alternative base first). A file that is not valid JSON is skipped.
* ``"mode": "items"`` keys entries by the item's glyph name (main menu: explore, collection, ...);
  ``"mode": "slots"`` is an array by position, used only in carousel mode.
* entry values fall back to the root object, then to the scheme (resolve_entry mirrors find_grid_layout_uncached).
* ``"focus_zoom"`` (percent) enlarges the highlighted cell; ignored in carousel mode.

Edits use the scheme write path (ThemeProject.scheme_set) with section ``layout`` (root keys) or
``layout/items/<name>`` / ``layout/slots/<n>`` (one entry); the target is the layout file, or
``<theme.json>#modules/<screen>`` for a layout kept inside theme.json.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

SECTION = "layout"
NEWEST = "2612"
FOCUS_ZOOM_DEFAULT = 110
ANIMATION_TIME_DEFAULT = 200

# per-entry keys the editor draws; the rest are kept in the file and listed as "not shown in the preview"
PREVIEWED = {"x", "y", "w", "h", "radius", "radius_pct", "glyph", "opacity", "angle", "label", "border", "shadow"}
NOT_PREVIEWED = {"rotate_x", "rotate_y", "depth", "perspective", "reflect", "slant", "text", "text_size", "text_x",
                 "text_y", "text_angle", "text_bg", "art", "label_width", "label_gap", "mascot", "motion"}


def is_layout_section(section: str) -> bool:
    return section == SECTION or section.startswith(SECTION + "/")


def entry_section(name: str | int, slots: bool = False) -> str:
    return f"{SECTION}/{'slots' if slots else 'items'}/{name}"


def json_path(section: str, key: str, module: str | None) -> list[str]:
    """Path inside the file for a layout write (module: the layout lives in theme.json modules.<module>.layout)."""
    parts = section.split("/")[1:] + [key]
    return (["modules", module, "layout"] if module else []) + parts


@dataclass
class LayoutSource:
    ref: str                       # file the layout was read from
    data: dict                     # the layout object
    module: str | None = None      # set when the layout is "modules.<module>.layout" inside theme.json

    @property
    def target(self) -> str:
        from .json_document import screen_target
        return screen_target(self.ref, self.module) if self.module else self.ref

    @property
    def editable(self) -> bool:
        return not self.ref.startswith("<")

    @property
    def mode(self) -> str:
        return str(self.data.get("mode", ""))

    @property
    def focus_zoom(self) -> int:
        try:
            return int(self.data.get("focus_zoom", 0) or 0)
        except (TypeError, ValueError):
            return 0


def _read(resolver, ref: str):
    try:
        return json.loads(resolver.view.read(ref).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError, KeyError, OSError):
        return None


def candidates(resolver, module: str) -> list[str]:
    bases = []
    if resolver.alternative and resolver.view.dir_exists(f"alternate/{resolver.alternative}"):
        bases.append(f"alternate/{resolver.alternative}/")
    bases.append("")
    return [f"{b}{d}layout/{module}.json" for b in bases for d in (resolver.dim_prefix, "")]


def find_layout(resolver, module: str) -> LayoutSource | None:
    """The layout MustardOS would use for this screen (ignoring whether the screen is a grid)."""
    if resolver is None:
        return None
    for rel in candidates(resolver, module):
        ref = resolver.view.find(rel)
        if ref:
            data = _read(resolver, ref)
            if isinstance(data, dict):
                return LayoutSource(ref, data)
    bases = []
    if resolver.alternative and resolver.view.dir_exists(f"alternate/{resolver.alternative}"):
        bases.append(f"alternate/{resolver.alternative}")
    bases.append("")
    for base in bases:
        ref = resolver.json_file(base)
        if not ref:
            continue
        root = _read(resolver, ref)
        layout = (((root or {}).get("modules") or {}).get(module) or {}).get("layout") \
            if isinstance(root, dict) else None
        if isinstance(layout, dict):
            return LayoutSource(ref, layout, module)
    return None


@dataclass
class LayoutEntry:
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    radius: int = 0
    glyph: int = 0
    opacity: int = 255
    angle: int = 0
    label: str = ""                # below | beside | none | ""
    border: bool = True
    shadow: bool = True
    three_d: bool = False          # rotate_x / rotate_y / depth / perspective: not drawn by the editor
    unsupported: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def _int(obj: dict, key: str, fallback: int) -> int:
    if key not in obj:
        return fallback
    v = obj[key]
    if isinstance(v, bool):
        return int(v)
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0                       # the frontend reads a non-number as 0


def _flag(entry: dict, root: dict, key: str) -> bool:
    v = entry.get(key, root.get(key, None))
    if v is None:
        return True
    if isinstance(v, bool):
        return v
    try:
        return int(v) != 0
    except (TypeError, ValueError):
        return False


def entry_data(layout: LayoutSource, glyph: str | None, slot: int, carousel: bool) -> dict | None:
    if layout.mode == "slots" and carousel:
        slots = layout.data.get("slots")
        return slots[slot] if isinstance(slots, list) and 0 <= slot < len(slots) and \
            isinstance(slots[slot], dict) else None
    if layout.mode == "items" and glyph:
        items = layout.data.get("items")
        e = items.get(glyph) if isinstance(items, dict) else None
        return e if isinstance(e, dict) else None
    return None


def resolve_entry(entry: dict, root: dict, cell_w: int, cell_h: int, cell_radius: int) -> LayoutEntry:
    out = LayoutEntry(raw=entry)
    out.x, out.y = _int(entry, "x", 0), _int(entry, "y", 0)
    out.w, out.h = _int(entry, "w", cell_w), _int(entry, "h", cell_h)
    out.radius = max(0, min(_int(entry, "radius", cell_radius), min(out.w, out.h) // 2))
    out.glyph = _int(entry, "glyph", 0)
    out.opacity = _int(entry, "opacity", 255)
    out.angle = _int(entry, "angle", 0)
    label = entry.get("label", root.get("label"))
    out.label = label if label in ("below", "beside", "none") else ""
    pct = _int(entry, "radius_pct", _int(root, "radius_pct", -1))
    if pct >= 0:
        out.radius = min(out.w, out.h) // 2 * min(pct, 100) // 100
    out.border = _flag(entry, root, "border")
    out.shadow = _flag(entry, root, "shadow")
    out.three_d = any(_int(entry, k, 0) for k in ("rotate_x", "rotate_y", "depth")) or \
        bool(_int(entry, "perspective", _int(root, "perspective", 0)))
    out.unsupported = sorted(k for k in set(entry) | set(root) if k in NOT_PREVIEWED)
    return out


# ------------------------------------------------------------------- writing
def default_target(resolver, module: str) -> str:
    """Where a new free layout is written: the resolution folder being edited (cell positions are pixels)."""
    folder = resolver.choice.folder
    return f"{folder + '/' if folder else ''}layout/{module}.json"


def new_layout_text(cells: dict[str, tuple[int, int, int, int]], focus_zoom: int = 0) -> str:
    """A readable new layout file: one line per item, like the MustardOS examples."""
    lines = ["{", '  "mode": "items",']
    if focus_zoom:
        lines.append(f'  "focus_zoom": {int(focus_zoom)},')
    lines.append('  "items": {')
    width = max((len(n) for n in cells), default=0) + 3
    rows = []
    for name, (x, y, w, h) in cells.items():
        key = f'"{name}":'.ljust(width)
        rows.append(f'    {key} {{ "x": {int(x)}, "y": {int(y)}, "w": {int(w)}, "h": {int(h)} }}')
    lines.append(",\n".join(rows))
    lines += ["  }", "}", ""]
    return "\n".join(lines)


def layout_value_text(value) -> str:
    return json.dumps(value)
