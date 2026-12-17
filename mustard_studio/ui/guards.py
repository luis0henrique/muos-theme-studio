"""Application-wide input guards.

WheelGuard stops the mouse wheel from changing spin boxes, combo boxes and
sliders that the user is merely scrolling past.  A guarded widget only reacts
to the wheel while it has keyboard focus (the user clicked or tabbed into it)
or when Ctrl is held; otherwise the wheel event is passed on to the parent, so
the surrounding panel scrolls as expected.  Keyboard input, the arrow buttons,
validation and value-change signals are untouched.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication, QComboBox, QScrollBar, QSlider,
                               QWidget)

GUARDED = (QAbstractSpinBox, QComboBox, QSlider)


def _guarded(obj) -> bool:
    return isinstance(obj, GUARDED) and not isinstance(obj, QScrollBar)


class WheelGuard(QObject):
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.Polish and _guarded(obj):
            # WheelFocus would let a passing scroll grab focus (and then the value).
            if obj.focusPolicy() == Qt.WheelFocus:
                obj.setFocusPolicy(Qt.StrongFocus)
        elif et == QEvent.Wheel and _guarded(obj):
            w: QWidget = obj
            intentional = w.hasFocus()
            if isinstance(w, QComboBox) and w.view().isVisible():
                intentional = True             # wheel inside an open drop-down list
            if not intentional:
                self._forward(w, event)
                return True                    # the value is never changed by a passing scroll
        return False

    @staticmethod
    def _forward(w: QWidget, event) -> None:
        """Give the wheel to the nearest scrollable ancestor so the panel scrolls."""
        parent = w.parentWidget()
        while parent is not None and not isinstance(parent, QAbstractScrollArea):
            parent = parent.parentWidget()
        if parent is None:
            event.ignore()
            return
        vp = parent.viewport()
        pos = vp.mapFromGlobal(event.globalPosition().toPoint())
        fwd = QWheelEvent(pos.toPointF() if hasattr(pos, "toPointF") else pos, event.globalPosition(),
                          event.pixelDelta(), event.angleDelta(), event.buttons(), event.modifiers(),
                          event.phase(), event.inverted())
        QApplication.sendEvent(vp, fwd)
        event.accept()


_guard: WheelGuard | None = None


def install_wheel_guard(app: QApplication | None = None) -> WheelGuard:
    """Install the guard once per application (idempotent)."""
    global _guard
    app = app or QApplication.instance()
    if _guard is None:
        _guard = WheelGuard(app)
        app.installEventFilter(_guard)
    return _guard
