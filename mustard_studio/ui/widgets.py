"""Reusable value editors for scheme fields."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSizePolicy, QSlider, QSpinBox, QStyledItemDelegate, QWidget)

from ..core.scheme_schema import SchemeField

RECENT_COLOURS: list[str] = []


def remember_colour(hexstr: str) -> None:
    hexstr = hexstr.upper()
    if hexstr in RECENT_COLOURS:
        RECENT_COLOURS.remove(hexstr)
    RECENT_COLOURS.insert(0, hexstr)
    del RECENT_COLOURS[16:]


class ElidedLabel(QLabel):
    """A label that elides long text instead of forcing its column wider (full text in the tooltip)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text or ""
        super().setText(self._full)
        self.update()

    def full_text(self) -> str:
        return self._full

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(16, super().minimumSizeHint().height())

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        r = self.contentsRect()
        p.drawText(r, int(self.alignment() | Qt.AlignVCenter),
                   self.fontMetrics().elidedText(self._full, Qt.ElideMiddle, r.width()))


class BadgeDelegate(QStyledItemDelegate):
    """List rows with small outlined badges at the right edge: ROLE holds [(text, colour token), ...]."""

    ROLE = Qt.UserRole + 20

    def paint(self, p, option, index) -> None:
        super().paint(p, option, index)
        badges = index.data(self.ROLE) or []
        if not badges:
            return
        from . import theme_colours as tc
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        font = p.font()
        font.setBold(False)
        font.setPointSizeF(max(6.5, option.font.pointSizeF() - 1))
        p.setFont(font)
        fm = p.fontMetrics()
        right = option.rect.right() - 6
        for text, tone in reversed(badges):
            w = fm.horizontalAdvance(text) + 12
            r = QRectF(right - w, option.rect.center().y() - fm.height() / 2 - 0.5, w, fm.height() + 1)
            p.setPen(tc.colour(tone))
            p.drawRoundedRect(r, 3, 3)
            p.drawText(r, Qt.AlignCenter, text)
            right -= w + 5
        p.restore()


class ChipLabel(QLabel):
    """Pill-shaped status label (styled by QSS) that elides its text when space is short."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text or ""
        self._elide()
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._full) + 22, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, super().minimumSizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._elide()

    def _elide(self) -> None:
        avail = max(10, self.width() - 20)
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, avail))
        self.setVisible(bool(self._full))


class AdaptiveBar(QWidget):
    """A row of controls that drops button text (keeping icons) when space runs short.

    Its minimum width is small so neighbouring dock panels can always be resized;
    the full layout comes back as soon as there is room again.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text_buttons: list = []       # QToolButtons that can become icon-only
        self.optional: list = []           # widgets hidden when compact
        self.elastic: list = []            # widgets that shrink on their own (e.g. ChipLabel)
        self._compact = False
        self._full_width = 0

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, super().minimumSizeHint().height())

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if not self._compact and self.layout() is not None:
            slack = sum(w.sizeHint().width() - w.minimumSizeHint().width() for w in self.elastic if w.isVisible())
            self._full_width = self.layout().sizeHint().width() - slack
        want = e.size().width() < self._full_width
        if want != self._compact:
            self._compact = want
            for b in self.text_buttons:
                b.setToolButtonStyle(Qt.ToolButtonIconOnly if want else Qt.ToolButtonTextBesideIcon)
            for w in self.optional:
                w.setVisible(not want)


class HexEdit(QLineEdit):
    """Colour text field sized for 8 hex digits rather than the whole row."""

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance("WWWWWWW") + 16, super().sizeHint().height())

    minimumSizeHint = sizeHint


def compact(widget, policy=QSizePolicy.Preferred):
    """Content-sized horizontally (size hint), never stretched across a whole panel."""
    widget.setSizePolicy(policy, QSizePolicy.Fixed)
    return widget


def plain_value(field: SchemeField, raw: str | None) -> str:
    """A scheme value as short text for a row that is not being edited ("Scroll", "40", "FF8000")."""
    raw = (raw or "").strip()
    if field.type == "hex":
        return raw.upper()
    if field.enum:
        try:
            v = int(raw)
        except ValueError:
            return raw
        return field.enum.get(v, f"{v} - (undocumented)")
    return raw


