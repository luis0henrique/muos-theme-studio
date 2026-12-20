"""MustardOS theme constants gathered from the docs and the frontend source."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# Valid resolution folder names (https://muos.dev/themes/structure).  The
# frontend's scale_theme() searches these in this order.
RESOLUTIONS: list[tuple[int, int]] = [
    (640, 480), (720, 480), (720, 576), (720, 720), (1024, 768), (1280, 720), (1920, 1080),
]
# Additional folder names present in the bundled MustardOS theme (newer builds)
EXTRA_RESOLUTIONS: list[tuple[int, int]] = [(320, 240), (1366, 768)]


def res_name(w: int, h: int) -> str:
    return f"{w}x{h}"


RESOLUTION_NAMES = [res_name(*r) for r in RESOLUTIONS]
ALL_RESOLUTION_NAMES = RESOLUTION_NAMES + [res_name(*r) for r in EXTRA_RESOLUTIONS]

ROOT_FILES = ["name.txt", "version.txt", "credits.txt", "active.txt", "assets.muxzip"]
THEME_FOLDERS = ["scheme", "font", "glyph", "image", "alternate", "sound"]
RESOLUTION_SUBFOLDERS = ["font", "glyph", "image", "scheme"]

# Glyph image formats in the order MustardOS prefers them (images doc)
GLYPH_FORMATS = ["svg", "png", "jpg", "jpeg", "webp", "qoi", "tga", "gif", "bmp", "pcx"]
WALL_FORMATS = ["png", "svg"]
# Catalogue artwork formats in lookup order (frontend common/base/image_ext.c image_exts[]; SVG first)
CATALOGUE_FORMATS = ["svg", "png", "apng", "jpg", "jpeg", "webp", "qoi", "tga", "gif", "bmp", "pcx"]
# Catalogues a theme may ship itself (catalogue.c is_supported_theme_catalogue): <catalogue>/<box|grid>/
THEME_CATALOGUES = ["Folder", "Application", "Collection"]
FONT_FORMATS = ["ttf", "otf", "ttc", "pcf", "bdf", "bin"]
SOUND_FORMATS = ["wav"]
VIDEO_FORMATS = ["mp4"]

# Facts regenerated from the MustardOS frontend by tools/sync_frontend.py (screens, sounds, menu styles,
# style-tweak keys, layout JSON keys).  Never edit frontend_facts.json by hand.
FRONTEND_FACTS: dict = json.loads((Path(__file__).with_name("data") / "frontend_facts.json")
                                  .read_text(encoding="utf-8"))

# Known interface sounds (common/platform/audio.c snd_names), alphabetical for display
SOUND_NAMES: list[str] = sorted(FRONTEND_FACTS["sounds"])

# Readable screen names.  The frontend's own title is used when it has one (language.c "<screen>.title");
# these cover the rest and keep the names the editor already showed.
SCREEN_TITLES: dict[str, str] = {
    "muxlaunch": "Main Menu", "muxplore": "Explore Content", "muxcollect": "Collections",
    "muxhistory": "History", "muxapp": "Applications", "muxinfo": "Information",
    "muxconfig": "Configuration", "muxcustom": "Customisation", "muxtheme": "Theme Picker",
    "muxpicker": "Customisation Picker", "muxthemedown": "Theme Downloader", "muxinstall": "Installer",
    "muxcharge": "Charging", "muxmessage": "Message", "muxarchive": "Archive Manager",
    "muxtask": "Task Toolkit", "muxtweakgen": "General Settings", "muxtweakadv": "Advanced Settings",
    "muxpower": "Power Settings", "muxstorage": "Storage", "muxnetwork": "Wi-Fi Network",
    "muxlanguage": "Language", "muxtimezone": "Timezone", "muxrtc": "Date and Time",
    "muxtester": "Input Tester", "muxassign": "Assign Core", "muxgov": "Governor", "muxoption": "Content Options",
    "muxsearch": "Search", "muxkiosk": "Kiosk", "muxhdmi": "HDMI", "muxconnect": "Connectivity",
    "muxactivity": "Activity", "muxbackup": "Backup", "muxshot": "Screenshots", "muxspace": "Storage Space",
    "muxwebserv": "Web Services", "muxnetprofile": "Network Profiles", "muxnetscan": "Network Scan",
    # screens added to the frontend after 0.11.0
    "muxadjust": "Adjust Theme", "muxadjustscreen": "Adjust Screen Preview", "muxappcon": "Application Option",
    "muxarc": "Archive Contents", "muxbtall": "Bluetooth Devices", "muxbtcon": "Bluetooth Scan",
    "muxbtdev": "Bluetooth Device", "muxcolfilter": "Colour Filter", "muxcolour": "Custom Colours",
    "muxcontrol": "Control Scheme", "muxdanger": "Danger Settings", "muxdetail": "Device Details",
    "muxdevice": "Device Settings", "muxdistemp": "Display Temperature", "muxlink": "Device Link",
    "muxlogo": "Boot Logo", "muxmenuadjust": "Main Menu Options", "muxnetadv": "Advanced Network",
    "muxnetproxy": "Network Proxy", "muxorder": "Sort Order", "muxoverlay": "Content Overlay",
    "muxpass": "Passcode", "muxpasscfg": "Passcode Settings", "muxportal": "Network Sign-in",
    "muxprofile": "Profiles", "muxraopt": "RetroArch Options", "muxremap": "Button Remap",
    "muxrgb": "LED Lighting", "muxrgbzone": "LED Zones", "muxsaver": "Screensaver Options",
    "muxshader": "Shader", "muxsort": "Sort", "muxsoundfont": "Soundfont", "muxsplash": "Splash Screen",
    "muxtag": "Content Tag", "muxtext": "Text Viewer", "muxthemefilter": "Theme Filter",
    "muxthird": "Third Party Libraries", "muxwebcode": "Web Dashboard Code",
    # screens the frontend no longer has (see LEGACY_MODULES)
    "muxcredits": "Credits", "muxfavourite": "Favourites", "muxretro": "Pickles", "muxstart": "Start-up",
    "muxsysinfo": "System Info",
}

# Screens that come first in pickers; every other screen follows alphabetically by title.
_PRIMARY_SCREENS = ["muxlaunch", "muxplore", "muxcollect", "muxhistory", "muxapp", "muxinfo", "muxconfig"]


def _screen_title(screen: str) -> str:
    return SCREEN_TITLES.get(screen) or FRONTEND_FACTS["screens"].get(screen) or screen


def _ordered_screens(ids) -> list[str]:
    first = [s for s in _PRIMARY_SCREENS if s in ids]
    rest = sorted((s for s in ids if s not in first), key=lambda s: _screen_title(s).lower())
    return first + rest


# Frontend modules (screens) in the current MustardOS frontend, plus "default" (scheme/default.ini).
MODULES: dict[str, str] = {s: _screen_title(s) for s in _ordered_screens(FRONTEND_FACTS["screens"])}
MODULES["default"] = "All screens (default)"

# Screens older MustardOS releases had.  Themes made for them may still ship files such as
# scheme/muxsysinfo.ini; the editor keeps, lists and validates those files but does not offer the screens.
LEGACY_MODULES: dict[str, str] = {s: SCREEN_TITLES[s] for s in
                                  ("muxcredits", "muxfavourite", "muxretro", "muxstart", "muxsysinfo")}
# Where an old screen's content lives now (None: gone without a replacement).
MODULE_ALIASES: dict[str, str | None] = {
    "muxsysinfo": "muxdetail", "muxfavourite": "muxcollect", "muxcredits": None, "muxretro": None,
    "muxstart": None,
}
# Every screen name a theme file may legitimately use.
KNOWN_MODULES: dict[str, str] = {**MODULES, **LEGACY_MODULES}


def module_title(screen: str) -> str:
    """Readable name of a screen, including retired ones (``"muxsysinfo"`` → ``"System Info (old)"``)."""
    if screen in MODULES:
        return MODULES[screen]
    if screen in LEGACY_MODULES:
        return f"{LEGACY_MODULES[screen]} (old)"
    return screen


def current_module(screen: str) -> str:
    """The screen to show for *screen*: retired screens map to their replacement where there is one."""
    if screen in LEGACY_MODULES:
        return MODULE_ALIASES.get(screen) or screen
    return screen


# Main-menu style keys for [misc] MENU_STYLE_NAME (common/ui/nav/menu_style.c), needs MustardOS 2612
MENU_STYLES: list[str] = list(FRONTEND_FACTS["menu_styles"])

ASSET_ROLES = {
    "wall": "Wallpaper",
    "static": "Static artwork",
    "grid": "Grid cell image",
    "glyph": "Glyph / icon",
    "font": "Font",
    "sound": "Sound",
    "video": "Video wallpaper",
    "bootlogo": "Boot logo",
    "preview": "Theme preview",
    "catalogue": "Catalogue artwork",
    "overlay": "Overlay",
    "pack": "In-game overlay",
    "music": "Background music",
    "cellart": "Menu card art",
    "mascot": "Mascot",
    "other": "Other",
}


@dataclass(frozen=True)
class DeviceProfile:
    key: str
    name: str
    width: int
    height: int
    notes: str = ""

    @property
    def resolution(self) -> str:
        return res_name(self.width, self.height)

    @property
    def aspect(self) -> str:
        from math import gcd
        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"


# Screen sizes taken from internal/device/*/config/screen
DEVICE_PROFILES: list[DeviceProfile] = [
    DeviceProfile("rgcubexx-h", "Anbernic RG CubeXX", 720, 720, "1:1 square display"),
    DeviceProfile("rg35xx-h", "Anbernic RG35XX-H / Plus / Pro / SP / 2024", 640, 480),
    DeviceProfile("rg40xx-h", "Anbernic RG40XX-H / V", 640, 480),
    DeviceProfile("rg34xx-h", "Anbernic RG34XX-H / SP, RG Slide", 720, 480),
    DeviceProfile("rg28xx-h", "Anbernic RG28XX", 640, 480, "Rotated panel"),
    DeviceProfile("rg-vita-pro", "Anbernic RG Vita Pro", 1920, 1080),
    DeviceProfile("tui-brick", "TrimUI Brick / Brick Pro", 1024, 768),
    DeviceProfile("tui-spoon", "TrimUI Smart Pro", 1280, 720),
    DeviceProfile("hdmi-720x576", "HDMI output 720x576", 720, 576),
    DeviceProfile("hdmi-1280x720", "HDMI output 1280x720", 1280, 720),
]


def profile_by_key(key: str) -> DeviceProfile:
    for p in DEVICE_PROFILES:
        if p.key == key:
            return p
    return DEVICE_PROFILES[0]
