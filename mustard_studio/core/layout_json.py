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
import math
from dataclasses import dataclass, field

SECTION = "layout"
NEWEST = "2612"
FOCUS_ZOOM_DEFAULT = 110
ANIMATION_TIME_DEFAULT = 200

# keys that only affect movement: kept in the file and listed as "not shown in the preview"
NOT_PREVIEWED = {"mascot_bounce", "motion"}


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
    art: str = ""                  # cover | native | "" (image/menu/<screen>/<item>.png, cell_art.c)
    rotate_x: int = 0              # degrees, with depth/perspective in pixels (lv_draw_sdl_layer.c)
    rotate_y: int = 0
    depth: int = 0
    perspective: int = 0
    reflect: int = 0               # 0-255: strength of the mirror image below the cell
    slant: int = 0                 # pixels a picture cell leans ("art": "cover" only)
    text: str = ""                 # across | upwards: the full name written over the highlighted picture
    text_size: int = 100
    text_x: int = 0
    text_y: int = 0
    text_angle: int = 0
    text_bg: int = 120
    label_width: int = 0
    label_gap: int = 0
    unsupported: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @property
    def three_d(self) -> bool:
        return bool(self.rotate_x or self.rotate_y or self.depth or self.reflect)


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
    art = entry.get("art", root.get("art"))
    out.art = art if art in ("cover", "native") else ""
    pct = _int(entry, "radius_pct", _int(root, "radius_pct", -1))
    if pct >= 0:
        out.radius = min(out.w, out.h) // 2 * min(pct, 100) // 100
    out.border = _flag(entry, root, "border")
    out.shadow = _flag(entry, root, "shadow")

    def own(key: str, fallback: int) -> int:             # entry, then the whole layout, then the default
        return _int(entry, key, _int(root, key, fallback))
    out.rotate_x, out.rotate_y, out.depth = (_int(entry, k, 0) for k in ("rotate_x", "rotate_y", "depth"))
    out.perspective = max(0, own("perspective", 0))
    out.reflect = max(0, min(255, own("reflect", 0)))
    out.slant, out.text_size = own("slant", 0), own("text_size", 100)
    text = entry.get("text", root.get("text"))
    out.text = text if text in ("across", "upwards") else ""
    up = out.text == "upwards"
    rise = round(90 - math.degrees(math.atan2(out.slant, out.h))) if up else 0
    out.text_x, out.text_y = own("text_x", 0), own("text_y", out.h // 2 if up else out.h * 86 // 100)
    out.text_angle, out.text_bg = own("text_angle", rise), max(0, min(255, own("text_bg", 120)))
    out.label_width, out.label_gap = own("label_width", out.w * 7 // 4), own("label_gap", out.h // 12)
    out.unsupported = sorted(k for k in set(entry) | set(root) if k in NOT_PREVIEWED)
    return out


def full_names(layout: LayoutSource | None) -> bool:
    """grid_layout_full_names(): cells carry the full item names and the current item label is hidden."""
    return layout is not None and layout.data.get("text") in ("across", "upwards", "none")


@dataclass
class Mascot:
    """Root keys of a layout with a mascot (mascot.c). Positions are pixels."""
    size: int
    scale: int = 100
    side: str = ""                 # above | below | "" (below while the item is in the upper half)
    offsets: object = None         # [x, y] for every item, or {item: [x, y]}
    nudge: tuple[int, int] = (0, 0)

    def offset(self, item: str | None) -> tuple[int, int]:
        o = self.offsets.get(item or "") if isinstance(self.offsets, dict) else self.offsets
        return _pair(o)

    def place(self, cell: tuple[float, float, float, float], item: str | None, screen_h: int,
              sprite: tuple[int, int] | None) -> tuple[float, float, float, float]:
        """(x, y, w, h) of the mascot for the highlighted cell (left, top, right, bottom); sprite = scaled size."""
        left, top, right, bottom = cell
        below = self.side == "below" if self.side else (top + bottom) / 2 < screen_h / 2
        natural = sprite is not None and self.offsets is None
        w = sprite[0] if natural else self.size
        h = sprite[1] if natural else self.size if sprite else self.size * 3 // 4
        perched = natural and bool(self.side)
        gap = self.size // 8
        y = bottom + (-(h // 4) if perched else gap) if below else top - h + (h // 4 if perched else -gap)
        ox, oy = self.offset(item)
        return ((left + right) / 2 - w // 2 + ox + self.nudge[0], y + oy + self.nudge[1],
                sprite[0] if sprite else w, sprite[1] if sprite else h)


def _pair(value) -> tuple[int, int]:
    if not isinstance(value, list):
        return 0, 0
    nums = [int(v) if isinstance(v, (int, float)) else 0 for v in value[:2]]
    return tuple(nums + [0] * (2 - len(nums)))


def mascot(layout: LayoutSource | None) -> Mascot | None:
    if layout is None:
        return None
    d = layout.data

    def first(key: str) -> int:
        v = d.get(key)
        v = v[0] if isinstance(v, list) and v else v
        return int(v) if isinstance(v, (int, float)) else 0
    scale = first("mascot_scale") if first("mascot_scale") > 0 else 100
    size = first("mascot") * scale // 100
    if size <= 0:
        return None
    side = d.get("mascot_side")
    return Mascot(size, scale, side if side in ("above", "below") else "", d.get("mascot_offset"),
                  _pair(d.get("mascot_nudge")))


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
