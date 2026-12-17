"""MustardOS theme constants gathered from the docs and the frontend source."""
from __future__ import annotations

from dataclasses import dataclass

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
FONT_FORMATS = ["ttf", "otf", "ttc", "pcf", "bdf", "bin"]
SOUND_FORMATS = ["wav"]
VIDEO_FORMATS = ["mp4"]

# Known interface sounds (bundled MustardOS theme)
SOUND_NAMES = ["back", "confirm", "error", "info_close", "info_open", "keypress", "muos", "navigate",
               "option", "reboot", "shutdown", "startup"]

# Frontend modules (screens).  Titles come from the English language file.
MODULES: dict[str, str] = {
    "muxlaunch": "Main Menu", "muxplore": "Explore Content", "muxcollect": "Collections",
    "muxhistory": "History", "muxapp": "Applications", "muxinfo": "Information",
    "muxconfig": "Configuration", "muxcustom": "Customisation", "muxtheme": "Theme Picker",
    "muxpicker": "Customisation Picker", "muxthemedown": "Theme Downloader", "muxinstall": "Installer",
    "muxcharge": "Charging", "muxmessage": "Message", "muxretro": "Pickles", "muxarchive": "Archive Manager",
    "muxtask": "Task Toolkit", "muxtweakgen": "General Settings", "muxtweakadv": "Advanced Settings",
    "muxpower": "Power Settings", "muxstorage": "Storage", "muxnetwork": "Wi-Fi Network",
    "muxlanguage": "Language", "muxtimezone": "Timezone", "muxrtc": "Date and Time", "muxsysinfo": "System Info",
    "muxtester": "Input Tester", "muxassign": "Assign Core", "muxgov": "Governor", "muxoption": "Content Options",
    "muxsearch": "Search", "muxkiosk": "Kiosk", "muxhdmi": "HDMI", "muxconnect": "Connectivity",
    "muxactivity": "Activity", "muxbackup": "Backup", "muxshot": "Screenshots", "muxspace": "Storage Space",
    "muxcredits": "Credits", "muxstart": "Start-up", "muxwebserv": "Web Services", "muxnetprofile": "Network Profiles",
    "muxnetscan": "Network Scan", "muxfavourite": "Favourites", "default": "All screens (default)",
}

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
