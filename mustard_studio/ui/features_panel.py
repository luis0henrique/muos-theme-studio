"""Theme features panel: what the theme uses, grouped, with the three status marks.

Reads everything from core.features (no detection logic here). Groups are collapsible and remember
whether they were open. Marks are text symbols as well as colours, so state never depends on colour.
"""
from __future__ import annotations

import html

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..core.features import GROUPS, PROBLEM, UNUSED, USED, Feature, FeatureState, detect_all, summary
from ..core.versions import NEWEST
from . import theme_colours as tc
from .controller import ProjectController
from .widgets import free_columns

TONE = {USED: "success", UNUSED: "muted", PROBLEM: "error"}
LABEL = {USED: "Used", UNUSED: "Not used", PROBLEM: "Problem"}


def feature_tooltip(f: Feature, st: FeatureState) -> str:
    tip = [f"<b>{html.escape(f.title)}</b> &nbsp;{st.mark} {LABEL[st.status]}", html.escape(f.description)]
    if st.note:
        tip.append(html.escape(st.note))
    if f.needs_newer:
        tip.append(f"<i>Needs MustardOS {NEWEST} or newer; older firmware ignores it.</i>")
    if not f.editable:
        tip.append("<i>View only: the editor shows it but cannot change it yet.</i>")
    if st.evidence:
        more = f"<br>… and {len(st.evidence) - 8} more" if len(st.evidence) > 8 else ""
        tip.append("Found in:<br><code>" + "<br>".join(html.escape(e) for e in st.evidence[:8]) + "</code>" + more)
    return "<br>".join(tip)


class FeaturesPanel(QWidget):
    openFile = Signal(str)                 # a file that shows the feature (double-click)
    editFeature = Signal(str)              # double-click on a feature that has its own editor

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._dirty = False
        self.editors: set[str] = set()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        tc.set_tone(self.summary, "dim")
        lay.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Feature", "Details"])
        self._user_cols = False
        free_columns(self.tree, "features", {0: 180}, on_custom=self._columns_customised)
        self.tree.setIndentation(10)
        self.tree.itemExpanded.connect(lambda it: self._remember(it, True))
        self.tree.itemCollapsed.connect(lambda it: self._remember(it, False))
        self.tree.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.tree)
        self.states: list[tuple[Feature, FeatureState]] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        ctl.projectChanged.connect(self.schedule)
        ctl.contentChanged.connect(lambda _e: self.schedule())
        ctl.previewChanged.connect(self.schedule)

    def schedule(self) -> None:
        self._timer.start()

    # ------------------------------------------------------------- content
    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._dirty:
            self._timer.start()

    def refresh(self) -> None:
        self._timer.stop()
        self._dirty = not self.isVisible() and self.ctl.project is not None
        if self._dirty:                          # hidden (Simple workspace or a background tab)
            return
        if self.ctl.project is None or self.ctl.busy:
            self.states = []
            self.tree.clear()
            self.summary.setText("")
            return
        self.states = detect_all(self.ctl.project, self.ctl.resolver)
        self._populate()

    def _populate(self) -> None:
        settings = QSettings()
        scroll = self.tree.verticalScrollBar().value()
        self.tree.clear()
        for group in GROUPS:
            rows = [(f, st) for f, st in self.states if f.group == group]
            if not rows:
                continue
            used = sum(1 for _f, st in rows if st.status != UNUSED)
            head = QTreeWidgetItem([group, f"{used}/{len(rows)}"])
            head.setData(0, Qt.UserRole, ("group", group))
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            head.setForeground(1, QBrush(tc.colour("muted")))
            head.setFirstColumnSpanned(False)
            self.tree.addTopLevelItem(head)
            for f, st in rows:
                head.addChild(self._row(f, st))
            head.setExpanded(settings.value(f"features/open/{group}", True, type=bool))
        problems = sum(1 for _f, st in self.states if st.status == PROBLEM)
        self.summary.setText(summary(self.states) + (f" · {problems} with a problem" if problems else ""))
        self._fit_columns()
        self.tree.verticalScrollBar().setValue(scroll)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit_columns()

    def _columns_customised(self, custom: bool) -> None:
        self._user_cols = custom
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Until the user sets the widths, the names get all the space the details do not need."""
        if not self._user_cols:
            details = max(self.tree.sizeHintForColumn(1), self.tree.header().sectionSizeHint(1))
            self.tree.setColumnWidth(0, max(120, self.tree.viewport().width() - details))
            self.tree.setColumnWidth(1, details)

    def _row(self, f: Feature, st: FeatureState) -> QTreeWidgetItem:
        badges = []
        if f.needs_newer:
            badges.append(NEWEST)
        if not f.editable:
            badges.append("view only")
        it = QTreeWidgetItem([f"{st.mark}  {f.title}", "  ".join(badges)])
        it.setData(0, Qt.UserRole, ("feature", f.id))
        it.setForeground(0, QBrush(tc.colour(TONE[st.status]) if st.status != USED else tc.colour("text")))
        it.setForeground(1, QBrush(tc.colour("info")))
        if st.note:
            it.setText(0, f"{st.mark}  {f.title}  ·  {st.note}")
        tip = feature_tooltip(f, st)
        it.setToolTip(0, tip)
        it.setToolTip(1, it.toolTip(0))
        return it

    def _remember(self, item: QTreeWidgetItem, open_: bool) -> None:
        kind, name = item.data(0, Qt.UserRole) or ("", "")
        if kind == "group":
            QSettings().setValue(f"features/open/{name}", open_)

    def _open(self, item: QTreeWidgetItem, _col: int) -> None:
        kind, fid = item.data(0, Qt.UserRole) or ("", "")
        if kind != "feature":
            return
        if fid in self.editors:
            self.editFeature.emit(fid)
            return
        st = next((s for f, s in self.states if f.id == fid), None)
        if st and st.evidence and self.ctl.project:
            first = st.evidence[0].split("#")[0].split(": ")[0]
            if self.ctl.project.exists(first):
                self.openFile.emit(first)

    def state(self, feature_id: str) -> FeatureState | None:
        return next((s for f, s in self.states if f.id == feature_id), None)