class ValueEditor(QWidget):
    """Editor for one scheme value. Emits edited(text) with INI text."""

    edited = Signal(str)

    def __init__(self, field: SchemeField, parent=None):
        super().__init__(parent)
        self.field = field
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._block = False
        f = field
        if f.type == "hex":
            self.swatch = QPushButton()
            self.swatch.setFixedSize(26, 18)
            self.swatch.setToolTip("Pick colour")
            self.swatch.clicked.connect(self._pick)
            self.line = compact(HexEdit())
            self.line.setMaxLength(8)
            self.line.setPlaceholderText("RRGGBB")
            self.line.setInputMask("")
            self.line.editingFinished.connect(self._line_done)
            lay.addWidget(self.swatch)
            lay.addWidget(self.line)
            lay.addStretch(1)
            self.kind = "colour"
        elif f.enum:
            self.combo = compact(QComboBox())
            for k, label in f.enum.items():
                self.combo.addItem(f"{k} - {label}", k)
                self.combo.setItemData(self.combo.count() - 1, f"{k} - {label}", Qt.ToolTipRole)
            self.combo.setEditable(False)
            # sized for typical labels; the drop-down still shows long ones in full
            self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.combo.setMinimumContentsLength(min(18, max(len(f"{k} - {v}") for k, v in f.enum.items())))
            self.combo.activated.connect(lambda _i: self._emit(str(self.combo.currentData())))
            lay.addWidget(self.combo)
            lay.addStretch(1)
            self.kind = "enum"
        elif f.type in ("int", "uint") and f.is_alpha:
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, 255)
            self.slider.setMaximumWidth(90)
            self.slider.setMinimumWidth(36)
            self.spin = compact(QSpinBox())
            self.spin.setRange(0, 255)
            self.slider.valueChanged.connect(self._slider_moved)
            self.slider.sliderReleased.connect(lambda: self._emit(str(self.slider.value())))
            self.spin.editingFinished.connect(lambda: self._emit(str(self.spin.value())))
            lay.addWidget(self.slider, 1)
            lay.addWidget(self.spin)
            self.kind = "alpha"
        elif f.type in ("int", "uint"):
            self.spin = compact(QSpinBox())
            lo = f.min if f.min is not None else (0 if f.type == "uint" else -32768)
            hi = f.max if f.max is not None else (65535 if f.type == "uint" else 32767)
            self.spin.setRange(lo, hi)            # real limits; the width follows them (size hint)
            self.spin.setAccelerated(True)
            self.spin.setKeyboardTracking(False)
            self.spin.valueChanged.connect(lambda v: self._emit(str(v)))
            lay.addWidget(self.spin)
            lay.addStretch(1)
            self.kind = "int"
        elif f.type == "float":
            self.dspin = compact(QDoubleSpinBox())
            self.dspin.setRange(-10000, 10000)
            self.dspin.setDecimals(3)
            self.dspin.setKeyboardTracking(False)
            self.dspin.valueChanged.connect(lambda v: self._emit(f"{v:g}"))
            lay.addWidget(self.dspin)
            lay.addStretch(1)
            self.kind = "float"
        else:
            self.line = QLineEdit()
            self.line.editingFinished.connect(lambda: self._emit(self.line.text()))
            lay.addWidget(self.line, 1)
            self.kind = "str"

    def begin(self) -> None:
        """Focus the field ready to type over its value; a drop-down opens its list."""
        if self.kind == "enum":
            self.combo.setFocus()
            self.combo.showPopup()
            return
        w = getattr(self, "spin", None) or getattr(self, "dspin", None) or self.line
        w.setFocus()
        w.selectAll()

    def commit(self) -> bool:
        """Save text still being typed. False when it is not a valid value (the field is marked)."""
        if self.kind == "colour":
            self._line_done()
            return self.line.property("invalid") != "true"
        if self.kind == "alpha":
            self.spin.interpretText()
            self._emit(str(self.spin.value()))
        elif self.kind == "int":
            self.spin.interpretText()
        elif self.kind == "float":
            self.dspin.interpretText()
        elif self.kind == "str":
            self._emit(self.line.text())
        return True

    @staticmethod
    def row_height() -> int:
        """Height a property row needs for the tallest editor (spin box / combo)."""
        return QSpinBox().sizeHint().height() + 2

    def _set_invalid(self, on: bool) -> None:
        self.line.setProperty("invalid", "true" if on else "false")
        self.line.style().unpolish(self.line)
        self.line.style().polish(self.line)

    def _emit(self, text: str) -> None:
        if not self._block:
            self.edited.emit(text)

    def _slider_moved(self, v: int) -> None:
        self._block_set(lambda: self.spin.setValue(v))
        if not self.slider.isSliderDown():
            self._emit(str(v))

    def _block_set(self, fn) -> None:
        old = self._block
        self._block = True
        try:
            fn()
        finally:
            self._block = old

    def _pick(self) -> None:
        cur = QColor("#" + (self.line.text() or "000000")[-6:])
        dlg = QColorDialog(cur, self)
        for i, c in enumerate(RECENT_COLOURS[:16]):
            QColorDialog.setCustomColor(i, QColor("#" + c))
        if dlg.exec():
            c = dlg.selectedColor()
            text = f"{c.red():02X}{c.green():02X}{c.blue():02X}"
            remember_colour(text)
            self.set_value(text)
            self._emit(text)

    def _line_done(self) -> None:
        text = self.line.text().strip().lstrip("#").upper()
        if len(text) == 3:
            text = "".join(ch * 2 for ch in text)
        try:
            int(text, 16)
        except ValueError:
            self._set_invalid(True)
            return
        self._set_invalid(False)
        self._update_swatch(text)
        remember_colour(text)
        self._emit(text)

    def _update_swatch(self, text: str) -> None:
        try:
            v = int(text, 16) & 0xFFFFFF
        except ValueError:
            v = 0
        # the swatch shows theme data, so its fill is the value itself
        self.swatch.setStyleSheet(f"QPushButton{{background:#{v:06X}; border:1px solid #808080; border-radius:3px;"
                                  f"padding:0; min-height:0;}}")

    def set_value(self, raw: str | None) -> None:
        raw = (raw or "").strip() if self.field.type != "str" else (raw or "")
        def do():
            if self.kind == "colour":
                self.line.setText(raw.upper())
                self._update_swatch(raw)
            elif self.kind == "enum":
                try:
                    v = int(raw)
                except ValueError:
                    v = None
                i = self.combo.findData(v)
                if i < 0 and v is not None:
                    self.combo.addItem(f"{v} - (undocumented)", v)
                    i = self.combo.count() - 1
                self.combo.setCurrentIndex(max(0, i))
            elif self.kind == "alpha":
                try:
                    v = int(raw)
                except ValueError:
                    v = 0
                self.slider.setValue(v)
                self.spin.setValue(v)
            elif self.kind == "int":
                try:
                    self.spin.setValue(int(raw))
                except ValueError:
                    self.spin.setValue(0)
            elif self.kind == "float":
                try:
                    self.dspin.setValue(float(raw))
                except ValueError:
                    self.dspin.setValue(0)
            else:
                self.line.setText(raw)
        self._block_set(do)


