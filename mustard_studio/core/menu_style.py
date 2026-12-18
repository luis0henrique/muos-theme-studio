"""Built-in main menu styles ([misc] MENU_STYLE_NAME, MustardOS 2612; frontend common/ui/nav/menu_style.c + style/).

A menu style is a program inside MustardOS, not a file in the theme. While the theme loads, it replaces some scheme
values and builds a free layout (core.layout_json) from the screen size. This module repeats that arithmetic, so the
preview places every item where the device does; only the movement between items is not shown.

* Which style: MENU_STYLE_NAME counts while the user's own Main Menu Style setting is "Original" (the preview assumes
  it is). "dial" is the old name of "fan". A name MustardOS does not know means no style.
* MENU_STYLE only says whether users may pick a style themselves: -1 = automatic (no when the list text is invisible),
  0 = no, above 0 = yes. A named style always shows.
* Adjustments come from "modules.muxlaunch.styles.<style>" in <res>/theme.json, else in the root theme.json. Both are
  read from the theme itself, never from an alternative.

Integer rounding follows the C code: (int) and int division cut towards zero, lround rounds halves away from zero.
"""
from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field
from typing import Callable

from .constants import MENU_STYLES

MODULE = "muxlaunch"
NAME_KEY = ("misc", "MENU_STYLE_NAME")
ITEMS = ["explore", "collection", "history", "apps", "info", "config", "reboot", "shutdown"]
REF = "<menu style>"                       # LayoutSource.ref of a generated layout (read-only)

TITLES = {"list": "List", "grid": "Grid", "carousel": "Carousel", "coverflow": "Cover Flow", "bubbles": "Bubbles",
          "orbit": "Orbit", "stack": "Card Stack", "clock": "Clock", "rolodex": "Rolodex", "dock": "Dock", "fan": "Fan",
          "zigzag": "Staggered", "tiles": "Tiles", "sidebar": "Sidebar", "fluent": "Fluent", "spotlight": "Spotlight",
          "banners": "Banners", "crossbar": "Crossbar", "desktop": "Desktop", "tabbar": "Tab Bar", "paged": "Pages",
          "slices": "Slices", "mascot": "Mascot"}
STYLES = [k for k in MENU_STYLES if k != "dial"]         # "dial" is an alias

# layout options, in the order of the saved "options" string (common/ui/nav/menu_style.h)
OPTIONS = ["size", "spacing", "tilt", "swell", "position", "pile", "names", "large", "fit", "glyph", "text", "focus",
           "perch", "slicetext", "bounce", "gap", "slant", "textx", "textbg", "texty", "textangle", "namex", "namey",
           "nameangle", "namebg", "mascotscale", "radius", "glyphscale", "namewidth"]
_CELL = ["radius", "glyphscale"]
_NAME = ["namex", "namey", "nameangle", "namebg", "namewidth"] + _CELL
OFFERED = {                                              # style_options[]
    "list": ["position", "glyph", "fit"],
    "grid": ["size", "spacing", "names", "text"] + _NAME,
    "carousel": ["size", "spacing"] + _NAME,
    "coverflow": ["size", "spacing", "tilt", "names", "text"] + _NAME,
    "bubbles": ["size", "swell"] + _NAME,
    "orbit": ["size", "spacing", "tilt"] + _NAME,
    "stack": ["size", "position", "pile"] + _NAME,
    "clock": ["size", "spacing", "swell"] + _NAME,
    "rolodex": ["size", "tilt", "position"] + _NAME,
    "dock": ["size", "spacing"] + _NAME,
    "fan": ["size", "spacing", "tilt"] + _NAME,
    "zigzag": ["size", "spacing", "names", "text"] + _NAME,
    "tiles": ["spacing"] + _NAME,
    "sidebar": ["size", "position"] + _NAME,
    "fluent": ["spacing", "large"] + _CELL,
    "spotlight": ["size", "spacing", "names", "text"] + _NAME,
    "banners": ["size", "tilt", "position"] + _CELL,
    "crossbar": ["size", "spacing", "position", "names", "text"] + _NAME,
    "desktop": ["size", "position", "names", "text"] + _NAME,
    "tabbar": ["size"] + _NAME,
    "paged": ["size", "spacing", "names", "text"] + _NAME,
    "slices": ["focus", "gap", "slant", "slicetext", "textx", "texty", "textangle", "textbg", "text"],
    "mascot": ["size", "spacing", "perch", "mascotscale", "bounce", "names", "text"] + _NAME,
}


@dataclass(frozen=True)
class Number:
    """A numeric adjustment: JSON key, the option that offers it, and the range MustardOS's own editor allows."""
    key: str
    option: str
    title: str
    low: int
    high: int
    unit: str = "%"


NUMBERS = [
    Number("size_pct", "size", "Size", 20, 300), Number("spacing_pct", "spacing", "Spacing", 20, 400),
    Number("tilt", "tilt", "Tilt", -500, 500), Number("swell_pct", "swell", "Focus swell", 0, 500),
    Number("text_pct", "text", "Text size", 25, 400), Number("focus_width", "focus", "Focus width", 10, 95),
    Number("slice_gap", "gap", "Slice gap", 0, 200, "px"), Number("slant", "slant", "Slant", -60, 60, "°"),
    Number("text_bg", "textbg", "Text background", 0, 100), Number("text_x", "textx", "Text X", -960, 960, "px"),
    Number("text_y", "texty", "Text Y", 0, 1080, "px"), Number("text_angle", "textangle", "Text angle", -180, 180, "°"),
    Number("name_x", "namex", "X", -960, 960, "px"), Number("name_y", "namey", "Y", -1080, 1080, "px"),
    Number("name_angle", "nameangle", "Angle", -180, 180, "°"), Number("name_bg", "namebg", "Background", 0, 100),
    Number("mascot_scale", "mascotscale", "Mascot size", 10, 500),
    Number("glyph_pct", "glyphscale", "Glyph size", 10, 400), Number("name_w", "namewidth", "Width", 10, 300),
    Number("radius_pct", "radius", "Radius", 0, 100),
]
NUMBER = {n.key: n for n in NUMBERS}
CHOICES = {                                              # options that are a choice: value -> label
    "position": {0: "Left", 1: "Centre", 2: "Right"}, "pile": {0: "Up", 1: "Left", 2: "Right"},
    "names": {0: "Bar", 1: "Under icons", 2: "Hidden"}, "large": {0: "Three", 1: "Four"},
    "fit": {0: "Full", 1: "Fit to text"}, "glyph": {0: "Left", 1: "Right"},
    "perch": {0: "Between", 1: "Above", 2: "Below"}, "slicetext": {0: "Hidden", 1: "Shown"},
}
CHOICE_TITLES = {"position": "Position", "pile": "Pile", "names": "Item names", "large": "Large items", "fit": "Width",
                 "glyph": "Glyph position", "perch": "Mascot position", "slicetext": "Slice text"}
