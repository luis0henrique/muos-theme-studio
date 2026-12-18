"""Feature catalogue: every MustardOS theme capability, and whether a theme uses it.

One declarative list (FEATURES) that every status display reads, so the Theme features panel, the
inspector and later the "Add" actions never duplicate detection logic.

Status language (agreed with the owner, 2026-12-17): three marks plus two labels.

* ``used``     ●  the theme sets it (in any file; a note says where or how much)
* ``unused``   ○  not set; MustardOS falls back to its default
* ``problem``  ⚠  files are present but invalid or incomplete

Labels, which are properties of the feature rather than states:

* ``min_version`` "2612": the device needs MustardOS 2612 or newer for it;
* ``editable`` False: "view only", the editor shows it but cannot change it yet.

File-based features look at every resolution folder; scheme-based ones (colours, grid, menu style) use
the resolver, i.e. the resolution and alternative being previewed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable

from . import menu_style
from .assets import MUSIC_FORMATS
from .constants import ALL_RESOLUTION_NAMES, SOUND_NAMES
from .versions import NEWEST

GROUPS = ["Appearance", "Layout", "Sound and music", "Boot and power", "Variants and extras"]
USED, UNUSED, PROBLEM = "used", "unused", "problem"
MARKS = {USED: "●", UNUSED: "○", PROBLEM: "⚠"}

GRID_SCREENS = ["muxlaunch", "muxapp", "muxplore", "muxcollect", "muxhistory", "muxinstall"]
MUSIC_EXT = tuple(f".{e}" for e in MUSIC_FORMATS)
IMAGE_EXT = (".png", ".svg", ".jpg", ".jpeg", ".webp", ".bmp")


@dataclass
class FeatureState:
    status: str = UNUSED
    note: str = ""                                  # short plain-language detail ("12 of 12", "2 missing")
    evidence: list[str] = field(default_factory=list)   # files or keys that show it

    @property
    def mark(self) -> str:
        return MARKS[self.status]


@dataclass
class Feature:
    id: str
    title: str
    group: str
    description: str
    detect: Callable[["Scan"], FeatureState]
    min_version: str = ""        # "2612" when older firmware ignores it
    editable: bool = True        # False: shown as "view only"

    @property
    def needs_newer(self) -> bool:
        return self.min_version == NEWEST


class Scan:
    """What detection needs, computed once: the file list (resolution prefix removed) and the resolver."""

    def __init__(self, project, resolver=None):
        self.project = project
        self.resolver = resolver
        self.files: list[str] = project.list_files()
        self.lower = [f.lower() for f in self.files]
        # (resolution folder or "", path inside it, original path)
        self.parts: list[tuple[str, str, str]] = []
        for f in self.files:
            head, _, rest = f.partition("/")
            if head in ALL_RESOLUTION_NAMES and rest:
                self.parts.append((head, rest.lower(), f))
            else:
                self.parts.append(("", f.lower(), f))

    def find(self, pred: Callable[[str], bool]) -> list[str]:
        """Original paths whose resolution-free lower-case path matches pred."""
        return [orig for _res, rel, orig in self.parts if pred(rel)]

    def text(self, rel: str) -> str:
        return self.project.get_text(rel) or ""

    def json(self, rel: str):
        """Parsed JSON, or raises ValueError (MustardOS ignores invalid files)."""
        return json.loads(self.text(rel).lstrip("﻿"))

    def value(self, module: str, section: str, key: str, fallback=None):
        return self.resolver.value(module, section, key, fallback) if self.resolver else fallback

    def effective(self, module: str):
        return self.resolver.effective(module) if self.resolver else {}


def _used(evidence: list[str], note: str = "") -> FeatureState:
    return FeatureState(USED, note, sorted(evidence))


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ----------------------------------------------------------------- detectors
def _wallpapers(s: Scan) -> FeatureState:
    hits = s.find(lambda r: (r.startswith("image/wall/") and r.endswith(IMAGE_EXT))
                  or re.fullmatch(r"image/background\.(png|svg|jpg|jpeg)", r) is not None)
    return _used(hits, _count(len(hits), "image")) if hits else FeatureState()


def _video_wallpaper(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.endswith(".mp4") and (r.startswith("image/wall/") or r == "image/background.mp4"))
    return _used(hits, _count(len(hits), "video") + " · preview shows a still frame") if hits else FeatureState()


def _random_wallpaper(s: Scan) -> FeatureState:
    if s.value("muxlaunch", "misc", "RANDOM_BACKGROUND", 0) == 1:
        return _used(["[misc] RANDOM_BACKGROUND = 1"], "a random wallpaper per session")
    return FeatureState()


def _colours(s: Scan) -> FeatureState:
    if s.resolver is None:
        return FeatureState()
    layers = [l for l in s.resolver.layers("muxlaunch") if l.values]
    if not layers:
        return FeatureState()
    eff = s.effective("muxlaunch")
    problems = [p for e in eff.values() for p in e.problems]
    kinds = sorted({"theme.json" if l.path.split("#")[0].lower().endswith(".json") else "INI files" for l in layers})
    count = sum(1 for e in eff.values() if not e.is_default)
    if problems:
        return FeatureState(PROBLEM, _count(len(problems), "invalid value"), problems)
    return _used([l.path for l in layers], f"{count} values · {' and '.join(kinds)}")


def _fonts(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("font/") and r.endswith((".ttf", ".otf", ".ttc", ".pcf", ".bdf", ".bin")))
    if not hits:
        return FeatureState()
    kinds = sorted({h.rsplit(".", 1)[-1].upper() for h in hits})
    return _used(hits, f"{_count(len(hits), 'file')} · {', '.join(kinds)}")


def _glyphs(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("glyph/") and r.count("/") >= 2)
    screens = {h.split("/")[-2] for h in hits}
    return _used(hits, _count(len(screens), "screen")) if hits else FeatureState()


def _focus_images(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("image/") and r.rsplit("/", 1)[-1].rsplit(".", 1)[0].endswith("_focused"))
    return _used(hits, _count(len(hits), "image")) if hits else FeatureState()


def _overlay_image(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"image/overlay(\.png|\.svg|/.+\.(png|svg))", r) is not None)
    if not hits:
        return FeatureState()
    note = _count(len(hits), "image")
    if s.resolver is not None and not s.value("muxlaunch", "misc", "IMAGE_OVERLAY", 0):
        note += " · turned off ([misc] IMAGE_OVERLAY = 0)"
    return _used(hits, note)


def _language_images(s: Scan) -> FeatureState:
    hits, langs = [], set()
    for res, _rel, orig in s.parts:
        segs = (orig[len(res) + 1:] if res else orig).split("/")
        # image/<Language>/<type>/...: types are lower case, language folders are names like "English"
        if len(segs) >= 4 and segs[0].lower() == "image" and segs[1][:1].isupper():
            hits.append(orig)
            langs.add(segs[1])
    return _used(hits, ", ".join(sorted(langs))) if hits else FeatureState()


def _catalogue(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("catalogue/") or r == "assets.muxzip")
    return _used(hits, _count(len(hits), "file")) if hits else FeatureState()


def _cell_art(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("image/menu/") and r.count("/") == 3 and r.endswith(".png")
                  and not r.endswith("/mascot.png"))
    return _used(hits, _count(len(hits), "image")) if hits else FeatureState()


def _mascot(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("image/menu/")
                  and re.search(r"/(mascot|walk_left|walk_right)[./]", r) is not None)
    return _used(hits, _count(len(hits), "frame")) if hits else FeatureState()


def _layout_mode(s: Scan, screen: str) -> str:
    cols = s.value(screen, "grid", "COLUMN_COUNT", 0) or 0
    rows = s.value(screen, "grid", "ROW_COUNT", 0) or 0
    if cols <= 0 or rows <= 0:
        return "list"
    n = max(cols, rows)
    return "carousel" if (rows == 1 or cols == 1) and n > 2 and n % 2 == 1 else "grid"


def _grids(s: Scan, mode: str) -> FeatureState:
    if s.resolver is None:
        return FeatureState()
    from .constants import module_title
    screens = [m for m in GRID_SCREENS if _layout_mode(s, m) == mode]
    if not screens:
        return FeatureState()
    return _used([f"{m}: [grid] COLUMN_COUNT × ROW_COUNT" for m in screens],
                 ", ".join(module_title(m) for m in screens))


def _layout_files(s: Scan) -> tuple[list[str], list[str]]:
    """(valid, invalid) free-layout sources: layout/<screen>.json files and theme.json "layout" sections."""
    valid, invalid = [], []
    for f in s.find(lambda r: re.fullmatch(r"(alternate/[^/]+/(\d+x\d+/)?)?layout/[^/]+\.json", r) is not None):
        try:
            data = s.json(f)
            (valid if isinstance(data, dict) else invalid).append(f)
        except ValueError:
            invalid.append(f)
    for f in s.find(lambda r: r == "theme.json"):
        try:
            mods = s.json(f).get("modules")
        except (ValueError, AttributeError):
            continue
        if isinstance(mods, dict):
            valid += [f"{f}#modules/{m}/layout" for m, v in mods.items() if isinstance(v, dict)
                      and isinstance(v.get("layout"), dict)]
    return valid, invalid


def _free_layout(s: Scan) -> FeatureState:
    valid, invalid = _layout_files(s)
    if invalid:
        return FeatureState(PROBLEM, f"{_count(len(invalid), 'file')} not valid JSON (ignored by MustardOS)",
                            invalid)
    return _used(valid, _count(len(valid), "screen")) if valid else FeatureState()


def _highlight_zoom(s: Scan) -> FeatureState:
    hits = []
    for f in _layout_files(s)[0]:
        rel = f.split("#")[0]
        try:
            data = s.json(rel)
        except ValueError:
            continue
        if "#modules/" in f:
            data = data["modules"][f.split("#modules/")[1].split("/")[0]]["layout"]
        zoom = data.get("focus_zoom") if isinstance(data, dict) else None
        if isinstance(zoom, (int, float)) and zoom > 0 and zoom != 100:
            hits.append(f"{f}: focus_zoom = {zoom}")
    return _used(hits, _count(len(hits), "screen")) if hits else FeatureState()


def _menu_style(s: Scan) -> FeatureState:
    name = s.value("muxlaunch", "misc", "MENU_STYLE_NAME", "") or ""
    if not isinstance(name, str) or name.strip().lower() in ("", "theme"):
        return FeatureState()
    evidence = [f"[misc] MENU_STYLE_NAME = {name.strip()}"]
    key = menu_style.canonical(name)
    return _used(evidence, menu_style.TITLES[key]) if key else \
        FeatureState(PROBLEM, f"MustardOS has no style named {name.strip()}", evidence)


def _style_tweaks(s: Scan) -> FeatureState:
    hits = []
    for f in s.find(lambda r: r.endswith("theme.json")):
        try:
            mods = s.json(f).get("modules")
        except (ValueError, AttributeError):
            continue
        if isinstance(mods, dict):
            hits += [f"{f}: {m}.styles" for m, v in mods.items() if isinstance(v, dict) and v.get("styles")]
    return _used(hits) if hits else FeatureState()


def _sounds(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("sound/"))
    if not hits:
        return FeatureState()
    known = {h.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() for h in hits if h.lower().endswith(".wav")}
    found = known & set(SOUND_NAMES)
    if not found:
        return FeatureState(PROBLEM, "no file MustardOS plays (sound/<name>.wav)", hits)
    return _used(hits, f"{len(found)} of {len(SOUND_NAMES)}")


def _music(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("music/") and r.count("/") == 1 and r.endswith(MUSIC_EXT))
    return _used(hits, _count(len(hits), "track")) if hits else FeatureState()


def _boot_logo(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"image/bootlogo\.(png|bmp)", r) is not None)
    return _used(hits) if hits else FeatureState()


def _power_images(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"image/(reboot|shutdown)\.(png|bmp)", r) is not None)
    roles = sorted({h.rsplit("/", 1)[-1].split(".")[0] for h in hits})
    return _used(hits, " and ".join(roles)) if hits else FeatureState()


def _splash_colours(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"(bootlogo|reboot|shutdown)\.json|alternate/[^/]+_(bootlogo|reboot|shutdown)"
                                         r"\.json", r) is not None)
    bad = []
    for f in hits:
        try:
            s.json(f)
        except ValueError:
            bad.append(f)
    if bad:
        return FeatureState(PROBLEM, f"{_count(len(bad), 'file')} not valid JSON", bad)
    return _used(hits, _count(len(hits), "file")) if hits else FeatureState()


def _alternatives(s: Scan) -> FeatureState:
    names = set()
    for _res, rel, orig in s.parts:
        parts = orig.split("/")
        if len(parts) == 2 and parts[0].lower() == "alternate":
            stem, _, ext = parts[1].rpartition(".")
            if ext.lower() in ("ini", "muxalt") or (ext.lower() == "json" and not re.search(
                    r"_(bootlogo|reboot|shutdown)$", stem, re.I)):
                names.add(stem)
        elif len(parts) > 2 and parts[0].lower() == "alternate" and parts[1].lower() != "rgb":
            names.add(parts[1])
    if not names:
        return FeatureState()
    active = (s.project.get_text("active.txt") or "").splitlines()
    active = active[0].strip() if active else ""
    if active and active not in names:
        return FeatureState(PROBLEM, f"active.txt names '{active}', which does not exist", ["active.txt"])
    return _used(sorted(f"alternate/{n}" for n in names), _count(len(names), "alternative"))


def _resolutions(s: Scan) -> FeatureState:
    res = sorted({r for r, _rel, _o in s.parts if r}, key=lambda n: [int(x) for x in n.split("x")])
    return _used(res, ", ".join(res)) if res else FeatureState()


def _overlay_packs(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"overlay/(battery|bright|volume)/.+\.png", r) is not None)
    kinds = sorted({h.split("/")[-2] for h in hits})
    return _used(hits, ", ".join(kinds)) if hits else FeatureState()


def _leds(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith("rgb/") or r.startswith("alternate/rgb/"))
    return _used(hits) if hits else FeatureState()


def _preview_images(s: Scan) -> FeatureState:
    hits = s.find(lambda r: re.fullmatch(r"preview(\.\d+)?\.png", r) is not None)
    return _used(hits, _count(len(hits), "image")) if hits else FeatureState()


def _theme_lab(s: Scan) -> FeatureState:
    hits = s.find(lambda r: r.startswith(".lab/"))
    return _used(hits, "kept as is") if hits else FeatureState()


# ------------------------------------------------------------------ catalogue
FEATURES: list[Feature] = [
    Feature("wallpapers", "Wallpapers", "Appearance", "Background pictures (image/wall/), per screen or shared.",
            _wallpapers),
    Feature("colours", "Colours and sizes", "Appearance",
            "Colours, sizes and positions of every element (scheme INI files or theme.json).", _colours),
    Feature("fonts", "Fonts", "Appearance", "Font files (font/), for the whole theme or per screen.", _fonts),
    Feature("glyphs", "Icons", "Appearance", "Small icons beside menu items and in the header (glyph/).", _glyphs),
    Feature("focus_images", "Highlighted images", "Appearance",
            "Alternative grid pictures shown while an item is highlighted (<name>_focused.png).", _focus_images),
    Feature("overlay_image", "Screen overlay", "Appearance",
            "A picture drawn over the whole screen (image/overlay.png), turned on by [misc] IMAGE_OVERLAY.",
            _overlay_image),
    Feature("video_wallpaper", "Video wallpapers", "Appearance",
            "MP4 backgrounds, shown when the user enables video wallpapers (image/wall/<screen>.mp4).",
            _video_wallpaper),
    Feature("random_wallpaper", "Random wallpaper", "Appearance",
            "Picks a random matching wallpaper each session ([misc] RANDOM_BACKGROUND).", _random_wallpaper),
    Feature("language_images", "Language-specific images", "Appearance",
            "Pictures per language (image/<Language>/...).", _language_images),
    Feature("catalogue", "Content artwork", "Appearance",
            "Artwork for systems and folders (catalogue/ or assets.muxzip).", _catalogue),
    Feature("grid", "Grid layout", "Layout", "Items arranged in columns and rows ([grid] COLUMN_COUNT × ROW_COUNT).",
            lambda s: _grids(s, "grid")),
    Feature("carousel", "Carousel layout", "Layout", "One row or column that scrolls around the highlighted item.",
            lambda s: _grids(s, "carousel")),
    Feature("free_layout", "Free layout", "Layout",
            "Each item placed and sized individually (layout/<screen>.json).", _free_layout,
            min_version=NEWEST),
    Feature("highlight_zoom", "Highlight zoom", "Layout", "The highlighted item grows (focus_zoom in a free layout).",
            _highlight_zoom, min_version=NEWEST),
    Feature("menu_style", "Menu style", "Layout",
            "A built-in main-menu style such as dock or coverflow ([misc] MENU_STYLE_NAME).", _menu_style,
            min_version=NEWEST),
    Feature("style_tweaks", "Menu style tweaks", "Layout",
            "Theme adjustments for the built-in menu styles (\"styles\" in theme.json).", _style_tweaks,
            min_version=NEWEST),
    Feature("cell_art", "Menu card art", "Layout", "Pictures drawn inside main-menu cells (image/menu/).",
            _cell_art, min_version=NEWEST, editable=False),
    Feature("mascot", "Mascot", "Layout", "An animated character that follows the highlighted item.", _mascot,
            min_version=NEWEST, editable=False),
    Feature("sounds", "Interface sounds", "Sound and music", "Clicks and chimes for navigation (sound/<name>.wav).",
            _sounds),
    Feature("music", "Background music", "Sound and music",
            "Music played when the user picks theme music (music/).", _music),
    Feature("boot_logo", "Boot logo", "Boot and power", "The picture shown while the device starts.", _boot_logo),
    Feature("power_images", "Reboot and shutdown images", "Boot and power",
            "Pictures shown while the device restarts or turns off.", _power_images),
    Feature("splash_colours", "Splash colours", "Boot and power",
            "Background colours behind the boot, reboot and shutdown pictures (bootlogo.json...).", _splash_colours),
    Feature("alternatives", "Alternatives", "Variants and extras",
            "Colour variants the user can switch between on the device (alternate/).", _alternatives),
    Feature("resolutions", "Resolutions", "Variants and extras",
            "Versions of the theme laid out for each screen size.", _resolutions),
    Feature("preview_images", "Theme picker previews", "Variants and extras",
            "Screenshots shown in the device's theme picker (preview.png).", _preview_images),
    Feature("overlay_packs", "In-game overlays", "Variants and extras",
            "Battery, brightness and volume indicators shown over games (overlay/).", _overlay_packs),
    Feature("leds", "LED colours", "Variants and extras", "Colours for devices with RGB lights (rgb/).", _leds),
    Feature("theme_lab", "Theme Lab settings", "Variants and extras",
            "Settings saved by the device's own Theme Lab (.lab/); kept unchanged.", _theme_lab, editable=False),
]
BY_ID = {f.id: f for f in FEATURES}


def detect_all(project, resolver=None) -> list[tuple[Feature, FeatureState]]:
    scan = Scan(project, resolver)
    out = []
    for f in FEATURES:
        try:
            state = f.detect(scan)
        except Exception as exc:  # noqa: BLE001 - one bad file must not hide the whole list
            state = FeatureState(PROBLEM, f"could not be checked: {exc}")
        out.append((f, state))
    return out


def summary(states: list[tuple[Feature, FeatureState]]) -> str:
    used = sum(1 for _f, st in states if st.status != UNUSED)
    return f"{used} of {len(states)} used"