def free_columns(view, key: str, widths: dict[int, int] | None = None, stretch_last: bool = True,
                 on_custom=None) -> None:
    """Make every column of a tree or table view resizable by dragging, and remember the widths.

    All columns become Interactive (drag a divider; double-click it to fit the contents), the last one fills
    any spare width, and the view scrolls sideways when the columns are wider than it.  The widths are saved
    in the user's settings under ``columns/<key>``.  Right-click the header for Fit Columns to Contents and
    Reset Column Widths, which returns to ``widths`` (default: the widths at the time of this call, for example
    after ``resizeColumnsToContents()``).  ``on_custom(True)`` reports widths chosen by
    the user (also saved ones being restored), ``on_custom(False)`` a reset.
    """
    from PySide6.QtCore import QByteArray, QTimer
    from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QMenu
    from .style import Preferences

    header = view.header() if hasattr(view, "header") else view.horizontalHeader()
    defaults = widths or {c: header.sectionSize(c) for c in range(header.count())}
    header.setStretchLastSection(stretch_last)
    header.setMinimumSectionSize(24)
    for c in range(header.count()):
        header.setSectionResizeMode(c, QHeaderView.Interactive)
    view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)

    def apply_defaults() -> None:
        for c, w in defaults.items():
            if c < header.count():
                header.resizeSection(c, w)

    apply_defaults()
    pref_key = f"columns/{key}"
    try:
        saved = Preferences().s.value(pref_key)
        if saved:
            header.restoreState(QByteArray.fromBase64(str(saved).encode("ascii")))
            for c in range(header.count()):
                header.setSectionResizeMode(c, QHeaderView.Interactive)
            header.setStretchLastSection(stretch_last)
            if on_custom:
                on_custom(True)
    except Exception:  # noqa: BLE001 - an outdated or damaged state keeps the defaults
        apply_defaults()

    timer = QTimer(view)
    timer.setSingleShot(True)
    timer.setInterval(400)

    def save() -> None:
        try:
            Preferences().s.setValue(pref_key, bytes(header.saveState().toBase64()).decode("ascii"))
        except Exception:  # noqa: BLE001
            pass
    timer.timeout.connect(save)

    def resized(*_a) -> None:
        if header.underMouse() and QApplication.mouseButtons() != Qt.NoButton:      # dragged, not set by the program
            timer.start()
            if on_custom:
                on_custom(True)
    header.sectionResized.connect(resized)

    def fit() -> None:
        if on_custom:
            on_custom(True)
        for c in range(header.count() - (1 if stretch_last else 0)):
            view.resizeColumnToContents(c)
        timer.start()

    def reset() -> None:
        apply_defaults()
        try:
            Preferences().s.remove(pref_key)
        except Exception:  # noqa: BLE001
            pass
        if on_custom:
            on_custom(False)

    def menu(pos) -> None:
        m = QMenu(header)
        m.addAction("Fit Columns to Contents", fit)
        m.addAction("Reset Column Widths", reset)
        m.exec(header.mapToGlobal(pos))
    header.setContextMenuPolicy(Qt.CustomContextMenu)
    header.customContextMenuRequested.connect(menu)
    header.setToolTip("Drag a divider to resize a column; double-click it to fit the contents. "
                      "Right-click for more options.")
    view._free_columns = (fit, reset)      # keep the callbacks alive and reachable from tests
