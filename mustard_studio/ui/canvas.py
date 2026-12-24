"""Central preview canvas: renders the simulated screen and provides visual editing."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QImage, QKeyEvent, QMouseEvent, QPainter, QPen,
                           QWheelEvent, QAction)
from PySide6.QtWidgets import QMenu, QWidget

from ..preview.elements import Element
from ..preview.renderer import Renderer
from .controller import ProjectController

RULER = 22
HANDLE = 7
SNAP_PX = 6        # snapping distance in screen pixels
HANDLES = ["tl", "t", "tr", "r", "br", "b", "bl", "l"]


class PreviewCanvas(QWidget):
    zoomChanged = Signal(float)
    cursorMoved = Signal(object)          # QPointF in theme px or None
    assetDropped = Signal(object, list)   # Element, [paths]
    requestContext = Signal(object, object)

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.renderer = Renderer()
        from .media import NavSounds
        self.sounds = NavSounds(self)       # the theme's navigation sounds in Preview mode
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(160, 120)
        self.zoom = 1.0
        self.fit = True
        self.offset = QPointF(0, 0)
        self.show_rulers = True
        self.show_guides = True
        self.show_grid = False
        self.grid_size = 10
        self.show_bounds = True
        self.snap_enabled = True
        self.image: QImage | None = None
        self._dirty = True
        self._drag = None        # dict describing an active drag
        self._pan = None
        self._snap_lines: list[tuple[str, float]] = []
        self._guide_drag = None
        self._hover: Element | None = None
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(5)
        self._render_timer.timeout.connect(self._rerender)
        ctl.previewChanged.connect(self.schedule_render)
        ctl.liveChanged.connect(self.schedule_render)
        ctl.selectionChanged.connect(lambda _e: self.update())
        ctl.modeChanged.connect(lambda _m: self.update())

    # ------------------------------------------------------------- rendering
    def schedule_render(self) -> None:
        self._dirty = True
        if not self._render_timer.isActive():      # restarting it would hold back every frame while the mouse moves
            self._render_timer.start()

    def _rerender(self) -> None:
        r = self.ctl.resolver
        if r is None:
            self.image = None
            self.ctl.set_elements([])
            self.update()
            return
        img = QImage(r.width, r.height, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.black)
        p = QPainter(img)
        try:
            res = self.renderer.render(p, r, self.ctl.nav, self.ctl.render_options)
        finally:
            p.end()
        self.image = img
        self.ctl.menu_style = res.style
        self.ctl.set_elements(res.elements)
        self._notes = res.notes
        self._dirty = False
        self.update()

    def render_clean_image(self) -> QImage | None:
        """Render without editor overlays (for preview.png / screenshots)."""
        r = self.ctl.resolver
        if r is None:
            return None
        img = QImage(r.width, r.height, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.black)
        p = QPainter(img)
        opts = self.ctl.render_options
        hidden, opts.hidden = opts.hidden, set()
        try:
            Renderer(self.renderer.cache).render(p, r, self.ctl.nav, opts)
        finally:
            opts.hidden = hidden
            p.end()
        return img

    # ------------------------------------------------------------- geometry
    def _scale_xy(self) -> tuple[float, float]:
        r = self.ctl.resolver
        if r is None:
            return 1.0, 1.0
        return r.choice.scale_x * self.zoom, r.choice.scale_y * self.zoom

    def _origin(self) -> QPointF:
        r = self.ctl.resolver
        if r is None:
            return QPointF(0, 0)
        sx, sy = self._scale_xy()
        left = RULER if self.show_rulers else 0
        avail_w, avail_h = self.width() - left, self.height() - left
        w, h = r.width * sx, r.height * sy
        return QPointF(left + (avail_w - w) / 2 + self.offset.x(), left + (avail_h - h) / 2 + self.offset.y())

    def screen_rect(self) -> QRectF:
        """The target screen (selected resolution) in widget coordinates."""
        r = self.ctl.resolver
        if r is None:
            return QRectF()
        left = RULER if self.show_rulers else 0
        avail_w, avail_h = self.width() - left, self.height() - left
        w, h = r.device_w * self.zoom, r.device_h * self.zoom
        return QRectF(left + (avail_w - w) / 2 + self.offset.x(), left + (avail_h - h) / 2 + self.offset.y(), w, h)

    def fit_to_window(self) -> None:
        r = self.ctl.resolver
        if r is None:
            return
        left = RULER if self.show_rulers else 0
        dw, dh = r.device_w, r.device_h
        z = min((self.width() - left - 30) / dw, (self.height() - left - 30) / dh)
        self.zoom = max(0.1, z)
        self.offset = QPointF(0, 0)
        self.fit = True
        self.zoomChanged.emit(self.zoom)
        self.update()

    def set_zoom(self, z: float) -> None:
        self.zoom = max(0.1, min(8.0, z))
        self.fit = False
        self.zoomChanged.emit(self.zoom)
        self.update()

    def resizeEvent(self, e) -> None:  # noqa: N802
        if self.fit:
            self.fit_to_window()
        super().resizeEvent(e)

    def to_theme(self, pos: QPointF) -> QPointF:
        o = self._origin()
        sx, sy = self._scale_xy()
        return QPointF((pos.x() - o.x()) / sx, (pos.y() - o.y()) / sy)

    def to_widget(self, pt: QPointF) -> QPointF:
        o = self._origin()
        sx, sy = self._scale_xy()
        return QPointF(o.x() + pt.x() * sx, o.y() + pt.y() * sy)

    def rect_to_widget(self, r: QRectF) -> QRectF:
        a = self.to_widget(r.topLeft())
        sx, sy = self._scale_xy()
        return QRectF(a.x(), a.y(), r.width() * sx, r.height() * sy)

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(38, 38, 42))
        r = self.ctl.resolver
        if r is None or self.image is None:
            p.setPen(QColor(160, 160, 160))
            p.drawText(self.rect(), Qt.AlignCenter, "Open or create a theme to start")
            return
        sx, sy = self._scale_xy()
        o = self._origin()
        target = QRectF(o.x(), o.y(), r.width * sx, r.height * sy)
        screen = self.screen_rect()
        # device bezel + screen; letterbox bars stay black like on the device
        p.fillRect(screen.adjusted(-6, -6, 6, 6), QColor(15, 15, 15))
        p.fillRect(screen, Qt.black)
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 1.5)
        p.drawImage(target, self.image)
        edit = self.ctl.mode == "edit"
        if edit and (target.width() < screen.width() - 1 or target.height() < screen.height() - 1):
            p.save()
            p.setBrush(QBrush(QColor(255, 255, 255, 22), Qt.BDiagPattern))
            p.setPen(Qt.NoPen)
            for bar in (QRectF(screen.left(), screen.top(), screen.width(), target.top() - screen.top()),
                        QRectF(screen.left(), target.bottom(), screen.width(), screen.bottom() - target.bottom()),
                        QRectF(screen.left(), screen.top(), target.left() - screen.left(), screen.height()),
                        QRectF(target.right(), screen.top(), screen.right() - target.right(), screen.height())):
                if bar.width() > 1 and bar.height() > 1:
                    p.drawRect(bar)
            p.restore()
        if edit:
            for el in self.ctl.elements:
                if el.warning and el.image_rect is not None:
                    wr = self.rect_to_widget(el.image_rect).intersected(target.adjusted(-1, -1, 1, 1))
                    p.setPen(QPen(QColor(255, 150, 0, 220), 2, Qt.DashLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(wr.adjusted(1, 1, -1, -1))
                    p.setBrush(QColor(255, 150, 0))
                    p.setPen(Qt.NoPen)
                    badge = QRectF(wr.left() + 6, wr.top() + 6, 18, 18)
                    p.drawEllipse(badge)
                    p.setPen(Qt.black)
                    p.drawText(badge, Qt.AlignCenter, "!")
                    p.setBrush(Qt.NoBrush)
        if edit and self.show_grid:
            self._paint_grid(p, target, sx, sy)
        if edit and self.show_bounds:
            p.setPen(QPen(QColor(0, 200, 255, 90), 1, Qt.DashLine))
            for el in self.ctl.elements:
                if el.selectable and el.kind not in ("background", "wallpaper"):
                    p.drawRect(self.rect_to_widget(el.rect))
        if edit and self._hover and self._hover is not self.ctl.selected:
            p.setPen(QPen(QColor(255, 255, 255, 160), 1))
            p.drawRect(self.rect_to_widget(self._hover.rect))
        if edit and self.ctl.selected:
            self._paint_selection(p, self.ctl.selected)
        if edit and self.show_guides and self.ctl.project:
            pen = QPen(QColor(255, 60, 160), 1)
            p.setPen(pen)
            for gy in self.ctl.project.info.guides_h:
                y = self.to_widget(QPointF(0, gy)).y()
                p.drawLine(QPointF(target.left() - 4, y), QPointF(target.right() + 4, y))
            for gx in self.ctl.project.info.guides_v:
                x = self.to_widget(QPointF(gx, 0)).x()
                p.drawLine(QPointF(x, target.top() - 4), QPointF(x, target.bottom() + 4))
        for kind, val in self._snap_lines:
            centred = kind in ("vc", "hc")
            # alignment guides are yellow; exact centring on the screen gets a strong cyan line with a label
            colour = QColor(0, 229, 255) if centred else QColor(255, 200, 0)
            p.setPen(QPen(colour, 2 if centred else 1))
            if kind in ("v", "vc"):
                x = self.to_widget(QPointF(val, 0)).x()
                p.drawLine(QPointF(x, target.top()), QPointF(x, target.bottom()))
                if centred:
                    p.drawText(QPointF(x + 4, target.top() + 14), "centre")
            else:
                y = self.to_widget(QPointF(0, val)).y()
                p.drawLine(QPointF(target.left(), y), QPointF(target.right(), y))
                if centred:
                    p.drawText(QPointF(target.left() + 4, y - 4), "centre")
        if self.show_rulers:
            self._paint_rulers(p, sx, sy, o)

    def _paint_grid(self, p: QPainter, target: QRectF, sx: float, sy: float) -> None:
        p.setPen(QPen(QColor(255, 255, 255, 35), 1))
        r = self.ctl.resolver
        step = max(2, self.grid_size)
        x = 0
        while x <= r.width:
            wx = target.left() + x * sx
            p.drawLine(QPointF(wx, target.top()), QPointF(wx, target.bottom()))
            x += step
        y = 0
        while y <= r.height:
            wy = target.top() + y * sy
            p.drawLine(QPointF(target.left(), wy), QPointF(target.right(), wy))
            y += step

    def _paint_selection(self, p: QPainter, el: Element) -> None:
        rect = self.rect_to_widget(el.rect)
        col = QColor(0, 160, 255) if (el.movable or el.resizable) else QColor(150, 150, 150)
        p.setPen(QPen(col, 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rect)
        if el.resizable or el.movable:
            p.setBrush(Qt.white)
            p.setPen(QPen(col, 1))
            for name, pt in self._handle_points(rect).items():
                if self._handle_allowed(el, name):
                    p.drawRect(QRectF(pt.x() - HANDLE / 2, pt.y() - HANDLE / 2, HANDLE, HANDLE))
        label = el.name + ("" if (el.movable or el.resizable) else "  (locked)")
        p.setFont(QFont(self.font().family(), 8))
        fm = p.fontMetrics()
        lr = QRectF(rect.left(), rect.top() - 18, fm.horizontalAdvance(label) + 10, 16)
        if lr.top() < (RULER if self.show_rulers else 0):
            lr.moveTop(rect.bottom() + 2)
        p.fillRect(lr, col)
        p.setPen(Qt.white)
        p.drawText(lr, Qt.AlignCenter, label)

    @staticmethod
    def _handle_points(r: QRectF) -> dict[str, QPointF]:
        cx, cy = r.center().x(), r.center().y()
        return {"tl": r.topLeft(), "t": QPointF(cx, r.top()), "tr": r.topRight(), "r": QPointF(r.right(), cy),
                "br": r.bottomRight(), "b": QPointF(cx, r.bottom()), "bl": r.bottomLeft(), "l": QPointF(r.left(), cy)}

    @staticmethod
    def _handle_allowed(el: Element, name: str) -> bool:
        horiz = "l" in name or "r" in name
        vert = "t" in name or "b" in name
        if el.kind == "footer":
            return name == "t"
        if el.kind == "header":
            return name == "b"
        ok_h = bool(el.w) or not horiz
        ok_v = bool(el.h) or not vert
        if horiz and ("l" in name) and not el.x and el.w:
            ok_h = False
        if vert and ("t" in name) and not el.y and el.h:
            ok_v = False
        return (horiz or vert) and ok_h and ok_v and (el.w or el.h)

    def _paint_rulers(self, p: QPainter, sx: float, sy: float, o: QPointF) -> None:
        r = self.ctl.resolver
        p.fillRect(QRectF(0, 0, self.width(), RULER), QColor(52, 52, 58))
        p.fillRect(QRectF(0, 0, RULER, self.height()), QColor(52, 52, 58))
        p.setFont(QFont(self.font().family(), 7))
        p.setPen(QColor(180, 180, 180))
        step = self._ruler_step(sx)
        x = 0
        while x <= r.width:
            wx = o.x() + x * sx
            major = (x // step) % 5 == 0
            p.drawLine(QPointF(wx, RULER - (10 if major else 4)), QPointF(wx, RULER))
            if major:
                p.drawText(QPointF(wx + 2, 9), str(x))
            x += step
        step = self._ruler_step(sy)
        y = 0
        while y <= r.height:
            wy = o.y() + y * sy
            major = (y // step) % 5 == 0
            p.drawLine(QPointF(RULER - (10 if major else 4), wy), QPointF(RULER, wy))
            if major:
                p.save()
                p.translate(9, wy + 2)
                p.rotate(90)
                p.drawText(QPointF(0, 0), str(y))
                p.restore()
            y += step
        p.fillRect(QRectF(0, 0, RULER, RULER), QColor(45, 45, 50))

    @staticmethod
    def _ruler_step(scale: float) -> int:
        for s in (2, 5, 10, 20, 25, 50, 100):
            if s * scale >= 6:
                return s
        return 100

    # ------------------------------------------------------------ hit test
    def element_at(self, pos: QPointF) -> Element | None:
        pt = self.to_theme(pos)
        hits = [e for e in self.ctl.elements if e.selectable and e.rect.contains(pt)]
        if not hits:
            return None
        # prefer the smallest, top-most element
        hits.sort(key=lambda e: (e.rect.width() * e.rect.height(), -e.z))
        return hits[0]

    def handle_at(self, pos: QPointF) -> str | None:
        el = self.ctl.selected
        if not el:
            return None
        rect = self.rect_to_widget(el.rect)
        for name, pt in self._handle_points(rect).items():
            if self._handle_allowed(el, name) and abs(pos.x() - pt.x()) <= HANDLE and abs(pos.y() - pt.y()) <= HANDLE:
                return name
        return None

    # --------------------------------------------------------------- mouse
    def mousePressEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        self.setFocus()
        pos = e.position()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and e.modifiers() & Qt.AltModifier):
            self._pan = (pos, QPointF(self.offset))
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.ctl.resolver is None:
            return
        if self.show_rulers and e.button() == Qt.LeftButton and (pos.x() < RULER or pos.y() < RULER) \
                and self.ctl.mode == "edit":
            self._guide_drag = "h" if pos.y() < RULER else "v"
            return
        if self.ctl.mode == "preview":
            if e.button() == Qt.LeftButton:
                self._preview_click(pos)
            elif e.button() == Qt.RightButton:       # there is no context menu in Preview: it is the B button
                self._preview_key(Qt.Key_Escape)
            return
        if e.button() == Qt.LeftButton:
            guide = self._guide_at(pos)
            if guide:
                self._guide_drag = guide
                return
            handle = self.handle_at(pos)
            el = self.ctl.selected if handle else self.element_at(pos)
            if el is not self.ctl.selected:
                self.ctl.select(el)
            if el and (handle or el.movable):
                self._start_drag(el, pos, handle)
        elif e.button() == Qt.RightButton:
            el = self.element_at(pos)
            if el and el is not self.ctl.selected:
                self.ctl.select(el)
            self.requestContext.emit(el, e.globalPosition().toPoint())

    def _guide_at(self, pos: QPointF):
        info = self.ctl.project.info if self.ctl.project else None
        if not info or not self.show_guides:
            return None
        for i, gy in enumerate(info.guides_h):
            if abs(self.to_widget(QPointF(0, gy)).y() - pos.y()) < 4:
                return ("move-h", i)
        for i, gx in enumerate(info.guides_v):
            if abs(self.to_widget(QPointF(gx, 0)).x() - pos.x()) < 4:
                return ("move-v", i)
        return None

    def _start_drag(self, el: Element, pos: QPointF, handle: str | None) -> None:
        r = self.ctl.resolver
        eff = r.effective(self.ctl.module)
        base = {}
        for b in el.x + el.y + el.w + el.h:
            e = eff.get(b.ident)
            base[b.ident] = (b.base or 0) if b.target else e.value if e and isinstance(e.value, (int, float)) else 0
        self._drag = {"el": el, "start": pos, "rect": QRectF(el.rect), "handle": handle, "base": base,
                      "targets": {b.ident: b.target or self.ctl.target_for(*b.ident)
                                  for b in el.x + el.y + el.w + el.h}}
        self.ctl.begin_live()

    def mouseMoveEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        pos = e.position()
        if self.ctl.resolver is not None:
            self.cursorMoved.emit(self.to_theme(pos))
        if self._pan:
            start, off = self._pan
            self.offset = off + (pos - start)
            self.fit = False
            self.update()
            return
        if self._guide_drag:
            self._drag_guide(pos)
            return
        if self._drag:
            self._update_drag(pos, e.modifiers())
            return
        if self.ctl.mode == "edit":
            h = self.handle_at(pos)
            if h:
                self.setCursor({"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
                                "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                                "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}[h])
            else:
                el = self.element_at(pos)
                self.setCursor(Qt.SizeAllCursor if el and el is self.ctl.selected and el.movable
                               else Qt.ArrowCursor)
                if el is not self._hover:
                    self._hover = el
                    self.update()

    def _drag_guide(self, pos: QPointF) -> None:
        info = self.ctl.project.info
        pt = self.to_theme(pos)
        g = self._guide_drag
        if g == "h":
            info.guides_h.append(round(pt.y()))
            self._guide_drag = ("move-h", len(info.guides_h) - 1)
        elif g == "v":
            info.guides_v.append(round(pt.x()))
            self._guide_drag = ("move-v", len(info.guides_v) - 1)
        else:
            kind, idx = g
            if kind == "move-h":
                info.guides_h[idx] = round(pt.y())
            else:
                info.guides_v[idx] = round(pt.x())
        self.update()

    def _snap_candidates(self, el: Element) -> tuple[list[float], list[float]]:
        r = self.ctl.resolver
        xs = [0, r.width / 2, r.width]
        ys = [0, r.height / 2, r.height]
        if self.ctl.project:
            xs += self.ctl.project.info.guides_v
            ys += self.ctl.project.info.guides_h
        for other in self.ctl.elements:
            if other is el or other.group == el.id or not other.selectable or other.kind in ("background",
                                                                                              "wallpaper"):
                continue
            xs += [other.rect.left(), other.rect.center().x(), other.rect.right()]
            ys += [other.rect.top(), other.rect.center().y(), other.rect.bottom()]
        return xs, ys

    def _snap(self, value: float, candidates: list[float], tol: float) -> tuple[float, float | None]:
        best, line = value, None
        dist = tol
        for c in candidates:
            if abs(c - value) < dist:
                dist, best, line = abs(c - value), c, c
        if line is None and self.show_grid and self.grid_size > 1:
            g = round(value / self.grid_size) * self.grid_size
            if abs(g - value) < tol:
                return g, None
        return best, line

    def _update_drag(self, pos: QPointF, mods) -> None:
        d = self._drag
        el, handle, rect0 = d["el"], d["handle"], d["rect"]
        sx, sy = self._scale_xy()
        dx = (pos.x() - d["start"].x()) / sx
        dy = (pos.y() - d["start"].y()) / sy
        if mods & Qt.ShiftModifier and not handle:
            if abs(dx) > abs(dy):
                dy = 0
            else:
                dx = 0
        new = QRectF(rect0)
        if not handle:
            new.translate(dx if el.x else 0, dy if el.y else 0)
        else:
            if "l" in handle:
                new.setLeft(rect0.left() + dx)
            if "r" in handle:
                new.setRight(rect0.right() + dx)
            if "t" in handle:
                new.setTop(rect0.top() + dy)
            if "b" in handle:
                new.setBottom(rect0.bottom() + dy)
        self._snap_lines = []
        if self.snap_enabled and not (mods & Qt.ControlModifier):
            xs, ys = self._snap_candidates(el)
            tol_x, tol_y = SNAP_PX / sx, SNAP_PX / sy
            if not handle:
                best = None
                for edge in (new.left(), new.center().x(), new.right()):
                    s, line = self._snap(edge, xs, tol_x)
                    if line is not None and (best is None or abs(s - edge) < abs(best[0])):
                        best = (s - edge, line)
                if best and el.x:
                    new.translate(best[0], 0)
                    self._snap_lines.append(("v", best[1]))
                best = None
                for edge in (new.top(), new.center().y(), new.bottom()):
                    s, line = self._snap(edge, ys, tol_y)
                    if line is not None and (best is None or abs(s - edge) < abs(best[0])):
                        best = (s - edge, line)
                if best and el.y:
                    new.translate(0, best[0])
                    self._snap_lines.append(("h", best[1]))
            else:
                if "l" in handle:
                    s, line = self._snap(new.left(), xs, tol_x)
                    new.setLeft(s)
                    if line is not None:
                        self._snap_lines.append(("v", line))
                if "r" in handle:
                    s, line = self._snap(new.right(), xs, tol_x)
                    new.setRight(s)
                    if line is not None:
                        self._snap_lines.append(("v", line))
                if "t" in handle:
                    s, line = self._snap(new.top(), ys, tol_y)
                    new.setTop(s)
                    if line is not None:
                        self._snap_lines.append(("h", line))
                if "b" in handle:
                    s, line = self._snap(new.bottom(), ys, tol_y)
                    new.setBottom(s)
                    if line is not None:
                        self._snap_lines.append(("h", line))
        self._mark_centred(new)
        self.apply_geometry(el, rect0, new, live=True, base=d["base"], targets=d["targets"])

    def _mark_centred(self, rect: QRectF) -> None:
        """Add the strong centre lines when the dragged rectangle is exactly centred on the screen."""
        r = self.ctl.resolver
        if r is None:
            return
        if abs(rect.center().x() - r.width / 2) < 0.5:
            self._snap_lines = [ln for ln in self._snap_lines if ln != ("v", r.width / 2)] + [("vc", r.width / 2)]
        if abs(rect.center().y() - r.height / 2) < 0.5:
            self._snap_lines = [ln for ln in self._snap_lines if ln != ("h", r.height / 2)] + [("hc", r.height / 2)]

    def apply_geometry(self, el: Element, old: QRectF, new: QRectF, live: bool = False, base=None,
                       targets=None, text: str | None = None) -> bool:
        """Translate a rectangle change into scheme value changes via the element bindings."""
        r = self.ctl.resolver
        if r is None:
            return False
        eff = r.effective(self.ctl.module)
        binds = el.x + el.y + el.w + el.h
        base = base or {b.ident: (b.base if b.target else eff[b.ident].value if b.ident in eff else 0)
                        for b in binds}
        targets = targets or {b.ident: b.target or self.ctl.target_for(*b.ident) for b in binds}
        current = {b.ident: str(int(b.base)) if b.target and b.base is not None else
                   str(eff[b.ident].raw) if b.ident in eff else "" for b in binds}
        deltas = {"x": new.left() - old.left(), "y": new.top() - old.top(),
                  "w": new.width() - old.width(), "h": new.height() - old.height()}
        if el.kind == "footer":
            deltas["h"] = old.top() - new.top()
        changes: dict[tuple[str, str], int] = {}
        for role in ("x", "y", "w", "h"):
            for b in getattr(el, role):
                val = base.get(b.ident, 0) or 0
                newv = int(round(val + b.factor * deltas[role]))
                if b.ident in changes:
                    continue
                f = r.schema.get(*b.ident)
                if f and f.min is not None:
                    newv = max(f.min, newv)
                if role in ("w", "h"):
                    newv = max(0 if role == "h" and el.kind in ("header", "footer") else 1, newv)
                changes[b.ident] = newv
        fixed = {b.ident for b in binds if b.target}      # free layout: compare with the drag start, not the file
        rows = [(targets[k], k[0], k[1], str(v)) for k, v in changes.items()
                if str(v) != current.get(k, "") or (live and k in fixed)]
        if not rows:
            return False
        if live:
            self.ctl.update_live(rows)
            return True
        return self.ctl.set_values(rows, text or f"Move/resize {el.name}")

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if self._pan:
            self._pan = None
            self.setCursor(Qt.ArrowCursor)
            return
        if self._guide_drag:
            g = self._guide_drag
            info = self.ctl.project.info
            if isinstance(g, tuple):
                kind, idx = g
                lst = info.guides_h if kind == "move-h" else info.guides_v
                pt = self.to_theme(e.position())
                r = self.ctl.resolver
                if idx < len(lst) and (pt.x() < 0 or pt.y() < 0 or pt.x() > r.width or pt.y() > r.height):
                    lst.pop(idx)      # dragging a guide off the screen removes it
            self._guide_drag = None
            self.update()
            return
        if self._drag:
            el = self._drag["el"]
            self._drag = None
            self._snap_lines = []
            self.ctl.end_live(f"Move/resize {el.name}")
            self.update()

    def mouseDoubleClickEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if self.ctl.mode == "edit":
            el = self.element_at(e.position())
            if el and el.asset_role:
                self.requestContext.emit(el, "edit")

    def wheelEvent(self, e: QWheelEvent) -> None:  # noqa: N802
        if e.angleDelta().y():
            factor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            before = self.to_theme(e.position())
            self.set_zoom(self.zoom * factor)
            after = self.to_widget(before)
            self.offset += e.position() - after
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._hover = None
        self.cursorMoved.emit(None)
        self.update()

    # ---------------------------------------------------------- preview mode
    def _preview_click(self, pos: QPointF) -> None:
        el = self.element_at(pos)
        nav = self.ctl.nav
        if nav.overlay and nav.overlay.kind == "keyboard":      # click a key to type it
            pt = self.to_theme(pos)
            hit = next((i for i, r in enumerate(nav.overlay.key_rects) if r.contains(pt)), None)
            if hit is not None:
                nav.overlay.selected = hit
                self._preview_key(Qt.Key_Return)
            return
        if el is None:
            return
        if el.kind == "roller":
            nav.index = int(el.id.rsplit(".", 1)[1])
            self.ctl.previewChanged.emit()
        elif el.kind == "cell" or el.kind == "item":
            items = nav.screen.items
            if el.kind == "item":
                idx = int(el.id.rsplit(".", 1)[1])
                count = sum(1 for x in self.ctl.elements if x.kind == "item")
                cur = nav.index
                start = 0
                if len(items) > count:
                    start = min(max(0, cur - count // 2), len(items) - count)
                target = start + idx
            else:
                name = el.id.split("grid.cell.", 1)[1]
                target = next((i for i, it in enumerate(items) if (it.glyph or str(i)) == name), nav.index)
                if items and sum(1 for it in items if it.glyph == name) > 1:
                    target = self._nearest_cell_index(el)
            if target == nav.index:
                nav.activate()
            else:
                nav.index = target
            self.ctl.previewChanged.emit()

    def _nearest_cell_index(self, el: Element) -> int:
        cells = [e for e in self.ctl.elements if e.kind == "cell"]
        focus_el = None
        nav = self.ctl.nav
        for c in cells:
            if c.asset_ref and "focus" in (c.asset_ref or ""):
                focus_el = c
        return nav.index if focus_el is None else nav.index

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        key = e.key()
        if self.ctl.mode == "preview":
            self._preview_key(key)
            return
        el = self.ctl.selected
        if el and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and el.movable:
            step = 10 if e.modifiers() & Qt.ShiftModifier else 1
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(key, 0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(key, 0)
            new = QRectF(el.rect).translated(dx if el.x else 0, dy if el.y else 0)
            if e.modifiers() & Qt.AltModifier and el.resizable:
                new = QRectF(el.rect)
                new.setWidth(new.width() + dx)
                new.setHeight(new.height() + dy)
            self.apply_geometry(el, el.rect, new, text=f"Nudge {el.name}")
            return
        if key == Qt.Key_Escape:
            self.ctl.select(None)
            return
        super().keyPressEvent(e)

    def _preview_key(self, key) -> None:
        nav = self.ctl.nav
        if self.ctl.resolver is None:
            return
        steps = {Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1), Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0)}

        def value():
            item = nav.focused_item()
            return item.value if item is not None and item.value_row else None

        def state():
            ov = nav.overlay
            item = nav.focused_item()
            return (len(nav.stack), nav.index, getattr(nav.screen, "section", None),
                    ov.kind if ov else None, getattr(ov, "selected", None) if ov else None,
                    item.value if item is not None else None)
        old_value = value()
        before = state()
        keyboard = bool(nav.overlay and nav.overlay.kind == "keyboard")
        sound = ""
        if keyboard and key in (Qt.Key_Backspace, Qt.Key_B, Qt.Key_Space, Qt.Key_Y):
            nav.backspace() if key in (Qt.Key_Backspace, Qt.Key_B) else nav.type_text(" ")
            sound = "keypress"
        elif keyboard and key in (Qt.Key_Escape, Qt.Key_X):
            nav.back()
            sound = "back"
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_A):
            nav.activate()
            sound = "keypress" if keyboard else "option" if value() != old_value and before[0] == len(nav.stack) \
                else "confirm"
        elif key in (Qt.Key_Escape, Qt.Key_Backspace, Qt.Key_B):
            help_open = bool(nav.overlay and nav.overlay.kind == "help")
            if nav.back():
                sound = "info_close" if help_open else "back"
        elif key in (Qt.Key_Space, Qt.Key_M):
            nav.toggle_help()
            sound = "info_open" if nav.overlay and nav.overlay.kind == "help" else "info_close"
        elif key in steps:
            self.ctl.move_focus(*steps[key])
            if state() != before:
                sound = "option" if before[2] != state()[2] or value() != old_value and before[1] == nav.index \
                    else "navigate"
        else:
            return
        if sound:
            self.sounds.set_project(self.ctl.project)
            self.sounds.play(sound)
        self.ctl.previewChanged.emit()

    # ------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls() and self.ctl.mode == "edit":
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:  # noqa: N802
        el = self.element_at(e.position())
        if el and el.asset_role:
            self._hover = el
            e.acceptProposedAction()
        else:
            e.ignore()
        self.update()

    def dropEvent(self, e) -> None:  # noqa: N802
        el = self.element_at(e.position())
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if el and el.asset_role and paths:
            self.assetDropped.emit(el, paths)
            e.acceptProposedAction()
