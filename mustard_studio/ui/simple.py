"""Simple workspace: Screens list + Theme features (left) and the screen's Layout switcher (right).

Built from the approved mockup (docs/mockups/simple_workspace.html). Everything shown here reads the
same core modules as the Advanced workspace (core.features, core.layout_switch); nothing is duplicated.
Section titles collapse and remember their state (owner's request, 2026-12-17).
"""
from __future__ import annotations

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from ..core.constants import module_title
from ..core.features import GROUPS, PROBLEM, UNUSED, Feature, FeatureState, detect_all, summary
from ..core.layout_switch import (CAROUSEL, DEFAULT_STYLE, FREE, FREE_SCREENS, GRID, LIST, MODE_HELP, MODE_TITLES,
                                  SCOPES, STYLE, STYLE_SCREEN, counts, current_layout, free_layout, menu_style,
                                  plan_layout, plan_style)
from ..core.menu_style import STYLES, TITLES
from ..core.versions import NEWEST
from . import theme_colours as tc
from .controller import ProjectController
from .features_panel import feature_tooltip
from .style_icons import ICON_SIZE, style_icon
from .widgets import compact

TONE = {"used": "success", "unused": "muted", "problem": "error"}


def _label(text: str = "", tone: str = "", role: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if tone:
        tc.set_tone(lb, tone)
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


class Section(QWidget):
    """A titled block whose title collapses it; the open/closed state is remembered."""

    def __init__(self, title: str, key: str, parent=None):
        super().__init__(parent)
        self.key = f"simple/open/{key}"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QWidget()
        bar.setProperty("role", "sechead")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        head = QHBoxLayout(bar)
        head.setContentsMargins(0, 0, 6, 0)
        self.button = QToolButton()
        self.button.setProperty("role", "section")
        self.button.setText(title)
        self.button.setCheckable(True)
        self.button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.button.setArrowType(Qt.DownArrow)
        self.button.setIconSize(QSize(8, 8))
        self.button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.button.toggled.connect(self._toggled)
        self.hint = _label(role="sechint")
        head.addWidget(self.button, 1)
        head.addWidget(self.hint)
        lay.addWidget(bar)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 4)
        self.body_lay.setSpacing(0)
        lay.addWidget(self.body)
        open_ = QSettings().value(self.key, True, type=bool)
        self.button.setChecked(open_)
        self._toggled(open_)

    def _toggled(self, open_: bool) -> None:
        self.body.setVisible(open_)
        self.button.setArrowType(Qt.DownArrow if open_ else Qt.RightArrow)
        QSettings().setValue(self.key, open_)

    @property
    def is_open(self) -> bool:
        return self.button.isChecked()

    def set_open(self, open_: bool) -> None:
        self.button.setChecked(open_)


class FeatureRow(QWidget):
    """● Title  note  [2612] [view only]  [+ Add]"""

    addClicked = Signal(str)
    editClicked = Signal(str)

    def __init__(self, f: Feature, st: FeatureState, can_add: bool, can_edit: bool = False, parent=None):
        super().__init__(parent)
        self.feature, self.state = f, st
        self.setProperty("role", "featrow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 2, 6, 2)
        lay.setSpacing(6)
        self.mark = _label(st.mark, TONE[st.status])
        self.mark.setFixedWidth(12)
        self.title = _label(f.title, "muted" if st.status == UNUSED else ("error" if st.status == PROBLEM else ""))
        lay.addWidget(self.mark)
        lay.addWidget(self.title)
        self.note = _label(st.note, "error" if st.status == PROBLEM else "muted")
        self.note.setMinimumWidth(0)
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.note, 1)
        self.badges: list[QLabel] = []
        if f.needs_newer:
            b = _label(NEWEST, "info", "badge")
            b.setToolTip(f"Needs MustardOS {NEWEST} or newer")
            self.badges.append(b)
        if not f.editable:
            b = _label("view only", "readonly", "badge")
            b.setToolTip("Shown, not editable in this version")
            self.badges.append(b)
        for b in self.badges:
            lay.addWidget(b)
        self.add = None
        if can_add and st.status == UNUSED:
            self.add = QPushButton("+ Add")
            self.add.setProperty("role", "add")
            self.add.setCursor(Qt.PointingHandCursor)
            self.add.clicked.connect(lambda: self.addClicked.emit(f.id))
            lay.addWidget(self.add)
        self.edit = None
        if can_edit and st.status != UNUSED:
            self.edit = QPushButton("Edit")
            self.edit.setProperty("role", "add")
            self.edit.setCursor(Qt.PointingHandCursor)
            self.edit.clicked.connect(lambda: self.editClicked.emit(f.id))
            lay.addWidget(self.edit)
        self.setToolTip(feature_tooltip(f, st))


