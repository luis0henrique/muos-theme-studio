"""Graphical scheme editor: every documented key, grouped by section, with
effective values, provenance and a selectable write target."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QSizePolicy, QSplitter, QVBoxLayout, QWidget)

from ..core.scheme_schema import GROUP_LABELS
from .controller import ProjectController
from . import theme_colours as tc
from .theme_colours import set_tone
from .property_panel import PropertyPanel


class SchemeEditor(QWidget):
    openFile = Signal(str, str, str)

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        # Two compact rows instead of one long one, so the dock can be made narrow.
        row0 = QHBoxLayout()
        row0.setSpacing(6)
        row0.addWidget(QLabel("Write to"))
        self.target = QComboBox()
        self.target.setToolTip("Which scheme file receives edits made here and on the canvas. The same setting as "
                               "Write to in the preview toolbar; here you can also pick one file.")
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.target.setMinimumContentsLength(10)
        self.target.activated.connect(self._target_changed)
        row0.addWidget(self.target, 1)
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search properties (name, key or description)…")
        self.search.setToolTip("Matches readable names (“help background”), INI keys (HELP_BACKGROUND, "
                               "help.HELP_RADIUS) and descriptions")
        self.search.setClearButtonEnabled(True)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)       # rebuild once typing pauses, not per keystroke
        self._search_timer.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        row1.addWidget(self.search, 1)
        self.only_set = QCheckBox("Only set by theme")
        self.only_set.setToolTip("Show only values the theme sets (hide built-in defaults)")
        self.only_set.toggled.connect(self._filter)
        row1.addWidget(self.only_set)
        lay.addLayout(row0)
        lay.addLayout(row1)
        self.layers_label = QLabel("")
        self.layers_label.setWordWrap(True)
        self.layers_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.layers_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        set_tone(self.layers_label, "dim")
        lay.addWidget(self.layers_label)
        self.split = QSplitter(Qt.Horizontal)
        self.split.setObjectName("scheme_split")
        self.split.setChildrenCollapsible(False)
        self.sections = _SectionList()
        self.sections.currentItemChanged.connect(self._section_changed)
        self.panel = PropertyPanel(ctl, grouped=False)
        self.panel.compact = True
        self.panel.setMinimumWidth(120)
        self._colour_keys: set = set()
        self._object_keys: set = set()
        self.panel.openFile.connect(self.openFile)
        self.split.addWidget(self.sections)
        self.split.addWidget(self.panel)
        # The list keeps its width when the dock is resized; the table takes the rest.
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([self.sections.sizeHint().width(), 10_000])
        self._user_split = False
        self.split.splitterMoved.connect(lambda *_a: setattr(self, "_user_split", True))
        lay.addWidget(self.split, 1)
        ctl.projectChanged.connect(self.reload)
        ctl.previewChanged.connect(self._refresh)
        self._last_module = None
        self.reload()

    def reload(self) -> None:
        r = self.ctl.resolver
        self.sections.blockSignals(True)
        self.sections.clear()
        if r is not None:
            for sec in r.schema.sections():
                it = QListWidgetItem(f"{GROUP_LABELS.get(sec, sec)}")
                it.setData(Qt.UserRole, sec)
                it.setToolTip(f"[{sec}]")
                self.sections.addItem(it)
        self.sections.blockSignals(False)
        if not self._user_split:
            self.split.setSizes([self.sections.sizeHint().width(), max(1, self.split.width())])
        if self.sections.count():
            self.sections.setCurrentRow(0)
        self._refresh_targets()

    def _refresh_targets(self) -> None:
        self.target.blockSignals(True)
        self.target.clear()
        r = self.ctl.resolver
        self.target.addItem("Where each value is defined (smart)", ("policy", "source"))
        self.target.addItem("This screen's file", ("policy", "module"))
        self.target.addItem("default.ini (all screens, this resolution)", ("policy", "default"))
        self.target.addItem("global.ini (whole theme)", ("policy", "global"))
        if r is not None and (r.uses_json() or any(f.lower().endswith("theme.json")
                                                   for f in self.ctl.project.list_files())):
            self.target.addItem("theme.json, this screen's section", ("policy", "json-screen"))
            self.target.addItem("theme.json (all screens, this resolution)", ("policy", "json"))
            if len(r.all_theme_json()) > 1:
                self.target.addItem("Every theme.json (all resolutions)", ("policy", "json-all"))
        if r is not None and r.alternative and r.view.find(f"alternate/{r.alternative}.json"):
            self.target.addItem(f"Alternative '{r.alternative}' (.json)", ("policy", "alt-json"))
        if r is not None:
            files = [f for f in self.ctl.project.list_files()
                     if (f.lower().endswith(".ini") and ("scheme/" in f.lower() or f.lower().startswith("alternate/")))
                     or f.lower().endswith("theme.json")
                     or (f.lower().startswith("alternate/") and f.lower().endswith(".json")
                         and not f.lower().endswith(("_bootlogo.json", "_reboot.json", "_shutdown.json")))]
            for f in files:
                self.target.addItem(f"File: {f}", ("file", f))
        # restore selection
        want = ("file", self.panel.explicit_target) if self.panel.explicit_target else ("policy", self.ctl.policy.target)
        for i in range(self.target.count()):
            if self.target.itemData(i) == want:
                self.target.setCurrentIndex(i)
        self.target.blockSignals(False)

    def _target_changed(self, _i: int) -> None:
        kind, val = self.target.currentData()
        self.ctl.policy.scope = ""            # an Advanced choice replaces the Simple "Changes apply to"
        if kind == "policy":
            self.ctl.policy.target = val
            self.panel.explicit_target = None
        else:
            self.panel.explicit_target = val
        self.ctl.message.emit(f"Edits will be written to: {self.target.currentText()}")

    def _section_changed(self, cur, _prev) -> None:
        if cur is None:
            return
        self._load_section()

    def _load_section(self) -> None:
        r = self.ctl.resolver
        if r is None:
            self.panel.set_keys([])
            return
        if self.search.text().strip():
            keys = [f.ident for f in r.schema.fields]
            self.panel.grouped = True
        else:
            item = self.sections.currentItem()
            sec = item.data(Qt.UserRole) if item else None
            keys = [f.ident for f in r.schema.in_section(sec)] if sec else []
            self.panel.grouped = False
        self.panel.setRootIsDecorated(self.panel.grouped)
        self.panel.filter_text = self.search.text().strip()
        self.panel.only_set = self.only_set.isChecked()
        self.panel.set_keys(keys)

    def _filter(self, *_a) -> None:
        self._load_section()

    def _refresh(self) -> None:
        r = self.ctl.resolver
        if r is None:
            self.layers_label.setText("")
            return
        layers = r.layers(self.ctl.module)
        chain = " → ".join(l.path for l in layers) or "(no scheme files: built-in defaults)"
        self.layers_label.setText(f"<b>{self.ctl.module}</b> · {r.choice.dim} · {len(layers)} file(s)")
        self.layers_label.setToolTip(f"Files read for this screen, later wins:<br>{chain}")
        if self.ctl.module != self._last_module:
            self._last_module = self.ctl.module
            self._load_section()
        else:
            self.panel.refresh_values()
        if self.target.count() and self.ctl.project and self.target.count() - 4 != sum(
                1 for f in self.ctl.project.list_files() if f.lower().endswith(".ini")
                and ("scheme/" in f.lower() or f.lower().startswith("alternate/"))):
            self._refresh_targets()


    # --------------------------------------------------- colour editor and canvas links
    def highlight(self, idents: set) -> None:
        """Mark keys using the colour selected in the Colour Editor (◆, blue)."""
        self._colour_keys = set(idents)
        self.panel.set_highlight(self._colour_keys)
        self._mark_sections()

    def show_object(self, idents: set) -> None:
        """Mark keys that affect the element selected on the canvas (▸, green). When the category shown has
        none of them, switch to the category that has the most."""
        self._object_keys = set(idents)
        self.panel.set_object_keys(self._object_keys)
        self._mark_sections()
        if not idents or self.search.text().strip():
            return
        cur = self.sections.currentItem()
        sec = cur.data(Qt.UserRole) if cur else None
        if any(s == sec for s, _k in idents):
            return
        counts: dict[str, int] = {}
        for s_, _k in idents:
            counts[s_] = counts.get(s_, 0) + 1
        best = max(counts, key=counts.get)
        for i in range(self.sections.count()):
            if self.sections.item(i).data(Qt.UserRole) == best:
                self.sections.setCurrentRow(i)
                break

    def _mark_sections(self) -> None:
        colour_tint, object_tint = tc.colour("highlight_row"), tc.colour("object_row")
        for i in range(self.sections.count()):
            it = self.sections.item(i)
            sec = it.data(Qt.UserRole)
            nc = sum(1 for s, _k in self._colour_keys if s == sec)
            no = sum(1 for s, _k in self._object_keys if s == sec)
            label = GROUP_LABELS.get(sec, sec)
            marks = (f"  ◆{nc}" if nc else "") + (f"  ▸{no}" if no else "")
            it.setText(label + marks)
            it.setBackground(colour_tint if nc else object_tint if no else QBrush())
            f = it.font()
            f.setBold(bool(nc or no))
            it.setFont(f)
            tip = f"[{sec}]"
            if nc:
                tip += f" · ◆ {nc} use{'s' if nc != 1 else ''} the colour selected in the Colour Editor"
            if no:
                tip += f" · ▸ {no} affect{'s' if no == 1 else ''} the element selected on the canvas"
            it.setToolTip(tip)

    def set_compact(self, on: bool) -> None:
        self.panel.compact = on
        self.panel.rebuild()

    def reveal(self, ident: tuple) -> None:
        """Show one property: switch to its category, select and scroll to it."""
        if self.search.text():
            self.search.clear()
        for i in range(self.sections.count()):
            if self.sections.item(i).data(Qt.UserRole) == ident[0]:
                if self.sections.currentRow() != i:
                    self.sections.setCurrentRow(i)
                break
        self.panel.reveal(ident)

    # ---------------------------------------------------------------- layout
    def save_layout(self) -> dict:
        return {"split": bytes(self.split.saveState()).hex(), "header": self.panel.header_state().hex()}

    def restore_layout(self, state) -> None:
        """Restore saved splitter/column positions; ignore anything outdated or degenerate."""
        if not isinstance(state, dict):
            return
        try:
            split = bytes.fromhex(state.get("split", ""))
            header = bytes.fromhex(state.get("header", ""))
        except (TypeError, ValueError):
            return
        if split and self.split.restoreState(split):
            self._user_split = True
            sizes = self.split.sizes()
            if len(sizes) != 2 or not (80 <= sizes[0] <= 420):
                self.split.setSizes([self.sections.sizeHint().width(), 10_000])
                self._user_split = False
        if header:
            self.panel.restore_header_state(header)


class _SectionList(QListWidget):
    """Category list whose preferred width follows its longest label (no hard maximum).

    A fixed maximum width inside a QSplitter left an empty strip between the
    list and the table until the handle was dragged; a size hint lets the
    splitter allocate the right width from the first layout pass.
    """

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        widest = max((fm.horizontalAdvance(self.item(i).text()) for i in range(self.count())), default=120)
        return QSize(widest + 26, super().sizeHint().height())   # text + frame + padding

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(80, 60)
