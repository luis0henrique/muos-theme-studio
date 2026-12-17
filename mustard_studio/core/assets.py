"""Asset roles, MustardOS naming conventions, classification and conversion."""
from __future__ import annotations

import io
from dataclasses import dataclass

from .constants import ALL_RESOLUTION_NAMES, GLYPH_FORMATS, KNOWN_MODULES, module_title

IMAGE_EXTS = {"png", "jpg", "jpeg", "bmp", "gif", "webp", "svg", "tga", "qoi", "pcx", "tif", "tiff", "ico"}

# formats MustardOS accepts per role (images doc + frontend lookups)
ROLE_FORMATS = {
    "wall": ["png", "svg"],
    "static": ["png"],
    "grid": ["png", "svg"],
    "glyph": GLYPH_FORMATS,
    "catalogue": ["png"],
    "bootlogo": ["bmp"],
    "preview": ["png"],
    "overlay": ["png", "svg"],
    "video": ["mp4"],
    "font": ["ttf", "otf", "ttc", "pcf", "bdf", "bin"],
    "sound": ["wav"],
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
        return "Theme file"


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
        elif name.lower() == "bootlogo.bmp" or stem.lower() == "bootlogo":
            info.role = "bootlogo"
        elif name.lower() == "background.mp4":
            info.role = "video"
        elif len(parts) == 2 and stem.lower() in ("reboot", "shutdown", "kiosk", "screensaver", "none_box",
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
        return f"catalogue/{catalogue}/grid/{res}{element or 'default'}{suffix}.png"
    if role == "screen":
        return f"{pre}image/{element or 'reboot'}.png"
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
        canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        canvas.paste(img, ((tw - nw) // 2, (th - nh) // 2), img)
        img = canvas
    return img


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


def transform_image(data: bytes, op: str, **kw) -> bytes:
    """Simple image operations for the asset tools (returns PNG unless keep_format)."""
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(data))
    img.load()
    fmt = (img.format or "PNG").upper()
    img = img.convert("RGBA")
    if op == "flip_h":
        img = ImageOps.mirror(img)
    elif op == "flip_v":
        img = ImageOps.flip(img)
    elif op == "rotate":
        img = img.rotate(-int(kw.get("angle", 90)), expand=True)
    elif op == "resize":
        # uniform scale only: the requested box is fitted, never stretched
        img = resize_image(img, (int(kw["width"]), int(kw["height"])), "scale", kw.get("interpolation", "bicubic"))
    elif op == "fit_canvas":
        img = resize_image(img, (int(kw["width"]), int(kw["height"])), kw.get("policy", "fit"),
                           kw.get("interpolation", "bicubic"))
    elif op == "crop":
        img = img.crop((int(kw["x"]), int(kw["y"]), int(kw["x"]) + int(kw["width"]),
                        int(kw["y"]) + int(kw["height"])))
    elif op == "opacity":
        a = img.getchannel("A").point(lambda v: int(v * float(kw.get("factor", 1.0))))
        img.putalpha(a)
    elif op == "canvas":
        # centre the image on a canvas of the given size
        w, h = int(kw["width"]), int(kw["height"])
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(img, ((w - img.width) // 2, (h - img.height) // 2), img)
        img = out
    buf = io.BytesIO()
    if fmt == "BMP":
        img.convert("RGB").save(buf, "BMP")
    elif fmt in ("JPEG", "JPG"):
        img.convert("RGB").save(buf, "JPEG", quality=92)
    else:
        img.save(buf, "PNG", optimize=True)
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
