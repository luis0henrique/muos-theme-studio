"""Image Tools: look at one image and edit it. Nothing is written before OK.

Edits are kept as a list of steps and replayed on the opened image, so undo
only drops the last step and a JPEG is compressed once, when it is saved.
"""
from __future__ import annotations

import io
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox,
                               QToolButton, QVBoxLayout, QWidget)

from ...core.assets import (ANCHORS, EDITABLE_FORMATS, INTERPOLATIONS, OPAQUE_FORMATS, ROLE_FORMATS, classify,
                            edit_image, encode_image, flatten_image, image_meta)
from ...core.constants import ALL_RESOLUTION_NAMES
from ...preview.assets import decode_image
from .. import theme_colours as tc
from ..icons import icon
from ..style import Preferences
from .extras import Segments

OPEN_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.svg);;All files (*)"
MAX_SIDE = 4096
ZOOM_STEPS = [0.05, 0.1, 0.17, 0.25, 0.33, 0.5, 0.67, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0]
# What is drawn behind the image: one colour, or two for a checkerboard
BACKGROUNDS = {"dark_checker": ("Dark Checkerboard", "#2f3136", "#3d4047"),
               "light_checker": ("Light Checkerboard", "#ffffff", "#d5d8dd"),
               "dark": ("Dark Background", "#1b1c1f"),
               "light": ("Light Background", "#f4f5f7")}


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def background_brush(key: str, cell: int = 8) -> QBrush:
    _label, *colours = BACKGROUNDS[key]
    if len(colours) == 1:
        return QBrush(QColor(colours[0]))
    pm = QPixmap(cell * 2, cell * 2)
    pm.fill(QColor(colours[0]))
    p = QPainter(pm)
    p.fillRect(0, 0, cell, cell, QColor(colours[1]))
    p.fillRect(cell, cell, cell, cell, QColor(colours[1]))
    p.end()
    return QBrush(pm)


class Picture:
    """The bytes of an image file, plus its pixels when Image Tools can edit them (not for SVG)."""

    def __init__(self, data: bytes, ext: str):
        self.data, self.ext = data, ext
        self.image = None
        if ext in EDITABLE_FORMATS:
            from PIL import Image
            try:
                self.image = Image.open(io.BytesIO(data)).convert("RGBA")
            except Exception:  # noqa: BLE001 - a damaged file can still be replaced
                pass