MOTIONS = {"default": "Default", "ease": "Glide", "swing": "Swing", "orbit": "Orbit"}
CASCADE = {"size": "Size", "spacing": "Spacing", "angle": "Angle", "tilt": "Tilt", "fade": "Fade"}
BOUNCE = (8, 420)                                        # height %, speed ms
_SPATIAL = {"grid", "bubbles", "tiles", "fluent", "desktop", "paged", "mascot"}
_MIRRORED = {"banners", "rolodex", "sidebar", "desktop"}
_LEFT_FIRST = _MIRRORED | {"crossbar"}
_LEGACY = {"size_pct": ("size", 85, 100, 115), "spacing_pct": ("spacing", 80, 100, 125), "tilt": ("tilt", 0, 100, 160),
           "swell_pct": ("swell", 0, 100, 200), "text_pct": ("text", 80, 100, 125)}


def choices_for(style: str, option: str) -> dict[int, str]:
    """layout_allowed(): the values the style offers for an option."""
    out = dict(CHOICES[option])
    if option == "position":
        if style == "crossbar":
            out.pop(2)
        elif style not in ("stack", "list", "desktop"):
            out.pop(1)
    return out


def canonical(name) -> str:
    """The style MustardOS would use for a MENU_STYLE_NAME value, "" for none (menu_style_index + resolve)."""
    words = str(name or "").lstrip(" \t").split(None, 1)
    key = words[0].lower() if words else ""
    key = "fan" if key == "dial" else key
    return key if key in STYLES else ""


def named_style(resolver) -> str:
    return canonical(resolver.value(MODULE, *NAME_KEY, "")) if resolver is not None else ""


# ------------------------------------------------------------------- adjustments
def _int(v) -> int:
    if isinstance(v, (bool, int)):
        return int(v)
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


class Tweaks:
    """One "styles.<name>" object, read the way tweak.c reads it."""

    def __init__(self, data: dict | None = None):
        d = data if isinstance(data, dict) else {}
        self.data = d
        c = d.get("cascade")
        self.cascade = {k: _int(c.get(k, 0)) if isinstance(c, dict) else 0 for k in CASCADE}
        self.motion = d.get("motion") if d.get("motion") in MOTIONS else "default"
        self.time = _int(d.get("time", 0))
        self.swell = _int(d["swell"]) if "swell" in d else -1
        self.numbers = {n.key: _int(d[n.key]) for n in NUMBERS if n.key in d}
        self.options = d.get("options") if isinstance(d.get("options"), str) else ""
        self.bounce = (_int(d["bounce_height"]) if "bounce_height" in d else BOUNCE[0],
                       _int(d["bounce_speed"]) if "bounce_speed" in d else BOUNCE[1])
        self.nudge = (_int(d.get("mascot_x", 0)), _int(d.get("mascot_y", 0)))
        slots, items = d.get("slots"), d.get("items")
        self.slots = [s if isinstance(s, dict) else {} for s in slots[:16]] if isinstance(slots, list) else []
        self.items = {k: v for k, v in items.items() if isinstance(v, dict)} if isinstance(items, dict) else {}

    def slot(self, i: int) -> dict:
        return self.slots[i] if i < len(self.slots) else {}


def tweak_files(resolver) -> list[str]:
    """theme.json files that may hold adjustments, in the order MustardOS looks."""
    out = []
    for rel in (f"{resolver.dim_prefix}theme.json", "theme.json"):
        ref = resolver.project.find_nocase(rel)
        if ref and ref not in out:
            out.append(ref)
    return out


def find_tweaks(resolver, style: str) -> tuple[str, dict] | None:
    """(file, adjustments) of a style, or None."""
    for ref in tweak_files(resolver):
        try:
            root = json.loads(resolver.project.read_bytes(ref).decode("utf-8-sig"))
            entry = root["modules"][MODULE]["styles"][style]
        except (ValueError, KeyError, TypeError, OSError):
            continue
        if isinstance(entry, dict):
            return ref, entry
    return None


def save_tweaks(resolver, style: str, data: dict) -> tuple[str, str | None] | None:
    """(file, new text) that saves a style's adjustments, text None when the file is no longer needed; None when
    nothing changes. They go where the style already keeps them, else in the root theme.json, like MustardOS does.
    Raises ValueError when that file is not valid JSON."""
    found = find_tweaks(resolver, style)
    rel = found[0] if found else resolver.project.find_nocase("theme.json") or "theme.json"
    old = found[1] if found else {}
    if old == data:
        return None
    doc = resolver.project._json_doc(rel)
    path = ["modules", MODULE, "styles", style]
    if data:
        for k in old.keys() - data.keys():
            doc.remove(path + [k], prune=False)
        for k, v in data.items():
            if old.get(k) != v or k not in old:
                doc.set(path + [k], v)
    else:
        doc.remove(path)
    text = doc.to_bytes().decode("utf-8")
    return rel, text if json.loads(text.lstrip("\ufeff")) else None


def options_text(current: str, changes: dict[str, int | None]) -> str:
    """The saved "options" string with some choices changed; None = back to the default ('-')."""
    chars = list(current.ljust(len(OPTIONS), "-"))
    for name, value in changes.items():
        chars[OPTIONS.index(name)] = "-" if value is None else str(value)
    return "".join(chars).rstrip("-")


