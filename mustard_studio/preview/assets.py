"""Image and font loading for the preview, with caching keyed by content."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QRectF, Qt, QPointF
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter,
                           QRawFont)
from PySide6.QtSvg import QSvgRenderer

from .lvgl_font import LvglFont, LvglFontError


class AssetCache:
    """Caches decoded images/fonts by (reference, content hash)."""

    def __init__(self):
        self._images: dict[tuple, QImage] = {}
        self._fonts: dict[tuple, "FontHandle"] = {}
        self._lvgl: dict[str, LvglFont] = {}
        self._qt_families: dict[str, str] = {}

    def clear(self) -> None:
        self._images.clear()
        self._fonts.clear()

    @staticmethod
    def _key(data: bytes) -> str:
        return hashlib.blake2b(data, digest_size=12).hexdigest()

    # ------------------------------------------------------------------ images
    def image(self, data: bytes, name: str, size: tuple[int, int] | None = None) -> QImage | None:
        k = (self._key(data), name.lower().endswith(".svg"), size)
        if k in self._images:
            return self._images[k]
        img = decode_image(data, name, size)
        if img is not None:
            self._images[k] = img
        return img

    # ------------------------------------------------------------------- fonts
    def font(self, data: bytes | None, name: str, px: int) -> "FontHandle":
        key = (self._key(data) if data else "<default>", name, px)
        if key in self._fonts:
            return self._fonts[key]
        handle: FontHandle | None = None
        if data and name.lower().endswith(".bin"):
            h = self._key(data)
            try:
                lv = self._lvgl.get(h) or LvglFont(data)
                self._lvgl[h] = lv
                handle = LvglFontHandle(lv)
            except (LvglFontError, Exception):
                handle = None
        elif data:
            handle = self._qt_font(data, px)
        if handle is None:
            from ..core.resolver import BUNDLED_FONT
            fallback = BUNDLED_FONT.read_bytes() if BUNDLED_FONT.exists() else None
            handle = self._qt_font(fallback, px) if fallback else QtFontHandle(QFont("Sans Serif"), px)
        self._fonts[key] = handle
        return handle

    def _qt_font(self, data: bytes | None, px: int) -> "FontHandle | None":
        if not data:
            return None
        raw = QRawFont(QByteArray(data), float(px))
        if raw.isValid():
            return RawFontHandle(raw, px)
        h = self._key(data)
        fam = self._qt_families.get(h)
        if fam is None:
            fid = QFontDatabase.addApplicationFontFromData(QByteArray(data))
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            fam = fams[0] if fams else ""
            self._qt_families[h] = fam
        if not fam:
            return None
        f = QFont(fam)
        return QtFontHandle(f, px)


def decode_image(data: bytes, name: str, size: tuple[int, int] | None = None) -> QImage | None:
    if name.lower().endswith(".svg"):
        r = QSvgRenderer(QByteArray(data))
        if not r.isValid():
            return None
        ds = r.defaultSize()
        w, h = (size if size else (max(ds.width(), 1), max(ds.height(), 1)))
        if size and ds.width() > 0 and ds.height() > 0:
            # keep aspect ratio inside the hint box, like the SVG decoder hint
            scale = min(size[0] / ds.width(), size[1] / ds.height())
            w, h = max(1, round(ds.width() * scale)), max(1, round(ds.height() * scale))
        img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        r.render(p, QRectF(0, 0, w, h))
        p.end()
        return img
    img = QImage()
    if not img.loadFromData(data):
        try:
            from PIL import Image
            import io
            pil = Image.open(io.BytesIO(data)).convert("RGBA")
            img = QImage(pil.tobytes(), pil.width, pil.height, QImage.Format_RGBA8888).copy()
        except Exception:
            return None
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def recolour(img: QImage, colour: int, opa: int) -> QImage:
    """LVGL img_recolor: blend every pixel toward colour by opa, keeping alpha."""
    if opa <= 0:
        return img
    out = img.copy()
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    c = QColor((colour >> 16) & 255, (colour >> 8) & 255, colour & 255)
    p.setOpacity(min(opa, 255) / 255.0)
    p.fillRect(out.rect(), c)
    p.end()
    return out


# ----------------------------------------------------------------- font handles
class FontHandle:
    line_height: int = 20
    base_line: int = 4

    def width(self, text: str) -> float:
        raise NotImplementedError

    def draw(self, p: QPainter, x: float, y: float, text: str, colour: QColor) -> None:
        """Draw one line with its line box top-left at (x, y)."""
        raise NotImplementedError

    def elide(self, text: str, max_w: float) -> str:
        if self.width(text) <= max_w:
            return text
        dots = "..."
        while text and self.width(text + dots) > max_w:
            text = text[:-1]
        return text + dots if text else ""

    def wrap(self, text: str, max_w: float) -> list[str]:
        lines: list[str] = []
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for w in words:
                cand = w if not cur else f"{cur} {w}"
                if self.width(cand) <= max_w or not cur:
                    cur = cand
                else:
                    lines.append(cur)
                    cur = w
            lines.append(cur)
        return lines


class LvglFontHandle(FontHandle):
    def __init__(self, font: LvglFont):
        self.font = font
        self.line_height = font.line_height
        self.base_line = font.base_line
        self._glyph_img: dict[int, QImage | None] = {}

    def width(self, text: str) -> float:
        return self.font.text_width(text)

    def _img(self, cp: int) -> QImage | None:
        if cp in self._glyph_img:
            return self._glyph_img[cp]
        res = self.font.alpha_bitmap(cp)
        img = None
        if res:
            g, buf = res
            img = QImage(bytes(buf), g.box_w, g.box_h, g.box_w, QImage.Format_Alpha8).copy()
        self._glyph_img[cp] = img
        return img

    def draw(self, p: QPainter, x: float, y: float, text: str, colour: QColor) -> None:
        f = self.font
        pen_x = x
        for ch in text:
            cp = ord(ch)
            g = f.glyph(cp if cp != 9 else 32)
            if g is None:
                continue
            img = self._img(cp)
            if img is not None:
                gy = y + (f.line_height - f.base_line) - g.box_h - g.ofs_y
                tinted = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
                tinted.fill(colour)
                tp = QPainter(tinted)
                tp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                tp.drawImage(0, 0, img)
                tp.end()
                p.drawImage(QPointF(round(pen_x + g.ofs_x), round(gy)), tinted)
            pen_x += f.advance(cp)


class RawFontHandle(FontHandle):
    """TrueType/OpenType via QRawFont, sized in pixels like LVGL's tiny_ttf."""

    def __init__(self, raw: QRawFont, px: int):
        self.raw = raw
        asc, desc = raw.ascent(), raw.descent()
        self.line_height = int(round(asc + desc))
        self.base_line = int(round(desc))
        self._font_cache: QFont | None = None
        self.px = px

    def _qfont(self) -> QFont:
        if self._font_cache is None:
            f = QFont(self.raw.familyName())
            f.setPixelSize(self.px)
            f.setStyleStrategy(QFont.PreferAntialias)
            self._font_cache = f
        return self._font_cache

    def width(self, text: str) -> float:
        idx = self.raw.glyphIndexesForString(text)
        adv = self.raw.advancesForGlyphIndexes(idx)
        return sum(a.x() for a in adv)

    def draw(self, p: QPainter, x: float, y: float, text: str, colour: QColor) -> None:
        from PySide6.QtGui import QGlyphRun
        idx = self.raw.glyphIndexesForString(text)
        adv = self.raw.advancesForGlyphIndexes(idx)
        pos = []
        cx = 0.0
        for a in adv:
            pos.append(QPointF(cx, 0))
            cx += a.x()
        run = QGlyphRun()
        run.setRawFont(self.raw)
        run.setGlyphIndexes(idx)
        run.setPositions(pos)
        p.save()
        p.setPen(colour)
        p.drawGlyphRun(QPointF(x, y + self.raw.ascent()), run)
        p.restore()


class QtFontHandle(FontHandle):
    def __init__(self, font: QFont, px: int):
        self.qfont = QFont(font)
        self.qfont.setPixelSize(px)
        fm = QFontMetricsF(self.qfont)
        self.fm = fm
        self.line_height = int(round(fm.height()))
        self.base_line = int(round(fm.descent()))

    def width(self, text: str) -> float:
        return self.fm.horizontalAdvance(text)

    def draw(self, p: QPainter, x: float, y: float, text: str, colour: QColor) -> None:
        p.save()
        p.setFont(self.qfont)
        p.setPen(colour)
        p.drawText(QPointF(x, y + self.fm.ascent()), text)
        p.restore()
