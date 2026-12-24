"""The status bar's readout of the selected element: its name, then X, Y, W and H in fixed columns."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from .theme_colours import set_tone


def divider() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.VLine)
    f.setProperty("role", "statusline")
    f.setFixedSize(1, 14)
    return f


class Figures(QWidget):
    """Dim captions with numbers that keep their width, so nothing moves while the values change."""

    def __init__(self, captions: str, title: str = "", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        if title:
            h.addWidget(QLabel(title))
            h.addSpacing(6)
        self.values: list[QLabel] = []
        for i, c in enumerate(captions):
            if i:
                h.addSpacing(6)
            cap = QLabel(c)
            set_tone(cap, "muted")
            val = QLabel()
            val.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            val.setMinimumWidth(val.fontMetrics().horizontalAdvance("-0000"))
            h.addWidget(cap)
            h.addWidget(val)
            self.values.append(val)
        h.addWidget(divider())
        h.addSpacing(4)

    def set_values(self, *numbers: float) -> None:
        for label, n in zip(self.values, numbers):
            label.setText(f"{n:.0f}")


class SelectionReadout(QWidget):
    NAME_WIDTH = 220

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.name = QLabel()
        self.figures = Figures("XYWH")
        self.figures.setToolTip("Position and size of the selected element, in theme pixels")
        h.addWidget(self.name)
        h.addWidget(self.figures)
        self.show_element(None)

    def show_element(self, el) -> None:
        self.setVisible(el is not None)
        if el is None:
            return
        self.name.setText(self.name.fontMetrics().elidedText(el.name, Qt.ElideRight, self.NAME_WIDTH))
        self.name.setToolTip(el.name)
        r = el.rect
        self.figures.set_values(r.left(), r.top(), r.width(), r.height())
