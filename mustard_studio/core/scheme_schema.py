"""Scheme (INI) parameter schema.

The authoritative list of keys comes from the ``theme_fields`` table in
``frontend/common/display/theme.c`` and the defaults in ``init_theme_config``.
``tools/extract_schema.py`` regenerates ``data/scheme_fields.json`` from a
frontend checkout.  Human readable descriptions and value enumerations come
from https://muos.dev/themes/scheme and are kept in this module.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

# LVGL 8 enum values used as defaults in init_theme_config
_LV_CONSTANTS = {
    "LV_ALIGN_BOTTOM_MID": 5, "LV_LABEL_LONG_WRAP": 0, "LV_LABEL_LONG_DOT": 1,
    "LV_LABEL_LONG_SCROLL": 2, "LV_LABEL_LONG_SCROLL_CIRCULAR": 3, "LV_TEXT_ALIGN_CENTER": 2,
    "LV_GRID_ALIGN_CENTER": 1, "LV_BORDER_SIDE_LEFT": 4,
}

ALIGN_9 = {0: "Default", 1: "Top left", 2: "Top middle", 3: "Top right", 4: "Bottom left",
           5: "Bottom middle", 6: "Bottom right", 7: "Left middle", 8: "Right middle", 9: "Centre"}
GRAD_DIR = {0: "None", 1: "Vertical", 2: "Horizontal"}
LONG_MODE = {0: "Wrap", 1: "Ellipsis (scroll when selected)", 2: "Scroll", 3: "Scroll circular", 4: "Clip"}
TEXT_ALIGN = {0: "Auto", 1: "Left", 2: "Centre", 3: "Right"}

ENUMS: dict[tuple[str, str], dict[int, str]] = {
    ("background", "BACKGROUND_GRADIENT_DIRECTION"): GRAD_DIR,
    ("background", "BACKGROUND_GRADIENT_DITHER"): {0: "Disabled", 1: "Enabled"},
    ("status", "ALIGN"): {0: "Left", 1: "Right", 2: "Centre", 3: "Spaced evenly", 4: "Equal space around",
                          5: "First left, last right, others evenly"},
    ("date", "DATETIME_ALIGN"): TEXT_ALIGN,
    ("header", "HEADER_TEXT_ALIGN"): TEXT_ALIGN,
    ("navigation", "ALIGNMENT"): {0: "Left", 1: "Centre", 2: "Right", 3: "Space around", 4: "Space between",
                                  5: "Space evenly"},
    ("grid", "NAVIGATION_TYPE"): {2: "Left/right wraps to adjacent row", 4: "Left/right wraps on active row"},
    ("grid", "ALIGNMENT"): {0: "Use LOCATION_X / LOCATION_Y", **{k: v for k, v in ALIGN_9.items() if k}},
    ("grid", "CURRENT_ITEM_LABEL_ALIGNMENT"): ALIGN_9,
    ("grid", "CURRENT_ITEM_LABEL_TEXT_ALIGNMENT"): TEXT_ALIGN,
    ("grid", "CURRENT_ITEM_LABEL_LABEL_LONG_MODE"): LONG_MODE,
    ("grid", "CELL_COLUMN_ALIGN"): {0: "Left", 1: "Centre", 2: "Right"},
    ("grid", "CELL_ROW_ALIGN"): {0: "Top", 1: "Centre", 2: "Bottom"},
    ("grid", "CELL_LABEL_LONG_MODE"): LONG_MODE,
    ("list", "LIST_DEFAULT_GRADIENT_DIRECTION"): GRAD_DIR,
    ("list", "LIST_FOCUS_GRADIENT_DIRECTION"): GRAD_DIR,
    ("list", "LIST_DEFAULT_LABEL_LONG_MODE"): LONG_MODE,
    ("counter", "COUNTER_ALIGNMENT"): {0: "Left", 1: "Centre", 2: "Right"},
    ("misc", "CONTENT_ALIGNMENT"): {0: "Left", 1: "Centre", 2: "Right"},
    ("misc", "NAVIGATION_TYPE"): {0: "Vertical", 1: "Horizontal", 2: "Launch menu: 2 rows of 4",
                                  3: "Launch menu: rows of 3 and 5", 4: "As 2 with wrap-around",
                                  5: "As 3 with wrap-around"},
    ("misc", "STATIC_ALIGNMENT"): {0: "Bottom right, above footer", 1: "Middle right",
                                   2: "Top right, below header", 3: "Fullscreen, behind header and footer",
                                   4: "Fullscreen, above header and footer"},
    ("misc", "IMAGE_OVERLAY"): {0: "No overlay", 1: "Use overlay PNG"},
    ("misc", "ANTIALIASING"): {0: "Disabled", 1: "Enabled"},
    ("misc", "RANDOM_BACKGROUND"): {0: "Off", 1: "Random numbered wallpaper"},
    ("misc", "ANIMATED_BACKGROUND"): {0: "Off", 1: "Animated sequence"},
    ("misc", "CONTENT_SIZE_TO_CONTENT"): {0: "Off", 1: "Size items to text"},
}

DESCRIPTIONS: dict[tuple[str, str], str] = {
    ("misc", "ANIMATED_BACKGROUND"): "Has no effect: current MustardOS versions ignore it.",
    ("misc", "RANDOM_BACKGROUND"): "Picks one of the numbered wallpapers (default.1.png, default.2.png…).",
    ("background", "BACKGROUND"): "Screen background colour (drawn under the wallpaper).",
    ("background", "BACKGROUND_GRADIENT_COLOR"): "Second colour of the background gradient.",
    ("background", "BACKGROUND_GRADIENT_START"): "Gradient start point (0-255).",
    ("background", "BACKGROUND_GRADIENT_STOP"): "Gradient end point (0-255).",
    ("background", "BACKGROUND_GRADIENT_BLUR"): "0 disabled, 1+ blur level.",
    ("animation", "ANIMATION_DELAY"): "Reserved: parsed but has no visible effect (minimum 10).",
    ("font", "FONT_LIST_SIZE"): "List font point size; 0 = device default (20, or 32/30/36 at 1024/1280/1920 wide).",
    ("font", "FONT_HEADER_SIZE"): "Header font point size; 0 = device default.",
    ("font", "FONT_FOOTER_SIZE"): "Footer font point size; 0 = device default.",
    ("font", "FONT_PANEL_SIZE"): "Grid panel font point size; 0 = device default.",
    ("font", "FONT_LIST_PAD_TOP"): "Pixels; moves list text down. Do not combine with FONT_LIST_PAD_BOTTOM.",
    ("font", "FONT_LIST_PAD_BOTTOM"): "Pixels; moves list text up. Do not combine with FONT_LIST_PAD_TOP.",
    ("font", "FONT_LIST_PAD_LEFT"): "Pixels left of list text (room for the glyph).",
    ("font", "FONT_LIST_PAD_RIGHT"): "Pixels right of list text.",
    ("status", "PADDING_LEFT"): "Pixels left of the status icon row.",
    ("status", "PADDING_RIGHT"): "Pixels right of the status icon row.",
    ("battery", "BATTERY_NORMAL"): "Battery icon recolour.",
    ("battery", "BATTERY_ACTIVE"): "Battery icon recolour while charging.",
    ("battery", "BATTERY_LOW"): "Battery icon recolour when low.",
    ("network", "NETWORK_NORMAL"): "Network icon recolour when disconnected.",
    ("network", "NETWORK_ACTIVE"): "Network icon recolour when connected.",
    ("bluetooth", "BLUETOOTH_NORMAL"): "Bluetooth icon recolour when disconnected.",
    ("bluetooth", "BLUETOOTH_ACTIVE"): "Bluetooth icon recolour when connected.",
    ("date", "DATETIME_TEXT"): "Clock text colour.",
    ("footer", "FOOTER_HEIGHT"): "Footer height in pixels.",
    ("footer", "FOOTER_TEXT"): "Footer text colour (navigation hints have their own colours).",
    ("header", "HEADER_HEIGHT"): "Header height in pixels.",
    ("header", "HEADER_TEXT"): "Screen title colour.",
    ("header", "PADDING_LEFT"): "Pixels left of the title.",
    ("header", "PADDING_RIGHT"): "Pixels right of the title.",
    ("help", "HELP_RADIUS"): "Help window corner radius (0 square, 10+ very round).",
    ("navigation", "SPACING"): "Pixels between footer hints.",
    ("grid", "LOCATION_X"): "Grid panel left edge in pixels (used when ALIGNMENT = 0).",
    ("grid", "LOCATION_Y"): "Grid panel top edge in pixels (used when ALIGNMENT = 0).",
    ("grid", "COLUMN_COUNT"): "Columns. Grid mode is enabled when COLUMN_COUNT and ROW_COUNT are both > 0. "
                              "One row (or one column) with an odd count > 2 becomes a carousel.",
    ("grid", "ROW_COUNT"): "Rows visible at once.",
    ("grid", "COLUMN_WIDTH"): "Width of each grid column in pixels.",
    ("grid", "ROW_HEIGHT"): "Height of each grid row in pixels.",
    ("grid", "COLUMN_PADDING"): "Pixels between columns.",
    ("grid", "ROW_PADDING"): "Pixels between rows.",
    ("grid", "CELL_WIDTH"): "Cell width in pixels.",
    ("grid", "CELL_HEIGHT"): "Cell height in pixels.",
    ("grid", "CELL_RADIUS"): "Cell corner radius.",
    ("grid", "CELL_BORDER_WIDTH"): "Cell border width in pixels.",
    ("grid", "CELL_IMAGE_PADDING_TOP"): "Image offset from the top of the cell (centres if text alpha is 0).",
    ("grid", "CELL_TEXT_PADDING_BOTTOM"): "Label distance from the bottom of the cell.",
    ("grid", "CELL_TEXT_PADDING_SIDE"): "Label side padding.",
    ("grid", "CURRENT_ITEM_LABEL_WIDTH"): "Selected-item label width; 0 = size to content.",
    ("grid", "CURRENT_ITEM_LABEL_HEIGHT"): "Selected-item label height; 0 = size to content.",
    ("list", "LIST_DEFAULT_RADIUS"): "Corner radius for list item backgrounds (default and focus).",
    ("list", "LIST_DEFAULT_BORDER_SIDE"): "Bitmask: 1 Bottom, 2 Top, 4 Left, 8 Right (add together).",
    ("list", "LIST_FOCUS_BORDER_SIDE"): "Bitmask: 1 Bottom, 2 Top, 4 Left, 8 Right (add together).",
    ("list", "LIST_DEFAULT_GLYPH_PAD_LEFT"): "Pixels from the left edge to the glyph centre.",
    ("image_list", "IMAGE_LIST_PAD_LEFT"): "Box-art left padding (pushes the art to the right side).",
    ("charging", "CHARGER_Y_POS"): "Offset from centre; negative up, positive down.",
    ("verbose", "VERBOSE_BOOT_Y_POS"): "Pixels from top.",
    ("bar", "BAR_Y_POS"): "Volume/brightness bar position, pixels from top.",
    ("counter", "COUNTER_TEXT_SEPARATOR"): "Text between current index and total (leading/trailing spaces kept).",
    ("counter", "COUNTER_TEXT_FADE_TIME"): "Idle fade time; 0 disables.",
    ("misc", "CONTENT_ITEM_COUNT"): "Number of list items shown; with CONTENT_HEIGHT this sets each item's height.",
    ("misc", "CONTENT_ITEM_HEIGHT"): "Fixed item height (overrides CONTENT_ITEM_COUNT).",
    ("misc", "CONTENT_PADDING_LEFT"): "Pixels from the screen's left edge to list items.",
    ("misc", "CONTENT_PADDING_TOP"): "Pixels added below header + 2px before the list starts.",
    ("misc", "CONTENT_HEIGHT"): "List panel height (default: screen height - header - footer - 4).",
    ("misc", "CONTENT_WIDTH"): "List item width in pixels (default: full screen width).",
    ("misc", "LABEL_WIDTH"): "Max width (percent) of the left-hand label in settings lists.",
    ("glyph", "LIST"): "List glyph size in pixels; 0 = 75% of the item height.",
    ("glyph", "FOOTER"): "Footer glyph size in pixels; 0 = auto.",
    ("glyph", "HEADER"): "Header glyph size in pixels; 0 = auto.",
    ("glyph", "GRID"): "Grid glyph size in pixels; 0 = auto.",
    ("sdl", "SOLID_R"): "Red channel for solid fills outside themed elements.",
}

# Keys read by the frontend outside the field table (see load_theme_from_scheme)
EXTRA_FIELDS = [
    {"section": "misc", "key": "CONTENT_WIDTH", "type": "int", "group": "misc", "default_expr": "device.width"},
]

# Keys found in community themes that the current frontend does not read
LEGACY_KEYS: dict[tuple[str, str], str] = {
    ("meta", "META_CUT"): "Used by older muOS releases; ignored by the current frontend.",
    ("counter", "COUNTER_ENABLED"): "Removed setting; the counter is controlled by the user's settings.",
    ("misc", "OVERLAY_IMAGE"): "Older spelling; the current frontend reads [misc] IMAGE_OVERLAY.",
    ("grid", "PANEL_WIDTH"): "Not read by the current frontend.",
}

GROUP_LABELS = {
    "background": "Background", "animation": "Animation", "font": "Fonts", "status": "Status",
    "battery": "Battery", "network": "Network", "bluetooth": "Bluetooth", "date": "Date & Time",
    "footer": "Footer", "header": "Header", "help": "Help", "dialogue": "Dialogs",
    "navigation": "Navigation", "grid": "Grids", "list": "Lists", "image_list": "Image Lists",
    "charging": "Charging", "verbose": "Verbose Boot", "keyboard": "Keyboard", "notification": "Notifications",
    "bar": "Volume / Brightness Bar", "roll": "Passcode Roll", "counter": "Counter", "glyph": "Glyph Sizes",
    "terminal": "Terminal", "sdl": "SDL (advanced)", "misc": "Misc / Content", "meta": "Meta",
}


@dataclass
class SchemeField:
    section: str
    key: str
    type: str                     # int | hex | uint | float | str
    group: str = ""
    default: str | None = None    # literal default as INI text
    default_expr: str | None = None
    min: int | None = None
    max: int | None = None
    enum: dict[int, str] = field(default_factory=dict)
    description: str = ""

    @property
    def ident(self) -> tuple[str, str]:
        return self.section, self.key

    @property
    def is_colour(self) -> bool:
        return self.type == "hex"

    @property
    def is_alpha(self) -> bool:
        return self.type == "int" and ("ALPHA" in self.key or self.key.endswith("_OPA"))

    def default_for(self, width: int, height: int, header_h: int = 42, footer_h: int = 42) -> str | None:
        if self.default is not None:
            return self.default
        expr = self.default_expr or ""
        if expr in _LV_CONSTANTS:
            return str(_LV_CONSTANTS[expr])
        if "device.width" == expr:
            return str(width)
        m = re.search(r"device->mux\.width \* \.(\d+)", expr)
        if m:
            return str(int(width * float("0." + m.group(1))))
        m = re.search(r"device->mux\.width - (\d+)", expr)
        if m:
            return str(width - int(m.group(1)))
        m = re.search(r"device->mux\.height - (\d+)", expr)
        if m and "header" not in expr:
            return str(height - int(m.group(1)))
        if "theme->footer.height * 2" in expr:
            return str(-(footer_h * 2))
        if "header.height" in expr and "footer.height" in expr:
            return str(height - header_h - footer_h - 4)
        return None


def describe(f: SchemeField) -> str:
    if f.description:
        return f.description
    k = f.key
    if f.is_colour:
        return "Colour as six hex digits (RRGGBB), without '#'."
    if k.endswith("_ALPHA") or k == "ALPHA":
        return "Transparency: 0 invisible, 255 fully solid."
    if "RADIUS" in k:
        return "Corner radius in pixels (0 = square)."
    if "PAD" in k or "OFFSET" in k or k.endswith(("_X", "_Y")):
        return "Pixels."
    if "WIDTH" in k or "HEIGHT" in k:
        return "Pixels."
    return ""


@lru_cache(maxsize=1)
def load_schema() -> "Schema":
    raw = json.loads((DATA_DIR / "scheme_fields.json").read_text(encoding="utf-8"))
    raw += EXTRA_FIELDS
    fields: list[SchemeField] = []
    for r in raw:
        f = SchemeField(section=r["section"], key=r["key"], type=r["type"], group=r.get("group", ""),
                        default=r.get("default"), default_expr=r.get("default_expr"),
                        min=r.get("min"), max=r.get("max"))
        f.enum = ENUMS.get(f.ident, {})
        f.description = DESCRIPTIONS.get(f.ident, "")
        f.description = describe(f)
        if f.is_alpha and f.min is None:
            f.min, f.max = 0, 255
        fields.append(f)
    return Schema(fields)


class Schema:
    def __init__(self, fields: list[SchemeField]):
        self.fields = fields
        self._by_ident = {f.ident: f for f in fields}

    def get(self, section: str, key: str) -> SchemeField | None:
        return self._by_ident.get((section, key))

    def sections(self) -> list[str]:
        out: list[str] = []
        for f in self.fields:
            if f.section not in out:
                out.append(f.section)
        return out

    def in_section(self, section: str) -> list[SchemeField]:
        return [f for f in self.fields if f.section == section]

    def is_known(self, section: str, key: str) -> bool:
        return (section, key) in self._by_ident


# ---------------------------------------------------------------- value parsing
_INT_RE = re.compile(r"^[ \t\n\v\f\r]*[+-]?\d+$")
_HEX_RE = re.compile(r"^[ \t\n\v\f\r]*[+]?(0[xX])?[0-9A-Fa-f]+$")
_FLOAT_RE = re.compile(r"^[ \t\n\v\f\r]*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def parse_device_value(f: SchemeField, raw: str | None) -> tuple[object | None, str | None]:
    """Convert a raw INI value exactly like frontend/common/config/ini.c.

    Returns (value, problem).  value is None when MustardOS would fall back to
    the default; problem explains why.
    """
    if raw is None:
        return None, None
    if f.type == "str":
        return raw, None
    if f.type in ("int", "uint"):
        if not _INT_RE.match(raw):
            if raw.strip() and _INT_RE.match(raw.rstrip()):
                return None, "trailing whitespace makes this number invalid on the device"
            return None, f"'{raw.strip()}' is not a whole number"
        v = int(raw.strip())
        if f.type == "uint" and (v < 0 or v > 65535):
            return None, "out of range for an unsigned 16-bit value"
        v = max(-32768, min(32767, v))
        if f.min is not None and v < f.min:
            return v, f"below the accepted minimum {f.min}"
        if f.max is not None and v > f.max:
            return v, f"above the accepted maximum {f.max}"
        return v, None
    if f.type == "hex":
        s = raw
        if not _HEX_RE.match(s):
            if s.strip().startswith("#"):
                return None, "colours must not start with '#'"
            if s.strip() and _HEX_RE.match(s.rstrip()):
                return None, "trailing whitespace makes this colour invalid on the device"
            return None, f"'{s.strip()}' is not a hexadecimal colour"
        v = int(s.strip(), 16)
        if v > 0xFFFFFFFF:
            return None, "colour value too large"
        return v, None
    if f.type == "float":
        if not _FLOAT_RE.match(raw):
            return None, f"'{raw.strip()}' is not a number"
        return float(raw.strip()), None
    return raw, None


def format_colour(value: int) -> str:
    return f"{value & 0xFFFFFF:06X}"
