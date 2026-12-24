"""Properties Inspector: contextual properties for the selected preview element."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from .controller import ProjectController
from .icons import icon
from .widgets import compact
from .theme_colours import set_tone
from .property_panel import PropertyPanel


def _binding_text(b) -> str:
    if b.target:                                  # free layout value: "layout/muxlaunch.json: apps x"
        item = b.section.split("/")[-1]
        return f"{b.target.split('#')[0]}: {item} {b.key}"
    return f"[{b.section}] {b.key}" + (f" ×{b.factor:g}" if b.factor != 1 else "")


class Inspector(QWidget):
    replaceAsset = Signal(object)        # Element
    editAsset = Signal(object)           # Element
    locateFile = Signal(str)
    geometryEdited = Signal(object, object)   # Element, QRectF

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(5)
        self.title = QLabel("No selection")
        self.title.setProperty("role", "title")
        self.note = QLabel("")             # only shown with nothing selected; element notes are tooltips
        self.note.setWordWrap(True)
        set_tone(self.note, "muted")
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        set_tone(self.warn, "warning")
        self.warn.setVisible(False)
        lay.addWidget(self.title)
        lay.addWidget(self.note)
        lay.addWidget(self.warn)

        self.geo_box = QGroupBox("Position and size")
        gl = QVBoxLayout(self.geo_box)
        gl.setContentsMargins(6, 4, 6, 6)
        gl.setSpacing(4)
        self.spins = {}
        for name in ("X", "Y", "W", "H"):
            s = compact(QSpinBox())
            s.setRange(-4000, 4000)          # real limits; the size hint fits "-4000"
            s.setKeyboardTracking(False)
            s.setAlignment(Qt.AlignRight)
            s.valueChanged.connect(lambda _v, n=name: self._geo_changed(n))
            self.spins[name] = s
        self.geo_grid = GeometryGrid(self.spins)
        gl.addWidget(self.geo_grid)
        lay.addWidget(self.geo_box)

        self.asset_box = QGroupBox("Resource")
        al = QVBoxLayout(self.asset_box)
        row = QHBoxLayout()
        self.thumb = QLabel()
        self.thumb.setFixedSize(72, 72)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setProperty("role", "thumb")
        self.thumb.setToolTip("Double-click to open in Image Tools")
        self.thumb.installEventFilter(self)
        self.asset_label = QLabel("")
        self.asset_label.setWordWrap(True)
        row.addWidget(self.thumb)
        row.addWidget(self.asset_label, 1)
        al.addLayout(row)
        brow = QHBoxLayout()
        self.btn_replace = compact(QPushButton(icon("replace"), "Replace…"))
        self.btn_replace.setToolTip("Replace with another file (converted to the right format)")
        self.btn_replace.clicked.connect(lambda: self.ctl.selected and self.replaceAsset.emit(self.ctl.selected))
        self.btn_locate = compact(QPushButton(icon("folder-search"), "Locate"))
        self.btn_locate.setToolTip("Select the file in the Project Explorer")
        self.btn_locate.clicked.connect(self._locate)
        brow.addWidget(self.btn_replace)
        brow.addWidget(self.btn_locate)
        brow.addStretch(1)
        al.addLayout(brow)
        lay.addWidget(self.asset_box)

        self.hide_check = QCheckBox("Hide in editor")
        self.hide_check.setToolTip("Hides it in the preview only; the theme is not changed")
        self.hide_check.toggled.connect(self._toggle_hidden)
        lay.addWidget(self.hide_check)

        self.props = PropertyPanel(ctl, ordered_view=False, columns_key="inspector")
        lay.addWidget(self.props, 1)

        ctl.selectionChanged.connect(self._on_selection)
        ctl.previewChanged.connect(self._refresh)
        self._block = False
        self._current_id = None
        self._on_selection(None)

    def eventFilter(self, obj, e) -> bool:  # noqa: N802
        if obj is self.thumb and e.type() == QEvent.MouseButtonDblClick and self.ctl.selected:
            self.editAsset.emit(self.ctl.selected)
            return True
        return super().eventFilter(obj, e)

    def _on_selection(self, el) -> None:
        if self.ctl.live and el is not None and el.id == self._current_id:
            self._refresh_geometry(el)       # a drag step: the rest is refreshed when the drag ends
            return
        self._current_id = el.id if el else None
        has = el is not None
        self.geo_box.setVisible(has)
        self.asset_box.setVisible(bool(el and el.asset_role))
        self.hide_check.setVisible(has)
        if not has:
            self.warn.setVisible(False)
            self.title.setText("No selection")
            self.note.setText("Click an item in the preview.")
            self.note.setToolTip("In Edit mode, items with a blue frame can be moved or resized; the changes go "
                                 "to the scheme values listed here.")
            self.note.setVisible(True)
            self.props.set_keys([])
            return
        self.note.setVisible(False)
        self.title.setText(el.name)
        self.props.set_keys(el.all_keys())
        self._refresh()

    def _refresh(self) -> None:
        el = self.ctl.selected
        if el is None:
            return
        self._block = True
        try:
            self.title.setToolTip(el.note or "")
            self.warn.setText(f"⚠ {el.warning}" if el.warning else "")
            self.warn.setToolTip("Use Replace… to swap in an image made for this resolution. "
                                 "The editor never resizes the file.")
            self.warn.setVisible(bool(el.warning))
            self._refresh_geometry(el)
            for name, binds in (("X", el.x), ("Y", el.y), ("W", el.w), ("H", el.h)):
                s = self.spins[name]
                s.setEnabled(bool(binds))
                s.setToolTip(", ".join(_binding_text(b) for b in binds) or "Not configurable in MustardOS")
            bound = any(getattr(el, role) for role in ("x", "y", "w", "h"))
            self.geo_box.setToolTip("" if bound else "Fixed by MustardOS; only the style below can change")
            self.hide_check.setChecked(el.id in self.ctl.render_options.hidden)
            if el.asset_role:
                ref = el.asset_ref
                r = self.ctl.resolver
                if ref:
                    origin = ("MustardOS default" if ref.startswith("<bundled>") else
                              "packaged alternative" if ref.startswith("<muxalt") else "")
                    name = ref.split("/")[-1].split(">")[-1]
                    self.asset_label.setText(name + (f"\n{origin}" if origin else ""))
                    self.asset_label.setToolTip(f"In use: {ref}")
                    try:
                        from ..preview.assets import decode_image
                        img = decode_image(r.read_ref(ref), ref, (72, 72))
                        self.thumb.setPixmap(QPixmap.fromImage(img).scaled(70, 70, Qt.KeepAspectRatio,
                                                                           Qt.SmoothTransformation) if img else QPixmap())
                    except Exception:
                        self.thumb.setPixmap(QPixmap())
                else:
                    self.asset_label.setText("No file")
                    self.asset_label.setToolTip("MustardOS finds no file for this item")
                    self.thumb.setPixmap(QPixmap())
                self.btn_replace.setToolTip("Replace with another file (converted to the right format)"
                                            + (f"\nSaves {el.asset_target}" if el.asset_target else ""))
                self.btn_locate.setEnabled(bool(ref) and not ref.startswith("<"))
                self.btn_replace.setEnabled(bool(el.asset_target) or bool(ref and not ref.startswith("<")))
        finally:
            self._block = False
        self.props.refresh_values()

    def _refresh_geometry(self, el) -> None:
        for name, val in (("X", el.rect.left()), ("Y", el.rect.top()), ("W", el.rect.width()),
                          ("H", el.rect.height())):
            s = self.spins[name]
            blocked = s.blockSignals(True)
            s.setValue(int(round(val)))
            s.blockSignals(blocked)

    def _geo_changed(self, name: str) -> None:
        if self._block or self.ctl.selected is None:
            return
        el = self.ctl.selected
        new = QRectF(self.spins["X"].value(), self.spins["Y"].value(), self.spins["W"].value(),
                     self.spins["H"].value())
        self.geometryEdited.emit(el, new)

    def _toggle_hidden(self, on: bool) -> None:
        if self._block or self.ctl.selected is None:
            return
        hidden = self.ctl.render_options.hidden
        (hidden.add if on else hidden.discard)(self.ctl.selected.id)
        if self.ctl.project:
            self.ctl.project.info.hidden_elements = sorted(hidden)
        self.ctl.previewChanged.emit()

    def _locate(self) -> None:
        el = self.ctl.selected
        if el and el.asset_ref and not el.asset_ref.startswith("<"):
            self.locateFile.emit(el.asset_ref)


class GeometryGrid(QWidget):
    """X/Y on one row and W/H on the next; a single row of four when the panel is wide."""

    WIDE = 420

    def __init__(self, spins: dict[str, QSpinBox], parent=None):
        super().__init__(parent)
        self.spins = spins
        self.labels = {}
        for name, tip in (("X", "Left edge"), ("Y", "Top edge"), ("W", "Width"), ("H", "Height")):
            lb = QLabel(name)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lb.setToolTip(tip)
            lb.setBuddy(spins[name])
            self.labels[name] = lb
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(4)
        self._wide = None
        self._arrange(False)

    def _arrange(self, wide: bool) -> None:
        if wide == self._wide:
            return
        self._wide = wide
        for w in list(self.labels.values()) + list(self.spins.values()):
            self.grid.removeWidget(w)
        order = ("X", "Y", "W", "H")
        for i, name in enumerate(order):
            row, col = (0, i) if wide else divmod(i, 2)
            self.grid.addWidget(self.labels[name], row, col * 2)
            self.grid.addWidget(self.spins[name], row, col * 2 + 1)
        cols = 8 if wide else 4
        for c in range(9):
            self.grid.setColumnStretch(c, 0)
        self.grid.setColumnStretch(cols, 1)      # spare width goes to the right, not into the fields
        for c in range(0, cols, 2):
            self.grid.setColumnMinimumWidth(c, self.fontMetrics().horizontalAdvance("W") + 4)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._arrange(e.size().width() >= self.WIDE)
