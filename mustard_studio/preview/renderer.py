"""QPainter re-implementation of the MustardOS frontend layout.

The renderer draws one simulated screen at the *theme* resolution chosen by
the resolver and returns the list of editable elements with their bindings.
Layout rules are ported from the frontend (see docs/PREVIEW_FIDELITY.md):

* screen background colour/gradient, wallpaper (image.c get_wallpaper_path)
* header: title, clock and status row overlap across the full width because
  the header is a flex row with SPACE_BETWEEN and full-width children
* footer: flex row of glyph + text pairs with navigation ALIGNMENT/SPACING
* grid panel (common.c create_grid_panel / create_grid_item) and the
  carousel rule (grid.c is_carousel_grid_mode)
* content list item count/height maths (theme.c load_theme)
* static artwork placement (common.c, STATIC_ALIGNMENT) and box art
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QTransform)

from ..core import layout_json, menu_style
from ..core.resolver import ThemeResolver
from .assets import AssetCache, FontHandle, recolour
from .elements import Element, KeyBinding as KB
from .screens import KEYBOARD_WIDTHS, KEYBOARDS, ROLLER_VALUES, Navigator, Screen


def qcolor(rgb: int, alpha: int = 255) -> QColor:
    return QColor((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255, max(0, min(255, int(alpha))))


def tilt_projection(cell: QRectF, entry) -> Callable[[float, float], QPointF]:
    """layer_3d_project(): where a point of the flat cell lands once the cell is turned (no fold, no anchor)."""
    rx, ry, rz = (math.radians(a) for a in (entry.rotate_x, entry.rotate_y, entry.angle))
    cx, cy = cell.center().x(), cell.center().y()
    focal = entry.perspective or 2 * max(cell.width(), cell.height())

    def turned(x: float, y: float) -> tuple[float, float, float]:
        px = (x - cx) * math.cos(rz) - (y - cy) * math.sin(rz)
        py = (x - cx) * math.sin(rz) + (y - cy) * math.cos(rz)
        z = px * math.sin(ry)
        return px * math.cos(ry), py * math.cos(rx) + z * math.sin(rx), z * math.cos(rx) - py * math.sin(rx)
    nearest = min(turned(x, y)[2] for x in (cell.left(), cell.right()) for y in (cell.top(), cell.bottom()))

    def project(x: float, y: float) -> QPointF:
        tx, ty, tz = turned(x, y)
        scale = focal / max(1.0, focal + tz + entry.depth - nearest)
        return QPointF(cx + tx * scale, cy + ty * scale)
    return project


@dataclass
class DeviceSettings:
    """User-side Customisation settings that change how a theme is drawn.

    Glyph sizes use the frontend convention: -2 = use the theme's [glyph]
    value, -1 = native image size, 0 = automatic, N = N pixels.
    """
    glyph_size_list: int = -2
    glyph_size_header: int = -2
    glyph_size_footer: int = -2
    glyph_size_grid: int = -2
    show_clock: bool = True
    show_network: bool = True
    show_battery: bool = True
    show_bluetooth: bool = False
    show_title: bool = False      # MustardOS: Customisation > Header Title, off by default
    menu_label: bool = True
    theme_scaling: int = 1        # 0 no scaling, 1 scale with letterbox (default), 2 stretch to screen
    video_wallpaper: bool = False # the user's Video Wallpaper setting
    background_scale: int = 2     # wallpaper: 0 native size, 1 fit inside, 2 fill/cover (default)
    item_counter: bool = True     # the user's Menu Counter settings (folder and file counters)
    font_source: str = "theme"    # the user's font: theme (theme fonts) | system (MustardOS Noto Sans) | file
    font_file: str = ""           # a .ttf/.otf/.bin on this computer, used when font_source == "file"


_FONT_FILES: dict[str, tuple[float, bytes]] = {}


def _read_font_file(path: str) -> bytes | None:
    """Bytes of a font file on this computer, re-read when it changes."""
    import os
    try:
        mtime = os.path.getmtime(path)
        hit = _FONT_FILES.get(path)
        if hit and hit[0] == mtime:
            return hit[1]
        with open(path, "rb") as fh:
            data = fh.read()
        _FONT_FILES[path] = (mtime, data)
        return data
    except OSError:
        return None


@dataclass
class RenderOptions:
    hidden: set[str] = field(default_factory=set)     # element ids hidden in the editor only
    show_video_note: bool = True
    grid_override: bool | None = None
    video_frame: Callable[[str], QImage | None] | None = None   # first frame of a video, None until it is known
    preview: bool = False          # Preview mode: show the highlighted cell's focus zoom
    device: DeviceSettings = field(default_factory=DeviceSettings)
    style_tweaks: dict | None = None       # menu style adjustments being tried out (None = the saved ones)


@dataclass
class RenderResult:
    elements: list[Element]
    width: int
    height: int
    notes: list[str]
    module: str
    style: "menu_style.Style | None" = None      # the main menu style in use


class Renderer:
    def __init__(self, cache: AssetCache | None = None):
        self.cache = cache or AssetCache()
        self.style: menu_style.Style | None = None

    # ================================================================= helpers
    def _v(self, sec: str, key: str, default=0):
        if self.style is not None and (sec, key) in self.style.values:
            return self.style.values[(sec, key)]
        return self.r.device_value(self.module, sec, key, default)

    def _layout(self):
        """The free layout in use: the one a menu style builds, else the theme's own."""
        return self.style.source if self.style is not None else layout_json.find_layout(self.r, self.module)

    def _font(self, section: str | None, grid: bool = False, scale: int = 100) -> FontHandle:
        size = self.r.font_size(self.module, section or "list", grid)
        px = max(1, size * scale // 100)
        dev = self.opts.device
        if dev.font_source == "system":
            from ..core.resolver import BUNDLED_FONT
            if BUNDLED_FONT.exists():
                return self.cache.font(BUNDLED_FONT.read_bytes(), BUNDLED_FONT.name, px)
        elif dev.font_source == "file" and dev.font_file:
            data = _read_font_file(dev.font_file)
            if data:
                return self.cache.font(data, dev.font_file, px)
        ref = self.r.font(self.module, section, grid=grid)
        data = self.r.read_ref(ref) if ref else None
        return self.cache.font(data, ref or "", px)

    def _image(self, ref: str | None, size: tuple[int, int] | None = None) -> QImage | None:
        if not ref:
            return None
        try:
            data = self.r.read_ref(ref)
        except (OSError, KeyError):
            return None
        return self.cache.image(data, ref, size)

    @staticmethod
    def _rounded(rect: QRectF, radius: float) -> QPainterPath:
        path = QPainterPath()
        r = max(0.0, min(radius, rect.width() / 2, rect.height() / 2))
        path.addRoundedRect(rect, r, r)
        return path

    def _fill_bg(self, p: QPainter, rect: QRectF, radius: float, colour: int, alpha: int,
                 grad_colour: int | None = None, start: int = 0, stop: int = 255, direction: int = 0) -> None:
        if alpha <= 0:
            return
        path = self._rounded(rect, radius)
        if direction in (1, 2) and grad_colour is not None:
            if direction == 1:
                g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            else:
                g = QLinearGradient(rect.topLeft(), rect.topRight())
            g.setColorAt(max(0.0, min(1.0, start / 255)), qcolor(colour, alpha))
            g.setColorAt(max(0.0, min(1.0, stop / 255)), qcolor(grad_colour, alpha))
            if start > 0:
                g.setColorAt(0.0, qcolor(colour, alpha))
            if stop < 255:
                g.setColorAt(1.0, qcolor(grad_colour, alpha))
            p.fillPath(path, QBrush(g))
        else:
            p.fillPath(path, qcolor(colour, alpha))

    def _border(self, p: QPainter, rect: QRectF, radius: float, width: int, colour: int, alpha: int,
                sides: int = 15) -> None:
        if width <= 0 or alpha <= 0:
            return
        if sides == 15:
            inner = rect.adjusted(width / 2, width / 2, -width / 2, -width / 2)
            p.save()
            p.setPen(QPen(qcolor(colour, alpha), width))
            p.setBrush(Qt.NoBrush)
            p.drawPath(self._rounded(inner, max(0, radius - width / 2)))
            p.restore()
            return
        p.save()
        p.setClipPath(self._rounded(rect, radius))
        c = qcolor(colour, alpha)
        if sides & 1:
            p.fillRect(QRectF(rect.left(), rect.bottom() - width, rect.width(), width), c)
        if sides & 2:
            p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), width), c)
        if sides & 4:
            p.fillRect(QRectF(rect.left(), rect.top(), width, rect.height()), c)
        if sides & 8:
            p.fillRect(QRectF(rect.right() - width, rect.top(), width, rect.height()), c)
        p.restore()

    def _shadow(self, p: QPainter, rect: QRectF, radius: float, width: int, colour: int, ox: int, oy: int,
                opa: int = 255) -> None:
        if width <= 0:
            return
        base = rect.translated(ox, oy)
        steps = max(3, min(12, width // 2))
        for i in range(steps):
            t = i / steps
            grow = width / 2 * (1 - t)
            a = opa * (t + 1 / steps) / steps * 1.6
            p.fillPath(self._rounded(base.adjusted(-grow, -grow, grow, grow), radius + grow), qcolor(colour, min(255, a)))

    def _draw_image(self, p: QPainter, img: QImage, rect: QRectF, opa: int = 255,
                    recolor: int = 0, recolor_opa: int = 0, radius: float = 0) -> None:
        if img is None or img.isNull() or opa <= 0:
            return
        if recolor_opa > 0:
            img = recolour(img, recolor, recolor_opa)
        p.save()
        p.setOpacity(p.opacity() * opa / 255)
        if radius > 0:
            p.setClipPath(self._rounded(rect, radius))
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(rect, img)
        p.restore()

    def _text(self, p: QPainter, font: FontHandle, rect: QRectF, text: str, colour: int, alpha: int,
              align: int = 1, mode: str = "dot", valign: str = "center", line_space: int = 0) -> QRectF:
        """Draw text inside rect. align: 0/1 left, 2 centre, 3 right. Returns the text bounds."""
        if alpha <= 0 or not text:
            return QRectF()
        if mode == "wrap":
            lines = font.wrap(text, max(1.0, rect.width()))
        else:
            lines = [font.elide(text, rect.width()) if mode == "dot" else text]
        lh = font.line_height + line_space
        total = lh * len(lines) - line_space
        if valign == "center":
            y = rect.top() + (rect.height() - total) / 2
        elif valign == "bottom":
            y = rect.bottom() - total
        else:
            y = rect.top()
        col = qcolor(colour, alpha)
        bounds = QRectF()
        for line in lines:
            w = font.width(line)
            if align == 2:
                x = rect.left() + (rect.width() - w) / 2
            elif align == 3:
                x = rect.right() - w
            else:
                x = rect.left()
            font.draw(p, round(x), round(y), line, col)
            bounds = bounds.united(QRectF(x, y, w, font.line_height))
            y += lh
        return bounds

    def _glyph_target(self, runtime: int, section_key: str, auto_px: int) -> int:
        """resolve_glyph_size(): -1 native, otherwise pixels."""
        size = self._v("glyph", section_key, 0) if runtime == -2 else runtime
        if size < 0:
            return -1
        return auto_px if size == 0 else size

    def _sized_glyph(self, ref: str | None, target: int) -> QImage | None:
        """Load a glyph scaled like apply_glyph_scale() (fit inside target x target)."""
        if not ref:
            return None
        is_svg = ref.lower().endswith(".svg")
        img = self._image(ref, (target, target) if (is_svg and target > 0) else None)
        if img is None or img.isNull():
            return None
        if target > 0 and not is_svg:
            img = img.scaled(target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return img

    def wallpaper_rect(self, iw: int, ih: int, W: int, H: int) -> QRectF:
        """load_wallpaper(): centred; zoom by Background Scaling (0 none, 1 fit, 2 fill). Never distorted."""
        mode = self.opts.device.background_scale
        if mode in (1, 2) and iw > 0 and ih > 0:
            wr, hr = W / iw, H / ih
            z = max(wr, hr) if mode == 2 else min(wr, hr)
        else:
            z = 1.0
        w, h = iw * z, ih * z
        return QRectF((W - w) / 2, (H - h) / 2, w, h)

    def _add(self, el: Element) -> Element:
        if self.style is not None:             # values the menu style replaces cannot be dragged
            fixed = self.style.values
            el.x, el.y, el.w, el.h = ([b for b in bs if b.ident not in fixed] for bs in (el.x, el.y, el.w, el.h))
            el.props = [k for k in el.props if k not in fixed]
        el.z = len(self.elements)
        self.elements.append(el)
        return el

    # ================================================================= render
    def render(self, p: QPainter | None, resolver: ThemeResolver, nav: Navigator,
               options: RenderOptions | None = None) -> RenderResult:
        """Render to p (may be None to only compute elements)."""
        self.r = resolver
        self.opts = options or RenderOptions()
        screen = nav.screen
        self.module = screen.module
        self.style = menu_style.active(resolver, screen.module, self.opts.device.menu_label, self.opts.style_tweaks) \
            if screen.grid_capable and self.opts.grid_override is None else None
        self.elements: list[Element] = []
        self.notes: list[str] = []
        W, H = resolver.width, resolver.height
        own_image = None
        if p is None:
            own_image = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)
            p = QPainter(own_image)
            p.setClipRect(QRectF(0, 0, 0, 0))
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setClipRect(QRectF(0, 0, W, H))
        self._render_screen(p, screen, nav, W, H)
        p.restore()
        if own_image is not None:
            p.end()
        return RenderResult(self.elements, W, H, self.notes, self.module, self.style)

    def _hidden(self, el_id: str) -> bool:
        return el_id in self.opts.hidden

    def _render_screen(self, p: QPainter, screen: Screen, nav: Navigator, W: int, H: int) -> None:
        v = self._v
        item = nav.focused_item()
        element_name = item.glyph if item else "default"
        hh, fh = v("header", "HEADER_HEIGHT", 42), v("footer", "FOOTER_HEIGHT", 42)

        # ---- screen background
        bg = self._add(Element("background", "Screen background", "background", QRectF(0, 0, W, H),
                               props=[("background", k) for k in (
                                   "BACKGROUND", "BACKGROUND_ALPHA", "BACKGROUND_GRADIENT_COLOR",
                                   "BACKGROUND_GRADIENT_START", "BACKGROUND_GRADIENT_STOP",
                                   "BACKGROUND_GRADIENT_DIRECTION")]))
        bg.selectable = False
        p.fillRect(QRectF(0, 0, W, H), Qt.black)
        if not self._hidden("background"):
            self._fill_bg(p, QRectF(0, 0, W, H), 0, v("background", "BACKGROUND"), v("background", "BACKGROUND_ALPHA"),
                          v("background", "BACKGROUND_GRADIENT_COLOR"), v("background", "BACKGROUND_GRADIENT_START"),
                          v("background", "BACKGROUND_GRADIENT_STOP"), v("background", "BACKGROUND_GRADIENT_DIRECTION"))

        charging = screen.module == "muxcharge"
        if charging and not self._hidden("charge"):
            self._fill_bg(p, QRectF(0, 0, W, H), 0, v("charging", "CHARGER_BACKGROUND"),
                          v("charging", "CHARGER_BACKGROUND_ALPHA"))

        static_align = v("misc", "STATIC_ALIGNMENT", 255)
        static_ref = self.r.static_image(self.module, element_name) if item else None

        def draw_static():
            if static_ref:
                self._render_static(p, static_ref, static_align, hh, fh, W, H, element_name)

        # ---- wallpaper (and static art when it is sent to the very back)
        wall_ref = self.r.wallpaper(self.module, element_name)
        video = self.r.video_wallpaper(self.module)
        wall_target = (f"{self.r.choice.folder}/image/wall/{self.module}.png" if self.r.choice.folder
                       else f"image/wall/{self.module}.png")
        wall = self._add(Element("wallpaper", "Wallpaper", "wallpaper", QRectF(0, 0, W, H), asset_ref=wall_ref,
                                 asset_role="wall", asset_target=wall_target,
                                 note=("Static wallpaper. " + (f"A video wallpaper ({video}) also exists; it plays "
                                                              "only when the user enables Video Wallpaper."
                                                              if video else "")).strip()))
        wall.selectable = False
        play_video = bool(video) and self.opts.device.video_wallpaper
        if play_video and not self._hidden("wallpaper"):
            self._render_video(p, video, W, H)
        if wall_ref and not play_video:
            img = self._image(wall_ref, (W, H) if wall_ref.lower().endswith(".svg") else None)
            if img is not None and not img.isNull():
                rect = self.wallpaper_rect(img.width(), img.height(), W, H)
                if (img.width(), img.height()) != (W, H):
                    mode = {0: "shown at native size", 1: "scaled to fit", 2: "scaled to fill (edges cropped)"}[
                        self.opts.device.background_scale if self.opts.device.background_scale in (0, 1, 2) else 2]
                    wall.warning = (f"Wallpaper is {img.width()}\u00d7{img.height()} but the screen is {W}\u00d7{H}: "
                                    f"MustardOS centres it and keeps its aspect ratio ({mode}, per the user's "
                                    "Background Scaling setting). Replace it with an image made for this resolution.")
                    wall.image_rect = rect
                tint = v("image_list", "IMAGE_LIST_RECOLOUR_ALPHA", 255) if charging else 0
                if tint > 0:                            # muxcharge.c recolours its wallpaper like box art
                    img = recolour(img, v("image_list", "IMAGE_LIST_RECOLOUR"), tint)
                    wall.warning = " ".join(filter(None, (wall.warning, (
                        "MustardOS tints the wallpaper of the charging screen with the [image_list] "
                        "IMAGE_LIST_RECOLOUR colour. Set IMAGE_LIST_RECOLOUR_ALPHA to 0 to keep its own colours."))))
                    wall.props = [("image_list", "IMAGE_LIST_RECOLOUR"), ("image_list", "IMAGE_LIST_RECOLOUR_ALPHA")]
                if not self._hidden("wallpaper"):
                    p.save()
                    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
                    p.drawImage(rect, img)
                    p.restore()
        if static_align == 3:
            draw_static()

        if charging:
            self._render_charge(p, nav, W, H)
            self._render_image_overlay(p, W, H)
            return

        grid_enabled = v("grid", "COLUMN_COUNT") > 0 and v("grid", "ROW_COUNT") > 0
        if self.opts.grid_override is not None:
            grid_enabled = self.opts.grid_override
        use_grid = grid_enabled and screen.grid_capable and bool(screen.items)

        if use_grid:
            self._render_grid(p, screen, nav, W, H)
            self._render_mascot(p, screen, nav, W, H)
        elif item is not None and item.kind == "roller":
            self._render_rollers(p, nav, W, H, hh, fh)
        else:
            self._render_list(p, screen, nav, W, H, hh, fh)

        # box art / static artwork in creation order (between content and header)
        if static_align not in (0, 1, 2, 3, 4):
            draw_static()
        elif not use_grid and screen.box_art and item and item.kind == "rom":
            self._render_box_art(p, hh, fh, W, H)

        self._render_header(p, screen, nav, W, hh)
        self._render_footer(p, nav.footer, W, H, fh)
        if static_align in (0, 1, 2, 4):
            draw_static()
        if use_grid and self.opts.device.menu_label:
            self._render_current_label(p, screen, nav, W, H)
        self._render_image_overlay(p, W, H)
        if screen.counter and screen.items and self.opts.device.item_counter:
            self._render_counter(p, nav, W)
        if nav.status.progress in ("volume", "brightness"):
            self._render_progress_bar(p, nav.status.progress, nav.status.progress_level, W, H)
        if nav.overlay:
            self._render_overlay(p, nav, W, H)
        if video:
            self.notes.append("This screen has a video wallpaper; " + (
                "the preview shows its first frame." if play_video else
                "turn on Video wallpapers in Device Settings to see it."))
        if not static_ref and static_align in (0, 1, 2, 3, 4) and self.module == "muxlaunch":
            pass

    def _render_image_overlay(self, p: QPainter, W: int, H: int) -> None:
        overlay = self.r.overlay_image(self.module) if self._v("misc", "IMAGE_OVERLAY") else None
        if overlay and not self._hidden("overlay"):
            img = self._image(overlay, (W, H))
            if img is not None:
                p.drawImage(QRectF(0, 0, W, H), img)

    def _render_video(self, p: QPainter, ref: str, W: int, H: int) -> None:
        """First frame of a video wallpaper, or a placeholder while it loads or cannot be decoded."""
        frame = self.opts.video_frame(ref) if self.opts.video_frame else None
        p.save()
        if frame is not None and not frame.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(self.wallpaper_rect(frame.width(), frame.height(), W, H), frame)
        else:
            p.fillRect(QRectF(0, 0, W, H), QColor(30, 32, 38))
            c, s = QPointF(W / 2, H / 2), min(W, H) / 12
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 110))
            p.drawPolygon([QPointF(c.x() - s * .7, c.y() - s), QPointF(c.x() + s, c.y()),
                           QPointF(c.x() - s * .7, c.y() + s)])
        p.restore()

    def _render_mascot(self, p: QPainter, screen: Screen, nav: Navigator, W: int, H: int) -> None:
        """mascot.c: the first frame, beside the highlighted cell (no bounce or walking in the editor)."""
        m = layout_json.mascot(self._layout())
        item = nav.focused_item()
        cell = next((e for e in self.elements if item and e.id == f"grid.cell.{item.glyph or nav.index}"), None)
        if m is None or cell is None:
            return
        ref = next((hit for el in ("mascot/1", "mascot")
                    if (hit := self.r.element_image(self.module, "menu", el, el, "png"))), None)
        img = self._image(ref)
        sprite = (img.width() * m.scale // 100, img.height() * m.scale // 100) if img is not None else None
        r = cell.rect
        rect = QRectF(*m.place((r.left(), r.top(), r.right(), r.bottom()), item.glyph, H, sprite))
        el = self._add(Element("mascot", "Mascot", "mascot", rect, asset_ref=ref, asset_role="mascot",
                               asset_target=f"image/menu/{self.module}/mascot.png",
                               note="Follows the highlighted item. It bounces on the device."))
        if self._hidden(el.id):
            return
        p.save()
        if img is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            p.drawImage(rect, img)
        else:                                      # no picture: a pointer in the highlight colour
            up = rect.center().y() > r.center().y()
            tip, base = (rect.top(), rect.bottom()) if up else (rect.bottom(), rect.top())
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(self._v("grid", "CELL_FOCUS_BACKGROUND")))
            p.drawPolygon([QPointF(rect.center().x(), tip), QPointF(rect.right(), base),
                           QPointF(rect.left(), base)])
        p.restore()

    # ================================================================ header
    def _render_header(self, p: QPainter, screen: Screen, nav: Navigator, W: int, hh: int) -> None:
        v = self._v
        rect = QRectF(0, 0, W, hh)
        el = self._add(Element("header", "Header", "header", rect,
                               h=[KB("header", "HEADER_HEIGHT")],
                               props=[("header", k) for k in ("HEADER_HEIGHT", "HEADER_BACKGROUND",
                                                               "HEADER_BACKGROUND_ALPHA")]))
        if self._hidden("header"):
            return
        p.save()
        p.setClipRect(rect, Qt.IntersectClip)
        self._render_header_content(p, screen, nav, W, hh, rect)
        p.restore()

    def _render_header_content(self, p: QPainter, screen: Screen, nav: Navigator, W: int, hh: int,
                               rect: QRectF) -> None:
        v = self._v
        dev = self.opts.device
        self._fill_bg(p, rect, 0, v("header", "HEADER_BACKGROUND"), v("header", "HEADER_BACKGROUND_ALPHA"))
        font = self._font("header")
        pad_top, pad_bot = v("font", "FONT_HEADER_PAD_TOP") * 2, v("font", "FONT_HEADER_PAD_BOTTOM") * 2
        line_box = QRectF(0, (hh - (font.line_height + pad_top + pad_bot)) / 2 + pad_top, W, font.line_height)

        # title (full width, padded, aligned by HEADER_TEXT_ALIGN)
        pl, pr = v("header", "PADDING_LEFT"), v("header", "PADDING_RIGHT")
        title_rect = QRectF(pl, line_box.top(), W - pl - pr, line_box.height())
        if not self._hidden("header.title") and dev.show_title:
            tb = self._text(p, font, title_rect, screen.title, v("header", "HEADER_TEXT"),
                            v("header", "HEADER_TEXT_ALPHA"), align=max(1, v("header", "HEADER_TEXT_ALIGN")))
        else:
            tb = QRectF()
        self._add(Element("header.title", "Header title", "text", tb if not tb.isNull() else title_rect,
                          x=[KB("header", "PADDING_LEFT")] if v("header", "HEADER_TEXT_ALIGN") in (0, 1) else
                          ([KB("header", "PADDING_RIGHT", -1)] if v("header", "HEADER_TEXT_ALIGN") == 3 else []),
                          props=[("header", k) for k in ("HEADER_TEXT", "HEADER_TEXT_ALPHA", "HEADER_TEXT_ALIGN",
                                                          "PADDING_LEFT", "PADDING_RIGHT")]
                          + [("font", "FONT_HEADER_PAD_TOP"), ("font", "FONT_HEADER_PAD_BOTTOM"),
                             ("font", "FONT_HEADER_SIZE")],
                          note="Title position follows HEADER_TEXT_ALIGN and the header paddings.", group="header"))

        # status icons (flex row aligned by [status] ALIGN)
        self._render_status(p, nav, W, hh, font)

        # clock
        dl, dr = v("date", "PADDING_LEFT"), v("date", "PADDING_RIGHT")
        if v("date", "DATETIME_STATUS_POSITION", -1) < 0 and not self._hidden("header.clock") and dev.show_clock:
            clock_rect = QRectF(dl, line_box.top(), W - dl - dr, line_box.height())
            cb = self._text(p, font, clock_rect, nav.status.time_text, v("date", "DATETIME_TEXT"),
                            v("date", "DATETIME_ALPHA"), align=max(1, v("date", "DATETIME_ALIGN")))
            self._add(Element("header.clock", "Clock", "text", cb if not cb.isNull() else clock_rect,
                              x=[KB("date", "PADDING_LEFT")] if v("date", "DATETIME_ALIGN") in (0, 1) else
                              ([KB("date", "PADDING_RIGHT", -1)] if v("date", "DATETIME_ALIGN") == 3 else []),
                              props=[("date", k) for k in ("DATETIME_TEXT", "DATETIME_ALPHA", "DATETIME_ALIGN",
                                                            "PADDING_LEFT", "PADDING_RIGHT")],
                              group="header"))

    def _render_status(self, p: QPainter, nav: Navigator, W: int, hh: int, font: FontHandle) -> None:
        v = self._v
        st = nav.status
        dev = self.opts.device
        icons: list[tuple[str, int, int]] = []    # (glyph name, colour, alpha)
        if dev.show_bluetooth:
            icons.append(("bluetooth_active" if st.bluetooth else "bluetooth_normal",
                          v("bluetooth", "BLUETOOTH_ACTIVE" if st.bluetooth else "BLUETOOTH_NORMAL"),
                          v("bluetooth", "BLUETOOTH_ACTIVE_ALPHA" if st.bluetooth else "BLUETOOTH_NORMAL_ALPHA")))
        if dev.show_network:
            icons.append(("network_active" if st.network else "network_normal",
                          v("network", "NETWORK_ACTIVE" if st.network else "NETWORK_NORMAL"),
                          v("network", "NETWORK_ACTIVE_ALPHA" if st.network else "NETWORK_NORMAL_ALPHA")))
        level = max(0, min(100, round(st.battery / 10) * 10))
        bname = f"capacity_charging_{level}" if st.charging else f"capacity_{level}"
        bkey = "BATTERY_ACTIVE" if st.charging else "BATTERY_LOW" if st.battery <= 20 else "BATTERY_NORMAL"
        bcol, balpha = v("battery", bkey), v("battery", f"{bkey}_ALPHA")
        if dev.show_battery:
            icons.append((bname, bcol, balpha))
        item_h = self.list_metrics(self.r.width, self.r.height, hh, 0)["item_h"]
        target = self._glyph_target(dev.glyph_size_header, "HEADER", int(item_h * 3 / 4))
        imgs = []
        for name, col, alpha in icons:
            ref = self.r.glyph_icon("header", name)
            imgs.append((ref, self._sized_glyph(ref, target), col, alpha))
        widths = [(6 + (img.width() if img is not None else 0)) for _, img, _, _ in imgs]
        pl, pr = v("status", "PADDING_LEFT"), v("status", "PADDING_RIGHT")
        avail = W - pl - pr
        total = sum(widths)
        align = v("status", "ALIGN", 1)
        n = len(widths)
        gap = 0.0
        if align == 1:
            x = pl + avail - total
        elif align == 2:
            x = pl + (avail - total) / 2
        elif align == 3:
            gap = (avail - total) / (n + 1)
            x = pl + gap
        elif align == 4:
            gap = (avail - total) / n
            x = pl + gap / 2
        elif align == 5:
            gap = (avail - total) / max(1, n - 1)
            x = pl
        else:
            x = pl
        icon_pad = v("font", "FONT_HEADER_ICON_PAD_TOP") * 2 - v("font", "FONT_HEADER_ICON_PAD_BOTTOM") * 2
        bounds = QRectF()
        for (ref, img, col, alpha), w in zip(imgs, widths):
            if img is not None and not self._hidden("header.status"):
                r = QRectF(x + 6, (hh - img.height()) / 2 + icon_pad / 2, img.width(), img.height())
                self._draw_image(p, img, r, 255, col, alpha)
                bounds = bounds.united(r)
            x += w + gap
        self._add(Element("header.status", "Status icons", "status", bounds if not bounds.isNull() else
                          QRectF(W - 80, 0, 80, hh),
                          x=([KB("status", "PADDING_RIGHT", -1)] if align == 1 else
                             [KB("status", "PADDING_LEFT")] if align == 0 else []),
                          props=[("status", "ALIGN"), ("status", "PADDING_LEFT"), ("status", "PADDING_RIGHT"),
                                 ("battery", bkey), ("battery", f"{bkey}_ALPHA"), ("network", "NETWORK_ACTIVE"),
                                 ("network", "NETWORK_NORMAL"), ("glyph", "HEADER")],
                          asset_ref=imgs[-1][0] if imgs else None, asset_role="glyph",
                          asset_target=f"glyph/header/{icons[-1][0]}.png" if icons else "", group="header"))

    # ================================================================ footer
    def _render_footer(self, p: QPainter, hints: list[tuple[str, str]], W: int, H: int, fh: int) -> None:
        v = self._v
        rect = QRectF(0, H - fh, W, fh)
        self._add(Element("footer", "Footer", "footer", rect, h=[KB("footer", "FOOTER_HEIGHT")],
                          props=[("footer", k) for k in ("FOOTER_HEIGHT", "FOOTER_BACKGROUND",
                                                          "FOOTER_BACKGROUND_ALPHA", "FOOTER_TEXT")]
                          + [("navigation", "ALIGNMENT"), ("navigation", "SPACING")]))
        if self._hidden("footer"):
            return
        p.save()
        p.setClipRect(rect, Qt.IntersectClip)
        self._render_footer_content(p, hints, W, H, fh, rect)
        p.restore()

    def _render_footer_content(self, p: QPainter, hints: list[tuple[str, str]], W: int, H: int, fh: int,
                               rect: QRectF) -> None:
        v = self._v
        self._fill_bg(p, rect, 0, v("footer", "FOOTER_BACKGROUND"), v("footer", "FOOTER_BACKGROUND_ALPHA"))
        font = self._font("footer")
        spacing = v("navigation", "SPACING")
        target = self._glyph_target(self.opts.device.glyph_size_footer, "FOOTER", int(fh * 3 / 4))
        parts = []   # (kind, width, payload)
        for glyph, text in hints:
            nav_key = f"NAV_{glyph.upper()}"
            galpha = v("navigation", f"{nav_key}_GLYPH_ALPHA", 255)
            ref = self.r.glyph_icon("footer", glyph)
            img = self._sized_glyph(ref, target) if galpha > 0 else None
            gw = (spacing + (img.width() if img is not None else 0) + 6) if galpha > 0 else 0
            parts.append(("glyph", gw, (img, nav_key, glyph, ref)))
            talpha = v("navigation", f"{nav_key}_TEXT_ALPHA", 255)
            tw = (font.width(text) + spacing) if talpha > 0 else 0
            parts.append(("text", tw, (text, nav_key)))
        total = sum(w for _, w, _ in parts)
        align = v("navigation", "ALIGNMENT", 0)
        n = len(parts)
        gap = 0.0
        if align == 1:
            x = (W - total) / 2
        elif align == 2:
            x = W - 12 - total
        elif align == 3:
            gap = (W - total) / max(n, 1)
            x = gap / 2
        elif align == 4:
            gap = (W - total) / max(n - 1, 1)
            x = 0
        elif align == 5:
            gap = (W - total) / (n + 1)
            x = gap
        else:
            x = 12
        pt, pb = v("font", "FONT_FOOTER_PAD_TOP") * 2, v("font", "FONT_FOOTER_PAD_BOTTOM") * 2
        ipt, ipb = v("font", "FONT_FOOTER_ICON_PAD_TOP") * 2, v("font", "FONT_FOOTER_ICON_PAD_BOTTOM") * 2
        bounds = QRectF()
        for kind, w, payload in parts:
            if kind == "glyph":
                img, nav_key, glyph, ref = payload
                if img is not None:
                    r = QRectF(x + spacing, rect.top() + (fh - img.height() - ipt - ipb) / 2 + ipt,
                               img.width(), img.height())
                    self._draw_image(p, img, r, v("navigation", f"{nav_key}_GLYPH_ALPHA", 255),
                                     v("navigation", f"{nav_key}_GLYPH", 0),
                                     v("navigation", f"{nav_key}_GLYPH_RECOLOUR_ALPHA", 255))
                    bounds = bounds.united(r)
            else:
                text, nav_key = payload
                tr_ = QRectF(x, rect.top() + (fh - font.line_height - pt - pb) / 2 + pt, w, font.line_height)
                b = self._text(p, font, tr_, text, v("navigation", f"{nav_key}_TEXT", 0xFFFFFF),
                               v("navigation", f"{nav_key}_TEXT_ALPHA", 255), align=1, mode="clip")
                bounds = bounds.united(b)
            x += w + gap
        first = hints[0][0].upper() if hints else "A"
        self._add(Element("footer.nav", "Navigation hints", "nav", bounds if not bounds.isNull() else rect,
                          props=[("navigation", "ALIGNMENT"), ("navigation", "SPACING"),
                                 ("navigation", f"NAV_{first}_GLYPH"), ("navigation", f"NAV_{first}_GLYPH_ALPHA"),
                                 ("navigation", f"NAV_{first}_GLYPH_RECOLOUR_ALPHA"),
                                 ("navigation", f"NAV_{first}_TEXT"), ("navigation", f"NAV_{first}_TEXT_ALPHA"),
                                 ("glyph", "FOOTER"), ("font", "FONT_FOOTER_PAD_TOP")],
                          asset_ref=parts[0][2][3] if parts else None, asset_role="glyph",
                          asset_target=f"glyph/footer/{hints[0][0]}.png" if hints else "",
                          note="Footer hints are laid out by [navigation] ALIGNMENT; individual hints are not "
                               "positioned by the theme.", group="footer"))

    # ================================================================== grid
    def _grid_geometry(self, cols: int, rows: int):
        v = self._v
        cw, rh = v("grid", "COLUMN_WIDTH"), v("grid", "ROW_HEIGHT")
        cpad, rpad = v("grid", "COLUMN_PADDING"), v("grid", "ROW_PADDING")
        width = cols * cw if cw else 0
        height = rows * rh if rh else 0
        if v("grid", "ALIGNMENT") == 0:
            x, y = v("grid", "LOCATION_X"), v("grid", "LOCATION_Y")
        else:
            x, y = self._align_rect(v("grid", "ALIGNMENT"), width, height, v("grid", "ALIGNMENT_X_OFFSET"),
                                    v("grid", "ALIGNMENT_Y_OFFSET"))
        return QRectF(x, y, width, height), cw, rh, cpad, rpad

    def _align_rect(self, align: int, w: float, h: float, ox: float, oy: float) -> tuple[float, float]:
        W, H = self.r.width, self.r.height
        hx = {1: 0, 4: 0, 7: 0, 2: (W - w) / 2, 5: (W - w) / 2, 9: (W - w) / 2,
              3: W - w, 6: W - w, 8: W - w}.get(align, 0)
        vy = {1: 0, 2: 0, 3: 0, 7: (H - h) / 2, 8: (H - h) / 2, 9: (H - h) / 2,
              4: H - h, 5: H - h, 6: H - h}.get(align, 0)
        return hx + ox, vy + oy

    def _render_grid(self, p: QPainter, screen: Screen, nav: Navigator, W: int, H: int) -> None:
        v = self._v
        items = screen.items
        cols, rows = v("grid", "COLUMN_COUNT"), v("grid", "ROW_COUNT")
        n = len(items)
        carousel_count = max(cols, rows)
        carousel = (rows == 1 or cols == 1) and carousel_count > 2 and carousel_count % 2 == 1
        panel, cw, rh, cpad, rpad = self._grid_geometry(cols, rows)
        moves_by_location = v("grid", "ALIGNMENT") == 0
        grid_el = self._add(Element(
            "grid", "Grid panel", "grid", panel,
            x=[KB("grid", "LOCATION_X")] if moves_by_location else [KB("grid", "ALIGNMENT_X_OFFSET")],
            y=[KB("grid", "LOCATION_Y")] if moves_by_location else [KB("grid", "ALIGNMENT_Y_OFFSET")],
            w=[KB("grid", "COLUMN_WIDTH", 1 / max(cols, 1))], h=[KB("grid", "ROW_HEIGHT", 1 / max(rows, 1))],
            props=[("grid", k) for k in ("COLUMN_COUNT", "ROW_COUNT", "COLUMN_WIDTH", "ROW_HEIGHT",
                                          "COLUMN_PADDING", "ROW_PADDING", "LOCATION_X", "LOCATION_Y", "ALIGNMENT",
                                          "BACKGROUND", "BACKGROUND_ALPHA", "NAVIGATION_TYPE")],
            note=("Carousel mode: one row/column with an odd count > 2. " if carousel else "")
            + "Resizing the panel changes COLUMN_WIDTH / ROW_HEIGHT."))
        if not self._hidden("grid"):
            self._fill_bg(p, panel, 0, v("grid", "BACKGROUND"), v("grid", "BACKGROUND_ALPHA"))
        cur = nav.index
        if carousel:
            slots = []
            for i in range(carousel_count):
                idx = (cur + i - carousel_count // 2) % n
                col = 0 if cols == 1 else i
                row = 0 if rows == 1 else i
                slots.append((idx, col, row, i == carousel_count // 2, abs(i - carousel_count // 2)))
        else:
            cur_row = cur // max(cols, 1)
            max_start = max(0, (n - 1) // cols - rows + 1)
            start_row = min(max(0, cur_row - rows + 1), max_start)
            slots = []
            for k in range(cols * rows):
                idx = start_row * cols + k
                if idx >= n:
                    break
                slots.append((idx, k % cols, k // cols, idx == cur, 0))
        fade = v("grid", "CAROUSEL_FADE")
        panel_font = self._font("panel", grid=True)
        first_cell = True
        free = self._layout()
        zoom = free.focus_zoom if free and not carousel else 0
        full_names = layout_json.full_names(free)
        gap = v("grid", "LAYOUT_SLOT_GAP") if carousel else 0
        page = cur // 4 * W if self.style is not None and self.style.key == "paged" else 0
        if self.style is not None:
            self.notes.append(f"Menu style: {self.style.title}")
        elif free:
            self.notes.append(f"Free layout: {free.ref.split('>')[-1]}")
        drawn: list = []
        for slot_i, (idx, col, row, focused, distance) in enumerate(slots):
            it = items[idx]
            cell_w, cell_h = v("grid", "CELL_WIDTH"), v("grid", "CELL_HEIGHT")
            track_x = panel.left() + col * (cw + cpad)
            track_y = panel.top() + row * (rh + rpad)
            calign, ralign = v("grid", "CELL_COLUMN_ALIGN", 1), v("grid", "CELL_ROW_ALIGN", 1)
            cx = track_x + {0: 0, 2: cw - cell_w}.get(calign, (cw - cell_w) / 2)
            cy = track_y + {0: 0, 2: rh - cell_h}.get(ralign, (rh - cell_h) / 2)
            cell = QRectF(cx, cy, cell_w, cell_h)
            el_id = f"grid.cell.{it.glyph or idx}"
            raw = layout_json.entry_data(free, it.glyph, slot_i, carousel) if free else None
            entry = layout_json.resolve_entry(raw, free.data, cell_w, cell_h, v("grid", "CELL_RADIUS")) \
                if raw is not None else None
            img_ref, foc_ref = self._grid_item_images(screen, it)
            art_ref = art_img = None
            if entry is not None and entry.art:
                art_ref = self._cell_art(it.glyph, entry.art, focused)
                art_img = self._image(art_ref)
            target = (f"{self.r.choice.folder + '/' if self.r.choice.folder else ''}image/grid/"
                      f"{self.module}/{it.glyph}.png") if screen.module == "muxlaunch" else ""
            if screen.module != "muxlaunch" and screen.catalogue:   # the item's own catalogue file
                target = f"catalogue/{screen.catalogue}/grid/{it.catalogue or it.label}.png"
            if entry is not None:
                if carousel and entry.opacity <= 0:
                    continue                       # only there to slide in on the device
                cell = QRectF(panel.left() + entry.x + gap * (slot_i - carousel_count // 2) - page,
                              panel.top() + entry.y, entry.w, entry.h)
                if art_img is not None:
                    img_ref, foc_ref = art_ref, None
                    target = (f"{self.r.choice.folder + '/' if self.r.choice.folder else ''}image/menu/"
                              f"{self.module}/{it.glyph}.png")
                slots_mode = free.mode == "slots"
                sec = layout_json.entry_section(slot_i if slots_mode else it.glyph, slots_mode)

                def lb(key, val, _sec=sec):
                    return [KB(_sec, key, target=free.target, base=val)] if free.editable else []
                binds = dict(x=lb("x", entry.x), y=lb("y", entry.y), w=lb("w", entry.w), h=lb("h", entry.h))
                file_name = free.ref.split(">")[-1]
                note = f"Placed by {file_name}" + (f" (theme.json, {free.module})" if free.module else "")
                if self.style is not None:
                    note = f"Placed by the {self.style.title} menu style."
                elif entry.unsupported:
                    note += "\nNot drawn by the editor: " + ", ".join(entry.unsupported)
                warning = ""
            else:
                binds = dict(w=[KB("grid", "CELL_WIDTH")], h=[KB("grid", "CELL_HEIGHT")])
                note = "All cells share CELL_WIDTH/HEIGHT; dragging a cell edge resizes every cell."
                warning = ""
            self._add(Element(el_id, f"Grid cell: {it.short or it.label}", "cell", cell, **binds,
                              props=[("grid", k) for k in (
                                  "CELL_WIDTH", "CELL_HEIGHT", "CELL_RADIUS", "CELL_BORDER_WIDTH",
                                  "CELL_IMAGE_PADDING_TOP", "CELL_TEXT_PADDING_BOTTOM", "CELL_TEXT_PADDING_SIDE",
                                  "CELL_SHADOW", "CELL_SHADOW_WIDTH")]
                              + [("grid", f"CELL_{s}_{k}") for s in (("FOCUS",) if focused else ("DEFAULT",))
                                 for k in ("BACKGROUND", "BACKGROUND_ALPHA", "BACKGROUND_GRADIENT_COLOR",
                                           "BACKGROUND_GRADIENT_DIRECTION", "BORDER", "BORDER_ALPHA", "TEXT",
                                           "TEXT_ALPHA", "IMAGE_ALPHA", "IMAGE_RECOLOUR", "IMAGE_RECOLOUR_ALPHA")],
                              asset_ref=(foc_ref if focused and foc_ref else img_ref),
                              asset_role="cellart" if art_img is not None else "grid", asset_target=target,
                              note=note, warning=warning, group="grid"))
            if self._hidden(el_id) or self._hidden("grid"):
                continue
            opacity = 1.0
            if carousel and not focused and fade > 0:
                opacity = max(0, 100 - fade * distance) / 100
            if entry is not None and entry.opacity < 255:
                opacity *= max(0, entry.opacity) / 255
            drawn.append((focused, cell, it, img_ref, foc_ref, opacity, entry, art_img))
            first_cell = False
        # the highlighted cell is drawn last (the frontend moves it to the foreground)
        for focused, cell, it, img_ref, foc_ref, opacity, entry, art_img in sorted(drawn, key=lambda d: d[0]):
            p.save()
            p.setOpacity(opacity)
            c = cell.center()
            scale = zoom / 100 if focused and zoom > 0 and self.opts.preview else 1.0
            three_d = entry is not None and entry.three_d
            angle = entry.angle if entry is not None and not three_d else 0
            if scale != 1.0 or angle:
                p.translate(c)
                p.rotate(angle)
                p.scale(scale, scale)
                p.translate(-c)
            font = panel_font if entry is None or entry.text_size in (100, 0) else \
                self._font("panel", grid=True, scale=entry.text_size)
            name = it.label if full_names else it.short or it.label

            def draw(q, _a=(cell, it, focused, img_ref, foc_ref, font, entry, art_img, name)):
                self._draw_cell(q, *_a)
            if three_d:
                self._draw_tilted(p, cell, entry, draw)
            else:
                draw(p)
            p.restore()
        if page or (self.style is not None and self.style.key == "paged"):
            self._page_dots(p, next((d[1] for d in drawn), None), cur // 4, W)

    def _page_dots(self, p: QPainter, first: QRectF | None, page: int, W: int) -> None:
        """muxlaunch.c paged_update(): two dots under the items."""
        if first is None:
            return
        p.save()
        p.setPen(Qt.NoPen)
        for i in range(2):
            p.setBrush(qcolor(self._v("grid", "CELL_FOCUS_BACKGROUND"), 255 if i == page else 102))
            p.drawEllipse(QRectF(W / 2 - 5 + i * 20 - 10, first.bottom() + 13, 10, 10))
        p.restore()

    def _draw_tilted(self, p: QPainter, cell: QRectF, entry, draw) -> None:
        """lv_draw_sdl_layer.c: the cell as a flat picture turned in space, with its mirror image below."""
        m = p.worldTransform()
        s = max(1.0, min(3.0, math.hypot(m.m11(), m.m12())))
        pad = 4 + max(0, self._v("grid", "CELL_SHADOW_WIDTH")) + max(abs(self._v("grid", "CELL_SHADOW_X_OFFSET")),
                                                                     abs(self._v("grid", "CELL_SHADOW_Y_OFFSET")))
        area = cell.adjusted(-pad, -pad, pad, pad)
        layer = QImage(max(1, round(area.width() * s)), max(1, round(area.height() * s)),
                       QImage.Format_ARGB32_Premultiplied)
        layer.fill(Qt.transparent)
        q = QPainter(layer)
        q.setRenderHints(p.renderHints())
        q.scale(s, s)
        q.translate(-area.topLeft())
        draw(q)
        q.end()
        project = tilt_projection(cell, entry)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        def put(img: QImage, r: QRectF) -> None:
            src = QPolygonF([QPointF(0, 0), QPointF(img.width(), 0), QPointF(img.width(), img.height()),
                             QPointF(0, img.height())])
            dst = QPolygonF([project(x, y) for x, y in ((r.left(), r.top()), (r.right(), r.top()),
                                                        (r.right(), r.bottom()), (r.left(), r.bottom()))])
            t = QTransform.quadToQuad(src, dst)
            if t is not None:
                p.save()
                p.setTransform(t, True)
                p.drawImage(0, 0, img)
                p.restore()
        if entry.reflect:
            h = cell.height() * 0.4
            part = layer.copy(round(pad * s), round((pad + cell.height() - h) * s), round(cell.width() * s),
                              max(1, round(h * s))).transformed(QTransform.fromScale(1, -1))
            q = QPainter(part)
            q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            g = QLinearGradient(0, 0, 0, part.height())
            g.setColorAt(0, QColor(0, 0, 0, entry.reflect))
            g.setColorAt(1, QColor(0, 0, 0, 0))
            q.fillRect(part.rect(), g)
            q.end()
            put(part, QRectF(cell.left(), cell.bottom(), cell.width(), h))
        put(layer, area)
        p.restore()

    def _cell_art(self, item: str, mode: str, focused: bool) -> str | None:
        """cell_art.c: image/menu/<screen>/<item>.png. With a named menu style, "cover" also accepts wallpapers."""
        def find(kind: str, el: str) -> str | None:
            return self.r.element_image(self.module, kind, el, el, "png")
        normal = find("menu", item)
        if mode == "native":
            return (focused and normal and find("menu", f"{item}_focused")) or normal
        return normal or (find("wall", item) if self._v("misc", "MENU_STYLE_NAME", "")
                          and not (self.style is not None and menu_style.has_card_art(self.r)) else None)

    def _grid_item_images(self, screen: Screen, it) -> tuple[str | None, str | None]:
        """grid.c update_grid_image_paths(): catalogue art by folder name, then system name, then default.

        Explore Content and Collections show an empty cell when nothing matches (no glyph fallback there);
        Applications use the app's own glyph, which lives outside the theme, so the item glyph stands in."""
        if screen.module == "muxlaunch" or not screen.catalogue:
            return self.r.grid_images(screen.module, it.glyph)
        if screen.catalogue == "Application":
            name = it.catalogue or "app"
            img = self.r.catalogue_image("Application", name)
            foc = self.r.catalogue_image("Application", f"{name}_focused", fallback="default_focused")
            if img is None:
                img = self.r.glyph_icon(screen.module, it.glyph)
            return img, foc or img
        names = [n for n in (it.catalogue or it.label, it.system) if n]
        img = self.r.catalogue_image(screen.catalogue, names)
        foc = self.r.catalogue_image(screen.catalogue, [f"{n}_focused" for n in names], fallback="default_focused")
        return img, foc or img

    def _draw_cell(self, p: QPainter, cell: QRectF, it, focused: bool, img_ref, foc_ref,
                   font: FontHandle, entry=None, art: QImage | None = None, name: str = "") -> None:
        v = self._v
        st = "FOCUS" if focused else "DEFAULT"
        if art is not None and entry.art == "native":       # the picture replaces the whole cell
            c = cell.center()
            p.drawImage(QPointF(c.x() - art.width() // 2, c.y() - art.height() // 2), art)
            return
        cover = entry is not None and entry.art == "cover"  # square cells without border or shadow (cell_art.c)
        radius = 0 if cover else entry.radius if entry is not None else v("grid", "CELL_RADIUS")
        if not cover and (entry is None or entry.shadow):
            self._shadow(p, cell, radius, v("grid", "CELL_SHADOW_WIDTH"), v("grid", "CELL_SHADOW"),
                         v("grid", "CELL_SHADOW_X_OFFSET"), v("grid", "CELL_SHADOW_Y_OFFSET"))
        shape = QPainterPath()                              # a picture cell may lean (parallelogram)
        if cover:
            lean = min(abs(entry.slant), cell.width() - 1)
            top, bottom = (lean, 0) if entry.slant > 0 else (0, lean)
            face = cell.width() - lean
            shape.addPolygon(QPolygonF([cell.topLeft() + QPointF(x, y) for x, y in (
                (top, 0), (top + face, 0), (bottom + face, cell.height()), (bottom, cell.height()))]))
            shape.closeSubpath()
        if art is not None:
            p.save()
            p.setClipPath(shape, Qt.IntersectClip)
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            aw = max(cell.width(), art.width() * cell.height() / max(1, art.height()))
            p.drawImage(QRectF(cell.center().x() - aw / 2, cell.top(), aw, cell.height()), art)
            p.restore()
        elif cover:
            p.fillPath(shape, qcolor(v("grid", f"CELL_{st}_BACKGROUND"), v("grid", f"CELL_{st}_BACKGROUND_ALPHA")))
        else:
            self._fill_bg(p, cell, radius, v("grid", f"CELL_{st}_BACKGROUND"),
                      v("grid", f"CELL_{st}_BACKGROUND_ALPHA"),
                      v("grid", f"CELL_{st}_BACKGROUND_GRADIENT_COLOR"),
                      v("grid", f"CELL_{st}_BACKGROUND_GRADIENT_START"),
                      v("grid", f"CELL_{st}_BACKGROUND_GRADIENT_STOP"),
                      v("grid", f"CELL_{st}_BACKGROUND_GRADIENT_DIRECTION"))
        if not cover and (entry is None or entry.border):
            self._border(p, cell, radius, v("grid", "CELL_BORDER_WIDTH"), v("grid", f"CELL_{st}_BORDER"),
                         v("grid", f"CELL_{st}_BORDER_ALPHA"))
        named = v("grid", "CELL_DEFAULT_TEXT_ALPHA") != 0 or v("grid", "CELL_FOCUS_TEXT_ALPHA") != 0
        label = entry.label if entry is not None else ""
        if label == "none":
            named = False
        rt = self.opts.device.glyph_size_grid
        gsize = v("glyph", "GRID") if rt == -2 else rt
        if entry is not None and entry.glyph > 0:
            gsize = entry.glyph
        if gsize > 0:
            box = (gsize, gsize)
        elif gsize == 0:
            box = (int(cell.width() * 3 / 4), int(cell.height() * 3 / 4))
        else:
            box = None
        pad_top = v("grid", "CELL_IMAGE_PADDING_TOP")
        refs = [] if art is not None else [img_ref] + ([foc_ref] if focused and foc_ref and foc_ref != img_ref else [])
        for i, ref in enumerate(refs):
            if not ref:
                continue
            is_svg = ref.lower().endswith(".svg")
            img = self._image(ref, box if (is_svg and box) else None)
            if img is None or img.isNull():
                continue
            nat_w, nat_h = img.width(), img.height()
            if not is_svg and box:
                scale = min(box[0] / nat_w, box[1] / nat_h)
            else:
                scale = 1.0
            if label == "beside":
                pad = cell.height() / 6
                nat = QRectF(cell.left() + pad, cell.top() + (cell.height() - nat_h) / 2, nat_w, nat_h)
            elif label in ("below", "none"):
                nat = QRectF(cell.left() + (cell.width() - nat_w) / 2, cell.top() + (cell.height() - nat_h) / 2,
                             nat_w, nat_h)
            elif named:
                nat = QRectF(cell.left() + (cell.width() - nat_w) / 2, cell.top() + pad_top, nat_w, nat_h)
            else:
                nat = QRectF(cell.left() + (cell.width() - nat_w) / 2, cell.top() + (cell.height() - nat_h) / 2 + pad_top,
                             nat_w, nat_h)
            c = nat.center()
            rect = QRectF(c.x() - nat_w * scale / 2, c.y() - nat_h * scale / 2, nat_w * scale, nat_h * scale)
            p.save()
            if entry is None or entry.glyph <= min(entry.w, entry.h):      # a larger glyph may stick out
                p.setClipPath(self._rounded(cell, radius), Qt.IntersectClip)
            self._draw_image(p, img, rect, v("grid", f"CELL_{st}_IMAGE_ALPHA", 255),
                             v("grid", f"CELL_{st}_IMAGE_RECOLOUR"), v("grid", f"CELL_{st}_IMAGE_RECOLOUR_ALPHA"))
            p.restore()
        if entry is not None and entry.text and entry.art == "cover" and label != "none":
            if focused:
                self._slice_text(p, cell, entry, font, name)
            return
        if named:
            side = v("grid", "CELL_TEXT_PADDING_SIDE")
            bottom = v("grid", "CELL_TEXT_PADDING_BOTTOM")
            text_rect = QRectF(cell.left() + side, cell.top(), cell.width() - 2 * side, cell.height() - bottom)
            mode = "wrap" if v("grid", "CELL_LABEL_LONG_MODE", 0) == 0 else "dot"
            if label in ("below", "beside"):           # free layout label placement (grid_layout.c)
                if label == "below":
                    lw, gap = entry.label_width, entry.label_gap
                    text_rect = QRectF(cell.center().x() - lw / 2, cell.bottom() + gap, lw, font.line_height * 2)
                    valign = "top"
                else:
                    pad = cell.height() / 6
                    glyph = entry.glyph if entry.glyph > 0 else cell.height() * 3 / 5
                    text_rect = QRectF(cell.left() + glyph + pad * 2, cell.top(), cell.width() - glyph - pad * 3,
                                       cell.height())
                    valign = "center"
                self._text(p, font, text_rect, name, v("grid", f"CELL_{st}_TEXT"),
                           v("grid", f"CELL_{st}_TEXT_ALPHA"), align=2 if label == "below" else 1, mode="dot",
                           valign=valign)
                return
            self._text(p, font, text_rect, name, v("grid", f"CELL_{st}_TEXT"),
                       v("grid", f"CELL_{st}_TEXT_ALPHA"), align=2, mode=mode, valign="bottom",
                       line_space=v("grid", "CELL_TEXT_LINE_SPACING"))

    def _slice_text(self, p: QPainter, cell: QRectF, entry, font: FontHandle, name: str) -> None:
        """grid_layout.c slice_label(): the full name in white on a dark strip, following the lean."""
        length = max(16, int(entry.h * 0.7) if abs(entry.text_angle) > 45 else entry.w - abs(entry.slant) - 16)
        h = font.line_height + 8
        lean = entry.slant * (0.5 - (entry.text_y / entry.h if entry.h else 0.5))
        c = QPointF(cell.center().x() + lean + entry.text_x, cell.top() + entry.text_y)
        box = QRectF(-length / 2, -h / 2, length, h)
        p.save()
        p.setClipRect(cell, Qt.IntersectClip)
        p.translate(c)
        p.rotate(-entry.text_angle)
        self._fill_bg(p, box, 6, 0, entry.text_bg)
        self._text(p, font, box.adjusted(8, 4, -8, -4), name, 0xFFFFFF, 255, align=2)
        p.restore()

    def _label_cannot_fit(self) -> bool:
        """True when the theme targets a release without fit-to-text grid labels (2606 and older)."""
        from ..core.versions import targets_release
        try:
            return targets_release(self.r.target_version())
        except Exception:  # noqa: BLE001
            return False

    def _render_current_label(self, p: QPainter, screen: Screen, nav: Navigator, W: int, H: int) -> None:
        v = self._v
        item = nav.focused_item()
        if not item or layout_json.full_names(self._layout()):
            return
        text_alpha = v("grid", "CURRENT_ITEM_LABEL_TEXT_ALPHA")
        bg_alpha = v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_ALPHA")
        border_alpha = v("grid", "CURRENT_ITEM_LABEL_BORDER_ALPHA")
        font = self._font("panel", grid=True)
        pl, pr = v("grid", "CURRENT_ITEM_LABEL_TEXT_PADDING_LEFT"), v("grid", "CURRENT_ITEM_LABEL_TEXT_PADDING_RIGHT")
        pt, pb = v("grid", "CURRENT_ITEM_LABEL_TEXT_PADDING_TOP"), v("grid", "CURRENT_ITEM_LABEL_TEXT_PADDING_BOTTOM")
        w, h = v("grid", "CURRENT_ITEM_LABEL_WIDTH"), v("grid", "CURRENT_ITEM_LABEL_HEIGHT")
        # MustardOS 2606 (LVGL 8) cannot fit the label to its text: with 0 the panel collapses to its padding
        # and the text is clipped away.  2612 sizes it to the text.
        collapsed = (w == 0 or h == 0) and self._label_cannot_fit()
        if w == 0:
            w = pl + pr if collapsed else min(W, font.width(item.label) + pl + pr)
        if h == 0:
            if collapsed:
                h = pt + pb
            else:
                lines = font.wrap(item.label, max(1, w - pl - pr))
                h = font.line_height * len(lines) + pt + pb
        x, y = self._align_rect(v("grid", "CURRENT_ITEM_LABEL_ALIGNMENT", 5), w, h,
                                v("grid", "CURRENT_ITEM_LABEL_OFFSET_X"), v("grid", "CURRENT_ITEM_LABEL_OFFSET_Y"))
        rect = QRectF(x, y, w, h)
        keys = ("ALIGNMENT", "WIDTH", "HEIGHT", "OFFSET_X", "OFFSET_Y", "RADIUS", "BORDER_WIDTH", "BORDER",
                "BORDER_ALPHA", "BACKGROUND", "BACKGROUND_ALPHA", "TEXT", "TEXT_ALPHA", "TEXT_ALIGNMENT")
        self._add(Element("grid.label", "Current item label", "label",
                          rect if rect.width() >= 8 and rect.height() >= 8
                          else QRectF(x, y, max(rect.width(), 8), max(rect.height(), 8)),
                          x=[KB("grid", "CURRENT_ITEM_LABEL_OFFSET_X")], y=[KB("grid", "CURRENT_ITEM_LABEL_OFFSET_Y")],
                          w=[KB("grid", "CURRENT_ITEM_LABEL_WIDTH")] if v("grid", "CURRENT_ITEM_LABEL_WIDTH") else [],
                          h=[KB("grid", "CURRENT_ITEM_LABEL_HEIGHT")] if v("grid", "CURRENT_ITEM_LABEL_HEIGHT") else [],
                          props=[("grid", f"CURRENT_ITEM_LABEL_{k}") for k in keys],
                          note=("Invisible on this theme's MustardOS version: a width or height of 0 makes the "
                                "label collapse (only MustardOS 2612 sizes it to the text). Set both."
                                if collapsed else "Hidden when its text, background and border alphas are all 0."),
                          group="grid"))
        if collapsed:
            if w > 0 and h > 0 and not self._hidden("grid.label"):   # the padding box still draws its background
                self._fill_bg(p, rect, v("grid", "CURRENT_ITEM_LABEL_RADIUS"),
                              v("grid", "CURRENT_ITEM_LABEL_BACKGROUND"), bg_alpha)
            return
        if self._hidden("grid.label") or (text_alpha == 0 and bg_alpha == 0 and border_alpha == 0):
            return
        radius = v("grid", "CURRENT_ITEM_LABEL_RADIUS")
        p.save()
        if self.style is not None and self.style.name_angle:
            p.translate(rect.center())
            p.rotate(-self.style.name_angle)
            p.translate(-rect.center())
        self._shadow(p, rect, radius, v("grid", "CURRENT_ITEM_LABEL_SHADOW_WIDTH"),
                     v("grid", "CURRENT_ITEM_LABEL_SHADOW"), v("grid", "CURRENT_ITEM_LABEL_SHADOW_X_OFFSET"),
                     v("grid", "CURRENT_ITEM_LABEL_SHADOW_Y_OFFSET"))
        self._fill_bg(p, rect, radius, v("grid", "CURRENT_ITEM_LABEL_BACKGROUND"), bg_alpha,
                      v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_GRADIENT_COLOR"),
                      v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_GRADIENT_START"),
                      v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_GRADIENT_STOP"),
                      v("grid", "CURRENT_ITEM_LABEL_BACKGROUND_GRADIENT_DIRECTION"))
        self._border(p, rect, radius, v("grid", "CURRENT_ITEM_LABEL_BORDER_WIDTH"),
                     v("grid", "CURRENT_ITEM_LABEL_BORDER"), border_alpha)
        inner = rect.adjusted(pl, pt, -pr, -pb)
        self._text(p, font, inner, item.label, v("grid", "CURRENT_ITEM_LABEL_TEXT"), text_alpha,
                   align=v("grid", "CURRENT_ITEM_LABEL_TEXT_ALIGNMENT", 2), mode="wrap",
                   line_space=v("grid", "CURRENT_ITEM_LABEL_TEXT_LINE_SPACING"))
        p.restore()

    # ================================================================== list
    def list_metrics(self, W: int, H: int, hh: int, fh: int) -> dict:
        """Item count/height maths from theme.c load_theme()."""
        v = self._v
        content_h = v("misc", "CONTENT_HEIGHT", H - 88)
        if content_h > H:
            content_h = H
        spacing = v("misc", "CONTENT_ITEM_SPACING", 2)
        count = max(1, v("misc", "CONTENT_ITEM_COUNT", 11))
        item_h = v("misc", "CONTENT_ITEM_HEIGHT", 0)
        if item_h > 0:
            panel = item_h + spacing
            count = max(1, content_h // panel)
        else:
            panel = content_h // count
            item_h = panel - spacing
        content_h = panel * count
        width = v("misc", "CONTENT_WIDTH", W) or W
        return {"content_h": content_h, "spacing": spacing, "count": count, "item_h": item_h, "panel": panel,
                "width": width}

    def _render_list(self, p: QPainter, screen: Screen, nav: Navigator, W: int, H: int, hh: int, fh: int) -> None:
        v = self._v
        m = self.list_metrics(W, H, hh, fh)
        align = v("misc", "CONTENT_ALIGNMENT")
        pad_left = v("misc", "CONTENT_PADDING_LEFT")
        y0 = hh + 2 + v("misc", "CONTENT_PADDING_TOP")
        if align == 1:
            x0 = (W - m["width"]) / 2 + pad_left
        elif align == 2:
            x0 = W - m["width"]
        else:
            x0 = pad_left
        content = QRectF(x0, y0, m["width"], m["content_h"])
        self._add(Element("list", "Content list", "list", content,
                          x=[KB("misc", "CONTENT_PADDING_LEFT")], y=[KB("misc", "CONTENT_PADDING_TOP")],
                          w=[KB("misc", "CONTENT_WIDTH")], h=[KB("misc", "CONTENT_HEIGHT")],
                          props=[("misc", k) for k in ("CONTENT_ITEM_COUNT", "CONTENT_ITEM_HEIGHT",
                                                        "CONTENT_ITEM_SPACING", "CONTENT_ALIGNMENT",
                                                        "CONTENT_PADDING_LEFT", "CONTENT_PADDING_TOP",
                                                        "CONTENT_WIDTH", "CONTENT_HEIGHT")],
                          note=f"{m['count']} items of {m['item_h']} px (+{m['spacing']} px spacing)."))
        items = screen.items
        if not items:
            font = self._font(None)
            msg = "No Content Found…" if screen.module == "muxplore" else "Nothing Found…"
            self._text(p, font, QRectF(0, 0, W, H), msg, v("list", "LIST_DEFAULT_TEXT"),
                       v("list", "LIST_DEFAULT_TEXT_ALPHA"), align=2)
            return
        if self._hidden("list"):
            return
        font = self._font(None)
        cur = nav.index
        count = m["count"]
        start = 0
        if len(items) > count:
            start = min(max(0, cur - count // 2), len(items) - count)
        glyph_alpha_off = v("list", "LIST_DEFAULT_GLYPH_ALPHA") == 0 and v("list", "LIST_FOCUS_GLYPH_ALPHA") == 0
        glyph_px = self._glyph_target(self.opts.device.glyph_size_list, "LIST", int(m["item_h"] * 3 / 4))
        gpl, gpr = v("list", "LIST_DEFAULT_GLYPH_PAD_LEFT"), v("list", "LIST_DEFAULT_GLYPH_PAD_RIGHT")
        text_x = gpl if glyph_alpha_off else (gpl + glyph_px + gpr if glyph_px > 0 else v("font", "FONT_LIST_PAD_LEFT"))
        radius = min(v("list", "LIST_DEFAULT_RADIUS"), m["item_h"] // 2)
        styled, fit = self.style is not None, bool(v("misc", "CONTENT_SIZE_TO_CONTENT"))
        for slot in range(min(count, len(items) - start)):
            idx = start + slot
            it = items[idx]
            focused = idx == cur
            st = "FOCUS" if focused else "DEFAULT"
            rect = QRectF(x0, y0 + slot * m["panel"], m["width"], m["item_h"])
            # apply_size_to_content() skips rows with more than a label and a glyph: value rows
            # (INIT_VALUE_ITEM) and the paged section header (list_frame.c) stay full width
            if fit and not (it.value or it.value_row) and it.kind != "section":
                fw = min(m["width"], text_x + font.width(it.label) + v("font", "FONT_LIST_PAD_RIGHT"))
                rect.setLeft({1: (W - fw) / 2 + pad_left, 2: W - fw - (max(pad_left, 10) if styled else 0)}.get(align, x0))
                rect.setWidth(fw)
            el_id = f"list.item.{slot}"
            gfolder = ("section", "left") if it.kind == "section" else (self.module, it.glyph)
            self._add(Element(el_id, f"List item: {it.label}", "item", rect,
                              h=[KB("misc", "CONTENT_ITEM_HEIGHT")] if v("misc", "CONTENT_ITEM_HEIGHT") > 0 else [],
                              props=[("list", f"LIST_{st}_{k}") for k in (
                                  "BACKGROUND", "BACKGROUND_ALPHA", "GRADIENT_START", "GRADIENT_STOP",
                                  "GRADIENT_DIRECTION", "BORDER_WIDTH", "BORDER_SIDE", "INDICATOR",
                                  "INDICATOR_ALPHA", "TEXT", "TEXT_ALPHA", "GLYPH_ALPHA", "GLYPH_RECOLOUR",
                                  "GLYPH_RECOLOUR_ALPHA")] + [("list", "LIST_DEFAULT_RADIUS"),
                                                              ("list", "LIST_DEFAULT_GLYPH_PAD_LEFT"),
                                                              ("font", "FONT_LIST_PAD_TOP"),
                                                              ("misc", "CONTENT_ITEM_COUNT")],
                              asset_ref=self.r.glyph_file(*gfolder), asset_role="glyph",
                              asset_target=f"glyph/{gfolder[0]}/{gfolder[1]}.png",
                              note=("Item height comes from CONTENT_HEIGHT / CONTENT_ITEM_COUNT"
                                    if v("misc", "CONTENT_ITEM_HEIGHT") <= 0 else ""), group="list"))
            bgc = v("list", f"LIST_{st}_BACKGROUND")
            # gradient: start==255 means solid, otherwise blend toward the screen background colour
            gstart = v("list", f"LIST_{st}_GRADIENT_START")
            gdir = v("list", f"LIST_{st}_GRADIENT_DIRECTION")
            gcol = bgc if gstart == 255 else v("background", "BACKGROUND")
            self._fill_bg(p, rect, radius, bgc, v("list", f"LIST_{st}_BACKGROUND_ALPHA"), gcol, gstart,
                          v("list", f"LIST_{st}_GRADIENT_STOP"), gdir)
            self._border(p, rect, radius, v("list", f"LIST_{st}_BORDER_WIDTH", 5), v("list", f"LIST_{st}_INDICATOR"),
                         v("list", f"LIST_{st}_INDICATOR_ALPHA"), v("list", f"LIST_{st}_BORDER_SIDE", 4))
            if it.kind == "section":
                self._render_section_row(p, font, rect, it, st, glyph_px, gpl, m["item_h"])
                continue
            if not glyph_alpha_off:
                ref = self.r.glyph_file(self.module, it.glyph)
                img = self._sized_glyph(ref, glyph_px)
                if img is not None:
                    ipad = v("font", "FONT_LIST_ICON_PAD_TOP") - v("font", "FONT_LIST_ICON_PAD_BOTTOM")
                    gr = QRectF(rect.left() + gpl, rect.top() + (rect.height() - img.height()) / 2 + ipad,
                                img.width(), img.height())
                    if styled and self.style.glyph_right:
                        gr.moveRight(rect.right() - gpl)
                    self._draw_image(p, img, gr, v("list", f"LIST_{st}_GLYPH_ALPHA"),
                                     v("list", f"LIST_{st}_GLYPH_RECOLOUR"),
                                     v("list", f"LIST_{st}_GLYPH_RECOLOUR_ALPHA"))
            tpad = v("font", "FONT_LIST_PAD_TOP") - v("font", "FONT_LIST_PAD_BOTTOM")
            tr_ = QRectF(rect.left() + text_x, rect.top() + tpad, rect.width() - text_x - v("font", "FONT_LIST_PAD_RIGHT"),
                         rect.height())
            if styled:                                  # muxlaunch.c restyle_list_item()
                edge = max(v("font", "FONT_LIST_PAD_RIGHT"), 12)
                if self.style.glyph_right:
                    tr_.setLeft(rect.left() + (v("font", "FONT_LIST_PAD_RIGHT") if fit else edge))
                    tr_.setRight(rect.right() - text_x)
                elif align == 2 and not fit:
                    tr_.setRight(rect.right() - edge)
            colour_key = "LIST_DISABLED_TEXT" if it.disabled else f"LIST_{st}_TEXT"
            if it.value:                                # theme.c apply_theme_list_value(): right-aligned, same font
                vw = min(font.width(it.value), tr_.width() / 2)
                self._text(p, font, QRectF(tr_.right() - vw, tr_.top(), vw, tr_.height()), it.value,
                           v("list", f"LIST_{st}_TEXT"), v("list", f"LIST_{st}_TEXT_ALPHA"), align=3, mode="dot")
                tr_.setRight(tr_.right() - vw - 10)
            self._text(p, font, tr_, it.label, v("list", colour_key), v("list", colour_key + "_ALPHA"),
                       align=1 if fit or not styled else align + 1)

    def _render_section_row(self, p: QPainter, font, rect: QRectF, it, st: str, glyph_px: int, gpl: int,
                            item_h: int) -> None:
        """list_frame.c build_bar(): a list row with glyph/section/left, the centred page label and
        glyph/section/right (inset by the glyph padding on both sides)."""
        v = self._v
        for name in ("left", "right"):
            img = self._sized_glyph(self.r.glyph_file("section", name), glyph_px)
            if img is None:
                continue
            x = rect.left() + gpl if name == "left" else rect.right() - gpl - img.width()
            self._draw_image(p, img, QRectF(x, rect.top() + (rect.height() - img.height()) / 2,
                                            img.width(), img.height()),
                             v("list", f"LIST_{st}_GLYPH_ALPHA"), v("list", f"LIST_{st}_GLYPH_RECOLOUR"),
                             v("list", f"LIST_{st}_GLYPH_RECOLOUR_ALPHA"))
        inset = gpl + item_h
        tpad = v("font", "FONT_LIST_PAD_TOP") - v("font", "FONT_LIST_PAD_BOTTOM")
        self._text(p, font, QRectF(rect.left() + inset, rect.top() + tpad, max(0.0, rect.width() - 2 * inset),
                                   rect.height()), it.label, v("list", f"LIST_{st}_TEXT"),
                   v("list", f"LIST_{st}_TEXT_ALPHA"), align=2, mode="dot")

    def _render_box_art(self, p: QPainter, hh: int, fh: int, W: int, H: int) -> None:
        """Box art placeholder for content items (real art comes from the user's catalogue)."""
        v = self._v
        box_h = H - hh - fh - 4
        size = min(box_h, W // 3)
        rect = QRectF(W - v("image_list", "IMAGE_LIST_PAD_RIGHT") - size,
                      hh + 2 + v("image_list", "IMAGE_LIST_PAD_TOP"), size, size * 4 / 3 if size * 4 / 3 < box_h else size)
        self._add(Element("boxart", "Box art (sample)", "boxart", rect,
                          x=[KB("image_list", "IMAGE_LIST_PAD_RIGHT", -1)], y=[KB("image_list", "IMAGE_LIST_PAD_TOP")],
                          props=[("image_list", k) for k in ("IMAGE_LIST_ALPHA", "IMAGE_LIST_RADIUS",
                                                              "IMAGE_LIST_RECOLOUR", "IMAGE_LIST_RECOLOUR_ALPHA",
                                                              "IMAGE_LIST_PAD_TOP", "IMAGE_LIST_PAD_RIGHT",
                                                              "IMAGE_LIST_PAD_LEFT", "IMAGE_LIST_PAD_BOTTOM")],
                          note="Sample artwork: real box art comes from the user's catalogue, not the theme."))
        if self._hidden("boxart"):
            return
        radius = v("image_list", "IMAGE_LIST_RADIUS")
        p.save()
        p.setOpacity(v("image_list", "IMAGE_LIST_ALPHA", 255) / 255)
        path = self._rounded(rect, radius)
        p.fillPath(path, QColor(70, 70, 90, 200))
        p.setPen(QPen(QColor(255, 255, 255, 90), 2, Qt.DashLine))
        p.drawPath(path)
        p.restore()

    # ================================================================ static
    def _render_static(self, p: QPainter, ref: str, align: int, hh: int, fh: int, W: int, H: int,
                       element_name: str) -> None:
        v = self._v
        img = self._image(ref, (W, H) if ref.lower().endswith(".svg") else None)
        if img is None:
            return
        if align in (0, 1, 2, 3, 4):
            box = QRectF(0, 0, W, H)
        else:
            box = QRectF(0, hh + 2, W, H - hh - fh - 4)
        pl, pr = v("image_list", "IMAGE_LIST_PAD_LEFT"), v("image_list", "IMAGE_LIST_PAD_RIGHT")
        pt, pb = v("image_list", "IMAGE_LIST_PAD_TOP"), v("image_list", "IMAGE_LIST_PAD_BOTTOM")
        iw, ih = img.width(), img.height()
        if align in (3, 4):
            x, y = box.left() + (box.width() - iw) / 2, box.top() + (box.height() - ih) / 2
        else:
            x = box.right() - pr - iw
            if align == 0:
                y = box.bottom() - pb - ih
            elif align == 1:
                y = box.top() + (box.height() - ih) / 2
            else:
                y = box.top() + pt
        rect = QRectF(x, y, iw, ih)
        warn = ""
        if align in (3, 4) and (iw, ih) != (W, H) and (iw >= W * 0.75 or ih >= H * 0.75):
            warn = (f"Full-screen artwork is {iw}\u00d7{ih} on a {W}\u00d7{H} screen; MustardOS draws it at its "
                    "native size, centred. Replace it with a version made for this resolution.")
        elif x < -1 or y < -1:
            warn = f"Artwork ({iw}\u00d7{ih}) is larger than the {W}\u00d7{H} screen and is cut off."
        target_dir = f"{self.r.choice.folder}/image/static/{self.module}" if self.r.choice.folder \
            else f"image/static/{self.module}"
        self._add(Element("static", "Static artwork", "static", rect,
                          x=[] if align in (3, 4) else [KB("image_list", "IMAGE_LIST_PAD_RIGHT", -1)],
                          y=([KB("image_list", "IMAGE_LIST_PAD_TOP")] if align in (2, 255) else
                             [KB("image_list", "IMAGE_LIST_PAD_BOTTOM", -1)] if align == 0 else []),
                          props=[("misc", "STATIC_ALIGNMENT")] + [("image_list", k) for k in (
                              "IMAGE_LIST_ALPHA", "IMAGE_LIST_RADIUS", "IMAGE_LIST_RECOLOUR",
                              "IMAGE_LIST_RECOLOUR_ALPHA", "IMAGE_LIST_PAD_TOP", "IMAGE_LIST_PAD_RIGHT",
                              "IMAGE_LIST_PAD_BOTTOM")],
                          asset_ref=ref, asset_role="static",
                          asset_target=f"{target_dir}/{element_name if self.module == 'muxlaunch' else 'default'}.png",
                          note="Position comes from STATIC_ALIGNMENT plus the image-list paddings.",
                          warning=warn, image_rect=rect if warn else None))
        if self._hidden("static"):
            return
        self._draw_image(p, img, rect, v("image_list", "IMAGE_LIST_ALPHA", 255), v("image_list", "IMAGE_LIST_RECOLOUR"),
                         v("image_list", "IMAGE_LIST_RECOLOUR_ALPHA"), v("image_list", "IMAGE_LIST_RADIUS"))

    # =============================================================== overlays
    # ================================================================ counter / volume and brightness bar
    def _render_counter(self, p: QPainter, nav: Navigator, W: int) -> None:
        """init_ui_item_counter() (common/ui/common.c): a size-to-content label at the top, offset by the theme."""
        v = self._v
        font = self._font(None)
        text = f"{nav.index + 1}{self._v('counter', 'COUNTER_TEXT_SEPARATOR', ' / ')}" \
               f"{len(nav.screen.items)}"
        pad = v("counter", "COUNTER_PADDING_AROUND", 5)
        w, h = font.width(text) + 2 * pad, font.line_height + 2 * pad
        align, side = v("counter", "COUNTER_ALIGNMENT", 0), v("counter", "COUNTER_PADDING_SIDE", 15)
        x = (W - w) / 2 if align == 1 else (W - side - w) if align == 2 else side
        rect = QRectF(x, v("counter", "COUNTER_PADDING_TOP", 0), w, h)
        self._add(Element("counter", "Item counter", "counter", rect,
                          # LV_ALIGN_TOP_RIGHT uses x = -PADDING_SIDE: dragging right lowers the padding
                          x=[KB("counter", "COUNTER_PADDING_SIDE", -1.0 if align == 2 else 1.0)]
                          if align in (0, 2) else [],
                          y=[KB("counter", "COUNTER_PADDING_TOP")],
                          props=[("counter", k) for k in (
                              "COUNTER_ALIGNMENT", "COUNTER_PADDING_TOP", "COUNTER_PADDING_SIDE",
                              "COUNTER_PADDING_AROUND", "COUNTER_TEXT", "COUNTER_TEXT_ALPHA", "COUNTER_BACKGROUND",
                              "COUNTER_BACKGROUND_ALPHA", "COUNTER_BORDER_COLOUR", "COUNTER_BORDER_ALPHA",
                              "COUNTER_BORDER_WIDTH", "COUNTER_RADIUS", "COUNTER_TEXT_SEPARATOR",
                              "COUNTER_TEXT_FADE_TIME")],
                          note="Shown when the user turns on the folder or file counter. With a fade time it "
                               "disappears a moment after each move; the preview keeps it visible."))
        if self._hidden("counter"):
            return
        radius = v("counter", "COUNTER_RADIUS")
        self._fill_bg(p, rect, radius, v("counter", "COUNTER_BACKGROUND"), v("counter", "COUNTER_BACKGROUND_ALPHA"))
        self._border(p, rect, radius, v("counter", "COUNTER_BORDER_WIDTH"), v("counter", "COUNTER_BORDER_COLOUR"),
                     v("counter", "COUNTER_BORDER_ALPHA"))
        self._text(p, font, rect, text, v("counter", "COUNTER_TEXT", 0xFFFFFF), v("counter", "COUNTER_TEXT_ALPHA"),
                   align=2, mode="clip")

    def _render_progress_bar(self, p: QPainter, kind: str, level: int, W: int, H: int) -> None:
        """The volume / brightness panel of common/ui/common.c: a row (space evenly) of glyph and bar."""
        v = self._v
        pw, ph = v("bar", "BAR_WIDTH", W - 25), v("bar", "BAR_HEIGHT", 42)
        rect = QRectF((W - pw) / 2, v("bar", "BAR_Y_POS", H - 96), pw, ph)
        prefix = "volume" if kind == "volume" else "bright"
        step = 3 if level > 70 else 2 if level > 35 else 1 if level > 0 else 0
        ref = self.r.glyph_icon("bar", f"{prefix}_{step}")
        name = "Volume bar" if kind == "volume" else "Brightness bar"
        self._add(Element("bar", name, "bar", rect, y=[KB("bar", "BAR_Y_POS")], w=[KB("bar", "BAR_WIDTH")],
                          h=[KB("bar", "BAR_HEIGHT")],
                          props=[("bar", k) for k in (
                              "BAR_WIDTH", "BAR_HEIGHT", "BAR_Y_POS", "BAR_BACKGROUND", "BAR_BACKGROUND_ALPHA",
                              "BAR_BORDER", "BAR_BORDER_ALPHA", "BAR_RADIUS", "BAR_PROGRESS_WIDTH",
                              "BAR_PROGRESS_HEIGHT", "BAR_PROGRESS_BACKGROUND", "BAR_PROGRESS_BACKGROUND_ALPHA",
                              "BAR_PROGRESS_ACTIVE_BACKGROUND", "BAR_PROGRESS_ACTIVE_BACKGROUND_ALPHA",
                              "BAR_PROGRESS_RADIUS", "BAR_ICON", "BAR_ICON_ALPHA")],
                          asset_ref=ref, asset_role="glyph", asset_target=f"glyph/bar/{prefix}_{step}.png",
                          note=f"Shown while the user changes the {'volume' if kind == 'volume' else 'brightness'}. "
                               f"The glyph is glyph/bar/{prefix}_0 to _3 by level (here {level}%)."))
        if self._hidden("bar"):
            return
        radius = v("bar", "BAR_RADIUS", 3)
        self._fill_bg(p, rect, radius, v("bar", "BAR_BACKGROUND"), v("bar", "BAR_BACKGROUND_ALPHA"))
        self._border(p, rect, radius, 2, v("bar", "BAR_BORDER"), v("bar", "BAR_BORDER_ALPHA"))
        img = self._image(ref)
        iw = img.width() if img is not None and not img.isNull() else 0
        bw, bh = v("bar", "BAR_PROGRESS_WIDTH", W - 90), v("bar", "BAR_PROGRESS_HEIGHT", 16)
        p.save()
        p.setClipRect(rect)                                      # LVGL clips children to the panel
        inner = rect.adjusted(2, 2, -2, -2)
        gap = max(0.0, (inner.width() - iw - bw) / 3)          # LV_FLEX_ALIGN_SPACE_EVENLY
        x = inner.left() + gap
        if iw:
            self._draw_image(p, img, QRectF(x, inner.center().y() - img.height() / 2, iw, img.height()), 255,
                             v("bar", "BAR_ICON"), v("bar", "BAR_ICON_ALPHA"))
            x += iw + gap
        track = QRectF(x, inner.center().y() - bh / 2, bw, bh)
        pr = v("bar", "BAR_PROGRESS_RADIUS", 3)
        self._fill_bg(p, track, pr, v("bar", "BAR_PROGRESS_BACKGROUND"), v("bar", "BAR_PROGRESS_BACKGROUND_ALPHA"))
        if level > 0:
            self._fill_bg(p, QRectF(track.left(), track.top(), bw * min(level, 100) / 100, bh), pr,
                          v("bar", "BAR_PROGRESS_ACTIVE_BACKGROUND"), v("bar", "BAR_PROGRESS_ACTIVE_BACKGROUND_ALPHA"))
        p.restore()

    # ================================================================ charging
    def _render_charge(self, p: QPainter, nav: Navigator, W: int, H: int) -> None:
        """muxcharge.c: a full-width panel, a quarter of the screen high, centred and moved by CHARGER_Y_POS. Its
        three labels are a wrapping flex row, spaced evenly, 30 px apart at least and 15 px between lines."""
        v = self._v
        ph = H // 4
        panel = QRectF(0, (H - ph) // 2 + v("charging", "CHARGER_Y_POS"), W, ph)
        self._add(Element("charge", "Charging panel", "charge", panel, y=[KB("charging", "CHARGER_Y_POS")],
                          props=[("charging", k) for k in ("CHARGER_BACKGROUND", "CHARGER_BACKGROUND_ALPHA",
                                                           "CHARGER_TEXT", "CHARGER_TEXT_ALPHA", "CHARGER_Y_POS")],
                          note="Shown only when the device is plugged in while switched off. The background colour "
                               "also covers the whole screen, behind the wallpaper. While the device is on, charging "
                               "only changes the battery icon: tick Charging in Device Settings to see that."))
        if self._hidden("charge"):
            return
        self._fill_bg(p, panel, 0, v("charging", "CHARGER_BACKGROUND"), v("charging", "CHARGER_BACKGROUND_ALPHA"))
        font = self._font(None)
        volts = 3.4 + 0.8 * nav.status.battery / 100
        lines: list[list[tuple[str, float]]] = [[]]
        for text in (f"Capacity: {nav.status.battery}%", f"Voltage: {volts:.2f} V",
                     "Press START button to continue booting..."):
            w = font.width(text)
            if lines[-1] and sum(x for _, x in lines[-1]) + 30 * len(lines[-1]) + w > W:
                lines.append([])
            lines[-1].append((text, w))
        y = panel.top() + (ph - font.line_height * len(lines) - 15 * (len(lines) - 1)) / 2
        p.save()
        p.setClipRect(panel, Qt.IntersectClip)
        for line in lines:
            space = (W - sum(w for _, w in line) - 30 * (len(line) - 1)) / (len(line) + 1)
            x = space
            for text, w in line:
                self._text(p, font, QRectF(x, y, w, font.line_height), text, v("charging", "CHARGER_TEXT"),
                           v("charging", "CHARGER_TEXT_ALPHA"), mode="clip")
                x += w + 30 + space
            y += font.line_height + 15
        p.restore()

    # ================================================================ passcode
    def _render_rollers(self, p: QPainter, nav: Navigator, W: int, H: int, hh: int, fh: int) -> None:
        """ui_muxpass.c + theme.c apply_pass_theme(): six 80x320 rollers spaced evenly in the content area. Their
        font is always the MustardOS one at a fixed size, never the theme's."""
        from ..core.resolver import BUNDLED_FONT
        v = self._v
        align, pad = v("misc", "CONTENT_ALIGNMENT"), v("misc", "CONTENT_PADDING_LEFT")
        left, right = {1: (pad * 2, 0), 2: (0, -pad)}.get(align, (pad, 0))
        area = QRectF(0, hh + 2 + v("misc", "CONTENT_PADDING_TOP"), W, self.list_metrics(W, H, hh, fh)["content_h"])
        room = W - left - right
        rw, rh = 80, 320
        digits = nav.screen.items
        per_line = max(1, min(len(digits), int(room // rw)))
        n_lines = -(-len(digits) // per_line)
        top = area.top() + (area.height() - n_lines * rh - 2 * (n_lines - 1)) / 2
        px = 48 if W >= 1280 else 32
        font = self.cache.font(BUNDLED_FONT.read_bytes() if BUNDLED_FONT.exists() else None, BUNDLED_FONT.name, px)
        pitch = font.line_height + 24
        for i, digit in enumerate(digits):
            line, col = divmod(i, per_line)
            in_line = min(per_line, len(digits) - line * per_line)
            gap = (room - in_line * rw) / (in_line + 1)
            rect = QRectF(left + gap + col * (rw + gap), top + line * (rh + 2), rw, rh)
            focused = i == nav.index
            sel = "ROLL_SELECT_" if focused else "ROLL_"
            keys = ["ROLL_TEXT", "ROLL_TEXT_ALPHA", "ROLL_SELECT_TEXT", "ROLL_SELECT_TEXT_ALPHA", f"{sel}BACKGROUND",
                    f"{sel}BACKGROUND_ALPHA", f"{sel}RADIUS"]
            if focused:
                keys += ["ROLL_BORDER_COLOUR", "ROLL_BORDER_ALPHA", "ROLL_BORDER_RADIUS"]
            self._add(Element(f"roller.{i}", f"Passcode digit {i + 1}", "roller", rect,
                              props=[("roll", k) for k in keys],
                              note="Size, position and font are fixed by MustardOS; the theme sets colours and "
                                   "corner radii."))
            if self._hidden(f"roller.{i}"):
                continue
            p.save()
            p.setClipRect(area, Qt.IntersectClip)
            band = QRectF(rect.left(), rect.center().y() - pitch / 2, rw, pitch)
            self._fill_bg(p, band, v("roll", f"{sel}RADIUS"), v("roll", f"{sel}BACKGROUND"),
                          v("roll", f"{sel}BACKGROUND_ALPHA"))
            if focused:                                 # a 2 px outline, 5 px outside the roller
                radius = min(v("roll", "ROLL_BORDER_RADIUS"), rw / 2 + 5) + 2
                self._border(p, rect.adjusted(-7, -7, 7, 7), radius, 2, v("roll", "ROLL_BORDER_COLOUR"),
                             v("roll", "ROLL_BORDER_ALPHA"))
            p.setClipRect(rect, Qt.IntersectClip)
            value = ROLLER_VALUES.index(digit.value)
            for off in range(-3, 4):
                key = "ROLL_TEXT" if off else "ROLL_SELECT_TEXT"
                self._text(p, font, band.translated(0, off * pitch), ROLLER_VALUES[(value + off) % len(ROLLER_VALUES)],
                           v("roll", key), v("roll", f"{key}_ALPHA"), align=2, mode="clip")
            p.restore()

    # ================================================================ on-screen keyboard
    def _render_keyboard(self, p: QPainter, nav: Navigator, W: int, H: int) -> None:
        """osk.c init_osk() + ui_<screen>.c entry panel: dimmed screen, a column (centred, 5 px apart) of the text
        field, the key matrix (5/6 x 5/9 of the screen) and the keyboard's own button hints."""
        v = self._v
        ov = nav.overlay
        font = self._font(None)
        p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, 128))
        mw, mh = W * 5 // 6, H * 5 // 9
        fh = font.line_height + 12 + 4
        ftarget = self._glyph_target(self.opts.device.glyph_size_footer, "FOOTER", int(v("footer", "FOOTER_HEIGHT",
                                                                                        42) * 3 / 4))
        hints = []
        for (glyph, text) in zip(("a", "b", "x", "y"), ov.options or ["Type", "Backspace", "Cancel", "Space"]):
            nav_key = f"NAV_{glyph.upper()}"
            ga = v("navigation", f"{nav_key}_GLYPH_ALPHA", 255)
            img = self._sized_glyph(self.r.glyph_icon("footer", glyph), ftarget) if ga > 0 else None
            hints.append((img, nav_key, text))
        hint_h = max([font.line_height] + [i.height() for i, _, _ in hints if i is not None])
        total = fh + 5 + mh + 5 + hint_h
        top = (H - total) / 2
        radius = v("keyboard", "OSK_RADIUS", 3)
        field = QRectF((W - mw) / 2, top, mw, fh)
        self._fill_bg(p, field, radius, v("keyboard", "OSK_BACKGROUND"), v("keyboard", "OSK_BACKGROUND_ALPHA"))
        self._border(p, field, radius, 2, v("keyboard", "OSK_BORDER"), v("keyboard", "OSK_BORDER_ALPHA"))
        self._text(p, font, field.adjusted(8, 0, -8, 0), ov.title, v("keyboard", "OSK_TEXT", 0xFFFFFF),
                   v("keyboard", "OSK_TEXT_ALPHA", 255), align=1)
        matrix = QRectF((W - mw) / 2, field.bottom() + 5, mw, mh)
        self._fill_bg(p, matrix, radius, v("keyboard", "OSK_BACKGROUND"), v("keyboard", "OSK_BACKGROUND_ALPHA"))
        self._border(p, matrix, radius, 2, v("keyboard", "OSK_BORDER"), v("keyboard", "OSK_BORDER_ALPHA"))
        inner = matrix.adjusted(2 + 10, 2 + 10, -(2 + 5), -(2 + 5))
        layout = KEYBOARDS[ov.layout]
        gap, rows = 10, len(layout)
        rh = (inner.height() - gap * (rows - 1)) / rows
        ir = v("keyboard", "OSK_ITEM_RADIUS", 3)
        index = 0
        ov.key_rects = []
        for r, keys in enumerate(layout):
            units = [1 if ov.layout == "hex" else KEYBOARD_WIDTHS.get((r, c), 1) for c in range(len(keys))]
            unit_w = (inner.width() - gap * (len(keys) - 1)) / sum(units)
            x = inner.left()
            y = inner.top() + r * (rh + gap)
            for c, key in enumerate(keys):
                kr = QRectF(x, y, unit_w * units[c], rh)
                ov.key_rects.append(kr)
                focus = index == ov.selected
                sfx = "_FOCUS" if focus else ""
                sa = v("keyboard", f"OSK_ITEM_SHADOW_ALPHA{sfx}", 255 if not focus else 96)
                if sa > 0:
                    p.fillPath(self._rounded(kr.translated(v("keyboard", f"OSK_ITEM_SHADOW_X_OFFSET{sfx}", 2),
                                                           v("keyboard", f"OSK_ITEM_SHADOW_Y_OFFSET{sfx}", 2)), ir),
                               qcolor(v("keyboard", f"OSK_ITEM_SHADOW_COLOUR{sfx}"), sa))
                bg = "OSK_ITEM_BACKGROUND_FOCUS" if focus else "OSK_ITEM_BACKGROUND"
                bd = "OSK_ITEM_BORDER_FOCUS" if focus else "OSK_ITEM_BORDER"
                self._fill_bg(p, kr, ir, v("keyboard", bg), v("keyboard", bg + "_ALPHA", 255))
                self._border(p, kr, ir, 3 if focus else 1, v("keyboard", bd), v("keyboard", bd + "_ALPHA", 255))
                tk = "OSK_TEXT_FOCUS" if focus else "OSK_TEXT"
                self._text(p, font, kr, key, v("keyboard", tk, 0xFFFFFF), v("keyboard", tk + "_ALPHA", 255),
                           align=2, mode="clip")
                x += kr.width() + gap
                index += 1
        # button hints: glyph + label pairs, 7 px apart inside a pair, 23 px between pairs, centred
        widths = [((img.width() + 7) if img is not None else 0) + font.width(text) for img, _, text in hints]
        x = (W - (sum(widths) + 23 * (len(hints) - 1))) / 2
        hy = matrix.bottom() + 5
        for (img, nav_key, text), w in zip(hints, widths):
            if img is not None:
                self._draw_image(p, img, QRectF(x, hy + (hint_h - img.height()) / 2, img.width(), img.height()),
                                 v("navigation", f"{nav_key}_GLYPH_ALPHA", 255), v("navigation", f"{nav_key}_GLYPH", 0),
                                 v("navigation", f"{nav_key}_GLYPH_RECOLOUR_ALPHA", 255))
                x += img.width() + 7
            self._text(p, font, QRectF(x, hy, font.width(text) + 1, hint_h), text, v("keyboard", "OSK_TEXT", 0xFFFFFF),
                       v("keyboard", "OSK_TEXT_ALPHA", 255), align=1, mode="clip")
            x += font.width(text) + 23
        self._add(Element("keyboard", "On-screen keyboard", "keyboard", field.united(matrix),
                          props=[("keyboard", k) for k in (
                              "OSK_BACKGROUND", "OSK_BACKGROUND_ALPHA", "OSK_BORDER", "OSK_BORDER_ALPHA", "OSK_RADIUS",
                              "OSK_TEXT", "OSK_TEXT_ALPHA", "OSK_TEXT_FOCUS", "OSK_TEXT_FOCUS_ALPHA",
                              "OSK_ITEM_BACKGROUND", "OSK_ITEM_BACKGROUND_ALPHA", "OSK_ITEM_BACKGROUND_FOCUS",
                              "OSK_ITEM_BACKGROUND_FOCUS_ALPHA", "OSK_ITEM_BORDER", "OSK_ITEM_BORDER_ALPHA",
                              "OSK_ITEM_BORDER_FOCUS", "OSK_ITEM_BORDER_FOCUS_ALPHA", "OSK_ITEM_RADIUS",
                              "OSK_ITEM_SHADOW_COLOUR", "OSK_ITEM_SHADOW_ALPHA", "OSK_ITEM_SHADOW_X_OFFSET",
                              "OSK_ITEM_SHADOW_Y_OFFSET", "OSK_ITEM_SHADOW_COLOUR_FOCUS", "OSK_ITEM_SHADOW_ALPHA_FOCUS",
                              "OSK_ITEM_SHADOW_X_OFFSET_FOCUS", "OSK_ITEM_SHADOW_Y_OFFSET_FOCUS")],
                          note="Size and layout are fixed by MustardOS (5/6 of the screen wide, 5/9 high); the "
                               "theme sets colours, borders, radii and key shadows. Arrow keys move the focus."))

    def _render_overlay(self, p: QPainter, nav: Navigator, W: int, H: int) -> None:
        v = self._v
        ov = nav.overlay
        font = self._font(None)
        if ov.kind == "keyboard":
            self._render_keyboard(p, nav, W, H)
        elif ov.kind == "help":
            p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, 155))
            rect = QRectF(W * 0.05, H * 0.05, W * 0.9, H * 0.9)
            radius = v("help", "HELP_RADIUS")
            self._fill_bg(p, rect, radius, v("help", "HELP_BACKGROUND"), v("help", "HELP_BACKGROUND_ALPHA"))
            self._border(p, rect, radius, 2, v("help", "HELP_BORDER"), v("help", "HELP_BORDER_ALPHA"))
            hfont = self._font("header")
            inner = rect.adjusted(16, 12, -16, -12)
            tb = self._text(p, hfont, QRectF(inner.left(), inner.top(), inner.width(), hfont.line_height),
                            ov.title, v("help", "HELP_TITLE"), 255, align=2)
            self._text(p, font, QRectF(inner.left(), tb.bottom() + 12, inner.width(), inner.height() - 40),
                       ov.text, v("help", "HELP_CONTENT"), 255, align=1, mode="wrap", valign="top")
            self._add(Element("help", "Help window", "help", rect,
                              props=[("help", k) for k in ("HELP_BACKGROUND", "HELP_BACKGROUND_ALPHA", "HELP_BORDER",
                                                            "HELP_BORDER_ALPHA", "HELP_CONTENT", "HELP_TITLE",
                                                            "HELP_RADIUS")]))
        elif ov.kind == "dialog":
            p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, v("dialogue", "DIALOGUE_DIM_ALPHA", 128)))
            w, h = W * 0.7, H * 0.4
            rect = QRectF((W - w) / 2, (H - h) / 2, w, h)
            radius = v("dialogue", "DIALOGUE_RADIUS_MAIN")
            self._shadow(p, rect, radius, 8, v("dialogue", "DIALOGUE_SHADOW_COLOUR"),
                         v("dialogue", "DIALOGUE_SHADOW_X_OFFSET"), v("dialogue", "DIALOGUE_SHADOW_Y_OFFSET"),
                         v("dialogue", "DIALOGUE_SHADOW_ALPHA", 255))
            self._fill_bg(p, rect, radius, v("dialogue", "DIALOGUE_BACKGROUND"), v("dialogue", "DIALOGUE_BACKGROUND_ALPHA"))
            self._border(p, rect, radius, 2, v("dialogue", "DIALOGUE_BORDER"), v("dialogue", "DIALOGUE_BORDER_ALPHA"))
            inner = rect.adjusted(16, 12, -16, -12)
            self._text(p, font, QRectF(inner.left(), inner.top(), inner.width(), font.line_height), ov.title,
                       v("dialogue", "DIALOGUE_TITLE"), 255, align=2)
            self._text(p, font, QRectF(inner.left(), inner.top() + font.line_height + 8, inner.width(),
                                       font.line_height * 2), ov.text, v("dialogue", "DIALOGUE_CONTENT"), 255,
                       align=2, mode="wrap", valign="top")
            ow = inner.width() / max(1, len(ov.options))
            for i, opt in enumerate(ov.options):
                orect = QRectF(inner.left() + i * ow + 8, inner.bottom() - font.line_height - 12, ow - 16,
                               font.line_height + 8)
                sel = i == ov.selected
                if sel:
                    self._fill_bg(p, orect, v("dialogue", "DIALOGUE_RADIUS_SELECTED"), v("dialogue", "DIALOGUE_SELECTION"),
                                  v("dialogue", "DIALOGUE_SELECTION_ALPHA"))
                self._text(p, font, orect, opt, v("dialogue", "DIALOGUE_OPTION") if sel else
                           v("dialogue", "DIALOGUE_CONTENT"), 255, align=2)
            self._add(Element("dialog", "Dialog", "dialog", rect,
                              props=[("dialogue", k) for k in ("DIALOGUE_BACKGROUND", "DIALOGUE_BACKGROUND_ALPHA",
                                                                "DIALOGUE_BORDER", "DIALOGUE_TITLE", "DIALOGUE_CONTENT",
                                                                "DIALOGUE_OPTION", "DIALOGUE_SELECTION",
                                                                "DIALOGUE_RADIUS_MAIN", "DIALOGUE_DIM_ALPHA")],
                              note="Dialog size is fixed by the frontend; only colours/radii are themeable."))
        else:
            mw = min(W - 40, font.width(ov.text) + 48)
            mh = font.line_height + v("font", "FONT_MESSAGE_PAD_TOP") + v("font", "FONT_MESSAGE_PAD_BOTTOM") + 16
            rect = QRectF((W - mw) / 2, (H - mh) / 2, mw, mh)
            radius = v("notification", "MSG_RADIUS")
            self._fill_bg(p, rect, radius, v("notification", "MSG_BACKGROUND"), v("notification", "MSG_BACKGROUND_ALPHA"))
            self._border(p, rect, radius, 2, v("notification", "MSG_BORDER"), v("notification", "MSG_BORDER_ALPHA"))
            self._text(p, font, rect, ov.text, v("notification", "MSG_TEXT"), v("notification", "MSG_TEXT_ALPHA"), align=2)
            self._add(Element("message", "Notification", "message", rect,
                              props=[("notification", k) for k in ("MSG_BACKGROUND", "MSG_BACKGROUND_ALPHA",
                                                                    "MSG_BORDER", "MSG_BORDER_ALPHA", "MSG_RADIUS",
                                                                    "MSG_TEXT", "MSG_TEXT_ALPHA")]))


def render_to_image(resolver: ThemeResolver, nav: Navigator, options: RenderOptions | None = None,
                    cache: AssetCache | None = None, scale_to_device: bool = False) -> tuple[QImage, RenderResult]:
    """Render a screen into a QImage (theme resolution, optionally scaled to the device)."""
    img = QImage(resolver.width, resolver.height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.black)
    p = QPainter(img)
    res = Renderer(cache).render(p, resolver, nav, options)
    p.end()
    if scale_to_device and (resolver.device_w, resolver.device_h) != (resolver.width, resolver.height):
        img = img.scaled(resolver.device_w, resolver.device_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return img, res