class ImageView(QWidget):
    """The image at a zoom level: wheel to zoom at the pointer, drag to move. 100% is one image pixel per screen pixel."""

    zoomChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 260)
        self.zoom, self.fit = 1.0, False
        self._pan = QPointF()              # image centre, from the centre of the view
        self._drag: QPointF | None = None
        self._image: QImage | None = None
        self._svg: QSvgRenderer | None = None
        self._size = (0, 0)
        self.set_background("dark_checker")

    def set_background(self, key: str) -> None:
        self._brush = background_brush(key)
        self.update()

    def show_image(self, image: QImage | None) -> None:
        self._image, self._svg = image, None
        self._set_size((image.width(), image.height()) if image is not None else (0, 0))

    def show_svg(self, data: bytes) -> None:
        r = QSvgRenderer(QByteArray(data))
        self._image, self._svg = None, r if r.isValid() else None
        ds = r.defaultSize()
        self._set_size((max(1, ds.width()), max(1, ds.height())) if self._svg else (0, 0))

    def _set_size(self, size: tuple[int, int]) -> None:
        self._size = size
        self._layout()

    def _layout(self) -> None:
        if self.fit and all(self._size):
            room = max(0.01, min((self.width() - 16) / self._size[0], (self.height() - 16) / self._size[1]))
            self.zoom = min(ZOOM_STEPS[-1], room * self.devicePixelRatioF())
            self._pan = QPointF()
        self._clamp()
        self.zoomChanged.emit()
        self.update()

    def _scale(self) -> float:
        return self.zoom / self.devicePixelRatioF()

    def _clamp(self) -> None:
        """An image smaller than the view stays centred; a larger one never leaves a gap."""
        s = self._scale()
        mx = max(0.0, (self._size[0] * s - self.width()) / 2)
        my = max(0.0, (self._size[1] * s - self.height()) / 2)
        self._pan = QPointF(max(-mx, min(mx, self._pan.x())), max(-my, min(my, self._pan.y())))

    def set_zoom(self, zoom: float, at: QPointF | None = None) -> None:
        old = self._scale()
        self.zoom, self.fit = max(ZOOM_STEPS[0], min(ZOOM_STEPS[-1], zoom)), False
        at = (at - QPointF(self.width() / 2, self.height() / 2)) if at is not None else QPointF()
        self._pan = at - (at - self._pan) * (self._scale() / old)
        self._clamp()
        self.zoomChanged.emit()
        self.update()

    def step_zoom(self, direction: int, at: QPointF | None = None) -> None:
        if direction > 0:
            z = next((s for s in ZOOM_STEPS if s > self.zoom * 1.001), ZOOM_STEPS[-1])
        else:
            z = next((s for s in reversed(ZOOM_STEPS) if s < self.zoom * 0.999), ZOOM_STEPS[0])
        self.set_zoom(z, at)

    def set_fit(self) -> None:
        self.fit = True
        self._layout()

    def zoom_text(self) -> str:
        if not all(self._size):
            return "–"
        percent = f"{self.zoom * 100:.0f}%"
        return f"Fit ({percent})" if self.fit else percent

    def image_rect(self) -> QRectF:
        s, dpr = self._scale(), self.devicePixelRatioF()
        w, h = self._size[0] * s, self._size[1] * s
        x = (self.width() - w) / 2 + self._pan.x()
        y = (self.height() - h) / 2 + self._pan.y()
        return QRectF(round(x * dpr) / dpr, round(y * dpr) / dpr, w, h)      # whole screen pixels keep it sharp

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), tc.colour("base"))
        if not all(self._size):
            p.setPen(tc.colour("muted"))
            p.drawText(self.rect(), Qt.AlignCenter, "This file cannot be shown as an image")
            p.end()
            return
        r = self.image_rect()
        p.setBrushOrigin(r.topLeft())
        p.fillRect(r, self._brush)
        if self._svg is not None:
            p.setRenderHint(QPainter.Antialiasing)
            self._svg.render(p, r)
        else:
            p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 1)
            p.drawImage(r, self._image)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(tc.colour("border_strong"), 0))
        p.drawRect(r.adjusted(-1, -1, 0, 0))
        p.end()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._layout()

    def wheelEvent(self, e) -> None:  # noqa: N802
        if e.angleDelta().y():
            self.step_zoom(1 if e.angleDelta().y() > 0 else -1, e.position())
        e.accept()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._drag = e.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None:
            self._pan += e.position() - self._drag
            self._drag = e.position()
            self._clamp()
            self.update()

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._drag = None
        self.unsetCursor()


