"""Small pictures of the main menu styles, drawn from the same geometry as the preview (core.menu_style)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

from ..core import menu_style
from ..core.layout_json import resolve_entry
from ..preview.renderer import tilt_projection

ICON_SIZE = QSize(52, 39)
_W, _H = 640, 480


def style_icon(key: str, colour: QColor, accent: QColor) -> QIcon:
    ratio = 2
    pm = QPixmap(ICON_SIZE * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.scale(ICON_SIZE.width() / _W, ICON_SIZE.height() / _H)
    st = menu_style.build(key, lambda _s, _k: 0, _W, _H)
    if st.layout is None:                                  # list: plain rows
        cells = [(QRectF(40, 40 + i * 70, 560, 48), None, i == 1) for i in range(6)]
    else:
        raw = st.layout["slots"] if st.slots else list(st.layout["items"].values())
        focus = len(raw) // 2 if st.slots else 0
        x0, y0 = st.values[("grid", "LOCATION_X")], st.values[("grid", "LOCATION_Y")]
        cells = []
        for i, e in enumerate(raw):
            entry = resolve_entry(e, st.layout, 0, 0, 0)
            cells.append((QRectF(x0 + entry.x, y0 + entry.y, entry.w, entry.h), entry, i == focus))
    for rect, entry, focused in sorted(cells, key=lambda c: c[2]):
        c = QColor(accent if focused else colour)
        c.setAlphaF((1.0 if focused else 0.55) * (min(255, entry.opacity) / 255 if entry else 1))
        p.setBrush(c)
        if entry is None:
            p.drawRoundedRect(rect, 10, 10)
        elif entry.slant:
            s = abs(entry.slant)
            p.drawPolygon(QPolygonF([rect.topLeft() + QPointF(s, 0), rect.topRight(),
                                     rect.bottomRight() - QPointF(s, 0), rect.bottomLeft()]))
        elif entry.angle or entry.rotate_x or entry.rotate_y:
            put = tilt_projection(rect, entry)
            p.drawPolygon(QPolygonF([put(x, y) for x, y in (
                (rect.left(), rect.top()), (rect.right(), rect.top()),
                (rect.right(), rect.bottom()), (rect.left(), rect.bottom()))]))
        else:
            p.drawRoundedRect(rect, entry.radius, entry.radius)
    p.end()
    return QIcon(pm)
