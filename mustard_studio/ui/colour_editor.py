"""Colour Editor panel: the theme's colours grouped by value, with bulk replacement.

Docked next to the Properties Inspector and Scheme Editor. Selecting a colour
lists (and highlights in the Scheme Editor) every property that uses it;
editing it shows a confirmation with every file that will change and applies
the replacement as one undo step.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.colour_usage import ColourUse, collect, hue_key, plan_replace
from ..core.constants import MODULES
from ..core.scheme_schema import GROUP_LABELS
from . import icons
from .icons import icon
from .theme_colours import set_tone
from .widgets import RECENT_COLOURS, compact, remember_colour


def swatch_icon(hexv: str, size: int = 16) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setPen(QColor("#808080"))
    p.setBrush(QColor("#" + hexv))
    p.drawRoundedRect(0, 0, size - 1, size - 1, 3, 3)
    p.end()
    return QIcon(pm)


def pick_colour(parent, start: str, title: str) -> str | None:
    dlg = QColorDialog(QColor("#" + start), parent)
    dlg.setWindowTitle(title)
    for i, c in enumerate(RECENT_COLOURS[:16]):
        QColorDialog.setCustomColor(i, QColor("#" + c))
    if not dlg.exec():
        return None
    c = dlg.selectedColor()
    return f"{c.red():02X}{c.green():02X}{c.blue():02X}"


class ColourEditorPanel(QWidget):
    highlightChanged = Signal(object)     # set[(section, key)]
    revealRequested = Signal(object)      # (section, key)

    SCOPES = (("screen", "This screen"), ("all", "All screens"))

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.groups: dict[str, list[ColourUse]] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.scope = compact(QComboBox())
        for k, label in self.SCOPES:
            self.scope.addItem(label, k)
        self.scope.setToolTip("This screen: colours in effect on the screen shown in the preview.\n"
                              "All screens: every screen of the current resolution and alternative.")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find #hex or property…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(80)
        self.sort = compact(QComboBox())
        for k, label in (("count", "Most used"), ("hue", "By colour"), ("hex", "By hex value")):
            self.sort.addItem(label, k)
        row.addWidget(self.scope)
        row.addWidget(self.search, 1)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        self.defaults = QCheckBox("Defaults")
        self.defaults.setToolTip("Include built-in defaults: also list colours the theme does not set (MustardOS defaults). Changing one "
                                 "creates an override.")
        row2.addWidget(self.defaults)
        row2.addStretch(1)
        row2.addWidget(self.sort)
        lay.addLayout(row2)
        self.context = QLabel()
        self.context.setWordWrap(True)
        set_tone(self.context, "dim")
        lay.addWidget(self.context)

        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        self.colours = QTreeWidget()
        self.colours.setHeaderLabels(["Colour", "Uses", "Used in"])
        self.colours.setRootIsDecorated(False)
        self.colours.setUniformRowHeights(True)
        self.colours.setIconSize(QSize(16, 16))
        from .widgets import free_columns
        fm = self.fontMetrics()
        free_columns(self.colours, "colour_editor.colours",
                     {0: fm.horizontalAdvance("#FFFFFF") + 56, 1: fm.horizontalAdvance("Uses") + 30})
        self.colours.currentItemChanged.connect(self._colour_selected)
        self.colours.setToolTip("Select a colour to mark its properties in the Scheme Editor (◆). Click it again, "
                                "click an empty area or press Esc to clear the selection.")
        self.colours.viewport().installEventFilter(self)
        self.colours.installEventFilter(self)
        self.colours.itemDoubleClicked.connect(lambda *_a: self.edit_selected())
        split.addWidget(self.colours)

        lower = QWidget()
        ll = QVBoxLayout(lower)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(4)
        bar = QHBoxLayout()
        self.summary = QLabel("Select a colour to see where it is used.")
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.edit_btn = compact(QPushButton(icon(icons.EDIT_COLOUR), "Edit…"))
        self.edit_btn.setToolTip("Pick a new colour for the checked properties (double-click a colour does the "
                                 "same)")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.clear_btn = compact(QPushButton(icon("x"), "Clear"))
        self.clear_btn.setToolTip("Clear the colour selection (also: click the selected colour again, click an empty "
                                  "area, or press Esc)")
        self.clear_btn.clicked.connect(self.clear_selection)
        bar.addWidget(self.summary, 1)
        bar.addWidget(self.clear_btn)
        bar.addWidget(self.edit_btn)
        ll.addLayout(bar)
        self.uses = QTreeWidget()
        self.uses.setHeaderLabels(["Property", "Defined in", "Screens"])
        self.uses.setRootIsDecorated(False)
        self.uses.setUniformRowHeights(True)
        self.uses.setSelectionMode(QAbstractItemView.SingleSelection)
        free_columns(self.uses, "colour_editor.uses",
                     {0: fm.horizontalAdvance("List Default Glyph Recolour") + 40,
                      1: fm.horizontalAdvance("720x720/scheme/default.ini") + 20})
        self.uses.itemClicked.connect(self._use_clicked)
        self.uses.itemChanged.connect(lambda *_a: self._update_summary())
        ll.addWidget(self.uses, 1)
        split.addWidget(lower)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.refresh)
        for sig in (self.scope.currentIndexChanged, self.sort.currentIndexChanged, self.defaults.toggled):
            sig.connect(lambda *_a: self.refresh())
        self.search.textChanged.connect(lambda _t: self._timer.start())
        ctl.previewChanged.connect(self._schedule)
        ctl.projectChanged.connect(lambda *_a: self.refresh())
        self._dirty = True

    # ------------------------------------------------------------- refresh
    def _schedule(self) -> None:
        self._dirty = True
        if self.isVisible():
            self._timer.start()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if self._dirty:
            self.refresh()

    def modules(self) -> list[str]:
        if self.scope.currentData() == "all":
            return list(MODULES)
        return [self.ctl.module]

    def current_hex(self) -> str | None:
        it = self.colours.currentItem()
        return it.data(0, Qt.UserRole) if it else None

    def refresh(self) -> None:
        self._dirty = False
        r = self.ctl.resolver
        keep = self.current_hex()
        self.colours.blockSignals(True)
        self.colours.clear()
        if r is None:
            self.groups = {}
            self.colours.blockSignals(False)
            self._colour_selected(None, None)
            return
        self.groups = collect(r, self.modules(), self.defaults.isChecked())
        alt = f", alternative “{r.alternative}”" if r.alternative else ""
        scope = f"screen {self.ctl.module}" if self.scope.currentData() == "screen" else "all screens"
        self.context.setText(f"{len(self.groups)} colour(s) · {scope} · {r.choice.dim}{alt}")
        needle = self.search.text().strip().lstrip("#").lower()
        items = list(self.groups.items())
        mode = self.sort.currentData()
        if mode == "count":
            items.sort(key=lambda kv: (-len(kv[1]), kv[0]))
        elif mode == "hue":
            items.sort(key=lambda kv: hue_key(kv[0]))
        else:
            items.sort(key=lambda kv: kv[0])
        for hexv, uses in items:
            if needle and needle not in hexv.lower() and not any(
                    needle in u.name.lower() or needle in u.key.lower() for u in uses):
                continue
            secs = sorted({GROUP_LABELS.get(u.section, u.section) for u in uses})
            it = QTreeWidgetItem([f"#{hexv}", str(len(uses)), ", ".join(secs)])
            it.setIcon(0, swatch_icon(hexv))
            it.setData(0, Qt.UserRole, hexv)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            it.setToolTip(0, f"#{hexv}: {len(uses)} propert{'y' if len(uses) == 1 else 'ies'}\n"
                             + "\n".join(f"• {u.name}" for u in uses[:12]) + ("\n…" if len(uses) > 12 else ""))
            it.setToolTip(2, ", ".join(secs))
            self.colours.addTopLevelItem(it)
            if hexv == keep:
                self.colours.setCurrentItem(it)
        self.colours.blockSignals(False)
        self._colour_selected(self.colours.currentItem(), None)

    def select_colour(self, hexv: str) -> bool:
        for i in range(self.colours.topLevelItemCount()):
            it = self.colours.topLevelItem(i)
            if it.data(0, Qt.UserRole) == hexv.upper():
                self.colours.setCurrentItem(it)
                return True
        return False

    # ------------------------------------------------------------ selection
    def _colour_selected(self, cur, _prev) -> None:
        self.uses.blockSignals(True)
        self.uses.clear()
        hexv = cur.data(0, Qt.UserRole) if cur else None
        uses = self.groups.get(hexv, []) if hexv else []
        for u in uses:
            screens = "all" if self.scope.currentData() == "all" and len(u.modules) == len(MODULES) else \
                ", ".join(sorted(u.modules)) if len(u.modules) <= 3 else f"{len(u.modules)} screens"
            it = QTreeWidgetItem([u.name, (u.path or "default").split("/")[-1], screens])
            it.setData(0, Qt.UserRole, u)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if (u.editable or u.inherited) else Qt.Unchecked)
            it.setToolTip(0, f"{u.name}\nOriginal key: {u.section}.{u.key}\nDefined in: "
                             f"{u.path or 'built-in default'}\nScreens: {', '.join(sorted(u.modules))}")
            it.setToolTip(1, u.path or "Built-in MustardOS default")
            if not u.editable and not u.inherited:
                it.setToolTip(0, it.toolTip(0) + "\nRead-only source: cannot be changed here")
                it.setDisabled(True)
            self.uses.addTopLevelItem(it)
        self.uses.blockSignals(False)
        self.edit_btn.setEnabled(bool(uses))
        self.clear_btn.setEnabled(hexv is not None)
        self._update_summary()
        self.highlightChanged.emit({u.ident for u in uses})

    def clear_selection(self) -> None:
        self.colours.setCurrentItem(None)
        self.colours.clearSelection()
        self._colour_selected(None, None)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if obj is self.colours.viewport() and ev.type() == QEvent.MouseButtonPress \
                and ev.button() == Qt.LeftButton:
            it = self.colours.itemAt(ev.position().toPoint())
            if it is None or (it is self.colours.currentItem() and it.isSelected()):
                self.clear_selection()          # empty area, or the selected colour clicked again
                return True
        if obj is self.colours and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
            self.clear_selection()
            return True
        return super().eventFilter(obj, ev)

    def checked_uses(self) -> list[ColourUse]:
        out = []
        for i in range(self.uses.topLevelItemCount()):
            it = self.uses.topLevelItem(i)
            if it.checkState(0) == Qt.Checked and not it.isDisabled():
                out.append(it.data(0, Qt.UserRole))
        return out

    def _update_summary(self) -> None:
        hexv = self.current_hex()
        if not hexv:
            self.summary.setText("Select a colour to see where it is used.")
            return
        n = self.uses.topLevelItemCount()
        c = len(self.checked_uses())
        files = {u.path or "default" for u in self.groups.get(hexv, [])}
        self.summary.setText(f"<b>#{hexv}</b>: {n} propert{'y' if n == 1 else 'ies'} in {len(files)} file(s)"
                             + (f" · {c} checked" if c != n else ""))

    def _use_clicked(self, it, _col) -> None:
        u = it.data(0, Qt.UserRole)
        if u is not None:
            self.revealRequested.emit(u.ident)

    # ------------------------------------------------------------------ edit
    def edit_selected(self) -> None:
        hexv = self.current_hex()
        uses = self.checked_uses()
        if not hexv or not uses or self.ctl.project is None:
            return
        new = pick_colour(self, hexv, f"Replace #{hexv}")
        if not new or new == hexv:
            return
        dlg = BulkReplaceDialog(self.ctl, hexv, new, uses, self.modules(), self)
        if dlg.exec() and dlg.apply():
            remember_colour(new)
            self.refresh()
            self.select_colour(new)


class BulkReplaceDialog(QDialog):
    """Confirmation: old and new colour, every property and file that will change."""

    def __init__(self, ctl, old: str, new: str, uses: list[ColourUse], modules: list[str], parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.old, self.new, self.uses = old, new, uses
        self.setWindowTitle("Replace colour")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        for label, hv in (("Original", old), ("New", new)):
            sw = QLabel()
            sw.setPixmap(swatch_icon(hv, 28).pixmap(28, 28))
            head.addWidget(sw)
            head.addWidget(QLabel(f"{label}<br><b>#{hv}</b>"))
            if label == "Original":
                head.addWidget(QLabel("→"))
        head.addStretch(1)
        lay.addLayout(head)
        r = ctl.resolver
        self.mode = compact(QComboBox())
        self.mode.addItem("Where each value is defined", "source")
        self.alt_file = None
        if r.alternative:
            ref = r.view.find(f"alternate/{r.alternative}.ini")
            if ref and not ref.startswith("<"):
                self.alt_file = ref
                self.mode.addItem(f"As overrides in alternative “{r.alternative}” only", "alternative")
        self.mode.setToolTip("“Where each value is defined” changes the files listed below. Writing overrides "
                             "into the previewed INI alternative leaves the shared files and other alternatives "
                             "untouched.")
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel("Write"))
        mrow.addWidget(self.mode)
        mrow.addStretch(1)
        lay.addLayout(mrow)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(["Property", "Original key", "File that changes", "Note"])
        self.table.setRootIsDecorated(False)
        from .widgets import free_columns
        free_columns(self.table, "colour_editor.confirm", {0: 220, 1: 220, 2: 220})
        lay.addWidget(self.table, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText("Replace")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.modules_all = list(MODULES)
        self.mode.currentIndexChanged.connect(self._fill)
        self._fill()

    def _fill(self) -> None:
        r = self.ctl.resolver
        self.rows = plan_replace(r, self.uses, self.mode.currentData(), self.ctl.target_for, self.alt_file,
                                 self.modules_all if self.mode.currentData() == "alternative" else None)
        self.table.clear()
        for row in self.rows:
            it = QTreeWidgetItem([row.use.name, f"{row.use.section}.{row.use.key}", row.path or "(skipped)",
                                  row.note])
            if row.path is None or row.note:
                set_tone_item(it, 3)
            self.table.addTopLevelItem(it)
        for c in range(3):
            self.table.resizeColumnToContents(c)
        files = sorted({row.path for row in self.rows if row.path})
        n = sum(1 for row in self.rows if row.path)
        self.info.setText(f"{n} value(s) in {len(files)} file(s) will change: " + ", ".join(files)
                          + ". This is one undo step.")
        self.ok.setEnabled(n > 0)

    def apply(self) -> bool:
        changes = [(row.path, row.use.section, row.use.key, self.new) for row in self.rows if row.path]
        return self.ctl.set_values(changes, f"Replace colour #{self.old} with #{self.new} ({len(changes)} values)")


def set_tone_item(it: QTreeWidgetItem, col: int) -> None:
    from . import theme_colours as tc
    it.setForeground(col, tc.colour("warning"))