class ImageToolsDialog(QDialog):
    """Edit the image rel. Works on bytes, so the caller decides where the result goes (see changes())."""

    def __init__(self, rel: str, data: bytes, parent=None, source: str = "", taken=lambda _rel: False):
        """source: where data comes from when rel is not in the theme yet; taken: is this file name in use?"""
        super().__init__(parent)
        self.rel, self.source, self.taken = rel, source, taken
        self.opened = Picture(data, _ext(rel))
        self._steps: list[tuple[str, dict]] = []
        self._undone: list[tuple[str, dict]] = []
        self._shown: tuple | None = None             # (picture, operations, image) of the last _pixels() call
        self._ratio = 1.0
        self._locked = {"scale": True, "canvas": False}
        self.prefs = Preferences()
        self.resize(940, 620)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.setSpacing(4)
        self.view = ImageView()
        left.addWidget(self.view, 1)
        left.addLayout(self._view_bar())
        lay.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(290)
        lay.addWidget(side)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        self.meta = QLabel()
        self.meta.setWordWrap(True)
        self.meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        s.addWidget(self.meta)
        self.btn_replace = QPushButton(icon("replace"), "Replace…")
        self.btn_replace.setToolTip("Use another file instead of this image")
        self.btn_replace.clicked.connect(lambda: self._choose_replacement())
        s.addWidget(self.btn_replace)
        self.tools = QWidget()
        t = QVBoxLayout(self.tools)
        t.setContentsMargins(0, 0, 0, 0)
        t.addWidget(self._transform_box())
        t.addWidget(self._size_box())
        row = QHBoxLayout()
        self.opacity = QSpinBox()
        self.opacity.setRange(0, 100)
        self.opacity.setSingleStep(5)
        self.opacity.setSuffix("%")
        self.opacity.setKeyboardTracking(False)
        self.opacity.valueChanged.connect(lambda v: self._add_step("opacity", percent=v))
        row.addWidget(QLabel("Opacity"))
        row.addWidget(self.opacity)
        row.addStretch(1)
        t.addLayout(row)
        s.addWidget(self.tools)
        self.no_tools = QLabel()
        self.no_tools.setWordWrap(True)
        tc.set_tone(self.no_tools, "dim")
        s.addWidget(self.no_tools)
        s.addStretch(1)
        s.addLayout(self._history_row())
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        s.addWidget(bb)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(b is bb.button(QDialogButtonBox.Ok))
        for w in self.findChildren(QSpinBox):
            w.installEventFilter(self)
        self._mode_changed()
        self._refresh()
        self.view.setFocus()

    # ------------------------------------------------------------------ widgets
    def _tool(self, name: str, tip: str, fn, *keys) -> QToolButton:
        b = QToolButton()
        b.setIcon(icon(name))
        b.setAutoRaise(True)
        b.setAccessibleName(tip)
        b.clicked.connect(lambda: fn())
        shortcuts = [QKeySequence(k) for k in keys]
        b.setToolTip(tip + (f" ({shortcuts[0].toString(QKeySequence.NativeText)})" if shortcuts else ""))
        for k in shortcuts:
            QShortcut(k, self, fn)
        return b

    def _view_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(2)
        self.zoom_label = QLabel()
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(self.fontMetrics().horizontalAdvance("Fit (3200%)") + 8)
        self.view.zoomChanged.connect(lambda: self.zoom_label.setText(self.view.zoom_text()))
        bar.addWidget(self._tool("zoom-out", "Zoom Out", lambda: self.view.step_zoom(-1), QKeySequence.ZoomOut))
        bar.addWidget(self.zoom_label)
        bar.addWidget(self._tool("zoom-in", "Zoom In", lambda: self.view.step_zoom(1), QKeySequence.ZoomIn, "Ctrl+="))
        bar.addWidget(self._tool("maximize", "Fit to Window", self.view.set_fit, "Ctrl+0"))
        bar.addWidget(self._tool("zoom-reset", "Actual Size (100%)", lambda: self.view.set_zoom(1.0), "Ctrl+1"))
        bar.addStretch(1)
        self.backgrounds: dict[str, QToolButton] = {}
        group = QButtonGroup(self)
        for key, (label, *_colours) in BACKGROUNDS.items():
            pm = QPixmap(16, 16)
            p = QPainter(pm)
            p.fillRect(pm.rect(), background_brush(key, 4))
            p.setPen(tc.colour("border_strong"))
            p.drawRect(0, 0, 15, 15)
            p.end()
            b = QToolButton()
            b.setIcon(QIcon(pm))
            b.setCheckable(True)
            b.setToolTip(label)
            b.setAccessibleName(label)
            b.clicked.connect(lambda _c=False, k=key: self.set_background(k))
            group.addButton(b)
            bar.addWidget(b)
            self.backgrounds[key] = b
        saved = self.prefs.get("image_background", "dark_checker")
        self.set_background(saved if saved in BACKGROUNDS else "dark_checker")
        return bar

    def set_background(self, key: str) -> None:
        self.backgrounds[key].setChecked(True)
        self.view.set_background(key)
        self.prefs.set("image_background", key)

    def _transform_box(self) -> QGroupBox:
        box = QGroupBox("Transform")
        g = QGridLayout(box)
        for i, (label, op, kw) in enumerate((("Flip Horizontal", "flip_h", {}), ("Flip Vertical", "flip_v", {}),
                                             ("Rotate 90°", "rotate", {"angle": 90}),
                                             ("Rotate 180°", "rotate", {"angle": 180}))):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, o=op, k=kw: self._add_step(o, **k))
            g.addWidget(b, i // 2, i % 2)
        return box

    def _size_box(self) -> QGroupBox:
        box = QGroupBox("Size")
        v = QVBoxLayout(box)
        self.mode = Segments({"scale": "Scale", "canvas": "Resize Canvas / Crop"})
        self.mode.buttons["scale"].setToolTip("Change the size of the picture itself")
        self.mode.buttons["canvas"].setToolTip("Add transparent space around the picture or cut its edges off; "
                                               "the pixels stay as they are")
        self.mode.changed.connect(lambda _k: self._mode_changed())
        v.addWidget(self.mode)
        row = QHBoxLayout()
        self.w, self.h = QSpinBox(), QSpinBox()
        for s in (self.w, self.h):
            s.setRange(1, MAX_SIDE)
        self.w.valueChanged.connect(lambda _v: self._size_edited(self.w))
        self.h.valueChanged.connect(lambda _v: self._size_edited(self.h))
        self.lock = QToolButton()
        self.lock.setCheckable(True)
        self.lock.setAutoRaise(True)
        self.lock.setAccessibleName("Keep Aspect Ratio")
        self.lock.toggled.connect(self._lock_toggled)
        row.addWidget(QLabel("Width"))
        row.addWidget(self.w, 1)
        row.addWidget(self.lock)
        row.addWidget(QLabel("Height"))
        row.addWidget(self.h, 1)
        v.addLayout(row)

        self.scale_page = QWidget()
        f = QFormLayout(self.scale_page)
        f.setContentsMargins(0, 0, 0, 0)
        self.interp = QComboBox()
        for k, label in INTERPOLATIONS.items():
            self.interp.addItem(label, k)
        self.interp.setCurrentIndex(self.interp.findData("bicubic"))
        f.addRow("Interpolation", self.interp)
        v.addWidget(self.scale_page)

        self.canvas_page = QWidget()
        c = QHBoxLayout(self.canvas_page)
        c.setContentsMargins(0, 0, 0, 0)
        grid = QGridLayout()
        grid.setSpacing(1)
        self.anchors: dict[str, QToolButton] = {}
        group = QButtonGroup(self)
        for i, (key, label) in enumerate(ANCHORS.items()):
            b = QToolButton()
            b.setIcon(icon("point"))
            b.setCheckable(True)
            b.setFixedSize(22, 22)
            b.setToolTip(f"Anchor: {label}")
            b.setAccessibleName(f"Anchor: {label}")
            group.addButton(b)
            grid.addWidget(b, i // 3, i % 3)
            self.anchors[key] = b
        self.anchors["center"].setChecked(True)
        c.addWidget(QLabel("Anchor"), 0, Qt.AlignTop)
        c.addLayout(grid)
        c.addStretch(1)
        off = QFormLayout()
        self.dx, self.dy = QSpinBox(), QSpinBox()
        for s, label, tip in ((self.dx, "Offset X", "Move the picture right (or left, below 0) from the anchor"),
                              (self.dy, "Offset Y", "Move the picture down (or up, below 0) from the anchor")):
            s.setRange(-MAX_SIDE, MAX_SIDE)
            s.setToolTip(tip)
            s.valueChanged.connect(lambda _v: self._update_apply())
            off.addRow(label, s)
        c.addLayout(off)
        v.addWidget(self.canvas_page)

        self.btn_apply = QPushButton("Apply")
        self.btn_apply.clicked.connect(lambda: self.apply_size())
        v.addWidget(self.btn_apply)
        res = self.rel.split("/", 1)[0]
        self.btn_fit = QPushButton()
        if res in ALL_RESOLUTION_NAMES:
            w, h = (int(x) for x in res.split("x"))
            self.btn_fit.setText(f"Fit to {res} Canvas")
            self.btn_fit.setToolTip("Scale to fit inside the screen and center on a transparent canvas of exactly "
                                    "the screen size. Nothing is cropped or stretched.")
            self.btn_fit.clicked.connect(lambda: self._add_step("fit_canvas", width=w, height=h,
                                                                interpolation=self.interp.currentData()))
        self._has_fit = res in ALL_RESOLUTION_NAMES
        v.addWidget(self.btn_fit)
        return box

    def _history_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.btn_undo = self._tool("arrow-back-up", "Undo", self.undo, QKeySequence.Undo)
        self.btn_redo = self._tool("arrow-forward-up", "Redo", self.redo, QKeySequence.Redo)
        self.btn_revert = QPushButton("Revert to Original")
        self.btn_revert.setToolTip("Back to the image as it was opened (Undo brings your edits back)")
        self.btn_revert.clicked.connect(lambda: self._add_step("revert"))
        row.addWidget(self.btn_undo)
        row.addWidget(self.btn_redo)
        row.addWidget(self.btn_revert, 1)
        return row

    # --------------------------------------------------------------------- size
    def _mode_changed(self) -> None:
        scale = self.mode.value == "scale"
        self.scale_page.setVisible(scale)
        self.canvas_page.setVisible(not scale)
        self.btn_fit.setVisible(scale and self._has_fit)
        self._reset_size()
        self.lock.setChecked(self._locked[self.mode.value])
        self._lock_toggled(self.lock.isChecked())

    def _reset_size(self) -> None:
        """Show the current size of the image in the fields."""
        img = self._pixels()
        if img is None:
            return
        self._ratio = img.width / img.height
        for s, v in ((self.w, img.width), (self.h, img.height), (self.dx, 0), (self.dy, 0)):
            s.blockSignals(True)
            s.setMaximum(max(MAX_SIDE, v))
            s.setValue(v)
            s.blockSignals(False)
        self._update_apply()

    def _lock_toggled(self, on: bool) -> None:
        self._locked[self.mode.value] = on
        self.lock.setIcon(icon("link" if on else "unlink"))
        self.lock.setToolTip("Aspect ratio locked: width and height change together" if on else
                             "Aspect ratio unlocked: width and height change separately")
        if on:
            self._size_edited(self.w)

    def _size_edited(self, field: QSpinBox) -> None:
        img = self._pixels()
        if self.lock.isChecked() and img is not None:
            other, v = (self.h, self.w.value() / self._ratio) if field is self.w else \
                (self.w, self.h.value() * self._ratio)
            if (self.w.value(), self.h.value()) != img.size:
                other.blockSignals(True)
                other.setValue(max(1, round(v)))
                other.blockSignals(False)
        self._update_apply()

    def _update_apply(self) -> None:
        img = self._pixels()
        moved = self.mode.value == "canvas" and (self.dx.value() or self.dy.value())
        self.btn_apply.setEnabled(img is not None and bool(moved or (self.w.value(), self.h.value()) != img.size))

    def apply_size(self) -> None:
        if not self.btn_apply.isEnabled():
            return
        size = {"width": self.w.value(), "height": self.h.value()}
        if self.mode.value == "scale":
            self._add_step("scale", **size, interpolation=self.interp.currentData())
        else:
            anchor = next(k for k, b in self.anchors.items() if b.isChecked())
            self._add_step("canvas", **size, anchor=anchor, offset=(self.dx.value(), self.dy.value()))

    # ------------------------------------------------------------------ history
    def _add_step(self, op: str, **kw) -> None:
        if op == "opacity" and self._steps and self._steps[-1][0] == "opacity":
            self._steps.pop()                        # one undo step while the value is being chosen
        self._steps.append((op, kw))
        self._undone.clear()
        self._refresh()

    def undo(self) -> None:
        if self._steps:
            self._undone.append(self._steps.pop())
            self._refresh()

    def redo(self) -> None:
        if self._undone:
            self._steps.append(self._undone.pop())
            self._refresh()

    def _state(self) -> tuple[Picture, list, int]:
        """The picture the steps start from, the pixel operations on it, and the opacity in percent."""
        picture, ops, opacity = self.opened, [], 100
        for op, kw in self._steps:
            if op in ("revert", "replace"):
                picture, ops, opacity = kw.get("picture", self.opened), [], 100
            elif op == "opacity":
                opacity = kw["percent"]
            else:
                ops.append((op, kw))
        return picture, ops, opacity

    def _pixels(self):
        """The edited image before opacity, or None when only Replace applies (SVG, damaged file)."""
        picture, ops, _opacity = self._state()
        if self._shown and self._shown[0] is picture and self._shown[1] == ops:
            return self._shown[2]
        img = picture.image
        if img is not None:
            for op, kw in ops:
                img = edit_image(img, op, **kw)
        self._shown = (picture, ops, img)
        return img

    def _result(self):
        img, opacity = self._pixels(), self._state()[2]
        return edit_image(img, "opacity", percent=opacity) if img is not None and opacity < 100 else img

    # ------------------------------------------------------------------ replace
    def _choose_replacement(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, f"Replace {self.rel.split('/')[-1]}", "", OPEN_FILTER)
        if f:
            self.replace_with(f)

    def replace_with(self, path: str) -> bool:
        """Take another file. It keeps the current file name; the extension changes only when it has to."""
        src, own, role = Path(path), _ext(self.rel), classify(self.rel).role
        ext, accepted = _ext(src.name), ROLE_FORMATS.get(role, ["png"])
        try:
            data = src.read_bytes()
            if decode_image(data, src.name, (64, 64)) is None:
                raise ValueError("The file is damaged or is not an image.")
            if ext == own or (ext == "svg" and "svg" in accepted):
                own = ext
            elif {ext, own} == {"jpg", "jpeg"}:
                pass                                 # the same format: no second compression
            else:
                if own not in EDITABLE_FORMATS:
                    own = "png"
                data = self._convert(data, src.name, own)
        except Exception as exc:  # noqa: BLE001 - any unreadable file
            QMessageBox.warning(self, "Replace", f"{src.name} cannot be read as an image.\n\n{exc}")
            return False
        name = self._name(own)
        if name != self.rel and self.taken(name):
            QMessageBox.warning(self, "Replace", f"The theme already has {name}. Edit or delete that file first, or "
                                                 f"choose a .{_ext(self.rel)} file.")
            return False
        self._add_step("replace", picture=Picture(data, own))
        return True

    def _convert(self, data: bytes, name: str, ext: str) -> bytes:
        from PIL import Image
        if _ext(name) == "svg":
            img = self._pixels()
            q = decode_image(data, name, img.size if img is not None else (512, 512))
            if q is None:
                raise ValueError("The SVG file is not valid.")
            q = q.convertToFormat(QImage.Format_RGBA8888)
            pil = Image.frombytes("RGBA", (q.width(), q.height()), bytes(q.constBits()), "raw", "RGBA",
                                  q.bytesPerLine())
        else:
            pil = Image.open(io.BytesIO(data)).convert("RGBA")
        return encode_image(pil, ext)

    def _name(self, ext: str) -> str:
        return self.rel if ext == _ext(self.rel) else f"{self.rel.rsplit('.', 1)[0]}.{ext}"

    # ------------------------------------------------------------------- output
    def changed(self) -> bool:
        picture, ops, opacity = self._state()
        return picture is not self.opened or bool(ops) or opacity < 100

    def changes(self) -> dict[str, bytes | None]:
        """Files to write; the old name maps to None when a replacement needed another extension."""
        if not self.changed():
            return {}
        picture, ops, opacity = self._state()
        name = self._name(picture.ext)
        data = encode_image(self._result(), picture.ext) if ops or opacity < 100 else picture.data
        return {name: data} if name == self.rel else {self.rel: None, name: data}

    # ------------------------------------------------------------------ display
    def _refresh(self) -> None:
        picture, _ops, opacity = self._state()
        img = self._result()
        if img is not None:
            if picture.ext in OPAQUE_FORMATS:
                img = flatten_image(img)
            self.view.show_image(QImage(img.tobytes(), img.width, img.height, img.width * 4,
                                        QImage.Format_RGBA8888).copy())
        elif picture.ext == "svg":
            self.view.show_svg(picture.data)
        else:
            self.view.show_image(decode_image(picture.data, "x." + picture.ext))
        self.tools.setVisible(img is not None)
        self.no_tools.setVisible(img is None)
        self.no_tools.setText("SVG images are drawn from shapes, so there are no pixels to edit here."
                              if picture.ext == "svg" else "This file can only be replaced here.")
        self.opacity.blockSignals(True)
        self.opacity.setValue(opacity)
        self.opacity.blockSignals(False)
        self._reset_size()
        self.btn_undo.setEnabled(bool(self._steps))
        self.btn_redo.setEnabled(bool(self._undone))
        self.btn_revert.setEnabled(self.changed())
        self._show_meta(picture, img)

    def _show_meta(self, picture: Picture, img) -> None:
        name = self._name(picture.ext)
        self.setWindowTitle(f"Image Tools - {name}")
        m = image_meta(picture.data, name)
        lines = [f"<b>{name}</b>", classify(name).describe()]
        if picture.ext == "svg":
            lines.append(f"{m['bytes'] / 1024:.1f} KiB • SVG (vector)")
        elif "width" in m:
            was = (m["width"], m["height"])
            size = f"{was[0]}×{was[1]}"
            if img is not None and img.size != was:
                size = f"{img.width}×{img.height} (was {size})"
            lines.append(f"{size} • {m['bytes'] / 1024:.1f} KiB<br>{m['mode']} • "
                         f"{'transparent' if m['alpha'] else 'opaque'} • {m['real_format']}")
        if self.changed():
            lines.append("<i>Modified. OK saves it.</i>")
        elif self.source:
            lines.append("<i>From the MustardOS default. Edits are saved as a new file in your theme.</i>"
                         if self.source.startswith("<bundled>") else
                         f"<i>Shown now: {self.source.split('/')[-1]}. Edits are saved as a new file.</i>")
        else:
            lines.append("&nbsp;")                   # keeps the buttons in place when the first edit adds a line
        self.meta.setText("<br>".join(lines))

    # ----------------------------------------------------------------- keyboard
    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(self.focusWidget(), QSpinBox):
            if self.focusWidget() is not self.opacity:
                self.apply_size()                    # Enter in a number field applies it instead of closing
            return
        super().keyPressEvent(e)

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if e.type() == QEvent.ShortcutOverride and (e.matches(QKeySequence.Undo) or e.matches(QKeySequence.Redo)):
            e.ignore()                               # a focused number field would keep Ctrl+Z for its own text
            return True
        return super().eventFilter(obj, e)
