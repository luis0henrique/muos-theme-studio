"""Asset roles, MustardOS naming conventions, classification and conversion."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

from .constants import ALL_RESOLUTION_NAMES, CATALOGUE_FORMATS, GLYPH_FORMATS, KNOWN_MODULES, module_title

IMAGE_EXTS = {"png", "apng", "jpg", "jpeg", "bmp", "gif", "webp", "svg", "tga", "qoi", "pcx", "tif", "tiff", "ico"}

MUSIC_FORMATS = ["ogg", "mp3", "flac", "opus", "wav"]

# formats MustardOS accepts per role (images doc + frontend lookups)
ROLE_FORMATS = {
    "wall": ["png", "svg"],
    "static": ["png"],
    "grid": ["png", "svg"],
    "glyph": GLYPH_FORMATS,
    "catalogue": CATALOGUE_FORMATS,
    "bootlogo": ["bmp"],
    "preview": ["png"],
    "overlay": ["png", "svg"],
    "video": ["mp4"],
    "font": ["ttf", "otf", "ttc", "pcf", "bdf", "bin"],
    "sound": ["wav"],
    "music": MUSIC_FORMATS,
    "pack": ["png"],            # in-game overlays: overlay/<battery|bright|volume>/
    "cellart": ["png"],
    "mascot": ["png"],
    "screen": ["png"],          # reboot.png / shutdown.png / kiosk.png / screensaver.png
}


@dataclass
class AssetInfo:
    path: str
    role: str
    resolution: str = ""
    module: str = ""
    element: str = ""
    focused: bool = False
    language: str = ""
    area: str = ""             # header/footer/panel for fonts

    def describe(self) -> str:
        res = f" at {self.resolution}" if self.resolution else " (all resolutions)"
        screen = module_title(self.module) if self.module else ""
        if self.role == "wall":
            if self.module in ("", "default"):
                return f"Default wallpaper{res}"
            return f"Wallpaper for {screen}" + (f" (item '{self.element}')" if self.element else "") + res
        if self.role == "static":
            return f"Static artwork for {screen}, item '{self.element}'{res}"
        if self.role == "grid":
            return f"Grid image for {screen}, item '{self.element}'{' (focused)' if self.focused else ''}{res}"
        if self.role == "glyph":
            return f"Glyph '{self.element}' in {self.module or 'unknown'}{res}"
        if self.role == "font":
            what = f"{self.area} font" if self.area else "main font"
            return f"{what.capitalize()} for {screen or 'all screens'}{res}"
        if self.role == "sound":
            return f"Interface sound '{self.element}'"
        if self.role == "bootlogo":
            return f"Boot logo{res}"
        if self.role == "preview":
            return f"Theme picker preview{res}"
        if self.role == "video":
            return f"Video wallpaper for {screen or 'all screens'}{res}"
        if self.role == "catalogue":
            return f"Catalogue artwork ({self.module}) '{self.element}'"
        if self.role == "screen":
            return f"Full-screen image '{self.element}'{res}"
        if self.role == "music":
            return "Background music"
        if self.role == "pack":
            return f"In-game {self.module} overlay, " + ("fallback" if self.element == "default"
                                                        else f"step {self.element}")
        if self.role == "cellart":
            return f"Card art for {screen}, item '{self.element}'{' (focused)' if self.focused else ''}{res}"
        if self.role == "mascot":
            return f"Mascot for {screen}, frame '{self.element}'{res}"
        if self.role == "splash":
            return f"{self.element.capitalize()} screen colours" + (f" for '{self.module}'" if self.module else "")
        if self.role == "led":
            return f"LED setting '{self.element}'" + (f" for '{self.module}'" if self.module else "")
        if self.role == "lab":
            return "Theme Lab setting, saved by the device (kept unchanged)"
        return "Theme file"


_SPLASH = re.compile(r"(?:alternate/([^/]+)_)?(bootlogo|reboot|shutdown)\.json", re.I)


def classify(rel: str) -> AssetInfo:
    parts = rel.split("/")
    res = ""
    if parts[0] in ALL_RESOLUTION_NAMES:
        res, parts = parts[0], parts[1:]
    name = parts[-1]
    stem, _, ext = name.rpartition(".")
    ext = ext.lower()
    info = AssetInfo(rel, "other", res)
    if not parts:
        return info
    head = parts[0].lower()
    if head == "image":
        if len(parts) >= 3 and parts[1].lower() not in ("wall", "static", "grid", "overlay", "menu"):
            info.language, parts = parts[1], [parts[0]] + parts[2:]      # image/<Language>/...
        if len(parts) >= 3 and parts[1] == "wall":
            if ext == "mp4":
                info.role, info.module = "video", stem
            elif len(parts) == 3:
                info.role, info.module = "wall", stem
            else:
                info.role, info.module, info.element = "wall", parts[2], stem
        elif len(parts) >= 4 and parts[1] in ("static", "grid"):
            info.role, info.module = parts[1], parts[2]
            info.element = stem[:-8] if stem.endswith("_focused") else stem
            info.focused = stem.endswith("_focused")
        elif len(parts) >= 4 and parts[1] == "menu":
            info.module = parts[2]
            if stem == "mascot" or parts[3] in ("mascot", "walk_left", "walk_right"):
                info.role, info.element = "mascot", "/".join(parts[3:])[:-len(ext) - 1]
            else:
                info.role, info.focused = "cellart", stem.endswith("_focused")
                info.element = stem[:-8] if info.focused else stem
        elif name.lower() == "bootlogo.bmp" or stem.lower() == "bootlogo":
            info.role = "bootlogo"
        elif name.lower() == "background.mp4":
            info.role = "video"
        elif len(parts) == 2 and stem.lower() in ("reboot", "shutdown", "kiosk", "screensaver", "none_box", "charge",
                                                   "none_preview", "overlay"):
            info.role, info.element = ("overlay" if stem.lower() == "overlay" else "screen"), stem
        elif len(parts) >= 3 and parts[1] == "overlay":
            info.role, info.module = "overlay", stem
    elif head == "glyph" and len(parts) >= 3:
        info.role, info.module, info.element = "glyph", parts[1], stem
    elif head == "font":
        info.role = "font"
        rest = parts[1:-1]
        if rest and rest[0] in ("header", "footer", "panel"):
            info.area = rest[0]
        elif rest:
            info.language = rest[0]
            if len(rest) > 1 and rest[1] in ("header", "footer", "panel"):
                info.area = rest[1]
        info.module = "" if stem == "default" else stem
    elif head == "sound":
        info.role, info.element = "sound", stem
    elif head == "music":
        info.role, info.element = "music", stem
    elif head == ".lab":
        info.role, info.element = "lab", name
    elif head == "overlay" and len(parts) == 3 and parts[1].lower() in ("battery", "bright", "volume"):
        info.role, info.module, info.element = "pack", parts[1].lower(), stem.rpartition("_")[2]
    elif head == "rgb" and len(parts) == 2:
        info.role, info.element = "led", name
    elif head == "alternate" and len(parts) == 4 and parts[1].lower() == "rgb":
        info.role, info.module, info.element = "led", parts[2], name
    elif ext == "json" and (m := _SPLASH.fullmatch("/".join(parts))):
        info.role, info.module, info.element = "splash", m.group(1) or "", m.group(2).lower()
    elif name.lower() == "preview.png" or (name.lower().startswith("preview.") and ext == "png"):
        info.role = "preview"
    elif head == "catalogue" and len(parts) >= 3:
        info.role, info.module = "catalogue", parts[1]
        info.element = stem[:-8] if stem.endswith("_focused") else stem
        info.focused = stem.endswith("_focused")
    return info


def suggest_path(role: str, module: str = "", element: str = "", resolution: str = "", ext: str = "png",
                 focused: bool = False, area: str = "", catalogue: str = "Folder") -> str:
    """Build the conventional path for a new asset."""
    pre = f"{resolution}/" if resolution else ""
    suffix = "_focused" if focused else ""
    module = module or "default"
    if role == "wall":
        if element and element != "default" and module == "muxlaunch":
            return f"{pre}image/wall/muxlaunch/{element}.{ext}"
        return f"{pre}image/wall/{module}.{ext}"
    if role == "video":
        return f"{pre}image/wall/{module}.mp4" if module != "default" else f"{pre}image/background.mp4"
    if role == "static":
        return f"{pre}image/static/{module}/{element or 'default'}.{ext}"
    if role == "grid":
        return f"{pre}image/grid/{module}/{element or 'default'}{suffix}.{ext}"
    if role == "glyph":
        return f"{pre}glyph/{module}/{element or 'default'}.{ext}"
    if role == "font":
        return f"{pre}font/{area + '/' if area else ''}{module if module != 'default' else 'default'}.{ext}"
    if role == "sound":
        return f"sound/{element or 'navigate'}.wav"
    if role == "bootlogo":
        return f"{pre}image/bootlogo.bmp"
    if role == "preview":
        return f"{resolution or '640x480'}/preview.png"
    if role == "overlay":
        return f"{pre}image/overlay.{ext}" if module == "default" else f"{pre}image/overlay/{module}.{ext}"
    if role == "catalogue":
        res = f"{resolution}/" if resolution else ""
        return f"catalogue/{catalogue}/grid/{res}{element or 'default'}{suffix}.{ext}"
    if role == "screen":
        return f"{pre}image/{element or 'reboot'}.png"
    if role == "music":
        return f"music/{element or 'track'}.{ext}"
    if role == "pack":
        kind = module if module in ("battery", "bright", "volume") else "battery"
        return f"overlay/{kind}/{kind + '_' + element if element.isdigit() else 'default'}.png"
    if role == "cellart":
        return f"{pre}image/menu/{module if module != 'default' else 'muxlaunch'}/{element or 'explore'}{suffix}.png"
    if role == "mascot":
        return f"{pre}image/menu/{module if module != 'default' else 'muxlaunch'}/{element or 'mascot'}.png"
    return f"{pre}{element}.{ext}"


def needs_conversion(role: str, ext: str) -> bool:
    allowed = ROLE_FORMATS.get(role)
    return bool(allowed) and ext.lower() not in allowed


INTERPOLATIONS = {"nearest": "Nearest (pixel art)", "bilinear": "Bilinear", "bicubic": "Bicubic"}
# Resize policies.  None of them distorts an image: the aspect ratio is always kept.
#   scale   - uniform scale so the image fits inside the box (output may be smaller than the box)
#   fit     - uniform scale to fit, centred on a transparent canvas of exactly the box size
#   fill    - uniform scale to cover the box, edges outside it are cropped (destructive; opt-in only)
FIT_POLICIES = {"scale": "Scale to fit (no padding)", "fit": "Fit on canvas (letterbox, no crop)",
                "fill": "Fill (crops the edges)"}
_LEGACY_FIT = {"contain": "scale", "cover": "fill", "stretch": "scale"}


def _resample(name: str):
    from PIL import Image
    return {"nearest": Image.NEAREST, "bilinear": Image.BILINEAR, "bicubic": Image.BICUBIC,
            "lanczos": Image.LANCZOS}.get(name, Image.BICUBIC)


def fit_size(src: tuple[int, int], box: tuple[int, int], policy: str = "scale") -> tuple[int, int]:
    """Size of src after a uniform scale into box (never distorted)."""
    sw, sh = src
    tw, th = box
    scale = max(tw / sw, th / sh) if policy == "fill" else min(tw / sw, th / sh)
    return max(1, round(sw * scale)), max(1, round(sh * scale))


def resize_image(img, box: tuple[int, int], policy: str = "scale", interpolation: str = "bicubic"):
    """Resize a Pillow image without ever changing its aspect ratio."""
    from PIL import Image
    policy = _LEGACY_FIT.get(policy, policy)
    nw, nh = fit_size(img.size, box, policy)
    img = img.convert("RGBA").resize((nw, nh), _resample(interpolation))
    tw, th = box
    if policy == "fill":
        left, top = (nw - tw) // 2, (nh - th) // 2
        img = img.crop((left, top, left + tw, top + th))
    elif policy == "fit":
        img = resize_canvas(img, (tw, th))
    return img


ANCHORS = {"top-left": "Top Left", "top": "Top", "top-right": "Top Right",
           "left": "Left", "center": "Center", "right": "Right",
           "bottom-left": "Bottom Left", "bottom": "Bottom", "bottom-right": "Bottom Right"}


def resize_canvas(img, size: tuple[int, int], anchor: str = "center", offset: tuple[int, int] = (0, 0)):
    """Pad (transparent) or crop an RGBA image to size without touching its pixels.

    The anchor is the side or corner that keeps its place; offset moves the image right and down from there.
    """
    from PIL import Image
    (w, h), (iw, ih) = size, img.size
    x = 0 if "left" in anchor else w - iw if "right" in anchor else (w - iw) // 2
    y = 0 if "top" in anchor else h - ih if "bottom" in anchor else (h - ih) // 2
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img, (x + offset[0], y + offset[1]))      # no mask: a mask would thin semi-transparent edges
    return out


def convert_image(data: bytes, target_ext: str, size: tuple[int, int] | None = None, keep_aspect: bool = True,
                  fit: str = "scale", interpolation: str = "bicubic") -> bytes:
    """Convert and optionally resize an image with Pillow. SVG input is rasterised by Qt by the caller.

    The aspect ratio is always preserved (``keep_aspect`` is accepted for
    compatibility only): non-uniform stretching is never applied.
    """
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    if size:
        img = resize_image(img, size, fit, interpolation)
    buf = io.BytesIO()
    t = target_ext.lower()
    if t == "bmp":
        img.convert("RGB").save(buf, "BMP")           # 24-bit, as required for boot logos
    elif t in ("jpg", "jpeg"):
        img.convert("RGB").save(buf, "JPEG", quality=92)
    elif t == "webp":
        img.save(buf, "WEBP")
    else:
        if img.mode not in ("RGBA", "RGB", "L", "LA", "P"):
            img = img.convert("RGBA")
        img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def image_meta(data: bytes, name: str) -> dict:
    meta = {"bytes": len(data), "format": name.rsplit(".", 1)[-1].upper() if "." in name else "?"}
    if name.lower().endswith(".svg"):
        meta["kind"] = "vector"
        return meta
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        meta.update(width=img.width, height=img.height, mode=img.mode,
                    alpha=img.mode in ("RGBA", "LA") or "transparency" in img.info,
                    real_format=img.format)
    except Exception:
        pass
    return meta


# Raster formats Image Tools can write back.  BMP and JPEG hold no transparency: it becomes black.
EDITABLE_FORMATS = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "bmp": "BMP", "gif": "GIF", "webp": "WEBP"}
OPAQUE_FORMATS = {"jpg", "jpeg", "bmp"}


def edit_image(img, op: str, **kw):
    """One Image Tools operation on an RGBA Pillow image; returns a new image."""
    from PIL import Image, ImageOps
    if op == "flip_h":
        return ImageOps.mirror(img)
    if op == "flip_v":
        return ImageOps.flip(img)
    if op == "rotate":
        return img.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[kw["angle"]])
    if op == "scale":
        return img.resize((kw["width"], kw["height"]), _resample(kw.get("interpolation", "bicubic")))
    if op == "canvas":
        return resize_canvas(img, (kw["width"], kw["height"]), kw.get("anchor", "center"), kw.get("offset", (0, 0)))
    if op == "fit_canvas":
        return resize_image(img, (kw["width"], kw["height"]), "fit", kw.get("interpolation", "bicubic"))
    if op == "opacity":
        out = img.copy()
        out.putalpha(img.getchannel("A").point(lambda v: round(v * kw["percent"] / 100)))
        return out
    raise ValueError(f"Unknown image operation: {op}")


def flatten_image(img):
    """What an RGBA image looks like in a format without transparency."""
    from PIL import Image
    return Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 255)), img)


def encode_image(img, ext: str) -> bytes:
    """An edited RGBA image in the format its file name promises."""
    fmt = EDITABLE_FORMATS[ext.lower()]
    buf = io.BytesIO()
    if ext.lower() in OPAQUE_FORMATS:
        flatten_image(img).convert("RGB").save(buf, fmt, **({"quality": 92} if fmt == "JPEG" else {}))
    elif fmt == "WEBP":
        img.save(buf, fmt, lossless=True)
    else:
        img.save(buf, fmt, optimize=True)
    return buf.getvalue()


def find_unusual_assets(files: list[str]) -> list[tuple[str, str]]:
    """Files whose names do not follow a convention MustardOS looks up (informational)."""
    out = []
    for f in files:
        info = classify(f)
        if info.role == "other" and not f.lower().endswith((".ini", ".txt", ".json", ".muxalt", ".muxzip",
                                                            ".html", ".sh")) and "/rgb/" not in f and \
                not f.startswith("rgb/"):
            out.append((f, "Not recognised by any MustardOS lookup convention"))
        if info.role in ("wall", "static", "grid") and info.module and info.module not in KNOWN_MODULES and \
                info.module != "default":
            out.append((f, f"Unknown screen module '{info.module}'"))
    return out