class SimpleSidebar(QWidget):
    """Left panel of the Simple workspace."""

    addFeature = Signal(str)          # feature id: the window runs its Add action
    editFeature = Signal(str)         # feature id: opens its editor

    def __init__(self, ctl: ProjectController, addable: set[str] | None = None, editors: set[str] | None = None,
                 parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.addable = set(addable or ())
        self.editors = set(editors or ())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        inner = QWidget()
        scroll.setWidget(inner)
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(4, 4, 0, 4)
        self.lay.setSpacing(2)

        self.screens_sec = Section("Screens", "screens")
        self.screens = QListWidget()
        self.screens.setProperty("role", "screens")
        self.screens.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.screens.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.screens.itemClicked.connect(self._screen_clicked)
        self.screens_sec.body_lay.addWidget(self.screens)
        self.lay.addWidget(self.screens_sec)

        self.features_title = _label("THEME FEATURES", role="sechint")
        self.features_title.setContentsMargins(6, 8, 0, 2)
        self.lay.addWidget(self.features_title)
        self.groups: dict[str, Section] = {}
        for g in GROUPS:
            sec = Section(g, f"group/{g}")
            self.groups[g] = sec
            self.lay.addWidget(sec)
        self.lay.addStretch(1)
        self.rows: dict[str, FeatureRow] = {}
        self.states: list[tuple[Feature, FeatureState]] = []
        self._dirty = True

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        ctl.projectChanged.connect(self._fill_screens)
        ctl.projectChanged.connect(self._timer.start)
        ctl.contentChanged.connect(lambda _e: self._timer.start())
        ctl.previewChanged.connect(self._timer.start)
        ctl.previewChanged.connect(self._sync_screen)
        self._fill_screens()

    # ------------------------------------------------------------- screens
    def _fill_screens(self) -> None:
        self.screens.clear()
        for sid, scr in self.ctl.nav.screens.items():
            base, _, sub = sid.partition(":")
            title = module_title(scr.module)
            text = f"{title}: games list" if sub else title
            it = QListWidgetItem(("    " if sub else "") + text)
            it.setData(Qt.UserRole, sid)
            it.setToolTip(f"{text} ({scr.module})")
            self.screens.addItem(it)
        self.screens.setFixedHeight(self.screens.sizeHintForRow(0) * self.screens.count() + 6
                                    if self.screens.count() else 0)
        self._sync_screen()

    def _screen_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.UserRole)
        if sid and sid != self.ctl.nav.screen.id:
            self.ctl.screen_jump(sid)

    def _sync_screen(self) -> None:
        cur = self.ctl.nav.screen.id
        for i in range(self.screens.count()):
            it = self.screens.item(i)
            if it.data(Qt.UserRole) == cur and not it.isSelected():
                self.screens.blockSignals(True)
                self.screens.setCurrentItem(it)
                self.screens.blockSignals(False)

    # ------------------------------------------------------------ features
    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._dirty:
            self._timer.start()

    def refresh(self) -> None:
        self._timer.stop()
        self._dirty = not self.isVisible() and self.ctl.project is not None
        if self._dirty:                          # hidden (Advanced workspace): scan when shown again
            return
        if self.ctl.project is None or self.ctl.busy:
            self.states = []
        else:
            self.states = detect_all(self.ctl.project, self.ctl.resolver)
        self.rows.clear()
        for g, sec in self.groups.items():
            while sec.body_lay.count():
                w = sec.body_lay.takeAt(0).widget()
                if w:
                    w.deleteLater()
            rows = [(f, st) for f, st in self.states if f.group == g]
            sec.setVisible(bool(rows))
            sec.hint.setText(f"{sum(1 for _f, st in rows if st.status != UNUSED)}/{len(rows)}" if rows else "")
            for f, st in rows:
                row = FeatureRow(f, st, f.id in self.addable, f.id in self.editors)
                row.addClicked.connect(self.addFeature)
                row.editClicked.connect(self.editFeature)
                sec.body_lay.addWidget(row)
                self.rows[f.id] = row
        self.features_title.setText("THEME FEATURES   " + (summary(self.states) if self.states else ""))