# ---------------------------------------------------------------------- result
@dataclass
class Style:
    """What a style does to the main menu."""
    key: str
    values: dict[tuple[str, str], int]          # scheme values it replaces
    layout: dict | None                         # the free layout it builds (None for "list")
    name_angle: int = 0
    glyph_right: bool = False                   # "list" only
    numbers: dict[str, int] = field(default_factory=dict)    # numeric adjustments in effect
    options: dict[str, int] = field(default_factory=dict)    # choices in effect

    @property
    def title(self) -> str:
        return TITLES[self.key]

    @property
    def slots(self) -> bool:
        return bool(self.layout) and self.layout["mode"] == "slots"

    @property
    def source(self):
        from .layout_json import LayoutSource
        return LayoutSource(f"{REF}{self.key}", self.layout) if self.layout else None


def lround(x: float) -> int:
    return int(math.floor(abs(x) + 0.5)) * (-1 if x < 0 else 1)


def _div(a: int, b: int) -> int:
    return int(a / b) if a % b else a // b


class _Builder:
    def __init__(self, key: str, value: Callable, w: int, h: int, tweaks: Tweaks, menu_label: bool, sprite_h: int):
        self.key, self.W, self.H, self.t = key, w, h, tweaks
        self.theme, self.menu_label, self.sprite_h = value, menu_label, sprite_h
        self.out: dict[tuple[str, str], int] = {}
        self.middle = 0
        self.mirror = False
        self.opt = {o: 1 for o in OPTIONS}
        self.opt.update(pile=0, glyph=0, names=int(key == "desktop"), perch=int(key == "mascot"),
                        fit=int(bool(self.v("misc", "CONTENT_SIZE_TO_CONTENT"))))
        if key == "list":
            self.opt["position"] = max(0, min(self.v("misc", "CONTENT_ALIGNMENT"), 2))
        elif key in _LEFT_FIRST:
            self.opt["position"] = 0
        for name, ch in zip(OPTIONS, tweaks.options):
            if ch in "012":
                self.opt[name] = int(ch)
        self.top = self.v("header", "HEADER_HEIGHT")
        self.foot = self.v("footer", "FOOTER_HEIGHT")

    # ------------------------------------------------------------- theme values
    def v(self, sec: str, key: str) -> int:
        if (sec, key) in self.out:
            return self.out[(sec, key)]
        return int(self.theme(sec, key) or 0)

    def put(self, sec: str = "grid", **values) -> None:
        for k, val in values.items():
            self.out[(sec, k)] = int(val)

    def num(self, key: str) -> int:
        return self.t.numbers[key] if key in self.t.numbers else self.default(key)

    def default(self, key: str) -> int:
        if key in _LEGACY:
            option, *values = _LEGACY[key]
            return values[self.opt[option]]
        if key == "slice_gap":
            return lround(self.W * 0.01)
        if key == "name_bg":
            return _div(self.v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_ALPHA") * 100, 255)
        if key == "text_y":
            return self.H - self.foot - lround(self.H * 0.06)
        return {"focus_width": 55, "text_bg": 50, "mascot_scale": 100, "glyph_pct": 100, "name_w": 100,
                "radius_pct": -1, "slant": 11}.get(key, 0)

    @property
    def size(self) -> float:
        return self.num("size_pct") / 100

    @property
    def spacing(self) -> float:
        return self.num("spacing_pct") / 100

    @property
    def tilt(self) -> float:
        return self.num("tilt") / 100

    def swell(self, base: int) -> int:
        n = self.num("swell_pct")
        return 100 + _div((base - 100) * n, 100) if n else 0

    @property
    def area(self) -> int:                               # between header and footer
        return self.H - self.top - self.foot

    @property
    def bottom(self) -> int:                             # style_content_bottom()
        if not self.menu_label:
            return self.H - self.foot
        label = self.v("grid", "CURRENT_ITEM_LABEL_HEIGHT") + abs(self.v("grid", "CURRENT_ITEM_LABEL_OFFSET_Y"))
        return self.H - max(label, self.foot)

    # --------------------------------------------------------- shared.c helpers
    def cells(self, rows, cols, column_w, row_h, cell, x=0, y=0) -> None:
        cell = int(cell)
        self.middle = max(rows, cols) // 2
        self.put(ROW_COUNT=rows, COLUMN_COUNT=cols, COLUMN_WIDTH=column_w, ROW_HEIGHT=row_h, LOCATION_X=x, LOCATION_Y=y,
                 CELL_WIDTH=cell, CELL_HEIGHT=cell, CELL_COLUMN_ALIGN=1, CELL_ROW_ALIGN=1, CELL_RADIUS=cell * 3 // 10,
                 CAROUSEL_FADE=0, LAYOUT_SLOT_GAP=0, CELL_ANIMATION_TIME=380, NAVIGATION_TYPE=0)

    def label(self, x: float, y: float, width: float) -> None:
        self.put(CURRENT_ITEM_LABEL_ALIGNMENT=9, CURRENT_ITEM_LABEL_WIDTH=width,
                 CURRENT_ITEM_LABEL_OFFSET_X=(self.W - x if self.mirror else x) - self.W / 2,
                 CURRENT_ITEM_LABEL_OFFSET_Y=y - self.H / 2)

    def hide_bar(self) -> None:
        self.put(CURRENT_ITEM_LABEL_BACKGROUND_ALPHA=0, CURRENT_ITEM_LABEL_BORDER_ALPHA=0,
                 CURRENT_ITEM_LABEL_TEXT_ALPHA=0, CURRENT_ITEM_LABEL_SHADOW_WIDTH=0)

    def cell_text(self) -> None:
        self.put(CELL_DEFAULT_TEXT_ALPHA=255, CELL_FOCUS_TEXT_ALPHA=255)

    def solid(self) -> None:
        self.put(CELL_DEFAULT_BACKGROUND_ALPHA=255, CELL_FOCUS_BACKGROUND_ALPHA=255)

    def _box(self, tw: dict, cx, cy, w, h):
        cx += _int(tw.get("dx", 0)) * self.W / 1000
        cy += _int(tw.get("dy", 0)) * self.H / 1000
        w += _div(_int(tw.get("dw", 0)) * self.W, 1000)
        h += _div(_int(tw.get("dh", 0)) * self.H, 1000)
        return cx, cy, max(8, w), max(8, h)

    def slots(self, entries: list[dict], **root) -> None:
        """entries: cx, cy, w, h, radius and optional rotate_x/rotate_y/angle/opacity/glyph/label."""
        out = []
        for i, e in enumerate(entries):
            tw, c = self.t.slot(i), self.t.cascade
            cx, cy, w, h = e["cx"], e["cy"], int(e["w"]), int(e["h"])
            angle, ry, opacity = e.get("angle", 0), e.get("rotate_y", 0), e.get("opacity", 255)
            dist, side = abs(i - self.middle), -1 if i < self.middle else 1
            if dist:
                grow = max(0.1, 1 + c["size"] * dist / 100)
                w, h = int(w * grow), int(h * grow)
                cx += side * dist * c["spacing"] * self.W / 1000
                angle += side * dist * c["angle"]
                ry -= side * dist * c["tilt"]
                opacity = max(0, min(255, opacity - _div(dist * c["fade"] * 255, 100)))
            cx, cy, w, h = self._box(tw, cx, cy, w, h)
            flip = -1 if self.mirror else 1
            cx = self.W - cx if self.mirror else cx
            o = {"x": lround(cx - w / 2), "y": lround(cy - h / 2), "w": w, "h": h, "radius": int(e["radius"]),
                 "rotate_x": _int(tw.get("tilt_x", e.get("rotate_x", 0))), "rotate_y": _int(tw.get("tilt_y", ry)) * flip,
                 "angle": _int(tw.get("angle", angle)) * flip, "opacity": _int(tw.get("opacity", opacity)),
                 "glyph": _int(tw.get("glyph", _div(int(e.get("glyph", 0)) * self.num("glyph_pct"), 100)))}
            if e.get("label"):
                o["label"] = e["label"]
            out.append(o)
        self.json = {"mode": "slots", **root, "slots": out}

    def items(self, boxes: list[tuple], **root) -> None:
        """boxes: (x, y, w, h, radius[, glyph[, label]]) per item, in menu order."""
        out = {}
        for name, (x, y, w, h, radius, *rest) in zip(ITEMS, boxes):
            tw = self.t.items.get(name, {})
            w, h = int(w), int(h)
            cx, cy, w, h = self._box(tw, x + w / 2, y + h / 2, w, h)
            left = self.W - cx - w / 2 if self.mirror else cx - w / 2
            glyph = int(rest[0]) if rest else 0
            o = {"x": lround(left), "y": lround(cy - h / 2), "w": w, "h": h, "radius": int(radius),
                 "glyph": _int(tw.get("glyph", _div(glyph * self.num("glyph_pct"), 100))),
                 "angle": _int(tw.get("angle", 0)), "rotate_x": _int(tw.get("tilt_x", 0)),
                 "rotate_y": _int(tw.get("tilt_y", 0)), "depth": _int(tw.get("depth", 0)),
                 "opacity": _int(tw.get("opacity", 255))}
            if len(rest) > 1 and rest[1]:
                o["label"] = rest[1]
            out[name] = o
        self.json = {"mode": "items", **root, "items": out}

    # ------------------------------------------------------------- style/*.c
    def banners(self) -> None:
        row = self.area / 5.5
        bh, bw = row * 0.78 * min(self.size, 1.1), self.W * 0.46 * self.size
        self.cells(7, 1, bw, int(row), bh)
        self.cell_text()
        self.hide_bar()
        out = []
        for i in range(7):
            o = i - 3
            w, h = int(bw * (1 if o else 1.12)), int(bh * (1 if o else 1.12))
            out.append(dict(cx=self.W * (0.01 if o else 0.05) + w / 2, cy=self.top + self.area / 2 + o * row, w=w, h=h,
                            radius=h * 0.2, angle=lround(-3 * self.tilt), opacity=0 if abs(o) == 3 else 255,
                            glyph=h * 0.6, label="beside"))
        self.slots(out, motion="swing")

    def bubbles(self) -> None:
        spots = [(0.30, 0.42, 0.46), (0.55, 0.30, 0.34), (0.75, 0.50, 0.30), (0.52, 0.72, 0.30),
                 (0.12, 0.72, 0.24), (0.88, 0.22, 0.22), (0.12, 0.22, 0.20), (0.90, 0.80, 0.20)]
        area = self.bottom - self.top
        unit = min(area, self.W / 1.88) * self.size
        left, upper = (self.W - unit * 1.88) / 2, self.top + (area - unit) / 2
        self.cells(2, 4, unit * 0.46, unit * 0.46, unit * 0.46)
        out = []
        for x, y, size in spots:
            d = int(unit * size)
            out.append((left + unit * 1.88 * x - d / 2, upper + unit * y - d / 2, d, d, d // 2))
        self.items(out, focus_zoom=self.swell(118))

    def _carousel_cells(self) -> tuple[int, int, int]:
        cols = 5 if self.W * 2 >= self.H * 3 else 3
        cw = int(min(self.W / cols, self.W * 0.94 / cols * self.spacing))
        cell = int(min(cw * 0.95, min(cw * 0.84, self.H * 0.40) * self.size))
        self.cells(1, cols, cw, int(cell * 1.15), cell, _div(self.W - cols * cw, 2),
                   (self.H - cell) / 2 - self.H * 0.05)
        self.put(CAROUSEL_FADE=30, LAYOUT_SLOT_GAP=lround(36 * self.H / 1080))
        return cols, cw, cell

    def carousel(self) -> None:
        cols, cw, cell = self._carousel_cells()
        self.slots([dict(cx=cw * (i + 0.5), cy=cell * 1.15 / 2, w=cell, h=cell, radius=self.v("grid", "CELL_RADIUS"))
                    for i in range(cols)])

    def coverflow(self) -> None:
        sizes, turn = (1.25, 0.95, 0.80), 50 * self.tilt
        squash = math.cos(math.radians(turn))
        cols, cw, cell = self._carousel_cells()
        gap = cell * 0.05 * self.spacing + cell * (self.spacing - 1)
        out = []
        for i in range(cols):
            dist, side = abs(i - cols // 2), 1 if i > cols // 2 else -1
            size, offset = int(cell * sizes[dist]), 0.0
            for s in range(1, dist + 1):
                offset += cell * sizes[s - 1] * (1 if s == 1 else squash) / 2 + cell * sizes[s] * squash / 2 + gap
            out.append(dict(cx=cols * cw / 2 + side * offset, cy=int(cell * 1.25 / 2), w=size, h=size,
                            radius=size * 0.22, rotate_y=int(-side * turn) if dist else 0))
        self.slots(out, motion="swing", reflect=70)

    def clock(self) -> None:
        area = self.area
        d = int(min(area * 0.2, self.W * 0.13) * self.size)
        radius = ((area - d) / 2 - area * 0.02) * min(self.spacing, 1)
        reach = min(radius * 1.3, (self.W - d) / 2 - self.W * 0.03)
        my = self.top + area / 2
        self.cells(2, 4, d, d, d)
        self.put(CELL_RADIUS=d // 2)
        self.label(self.W / 2, my, reach * 2 - d * 1.15)
        out = []
        for i in range(8):
            a = i * 2 * math.pi / 8
            out.append((self.W / 2 + reach * math.sin(a) - d / 2, my - radius * math.cos(a) - d / 2, d, d, d // 2))
        self.items(out, focus_zoom=self.swell(115))

    def crossbar(self) -> None:
        area = self.bottom - self.top
        size = min(area * 0.24, self.W * 0.15) * self.size
        fx, fy = self.W * (0.5 if self.opt["position"] else 0.25), self.top + area * 0.32
        self.cells(1, 9, self.W // 9, int(size), size)
        self.label(fx, fy + size * 0.95, self.W * 0.4)
        out = []
        for i in range(9):
            o = i - 4
            cell = int(size * (0.75 if o else 1.15))
            out.append(dict(cx=fx + o * size * 1.3 * self.spacing, cy=fy, w=cell, h=cell, radius=cell * 0.22,
                            opacity=0 if o < -1 else 110 if o == -1 else 255, glyph=cell * 0.6))
        self.slots(out, motion="swing")

    def desktop(self) -> None:
        margin = self.W * 0.03
        row = (self.area - margin) / 4
        ch = int(row * 0.92 * min(self.size, 1))
        cw = int(ch * 1.9)
        icon = int(ch * 0.42 * max(self.size, 1))
        left = (self.W - cw * 2 - margin) / 2 if self.opt["position"] == 1 else margin
        names = self.opt["names"]
        self.cells(2, 4, cw, int(row), ch)
        self.put(CELL_DEFAULT_BACKGROUND_ALPHA=0, CELL_DEFAULT_BORDER_ALPHA=0, CELL_SHADOW_WIDTH=0,
                 CELL_IMAGE_PADDING_TOP=ch * 0.04 if names == 1 else (ch - icon) / 2,
                 CELL_TEXT_PADDING_BOTTOM=ch * 0.03, CELL_TEXT_PADDING_SIDE=cw * 0.04)
        if names == 1:
            self.cell_text()
        if names:
            self.hide_bar()
        self.items([(left + i // 4 * (cw + margin), self.top + margin + i % 4 * row, cw, ch, ch * 0.12, icon,
                     "" if names == 1 else "none") for i in range(8)])

    def dock(self) -> None:
        sizes = (1.0, 0.7, 0.55, 0.45)
        front = min(self.H * 0.22, self.W * 0.19) * self.size
        gap = front * 0.1 * self.spacing + front * 0.1 * (self.spacing - 1) * 2
        base = self.H - self.foot - self.H * 0.04
        self.cells(1, 7, self.W // 7, int(front), front)
        self.put(CAROUSEL_FADE=10)
        self.label(self.W / 2, (self.top + base - front) / 2, self.W * 0.8)
        out = []
        for i in range(7):
            dist = abs(i - 3)
            size = int(front * sizes[dist])
            offset = sum(front * (sizes[s - 1] + sizes[s]) / 2 + gap for s in range(1, dist + 1))
            out.append(dict(cx=self.W / 2 + (-offset if i < 3 else offset), cy=base - size / 2, w=size, h=size,
                            radius=size * 0.25))
        self.slots(out, motion="swing")

    def fan(self) -> None:
        ch = self.H * 0.34 * self.size
        cw = ch * 0.72
        py = self.H * 1.6
        radius, turn = py - self.H * 0.47, 17 * self.spacing
        self.cells(1, 7, self.W // 7, int(ch), cw)
        self.put(CAROUSEL_FADE=15)
        out = []
        for i in range(7):
            o = i - 3
            a = math.radians(o * turn)
            reach = radius + (0 if o else ch * 0.2)
            out.append(dict(cx=self.W / 2 + reach * math.sin(a), cy=py - reach * math.cos(a), w=cw, h=ch,
                            radius=cw * 0.1, angle=lround(o * turn * self.tilt), opacity=0 if abs(o) == 3 else 255))
        self.slots(out, motion="orbit", centre_x=self.W // 2, centre_y=int(py), radius_x=int(radius),
                   radius_y=int(radius))

    def fluent(self) -> None:
        blocks = 4 if self.opt["large"] else 3
        tools = 8 - blocks
        gap = self.W * 0.0125 * self.spacing * self.spacing
        small = self.H * 0.14
        tool_y = self.H - self.foot - gap - small
        bw = (self.W - gap * (blocks + 1)) / blocks
        bh = tool_y - gap * 2 - self.top
        split = gap + (bw + gap) * (blocks - 1) - gap / 2
        paired = (bw + gap / 2 - small * 2) / 1.5 - 1
        span_left = gap + (bw + gap) * (blocks - 2)
        even = (bw * 2 + gap - small * tools) / (tools - 1)
        self.cells(2, 4, bw, bh, min(bw, bh))
        self.cell_text()
        self.put(CELL_IMAGE_PADDING_TOP=bh * 0.3, CELL_TEXT_PADDING_BOTTOM=bh * 0.3, CELL_TEXT_PADDING_SIDE=bw * 0.06)
        self.hide_bar()
        out = []
        for i in range(8):
            t = i - blocks
            if t < 0:
                out.append((gap + i * (bw + gap), self.top + gap, bw, bh, bw * 0.05, bw * 0.42))
            else:
                x = split + (t - 2) * (small + paired) + paired / 2 if tools == 4 else span_left + t * (small + even)
                out.append((x, tool_y, small, small, small * 0.15, small * 0.5, "none"))
        self.items(out, focus_zoom=103)

    def grid(self) -> None:
        content = self.bottom - self.top
        cw = int(min(self.W / 4, self.W * 0.2375 * self.spacing))
        rh = int(min(content / 2, content / 2 * self.spacing))
        cell = int(min(cw, rh, min(cw * 0.88, rh * 0.88) * self.size))
        self.cells(2, 4, cw, rh, cell, _div(self.W - cw * 4, 2), self.top + _div(content - rh * 2, 2))
        self.items([(i % 4 * cw + (cw - cell) / 2, i // 4 * rh + (rh - cell) / 2, cell, cell,
                     self.v("grid", "CELL_RADIUS"), 0) for i in range(8)])

    def mascot(self) -> None:
        bottom = self.bottom
        area = bottom - self.top
        margin = self.W * 0.03 * self.spacing
        size = max(_div(area, 5), 24)
        tw = (self.W - margin * 5) / 4 * min(self.size, 1.1)
        scale = self.num("mascot_scale")
        drawn = (self.sprite_h or size) * scale / 100
        perched = drawn * 0.75 + (drawn * self.t.bounce[0] / 100 if self.sprite_h else 0)
        room = (area - perched - margin * 2) / 1.5
        th = min(min(area * 0.44, tw * 1.2) * min(self.size, 1.1), max(room, area * 0.2))
        lw, lh = tw * 0.8, th * 0.5
        left = (self.W - (tw * 4 + margin * 3)) / 2
        self.cells(2, 4, self.W // 4, _div(area, 2), tw)
        out = []
        for i in range(8):
            w, h, y = (lw, lh, bottom - margin - lh) if i >= 4 else (tw, th, self.top + perched)
            out.append((left + i % 4 * (tw + margin) + (tw - w) / 2, y, w, h, self.v("grid", "CELL_RADIUS"),
                        min(w, h) * 0.42))
        self.items(out, art="native", mascot=size, mascot_scale=scale,
                   mascot_side=("between", "above", "below")[self.opt["perch"]])

    def orbit(self) -> None:
        front = min(self.H * 0.28, self.W * 0.16) * self.size
        rx = min(self.W * 0.40 * self.spacing, self.W * 0.46)
        ry = min(self.H * 0.22 * self.spacing, self.H * 0.27)
        self.cells(1, 9, self.W // 9, int(self.H * 0.8), front)
        self.put(CAROUSEL_FADE=20, CELL_ANIMATION_TIME=420)
        out = []
        for i in range(9):
            o = i - 4
            a = o * 2 * math.pi / 8
            size = int(front * (0.40 + 0.60 * (1 + math.cos(a)) / 2))
            out.append(dict(cx=self.W / 2 + rx * math.sin(a), cy=self.H * 0.43 + ry * math.cos(a), w=size, h=size,
                            radius=size * 0.30, rotate_y=lround(-35 * self.tilt * math.sin(a)) if o else 0))
        self.slots(out, motion="orbit")

    def paged(self) -> None:
        column = self.W / 4.4 * min(self.spacing, 1.1)
        cell = min(column * 0.82, self.area * 0.42) * self.size
        left = (self.W - column * 4) / 2 + (column - cell) / 2
        y = self.top + (self.area - cell) / 2 - self.area * 0.06
        self.cells(2, 4, column, cell, cell)
        self.put(CELL_RADIUS=cell * 0.18)
        self.items([(i // 4 * self.W + left + i % 4 * column, y, cell, cell, cell * 0.18, cell * 0.5)
                    for i in range(8)], focus_zoom=self.swell(106))

    def rolodex(self) -> None:
        area = self.area
        front = min(area * 0.24, self.W * 0.18) * self.size
        cy = self.top + area / 2
        self.cells(7, 1, front, _div(area, 7), front)
        self.put(CAROUSEL_FADE=15)
        self.label(self.W * 0.68, cy, self.W * 0.5)
        out = []
        for i in range(7):
            a = (i - 3) * math.pi / 6
            size = int(front * (0.5 + 0.5 * math.cos(a)))
            out.append(dict(cx=self.W * 0.30, cy=cy + area * 0.47 * math.sin(a), w=size, h=size, radius=size * 0.25,
                            rotate_x=lround(-35 * self.tilt * math.sin(a)), opacity=0 if i in (0, 6) else 255))
        self.slots(out, motion="swing")

    def sidebar(self) -> None:
        area = self.area
        row = area / 7
        small = int(row * 0.8 * min(self.size, 1))
        big = int(min(area * 0.5, self.W * 0.4) * self.size)
        cy = self.top + area / 2
        bx, by = self.W * 0.62, cy - area * 0.08
        self.cells(7, 1, small, int(row), small)
        self.label(bx, by + big / 2 + area * 0.1, self.W * 0.55)
        self.slots([dict(cx=self.W * 0.13 if i != 3 else bx, cy=cy + (i - 3) * row if i != 3 else by,
                         w=small if i != 3 else big, h=small if i != 3 else big,
                         radius=(small if i != 3 else big) * 0.25) for i in range(7)], motion="swing")

    def slices(self) -> None:
        lean = lround(self.H * math.tan(math.radians(self.num("slant"))))
        slant, gap = abs(lean), self.num("slice_gap")
        open_face = self.W * self.num("focus_width") / 100
        narrow = ((self.W - open_face) / 2 + slant) / 3 - gap
        shown = self.opt["slicetext"]
        self.cells(1, 9, self.W // 9, self.H, narrow + slant)
        self.put(CELL_RADIUS=0, CELL_DEFAULT_TEXT_ALPHA=0, CELL_FOCUS_TEXT_ALPHA=0)
        self.label(self.W / 2, self.H * 0.78, open_face + slant)
        out = []
        for i in range(9):
            o = i - 4
            dist = abs(o)
            reach = open_face / 2 + gap + (dist - 1) * (narrow + gap) + narrow / 2
            out.append(dict(cx=self.W / 2 + (math.copysign(reach, o) if o else 0), cy=self.H / 2,
                            w=(narrow if o else open_face) + slant, h=self.H, radius=0,
                            opacity=0 if dist == 4 else 255 - dist * 20, glyph=narrow * 0.6 if o else open_face * 0.3,
                            label="" if shown else "none"))
        self.slots(out, art="cover", slant=lean, text="across" if shown else "none", text_x=self.num("text_x"),
                   text_y=self.num("text_y"), text_angle=self.num("text_angle"),
                   text_bg=_div(self.num("text_bg") * 255, 100))

    def spotlight(self) -> None:
        area = self.bottom - self.top
        front = min(area * 0.62, self.W * 0.42) * min(self.size, 1.05)
        step = (front * 0.75 + self.W * 0.04) * self.spacing
        self.cells(1, 5, self.W // 5, int(front), front)
        out = []
        for i in range(5):
            o = i - 2
            size = int(front * 0.5 if o else front)
            out.append(dict(cx=self.W / 2 + (o * self.W * 0.62 if abs(o) > 1 else o * step), cy=self.top + area / 2,
                            w=size, h=size, radius=size * 0.2, opacity=(255, 150, 0)[abs(o)], glyph=size * 0.55))
        self.slots(out, motion="swing")

    def stack(self) -> None:
        front = min(self.H * 0.40, self.W * 0.30) * self.size
        top = self.H * 0.52 - front / 2
        anchor = self.W * (0.32, 0.5, 0.68)[self.opt["position"]]
        pile = self.opt["pile"]
        side = -1 if pile == 2 else 1
        self.cells(1, 7, self.W // 7, int(self.H * 0.8), front)
        self.solid()
        out = []
        for i in range(7):
            depth = 3 - i
            size = int(front * (1 - 0.1 * depth)) if depth > 0 else int(front)
            shift = front * 0.13 * depth * {1: -1, 2: 1}.get(pile, 0)
            cx = anchor + side * front * 1.4 if depth < 0 else anchor + (shift if depth > 0 else 0)
            cy = (top - front * 0.13 * depth if depth > 0 and pile == 0 else top) + size / 2
            out.append(dict(cx=cx, cy=cy, w=size, h=size, radius=size * 0.12, rotate_y=-40 * side if depth < 0 else 0,
                            opacity=0 if depth < 0 else 255))
        self.slots(out, motion="swing")

    def tabbar(self) -> None:
        area = self.bottom - self.top
        tab = min(self.W / 6 * 0.7, area * 0.16) * min(self.size, 1.1)
        tab_y = self.top + tab * 0.75
        big = int(min(area * 0.5, self.W * 0.36) * self.size)
        big_y = tab_y + tab / 2 + (area - tab * 1.25) / 2
        self.cells(1, 7, self.W // 7, int(tab), tab)
        self.label(self.W / 2, big_y + big / 2 + area * 0.07, self.W * 0.5)
        out = []
        for i in range(7):
            size = int(tab) if i != 3 else big
            place = i if i < 3 else i - 1
            out.append(dict(cx=self.W * (place + 0.5) / 6 if i != 3 else self.W / 2, cy=tab_y if i != 3 else big_y,
                            w=size, h=size, radius=size * 0.22, glyph=size * 0.6))
        self.slots(out, motion="swing")

    def tiles(self) -> None:
        tiles = [(0, 0, 2, 2), (2, 0, 2, 1), (2, 1, 1, 1), (3, 1, 1, 1),
                 (0, 2, 1, 1), (1, 2, 1, 1), (2, 2, 1, 1), (3, 2, 1, 1)]
        area = self.bottom - self.top
        gap = self.W * 0.015 * self.spacing * self.spacing
        left = self.W * 0.06
        uw, uh = (self.W - left * 2 - gap * 3) / 4, (area - gap * 4) / 3
        radius = int(min(uw, uh) * 0.15)
        self.cells(2, 4, uw, uh, min(uw, uh))
        self.put(CELL_RADIUS=radius)
        self.items([(left + c * (uw + gap), self.top + gap + r * (uh + gap), cs * uw + (cs - 1) * gap,
                     rs * uh + (rs - 1) * gap, radius) for c, r, cs, rs in tiles], focus_zoom=104)

    def zigzag(self) -> None:
        area = self.bottom - self.top
        gap = self.W * 0.02 * self.spacing * self.spacing
        cell = min((self.W * 0.92 - gap * 3.5) / 4.5, (area * 0.9 - gap) / 2) * min(self.size, 1)
        sx, sy = (cell + gap) / 2, cell + gap
        left, upper = (self.W - sx * 7 - cell) / 2, self.top + (area - sy - cell) / 2
        self.cells(1, 8, sx, sy, cell)
        self.items([(left + i * sx, upper + i % 2 * sy, cell, cell, self.v("grid", "CELL_RADIUS"), 0)
                    for i in range(8)])

    # ------------------------------------------------------- menu_style_apply()
    def run(self, card_art: bool) -> Style:
        key, t, offered = self.key, self.t, OFFERED[self.key]
        if card_art:
            self.solid()
            self.put(CELL_DEFAULT_IMAGE_RECOLOUR=self.v("grid", "CELL_DEFAULT_TEXT"),
                     CELL_FOCUS_IMAGE_RECOLOUR=self.v("grid", "CELL_FOCUS_TEXT"),
                     CELL_DEFAULT_IMAGE_RECOLOUR_ALPHA=255, CELL_FOCUS_IMAGE_RECOLOUR_ALPHA=255)
        self.mirror = key in _MIRRORED and self.opt["position"] == 2
        numbers = {n.key: self.num(n.key) for n in NUMBERS if n.option in offered}
        if key == "list":
            self.put(ROW_COUNT=0, COLUMN_COUNT=0)
            self.put("misc", NAVIGATION_TYPE=0, CONTENT_ALIGNMENT=self.opt["position"],
                     CONTENT_SIZE_TO_CONTENT=self.opt["fit"])
            return Style(key, self.out, None, glyph_right=bool(self.opt["glyph"]), numbers=numbers, options=self.opt)
        getattr(self, key)()
        if t.time > 0:
            self.put(CELL_ANIMATION_TIME=t.time)
        if "text" in offered and self.num("text_pct") != 100:
            self.json["text_size"] = self.num("text_pct")
        if t.swell >= 0:
            self.json["focus_zoom"] = t.swell
        if any(t.nudge):
            self.json["mascot_nudge"] = list(t.nudge)
        if t.motion != "default":
            self.json["motion"] = t.motion
        if "radius" in offered and self.num("radius_pct") >= 0:
            self.json["radius_pct"] = self.num("radius_pct")
        bar = "namex" in offered and ("names" not in offered or self.opt["names"] == 0)
        if bar:
            self.put(CURRENT_ITEM_LABEL_OFFSET_X=self.v("grid", "CURRENT_ITEM_LABEL_OFFSET_X") + self.num("name_x"),
                     CURRENT_ITEM_LABEL_OFFSET_Y=self.v("grid", "CURRENT_ITEM_LABEL_OFFSET_Y") + self.num("name_y"))
            if "name_w" in t.numbers:
                self.put(CURRENT_ITEM_LABEL_WIDTH=_div(self.v("grid", "CURRENT_ITEM_LABEL_WIDTH") * t.numbers["name_w"],
                                                       100))
            if "name_bg" in t.numbers:
                self.put(CURRENT_ITEM_LABEL_BACKGROUND_ALPHA=_div(t.numbers["name_bg"] * 255, 100))
        if "names" in offered and key != "desktop" and self.opt["names"]:
            if self.opt["names"] == 1:
                cell = self.v("grid", "CELL_WIDTH")
                self.cell_text()
                self.put("glyph", GRID=cell // 2)
                self.put(CELL_IMAGE_PADDING_TOP=cell // 10, CELL_TEXT_PADDING_BOTTOM=cell // 16)
            self.hide_bar()
        return Style(key, self.out, self.json, self.num("name_angle") if bar else 0, numbers=numbers, options=self.opt)


def build(key: str, value: Callable, width: int, height: int, tweaks: dict | None = None, menu_label: bool = True,
          card_art: bool = False, sprite_h: int = 0) -> Style:
    """Apply a style to theme values. value(section, key) returns the theme's own (effective) value."""
    return _Builder(key, value, width, height, Tweaks(tweaks), menu_label, sprite_h).run(card_art)


# ------------------------------------------------------------------- resolver
def _image_size(resolver, ref: str | None) -> tuple[int, int]:
    if not ref:
        return 0, 0
    from PIL import Image
    try:
        with Image.open(io.BytesIO(resolver.read_ref(ref))) as img:
            return img.size
    except Exception:                      # not an image MustardOS could open either
        return 0, 0


def has_card_art(resolver) -> bool:
    """detect_card_art(): the Explore grid picture is clearly not square, so cells are drawn solid."""
    w, h = _image_size(resolver, resolver.element_image(MODULE, "grid", "explore", "default", "png"))
    return bool(w and h) and (w * 4 < h * 3 or h * 4 < w * 3)


def active(resolver, module: str = MODULE, menu_label: bool = True, tweaks: dict | None = None) -> Style | None:
    """The style the main menu shows, or None. tweaks: use these adjustments instead of the saved ones."""
    if module != MODULE:
        return None
    key = named_style(resolver)
    if not key:
        return None
    if tweaks is None:
        found = find_tweaks(resolver, key)
        tweaks = found[1] if found else None
    sprite = 0
    if key == "mascot":
        for el in ("mascot/1", "mascot"):
            ref = resolver.element_image(MODULE, "menu", el, el, "png")
            if ref:
                sprite = _image_size(resolver, ref)[1]
                break
    return build(key, lambda s, k: resolver.value(MODULE, s, k, 0), resolver.width, resolver.height, tweaks,
                 menu_label, has_card_art(resolver), sprite)


# ----------------------------------------------------------------- navigation
def navigate(style: Style, index: int, count: int, dx: int, dy: int, cells: dict[int, tuple[float, ...]]) -> int:
    """Item highlighted after a D-pad press. cells: item index -> (left, top, right, bottom)."""
    if count <= 0 or (style.key == "list" and dx) or (style.key == "paged" and dy):
        return index
    if style.key in _SPATIAL:
        hit = spatial_target(index, dx, dy, cells)
        return index if hit < 0 else hit
    if style.key == "list" or style.key == "clock" or style.values.get(("grid", "ROW_COUNT")) == 1 \
            or style.values.get(("grid", "COLUMN_COUNT")) == 1:
        return (index + dx + dy) % count
    return index


def spatial_target(index: int, dx: int, dy: int, cells: dict[int, tuple[float, ...]]) -> int:
    """grid_spatial_target(): the closest cell in that direction; left/right wrap to the far end of the row."""
    if index not in cells:
        return -1
    fx1, fy1, fx2, fy2 = cells[index]
    along = (fx1 + fx2) * dx if dx else (fy1 + fy2) * dy
    near = (fx2 if dx > 0 else -fx1) if dx else (fy2 if dy > 0 else -fy1)
    lo, hi = (fy1, fy2) if dx else (fx1, fx2)
    best, wrap = None, None
    for i, (x1, y1, x2, y2) in cells.items():
        if i == index:
            continue
        c_along = (x1 + x2) * dx if dx else (y1 + y2) * dy
        c_lo, c_hi = (y1, y2) if dx else (x1, x2)
        overlap = min(hi, c_hi) - max(lo, c_lo)
        if c_along <= along + 4:
            if dx and overlap > 0 and (wrap is None or c_along < wrap[0]):
                wrap = (c_along, i)
            continue
        c_near = (x1 if dx > 0 else -x2) if dx else (y1 if dy > 0 else -y2)
        gap = max(0, c_near - near)
        centre = abs((c_lo + c_hi) - (lo + hi)) // 2
        tier = 0 if overlap > 0 else 1
        score = gap + (centre - (hi - lo) // 2) * 2 if tier else gap * 4 + centre
        if best is None or (tier, score) < best[:2]:
            best = (tier, score, i)
    if best is not None:
        return best[2]
    return wrap[1] if wrap else -1
