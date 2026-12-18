"""Boot/power splash, LED colours, background music and in-game overlay packs (no Qt here).

Rules ported from MustardOS (checked 2026-12-18):

* splash: internal ``script/var/theme.sh``. The picture is drawn at its own size, centred over a plain or
  vertical-gradient background. ``<role>.json`` sits at the theme root; ``alternate/<alt>_<role>.json``
  replaces it while that alternative is active.
* LEDs: frontend ``module/murgb.c``. Only ``colour_l`` and ``colour_r`` are read. A theme with an active.txt
  uses ``alternate/rgb/<alternative>/`` and nothing else; a theme without one uses ``rgb/``. Brightness is the
  user's own setting; ``bright`` and ``mode`` are written only because the official theme ships them.
* music: frontend ``common/platform/audio.c``. Files directly inside ``music/``, played in random order.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

from .assets import MUSIC_FORMATS
from .json_document import JsonDocument

# ------------------------------------------------------------------- splash
SPLASH_ROLES = {"bootlogo": "Boot", "reboot": "Reboot", "shutdown": "Shutdown"}
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})")


@dataclass(frozen=True)
class Splash:
    background: str = "000000"
    gradient: str = ""             # "" = plain background
    tint: str = "FFFFFF"
    tint_alpha: int = 0            # 0-255


def _hex(value) -> str:
    m = _HEX.fullmatch(value) if isinstance(value, str) else None
    return m.group(1) if m else ""


def splash_json_path(role: str, alternative: str = "") -> str:
    return f"alternate/{alternative}_{role}.json" if alternative else f"{role}.json"


def parse_splash(data: bytes | None) -> Splash:
    """Values the device would use; anything invalid falls back to its default."""
    if not data:
        return Splash()
    try:
        d = JsonDocument.from_bytes(data).data()
    except (ValueError, UnicodeDecodeError):
        return Splash()
    bg = _hex(d.get("background_colour")) or "000000"
    grad = _hex(d.get("background_gradient_colour"))
    alpha = str(d.get("png_recolour_alpha", "") or "")
    return Splash(bg, "" if grad.lower() == bg.lower() else grad, _hex(d.get("png_recolour")) or "FFFFFF",
                  min(255, int(alpha)) if alpha.isascii() and alpha.isdigit() else 0)


def load_splash(resolver, role: str, alternative: str = "") -> Splash:
    """The alternative's own file, else the theme's, as on the device."""
    for rel in dict.fromkeys((splash_json_path(role, alternative), splash_json_path(role))):
        hit = resolver.view.find(rel)
        if hit:
            return parse_splash(resolver.view.read(hit))
    return Splash()


def splash_bytes(splash: Splash, existing: bytes | None = None) -> bytes:
    """The JSON file for these values, keeping the layout and other keys of an existing file."""
    try:
        doc = JsonDocument.from_bytes(existing) if existing else JsonDocument("{}\n")
    except (ValueError, UnicodeDecodeError):
        doc = JsonDocument("{}\n")
    old = doc.data()
    for key, value in (("background_colour", splash.background),
                       ("background_gradient_colour", splash.gradient or splash.background),
                       ("png_recolour", splash.tint), ("png_recolour_alpha", splash.tint_alpha)):
        same = _hex(old.get(key)).lower() == value.lower() if isinstance(value, str) else old.get(key) == value
        if not same:
            doc.set([key], value)
    return doc.to_bytes()


def splash_image(resolver, role: str) -> str | None:
    """The picture the device draws: resolution folder, then the theme root. Only the boot logo may be a BMP."""
    for dim in (resolver.dim_prefix, ""):
        names = [f"{dim}image/{role}.png", f"{dim}image/{role}.bmp"] if role == "bootlogo" else \
            [f"{dim}image/{resolver.language}/{role}.png", f"{dim}image/{role}.png"]
        for rel in names:
            hit = resolver.view.find(rel)
            if hit:
                return hit
    return None


def compose_splash(splash: Splash, size: tuple[int, int], picture: bytes | None, is_bmp: bool = False):
    """What the device shows, as a Pillow RGB image."""
    from PIL import Image
    w, h = size

    def rgb(text: str) -> tuple[int, int, int]:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    top, bottom = rgb(splash.background), rgb(splash.gradient or splash.background)
    out = Image.new("RGB", (w, h), top)
    if bottom != top:
        strip = Image.new("RGB", (1, h))
        strip.putdata([tuple(round(a + (b - a) * y / max(1, h - 1)) for a, b in zip(top, bottom))
                       for y in range(h)])
        out = strip.resize((w, h))
    if not picture:
        return out
    img = Image.open(io.BytesIO(picture))
    if is_bmp:                                     # copied to the boot partition as it is: no background or tint
        img = img.convert("RGB")
        out = Image.new("RGB", (w, h))
        out.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
        return out
    img = img.convert("RGBA")
    amount = splash.tint_alpha * 100 // 255        # theme.sh works in whole percent
    if amount > 0:
        alpha = img.getchannel("A")
        img = Image.blend(img.convert("RGB"), Image.new("RGB", img.size, rgb(splash.tint)), amount / 100)
        img.putalpha(alpha)
    out.paste(img, ((w - img.width) // 2, (h - img.height) // 2), img)
    return out


# --------------------------------------------------------------------- LEDs
def led_folder(project, alternative: str = "") -> str:
    return f"alternate/rgb/{alternative}" if alternative and project.exists("active.txt") else "rgb"


def load_leds(project, alternative: str = "") -> tuple[str, str]:
    """(left, right) colours; a missing right colour follows the left one, a missing left one is off."""
    folder = led_folder(project, alternative)

    def read(name: str) -> str:
        return _hex((project.get_text(f"{folder}/{name}") or "").strip())
    left = read("colour_l") or "000000"
    return left, read("colour_r") or left


def led_files(project, left: str, right: str, alternative: str = "") -> dict[str, bytes]:
    folder = led_folder(project, alternative)
    files = {f"{folder}/colour_l": left.upper().encode(), f"{folder}/colour_r": right.upper().encode()}
    for name, value in (("bright", b"76"), ("mode", b"1")):     # as in the official theme
        if not project.find_nocase(f"{folder}/{name}"):
            files[f"{folder}/{name}"] = value
    return files


# -------------------------------------------------------------------- music
def music_files(project) -> list[str]:
    """Tracks MustardOS plays: supported files directly inside music/."""
    return [f for f in project.list_files() if f.count("/") == 1 and f.startswith("music/")
            and not f.startswith("music/.") and f.rsplit(".", 1)[-1].lower() in MUSIC_FORMATS]


def free_name(project, rel: str, taken=()) -> str:
    """rel, or rel with a number added when a file of that name is already there."""
    stem, dot, ext = rel.rpartition(".")
    n, out = 2, rel
    while project.find_nocase(out) or out.lower() in {t.lower() for t in taken}:
        out, n = f"{stem} ({n}){dot}{ext}", n + 1
    return out


# ----------------------------------------------------------- overlay packs
PACK_KINDS = {"battery": "Battery", "bright": "Brightness", "volume": "Volume"}


def pack_slots(project, kind: str) -> list[tuple[str, str, str | None]]:
    """[(label, path, existing file or None)]: the ten steps, any extra steps, and the fallback picture."""
    prefix = f"overlay/{kind}/{kind}_"
    steps = set(range(10))
    for f in project.list_files():
        low = f.lower()
        if low.startswith(prefix) and low.endswith(".png") and low[len(prefix):-4].isdigit():
            steps.add(int(low[len(prefix):-4]))
    rows = [(str(n), f"{prefix}{n}.png") for n in sorted(steps)] + [("Default", f"overlay/{kind}/default.png")]
    return [(label, rel, project.find_nocase(rel)) for label, rel in rows]


# ---------------------------------------------------------------- languages
def theme_languages(project) -> list[str]:
    """Languages the theme has pictures or fonts for (English is always offered first)."""
    from .assets import classify
    return ["English"] + sorted({lang for f in project.list_files() if (lang := classify(f).language)} - {"English"})