class ScreenPanel(QWidget):
    """Right panel: the screen being edited, its Layout switcher and where changes are written."""

    adjustStyle = Signal()

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)
        self.title = _label("", role="title")
        lay.addWidget(self.title)

        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(_label("Layout  ", "dim"))
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        for mode in (LIST, GRID, CAROUSEL, FREE, STYLE):
            b = QPushButton(MODE_TITLES[mode])
            b.setProperty("role", "seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, m=mode: self.switch(m))
            self.mode_group.addButton(b)
            self.mode_buttons[mode] = b
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        size = QHBoxLayout()
        self.cols_label = _label("Columns", "dim")
        self.cols = compact(QSpinBox())
        self.cols.setRange(1, 12)
        self.rows_label = _label("Rows", "dim")
        self.rows = compact(QSpinBox())
        self.rows.setRange(1, 12)
        for w in (self.cols_label, self.cols, self.rows_label, self.rows):
            size.addWidget(w)
        size.addStretch(1)
        self.cols.editingFinished.connect(self._size_edited)
        self.rows.editingFinished.connect(self._size_edited)
        lay.addLayout(size)

        zoom_row = QHBoxLayout()
        self.zoom_label = _label("Highlight zoom", "dim")
        self.zoom = compact(QSpinBox())
        self.zoom.setRange(100, 200)
        self.zoom.setSingleStep(5)
        self.zoom.setSuffix(" %")
        self.zoom.setSpecialValueText("Off")
        self.zoom.setKeyboardTracking(False)
        tip = (f"Enlarges the highlighted item (MustardOS {NEWEST}). Shown in Preview mode; it animates on the "
               "device when [grid] CELL_ANIMATION_TIME is above 0.")
        self.zoom_label.setToolTip(tip)
        self.zoom.setToolTip(tip)
        self.zoom.valueChanged.connect(self._zoom_edited)
        zoom_row.addWidget(self.zoom_label)
        zoom_row.addWidget(self.zoom)
        zoom_row.addStretch(1)
        lay.addLayout(zoom_row)

        style_row = QHBoxLayout()
        self.styles = QComboBox()
        self.styles.setIconSize(ICON_SIZE)
        self.styles.setMaxVisibleItems(12)
        self.styles.setToolTip("The preview places every item where MustardOS does; the movement between items "
                               "is only on the device.")
        for key in STYLES:
            self.styles.addItem(TITLES[key], key)
        self._icons_for = None
        self.styles.activated.connect(lambda _i: self.switch_style(self.styles.currentData()))
        self.adjust = QPushButton("Adjust\u2026")
        self.adjust.setToolTip("Size, spacing, tilt, item name and more")
        self.adjust.clicked.connect(self.adjustStyle)
        style_row.addWidget(self.styles, 1)
        style_row.addWidget(self.adjust)
        lay.addLayout(style_row)

        self.notes = _label("", "warning", wrap=True)
        self.notes.setVisible(False)
        lay.addWidget(self.notes)

        apply_row = QHBoxLayout()
        apply_row.addWidget(_label("Changes apply to", "dim"))
        self.scope = QComboBox()
        for sid, label in SCOPES:
            self.scope.addItem(label, sid)
        self.scope.currentIndexChanged.connect(self._scope_changed)
        apply_row.addWidget(self.scope, 1)
        lay.addLayout(apply_row)
        lay.addStretch(1)

        ctl.previewChanged.connect(self.refresh)
        ctl.projectChanged.connect(self.refresh)
        self.refresh()

    # --------------------------------------------------------------- state
    def refresh(self) -> None:
        r = self.ctl.resolver
        scr = self.ctl.nav.screen
        self.title.setText(module_title(scr.module) if r else "No theme open")
        enabled = r is not None and scr.grid_capable
        mode = current_layout(r, scr.module) if r is not None else LIST
        free_ok = scr.module in FREE_SCREENS
        for m, b in self.mode_buttons.items():
            b.setEnabled(enabled and (m not in (FREE, STYLE) or free_ok))
            b.setChecked(m == mode)
        cols, rows = counts(r, scr.module) if r is not None else (0, 0)
        self._set_size(mode, cols, rows)
        for m, b in self.mode_buttons.items():
            if r is not None and not scr.grid_capable:
                b.setToolTip("This screen is always a list in MustardOS.")
            elif m == FREE and not free_ok:
                b.setToolTip("Only the main menu has items that can be placed one by one.")
            elif m == STYLE and not free_ok:
                b.setToolTip("Only the main menu has styles.")
            else:
                b.setToolTip(MODE_HELP[m] + (f"\nNeeds MustardOS {NEWEST}." if m in (FREE, STYLE) else ""))
        for w in (self.styles, self.adjust):
            w.setVisible(mode == STYLE)
        if mode == STYLE:
            self._fill_icons()
            self.styles.setCurrentIndex(self.styles.findData(menu_style(r, scr.module)))
        src = free_layout(r, scr.module) if r is not None and mode == FREE else None
        for w in (self.zoom_label, self.zoom):
            w.setVisible(src is not None)
            w.setEnabled(bool(src and src.editable))
        if src is not None:
            self.zoom.blockSignals(True)
            self.zoom.setValue(src.focus_zoom if src.focus_zoom > 100 else 100)
            self.zoom.blockSignals(False)
        scope = self.ctl.policy.scope or "source"
        idx = self.scope.findData(scope)
        self.scope.blockSignals(True)
        self.scope.setCurrentIndex(max(0, idx))
        alt_item = self.scope.model().item(self.scope.findData("alternative"))
        if alt_item is not None:
            alt_item.setEnabled(bool(r and r.alternative))
        self.scope.blockSignals(False)
        self._show_target()

    def _fill_icons(self) -> None:
        pal = self.palette()
        text, accent = pal.text().color(), tc.colour("accent")
        if self._icons_for != (text.rgb(), accent.rgb()):
            self._icons_for = (text.rgb(), accent.rgb())
            for i in range(self.styles.count()):
                self.styles.setItemIcon(i, style_icon(self.styles.itemData(i), text, accent))

    def _set_size(self, mode: str, cols: int, rows: int) -> None:
        grid, car = mode == GRID, mode == CAROUSEL
        for w in (self.cols_label, self.cols):
            w.setVisible(grid or car)
        for w in (self.rows_label, self.rows):
            w.setVisible(grid)
        self.cols_label.setText("Items" if car else "Columns")
        self.cols_label.setToolTip("Items shown in the row" if car else "")
        for spin, v in ((self.cols, max(cols, rows) if car else cols), (self.rows, rows)):
            spin.blockSignals(True)
            spin.setValue(max(1, v))
            spin.blockSignals(False)
        self.cols.setSingleStep(2 if car else 1)
        self.cols.setMinimum(3 if car else 1)

    def _show_target(self) -> None:
        r = self.ctl.resolver
        if r is None:
            self.scope.setToolTip("")
            return
        from ..core.json_document import split_target
        from ..core.layout_switch import layout_target
        named = current_layout(r, self.ctl.nav.screen.module) == STYLE
        t, _note = layout_target(r, self.ctl.nav.screen.module, "MENU_STYLE_NAME" if named else "COLUMN_COUNT",
                                 "screen" if self.ctl.policy.scope in ("", "source") else self.ctl.policy.scope,
                                 "misc" if named else "grid")
        shown = "every theme.json" if t.startswith("*") else split_target(t)[0] + \
            (" (this screen's section)" if "#modules/" in t else "")
        self.scope.setToolTip(f"Where edits are saved.\nLayout: {shown}")

    def _scope_changed(self, _i: int) -> None:
        self.ctl.set_scope(self.scope.currentData())
        self._show_target()

    # ------------------------------------------------------------- actions
    def switch(self, mode: str, cols: int | None = None, rows: int | None = None) -> bool:
        r = self.ctl.resolver
        scr = self.ctl.nav.screen
        if mode == STYLE:
            return self.switch_style(menu_style(r, STYLE_SCREEN) or DEFAULT_STYLE) if r is not None else False
        if r is None or (mode == FREE and scr.module not in FREE_SCREENS):
            return False
        items = [it.glyph for it in scr.items if it.glyph]
        plan = plan_layout(r, scr.module, mode, cols, rows, self.ctl.policy.scope, items=items)
        what = f"{MODE_TITLES[mode]} {cols}×{rows}" if mode == GRID and cols else MODE_TITLES[mode]
        return self._apply(plan, scr.module, what, MODE_TITLES[mode].lower())

    def switch_style(self, style: str) -> bool:
        r = self.ctl.resolver
        if r is None or self.ctl.nav.screen.module != STYLE_SCREEN:
            return False
        return self._apply(plan_style(r, style, self.ctl.policy.scope), STYLE_SCREEN, TITLES[style], TITLES[style])

    def _apply(self, plan, module: str, what: str, shown: str) -> bool:
        self.notes.setText("\n".join(plan.notes))
        self.notes.setVisible(bool(plan.notes))
        if plan.empty:
            self.refresh()
            return False
        done = self.ctl.apply_layout_plan(plan, f"Show {module_title(module)} as {what}")
        if done:
            self.ctl.message.emit(f"{module_title(module)} now shows as {shown} · changed {', '.join(plan.files)}")
        return done

    def _size_edited(self) -> None:
        mode = current_layout(self.ctl.resolver, self.ctl.nav.screen.module) if self.ctl.resolver else LIST
        if mode == GRID:
            self.switch(GRID, self.cols.value(), self.rows.value())
        elif mode == CAROUSEL:
            self.switch(CAROUSEL, self.cols.value())

    def _zoom_edited(self, value: int) -> None:
        r = self.ctl.resolver
        if r is None:
            return
        module = self.ctl.nav.screen.module
        src = free_layout(r, module)
        if src is None or not src.editable:
            return
        from ..core.json_document import split_target
        from ..core.layout_json import SECTION, json_path
        from ..core.layout_switch import LayoutPlan, layout_target
        plan = LayoutPlan(FREE)
        if value <= 100:
            rel, mod = split_target(src.target)
            plan.remove_json.append((rel, json_path(SECTION, "focus_zoom", mod)))
            text = "Turn off highlight zoom"
        else:
            plan.changes.append((src.target, SECTION, "focus_zoom", str(value)))
            if int(r.value(module, "grid", "CELL_ANIMATION_TIME", 0) or 0) <= 0:
                target, _n = layout_target(r, module, "CELL_ANIMATION_TIME", "screen")
                plan.changes.append((target, "grid", "CELL_ANIMATION_TIME", "200"))
            text = f"Highlight zoom {value} %"
        self.ctl.apply_layout_plan(plan, text)
