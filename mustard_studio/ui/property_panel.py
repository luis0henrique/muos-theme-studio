"""Property table: shows scheme keys with their effective value, source layer and
override/reset actions. Used by the Properties Inspector and the Scheme Editor.

Names are shown in readable form ("Help Background Alpha"); the INI section and
key are always available in the tooltip and are what is read and written.

With ``contextual=True`` (Scheme Editor) rows show plain text, and an editor exists only for the row under the
mouse and the row being edited. A category of 90 keys then needs two editors at most instead of 90.
"""
from __future__ import annotations

import html

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QHeaderView, QMenu, QToolButton, QToolTip, QTreeWidget,
                               QTreeWidgetItem, QWidget)

from ..core.display_names import compact_name, display_names, matches, ordered, section_prefix
from ..core.scheme_schema import GROUP_LABELS, SchemeField
from . import theme_colours as tc
from .controller import ProjectController
from .icons import icon
from .widgets import ElidedLabel, ValueEditor, free_columns, plain_value

VALUE_COLUMN_WIDTH = 150      # swatch + hex, or slider + 0-255 field
CONTEXT_VALUE_WIDTH = 118     # contextual rows: room for every kind of editor, so none covers "Defined in"
MENU_WIDTH = 24               # room kept beside the source name for the ⋯ button of a contextual row
TIP_DELAY_MS = 1000           # the mouse rests this long on a name before its tooltip appears
HOVER_DELAY_MS = 40           # rows the mouse only passes over never build an editor
PROPERTY_MIN_WIDTH = 140     # the name column is never squeezed below this by automatic sizing
MARK = "◆ "                   # rows using the colour selected in the Colour Editor (marker + tint, not colour alone)
OBJECT_MARK = "▸ "            # rows that affect the element selected on the canvas
NEWER_TAG = "  · 2612"        # keys the theme's MustardOS version does not read
ROLE_IDENT = Qt.UserRole
ROLE_HEADER = Qt.UserRole + 1


def _short_source(path: str) -> str:
    """File name for the "defined in" column; a theme.json screen section reads "theme.json (screen)"."""
    if path.startswith("<"):
        return path
    rel, _, screen = path.partition("#modules/")
    return rel.split("/")[-1] + (" (screen)" if screen else "")


def _swatch(raw: str) -> QIcon:
    """Small colour square for a plain colour value (theme data, so the fill is the value itself)."""
    try:
        rgb = int(raw, 16) & 0xFFFFFF
    except ValueError:
        return QIcon()
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setPen(QColor("#808080"))
    p.setBrush(QColor(rgb))
    p.drawRect(0, 0, 13, 13)
    p.end()
    return QIcon(pm)


class RowEditor(QWidget):
    """The editor, source name and ⋯ button laid over the Value and Defined in cells of one contextual row."""

    def __init__(self, panel: "PropertyPanel", ident: tuple[str, str], field: SchemeField):
        super().__init__(panel.viewport())
        self.panel = panel
        self.ident = ident
        self.active = False          # being edited (has or had the focus), not just under the mouse
        self.undo_start = 0          # undo position when editing began: Esc returns to it
        self.edited = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.editor = ValueEditor(field)
        self.src = ElidedLabel()
        self.btn = panel._menu_button(ident)
        lay.addWidget(self.editor)
        lay.addSpacing(3)                # where the plain text of the cell starts
        lay.addWidget(self.src, 1)
        lay.addWidget(self.btn)
        self.editor.setContentsMargins(0, 0, 4, 0)
        for w in (self, *self.findChildren(QWidget)):
            w.installEventFilter(self)
            w.setToolTip("")             # tooltips belong to the Property column only
        self.btn.setAccessibleName("Overrides, reset, open the file")

    def place(self) -> None:
        """Cover the Value and Defined in cells of the row."""
        row = self.panel._rows.get(self.ident)
        rect = self.panel.visualItemRect(row[0]) if row else None
        if rect is None or not rect.isValid():
            self.hide()
            return
        hdr = self.panel.header()
        x, value_w = hdr.sectionViewportPosition(1), hdr.sectionSize(1)
        self.editor.setFixedWidth(value_w)       # never over "Defined in": the file name stays readable
        if self.editor.kind == "alpha":
            self.editor.slider.setVisible(value_w >= 100)          # a narrow column keeps the number field
        self.setGeometry(x, rect.y(), value_w + hdr.sectionSize(2), rect.height())
        self.show()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.panel._activate(self)
        elif et == QEvent.FocusIn:
            self.panel._activate(self)
        elif et == QEvent.FocusOut:
            self.panel._later_check_focus()
        elif et == QEvent.KeyPress and self.active and obj is not self.btn:
            if event.key() == Qt.Key_Escape:
                self.panel.cancel_edit()
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self.editor.commit():
                    self.panel.finish_edit()
                return True
        return False


class PropertyPanel(QTreeWidget):
    openFile = Signal(str, str, str)     # path, section, key

    def __init__(self, ctl: ProjectController, parent=None, grouped: bool = False, ordered_view: bool = True,
                 contextual: bool = False):
        super().__init__(parent)
        self.ctl = ctl
        self.contextual = contextual
        self._active: RowEditor | None = None      # the row being edited
        self._hover: RowEditor | None = None       # the row under the mouse
        self._mouse: QPoint | None = None          # last mouse position over the rows
        self._menu_open = False
        self.grouped = grouped
        self.ordered_view = ordered_view
        self.setColumnCount(3)
        self.setHeaderLabels(["Property", "Value", "Defined in"])
        hdr = self.header()
        hdr.setStretchLastSection(False)
        # Property names get the spare width (elided with a tooltip when narrow); the value and
        # "Defined in" columns are sized for their content and can be resized by the user.
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        hdr.setSectionResizeMode(2, QHeaderView.Interactive)
        hdr.setMinimumSectionSize(48)
        fm = self.fontMetrics()
        # wide enough for "ClassicDark.ini" plus the ⋯ button; longer names are elided
        self._def_widths = (CONTEXT_VALUE_WIDTH if contextual else VALUE_COLUMN_WIDTH,
                            fm.horizontalAdvance("ClassicDark.ini") + 34)
        self.setColumnWidth(1, self._def_widths[0])
        self.setColumnWidth(2, self._def_widths[1])
        self.setTextElideMode(Qt.ElideRight)
        self._user_cols = False
        self._auto_resizing = False
        hdr.sectionResized.connect(self._section_resized)
        if contextual:
            free_columns(self, "scheme_editor", on_custom=self._columns_customised)
        self._row_h = self.fontMetrics().height() + 10     # header rows match editor rows
        self.setRootIsDecorated(grouped)
        self.setAlternatingRowColors(True)
        # Rows hold editor widgets of different heights; let each row size to its editor.
        self.setUniformRowHeights(False)
        if contextual:
            self._row_h = max(self._row_h, ValueEditor.row_height())
            self.setIconSize(QSize(14, 14))
            self.viewport().setMouseTracking(True)
            self._hover_timer = QTimer(self)
            self._hover_timer.setSingleShot(True)
            self._hover_timer.setInterval(HOVER_DELAY_MS)
            self._hover_timer.timeout.connect(self._update_hover)
            self._focus_timer = QTimer(self)
            self._focus_timer.setSingleShot(True)
            self._focus_timer.setInterval(0)
            self._focus_timer.timeout.connect(self._check_focus)
            self._tip_timer = QTimer(self)
            self._tip_timer.setSingleShot(True)
            self._tip_timer.setInterval(TIP_DELAY_MS)
            self._tip_timer.timeout.connect(self._show_tip)
            self.itemClicked.connect(self._row_clicked)
            hdr.sectionResized.connect(lambda *_a: self._place_editors())
        self.setHorizontalScrollMode(QTreeWidget.ScrollPerPixel)
        self.keys: list[tuple[str, str]] = []
        self.explicit_target: str | None = None    # write all edits to this file when set
        self._rows: dict[tuple[str, str], tuple[QTreeWidgetItem, ValueEditor, ElidedLabel]] = {}
        self._names: dict[tuple[str, str], str] = {}
        self.filter_text = ""
        self.only_set = False
        self.highlight: set[tuple[str, str]] = set()          # colour selection (Colour Editor)
        self.object_keys: set[tuple[str, str]] = set()        # object selection (canvas)
        self.compact = False                                  # shorter display names (keys are unchanged)
        self._status: dict[tuple[str, str], str] = {}     # ident -> "⚠" problem / "" otherwise
        self._newer: set[tuple[str, str]] = set()          # keys the theme's MustardOS version ignores

    # ------------------------------------------------------------------ build
    def set_keys(self, keys: list[tuple[str, str]]) -> None:
        if list(keys) == list(getattr(self, "keys", [])) and self._rows:
            self.refresh_values()            # same element after a re-render: keep rows and scroll position
            return
        self.keys = list(keys)
        self.rebuild(keep_scroll=False)

    def rebuild(self, keep_scroll: bool = True) -> None:
        bar = self.verticalScrollBar()
        pos = bar.value() if keep_scroll else 0
        self.setUpdatesEnabled(False)
        try:
            self._rebuild()
        finally:
            self.setUpdatesEnabled(True)
        bar.setValue(pos)

    def _rebuild(self) -> None:
        self._close_editors()
        self.clear()
        self._rows.clear()
        r = self.ctl.resolver
        if r is None:
            return
        eff = r.effective(self.ctl.module)
        fields: list[SchemeField] = []
        for sec, key in self.keys:
            f = r.schema.get(sec, key)
            if f is None:
                continue
            e = eff.get((sec, key))
            if self.filter_text and not matches(f, self.filter_text):
                continue
            if self.only_set and (e is None or e.is_default):
                continue
            fields.append(f)
        self._names = display_names(fields)
        if self.grouped:
            by_sec: dict[str, list[SchemeField]] = {}
            for f in fields:
                by_sec.setdefault(f.section, []).append(f)
            for sec, flist in by_sec.items():
                g = self._header_item(None, GROUP_LABELS.get(sec, sec), f"[{sec}]")
                self._add_fields(g, flist, eff, subgroups=False)
                g.setExpanded(True)
        else:
            self._add_fields(self.invisibleRootItem(), fields, eff, subgroups=self.ordered_view)
        self.refresh_values()

    def _header_item(self, parent, text: str, tip: str = "") -> QTreeWidgetItem:
        it = QTreeWidgetItem([text, "", ""]) if parent is None else QTreeWidgetItem(parent, [text, "", ""])
        if parent is None:
            self.addTopLevelItem(it)
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setForeground(0, QBrush(tc.colour("accent_text")))
        it.setFlags(Qt.ItemIsEnabled)
        it.setData(0, ROLE_HEADER, True)
        it.setToolTip(0, tip)
        it.setFirstColumnSpanned(True)
        it.setSizeHint(0, QSize(0, self._row_h))
        return it

    def _add_fields(self, parent: QTreeWidgetItem, fields: list[SchemeField], eff, subgroups: bool) -> None:
        if self.ordered_view:
            seq = ordered(fields, self.ctl.resolver.schema)
        else:
            seq = [("", f) for f in fields]
        show_headers = subgroups and len({g for g, _f in seq}) > 1
        if self.compact:
            self._compact_names(seq, drop_state=show_headers)
        current_group = None
        for group, f in seq:
            if show_headers and group != current_group:
                current_group = group
                self._header_item(None, group or "General")
            sec, key = f.ident
            item = QTreeWidgetItem(parent, [self._names.get(f.ident, key), "", ""])
            item.setData(0, ROLE_IDENT, (sec, key))
            if self.contextual:
                item.setSizeHint(0, QSize(0, self._row_h))
                self._rows[(sec, key)] = (item, None, None)
                continue
            editor = ValueEditor(f)
            editor.edited.connect(lambda text, s=sec, k=key: self._edited(s, k, text))
            self.setItemWidget(item, 1, editor)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(4, 0, 0, 0)
            hl.setSpacing(0)
            src = ElidedLabel()
            hl.addWidget(src, 1)
            hl.addWidget(self._menu_button((sec, key)))
            self.setItemWidget(item, 2, holder)
            self._rows[(sec, key)] = (item, editor, src)

    def _menu_button(self, ident: tuple[str, str]) -> QToolButton:
        btn = QToolButton()
        btn.setIcon(icon("dots"))
        btn.setAutoRaise(True)
        btn.setToolTip("Overrides, reset, open the file…")
        btn.setFixedSize(22, 20)
        btn.clicked.connect(lambda _c=False: self._menu(*ident, btn))
        return btn

    def _compact_names(self, seq: list[tuple[str, SchemeField]], drop_state: bool) -> None:
        """Shorter names for one list: no repeated section word, no state word under a state heading, and
        abbreviations such as BG for Background. Rows that would end up with the same name keep the full one."""
        schema = self.ctl.resolver.schema
        prefixes: dict[str, str] = {}
        names: dict[tuple[str, str], str] = {}
        count: dict[tuple, int] = {}
        for group, f in seq:
            if f.section not in prefixes:
                prefixes[f.section] = section_prefix([x.key for x in schema.in_section(f.section)])
            names[f.ident] = compact_name(f.key, prefixes[f.section], drop_state)
            k = (group if drop_state else "", f.section, names[f.ident].lower())
            count[k] = count.get(k, 0) + 1
        for group, f in seq:
            if count[(group if drop_state else "", f.section, names[f.ident].lower())] == 1:
                self._names[f.ident] = names[f.ident]

    # --------------------------------------------------------------- tooltips
    def _tooltip(self, f: SchemeField, e) -> str:
        name = self._names.get(f.ident, f.key)
        parts = [f"<b>{html.escape(name)}</b>",
                 f"Original key: <code>{f.section}.{f.key}</code> &nbsp;(section <code>[{f.section}]</code>)"]
        if f.description:
            parts.append(html.escape(f.description))
        if e is not None:
            cur = e.raw if e.raw != "" else "(empty)"
            parts.append(f"Current value: <b>{html.escape(str(cur))}</b>")
        if f.enum:
            parts.append("Options: " + "; ".join(f"{k} = {html.escape(v)}" for k, v in f.enum.items()))
        rng = []
        if f.min is not None:
            rng.append(f"min {f.min}")
        if f.max is not None:
            rng.append(f"max {f.max}")
        if rng:
            parts.append("Range: " + ", ".join(rng))
        r = self.ctl.resolver
        d = f.default_for(r.width, r.height) if r else None
        parts.append(f"Built-in default: {d if d is not None else '(computed)'} &nbsp;·&nbsp; Type: {f.type}")
        if e is not None:
            if e.layer is None:
                parts.append("Defined in: built-in MustardOS default (not set by the theme)")
            else:
                parts.append(f"Defined in: <code>{html.escape(e.layer.path)}</code>"
                             + ("" if e.layer.editable else " (read-only)"))
                if e.shadowed:
                    parts.append("Overrides: " + ", ".join(f"<code>{html.escape(l.path)}</code> = {html.escape(v)}"
                                                         for l, v in e.shadowed))
        if e is not None and e.problems:
            parts.append(f"<span style='color:{tc.hex('error')}'>" + "<br>".join(html.escape(p) for p in e.problems)
                         + "</span>")
        return "<br>".join(parts)

    # ----------------------------------------------------------------- values
    def refresh_values(self) -> None:
        r = self.ctl.resolver
        if r is None:
            return
        eff = r.effective(self.ctl.module)
        for (sec, key), (item, editor, src) in self._rows.items():
            e = eff.get((sec, key))
            if e is None:
                continue
            if editor is not None:
                editor.set_value(e.raw)
                self._show_source(src, e)
            newer = r.ignored_by_target(sec, key)
            tip = self._tooltip(e.field, e)
            if newer:
                tip += (f"<br><span style='color:{tc.hex('warning')}'>Read only by MustardOS 2612: the theme's "
                        f"version.txt ({html.escape(r.target_version())}) targets a release that ignores this "
                        "setting, so the preview and the device use the built-in behaviour.</span>")
            item.setToolTip(0, tip)
            if editor is not None:
                editor.setToolTip(tip)
            else:
                self._show_plain((sec, key), e, dim=e.is_default or newer)
            # Set by the theme: bold, normal colour. Built-in default: dimmed, no marker. Problem: ⚠ (not colour
            # alone). A key the theme's MustardOS version ignores: dimmed, italic, tagged "2612".
            self._status[(sec, key)] = "⚠" if e.problems else ""
            if newer:
                self._newer.add((sec, key))
            else:
                self._newer.discard((sec, key))
            tone = "error" if e.problems else ("muted" if e.is_default or newer else None)
            item.setData(0, Qt.ForegroundRole, QBrush(tc.colour(tone)) if tone else None)
            font = item.font(0)
            font.setBold(not e.is_default and not newer)
            font.setItalic(newer)
            item.setFont(0, font)
        self._apply_highlight()

    @staticmethod
    def _show_source(src: ElidedLabel, e) -> None:
        """The "Defined in" text and tooltip for one effective value."""
        if e.layer is None:
            src.setText("")                   # built-in default: left blank so the theme's own values stand out
            tc.set_tone(src, "muted")
            src.setToolTip("Built-in MustardOS default (not set by the theme)")
            return
        src.setText(_short_source(e.layer.path))
        tc.set_tone(src, "" if e.layer.editable else "readonly")
        tip = f"Effective value from {e.layer.label}<br><code>{html.escape(e.layer.path)}</code>"
        if e.shadowed:
            tip += "<br>Overrides: " + ", ".join(f"{l.path} = {v}" for l, v in e.shadowed)
        if not e.layer.editable:
            tip += "<br>(read-only layer)"
        src.setToolTip(tip)

    # -------------------------------------------------------- contextual rows
    def _show_plain(self, ident: tuple[str, str], e, dim: bool) -> None:
        """Value and source as plain text, or nothing while an editor lies over them."""
        item = self._rows[ident][0]
        covering = [ed for ed in (self._active, self._hover) if ed is not None and ed.ident == ident]
        for ed in covering:
            ed.editor.set_value(e.raw)
            self._show_source(ed.src, e)
            if e.layer is not None and e.layer.editable:
                tc.set_tone(ed.src, "dim")       # same shade as the plain text it replaces
            ed.src.setToolTip("")
        text, swatch, source = "", QIcon(), ""
        if not covering:
            text = plain_value(e.field, e.raw)
            if e.field.type == "hex":
                swatch = _swatch(e.raw)
            source = _short_source(e.layer.path) if e.layer else ""
        item.setText(1, text)
        item.setIcon(1, swatch)
        item.setText(2, source)
        item.setForeground(1, QBrush(tc.colour("muted" if dim else "text")))
        item.setForeground(2, QBrush(tc.colour("text_dim" if e.layer is None or e.layer.editable else "readonly")))

    def _refresh_row(self, ident: tuple[str, str]) -> None:
        r = self.ctl.resolver
        if r is None or ident not in self._rows:
            return
        e = r.effective(self.ctl.module).get(ident)
        if e is not None:
            self._show_plain(ident, e, dim=e.is_default or ident in self._newer)

    def _make_editor(self, ident: tuple[str, str]) -> RowEditor:
        ed = RowEditor(self, ident, self.ctl.resolver.schema.get(*ident))
        ed.editor.edited.connect(lambda text: self._contextual_edit(ed, text))
        return ed

    def _contextual_edit(self, ed: RowEditor, text: str) -> None:
        """Save an edit. Fields also report on losing the focus: an unchanged value must not become an override."""
        r = self.ctl.resolver
        e = r.effective(self.ctl.module).get(ed.ident) if r else None
        if e is None or text == e.raw:
            return
        # One undo step for the whole edit, separate from earlier ones, so that Esc returns to the value before it.
        ed.edited = True
        self._edited(*ed.ident, text, merge_key=f"row|{id(ed)}|{ed.undo_start}")

    def _show_hover(self, ident: tuple[str, str] | None) -> None:
        old = self._hover
        if (old.ident if old else None) == ident:
            return
        self._hover = None
        if old is not None:
            self._drop(old)
        if ident is not None and not (self._active and self._active.ident == ident):
            self._hover = self._make_editor(ident)
            self._refresh_row(ident)
            self._hover.place()

    def _update_hover(self) -> None:
        if self._menu_open:
            return
        item = self.itemAt(self._mouse) if self._mouse is not None else None
        ident = item.data(0, ROLE_IDENT) if item is not None else None
        self._show_hover(tuple(ident) if ident else None)

    def _drop(self, ed: RowEditor) -> None:
        ed.hide()
        ed.deleteLater()             # it may be the sender of the signal being handled
        self._refresh_row(ed.ident)

    def _activate(self, ed: RowEditor) -> None:
        """The user started using an editor: keep it open until the edit ends."""
        if ed is self._active or ed is not self._hover:
            return
        self.finish_edit(refocus=False)
        self._hover, self._active = None, ed
        ed.active = True
        ed.undo_start = self.ctl.undo.index()
        self.setCurrentItem(self._rows[ed.ident][0])

    def open_editor(self, ident: tuple[str, str]) -> ValueEditor | None:
        """Start editing a row, ready to type. A drop-down list opens at once."""
        if ident not in self._rows or self.ctl.resolver is None:
            return None
        if not (self._active and self._active.ident == ident):
            self._show_hover(ident)
            self._activate(self._hover)
        self._active.editor.begin()
        return self._active.editor

    def finish_edit(self, refocus: bool = True) -> None:
        """Close the editor in use; its value is already saved."""
        ed, self._active = self._active, None
        if ed is None:
            return
        if refocus:
            self.setFocus()
        self._drop(ed)
        if self._mouse is not None:
            self._hover_timer.start()

    def cancel_edit(self) -> None:
        """Esc: put back the value the row had when editing began."""
        ed = self._active
        if ed is None:
            return
        ed.editor.edited.disconnect()        # text typed but not saved is dropped
        while ed.edited and self.ctl.undo.index() > ed.undo_start:
            self.ctl.undo.undo()
        self.finish_edit()

    def _later_check_focus(self) -> None:
        self._focus_timer.start()

    def _check_focus(self) -> None:
        """Close the editor once the focus has moved elsewhere in the program (not into its own list or dialog)."""
        w = QApplication.focusWidget()
        if self._active is None or w is None or self._menu_open or QApplication.activePopupWidget():
            return
        while w is not None:
            if w is self._active:
                return
            w = w.parentWidget()
        self.finish_edit(refocus=False)

    def _row_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        ident = item.data(0, ROLE_IDENT)
        if ident:
            self.open_editor(tuple(ident))

    def _close_editors(self) -> None:
        for ed in (self._active, self._hover):
            if ed is not None:
                ed.hide()
                ed.deleteLater()
        self._active = self._hover = None

    def _place_editors(self) -> None:
        for ed in (self._active, self._hover):
            if ed is not None:
                ed.place()

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if self.contextual:
            et = event.type()
            if et == QEvent.MouseMove:
                self._mouse = event.position().toPoint()
                self._hover_timer.start()
                self._tip_timer.start()
            elif et == QEvent.Leave:
                self._mouse = None
                self._hover_timer.start()
                self._tip_timer.stop()
            elif et in (QEvent.MouseButtonPress, QEvent.Wheel):
                self._tip_timer.stop()
            elif et == QEvent.ToolTip:
                return True                  # Qt shows the next tooltip at once after a first one; _show_tip waits
        return super().viewportEvent(event)

    def _show_tip(self) -> None:
        """The full description of a property, once the mouse has rested on its name."""
        if self._mouse is None or self._menu_open or self.columnAt(self._mouse.x()) != 0:
            return
        item = self.itemAt(self._mouse)
        if item is None or not item.toolTip(0) or QApplication.activePopupWidget():
            return
        cell = self.visualRect(self.indexFromItem(item, 0))
        QToolTip.showText(self.viewport().mapToGlobal(self._mouse), item.toolTip(0), self.viewport(), cell)

    def sizeHintForColumn(self, column: int) -> int:  # noqa: N802
        """Fit Columns to Contents leaves room for the editor and ⋯ button that appear in a contextual row."""
        w = super().sizeHintForColumn(column)
        if self.contextual and column == 1:
            return max(w, CONTEXT_VALUE_WIDTH)
        return w + MENU_WIDTH if self.contextual and column == 2 else w

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        super().scrollContentsBy(dx, dy)
        if self.contextual:
            self._show_hover(None)           # rows move under the mouse: no editors while scrolling
            self._place_editors()
            if self._mouse is not None:
                self._hover_timer.start()

    def updateGeometries(self) -> None:  # noqa: N802
        super().updateGeometries()
        if self.contextual:
            self._place_editors()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.contextual and event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_F2):
            item = self.currentItem()
            ident = item.data(0, ROLE_IDENT) if item is not None else None
            if ident:
                self.open_editor(tuple(ident))
                return
        super().keyPressEvent(event)

    # -------------------------------------------------------------- highlight
    def set_highlight(self, keys: set[tuple[str, str]]) -> None:
        """Mark rows using the colour selected in the Colour Editor: ◆ and a blue tint (not colour alone)."""
        self.highlight = set(keys)
        self._apply_highlight()

    def set_object_keys(self, keys: set[tuple[str, str]]) -> None:
        """Mark rows that affect the element selected on the canvas: ▸ and a green tint. Independent of the
        colour selection; a row in both shows both markers."""
        self.object_keys = set(keys)
        self._apply_highlight()

    def _apply_highlight(self) -> None:
        colour_tint = QBrush(tc.colour("highlight_row"))
        object_tint = QBrush(tc.colour("object_row"))
        for ident, (item, _ed, _src) in self._rows.items():
            by_colour, by_object = ident in self.highlight, ident in self.object_keys
            name = self._names.get(ident, ident[1])
            status = self._status.get(ident)
            name = f"{status} {name}" if status else name
            if ident in self._newer:
                name += NEWER_TAG
            prefix = (MARK if by_colour else "") + (OBJECT_MARK if by_object else "")
            item.setText(0, prefix + name)
            tint = colour_tint if by_colour else object_tint if by_object else QBrush()
            for c in range(3):
                item.setBackground(c, tint)

    def reveal(self, ident: tuple[str, str]) -> bool:
        row = self._rows.get(ident)
        if not row:
            return False
        self.setCurrentItem(row[0])
        self.scrollToItem(row[0], QTreeWidget.PositionAtCenter)
        return True

    # ------------------------------------------------------------------ edits
    def _target(self, sec: str, key: str) -> str:
        if self.explicit_target:
            return self.explicit_target
        return self.ctl.target_for(sec, key)

    def _edited(self, sec: str, key: str, text: str, merge_key: str = "") -> None:
        if self.ctl.project is None:
            return
        f = self.ctl.resolver.schema.get(sec, key)
        if f and f.type == "hex":
            text = text.upper()
        target = self._target(sec, key)
        self.ctl.set_values([(target, sec, key, text)], f"Set {key} = {text}",
                            merge_key=merge_key or f"{target}|{sec}|{key}")

    def _menu(self, sec: str, key: str, btn: QToolButton) -> None:
        r = self.ctl.resolver
        if r is None:
            return
        e = r.effective(self.ctl.module).get((sec, key))
        m = QMenu(self)
        module = self.ctl.module
        targets = [("This screen", r.edit_target(module, sec, key, "module")),
                   ("All screens (default.ini)", r.edit_target(module, sec, key, "default")),
                   ("Whole theme (global.ini)", r.edit_target(module, sec, key, "global"))]
        if r.alternative and r.view.find(f"alternate/{r.alternative}.ini") and \
                not r.view.find(f"alternate/{r.alternative}.ini").startswith("<"):
            targets.append((f"Alternative '{r.alternative}'", r.view.find(f"alternate/{r.alternative}.ini")))
        if r.uses_json():
            json_targets = [("This screen (theme.json)", r.edit_target(module, sec, key, "json-screen")),
                            ("All screens (theme.json)", r.edit_target(module, sec, key, "json"))]
            if len(r.all_theme_json()) > 1:
                json_targets.append(("All resolutions (every theme.json)",
                                     r.edit_target(module, sec, key, "json-all")))
            has_ini = any(layer.kind in ("global", "default", "module") for layer in r.layers(module))
            # a JSON-only theme (like the official one) gets no offer to start INI files
            targets = json_targets + (targets if has_ini else [t for t in targets if not t[1].endswith(".ini")])
        if r.alternative and r.view.find(f"alternate/{r.alternative}.json") and \
                not r.view.find(f"alternate/{r.alternative}.json").startswith("<"):
            targets.append((f"Alternative '{r.alternative}' (.json)", r.edit_target(module, sec, key, "alt-json")))
        cur = e.raw if e else ""
        for label, path in targets:
            shown = "every theme.json" if path.startswith("*") else path
            act = m.addAction(icon("layers-subtract"), f"Create override in {label}  →  {shown}")
            act.triggered.connect(lambda _c=False, p=path: self.ctl.set_value(sec, key, cur, file=p, merge=False))
        m.addSeparator()
        if e and e.layer and e.layer.editable:
            a = m.addAction(icon("arrow-back-up"), f"Reset: remove from {e.layer.path}")
            a.setToolTip("The value is inherited from the previous layer or the built-in default")
            a.triggered.connect(lambda: self.ctl.remove_value(e.layer.path, sec, key))
            a2 = m.addAction(icon("file-code"), f"Open {e.layer.path.split('#')[0]} in the text editor")
            a2.triggered.connect(lambda: self.openFile.emit(e.layer.path, sec, key))
        f = r.schema.get(sec, key)
        d = f.default_for(r.width, r.height) if f else None
        if d is not None and e and e.layer and e.layer.editable:
            a3 = m.addAction(icon("restore"), f"Set to built-in default ({d})")
            a3.triggered.connect(lambda: self.ctl.set_value(sec, key, d, file=e.layer.path, merge=False))
        m.addSeparator()
        a4 = m.addAction(icon("copy"), f"Copy key name ({sec}.{key})")
        a4.triggered.connect(lambda: QGuiApplication.clipboard().setText(key))
        if e and e.shadowed:
            m.addSeparator()
            for layer, val in e.shadowed:
                m.addAction(f"Also defined in {layer.path} = {val}").setEnabled(False)
        self._menu_open = True               # a contextual row keeps its button while the menu is open
        try:
            m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        finally:
            self._menu_open = False
        if self.contextual:
            self._hover_timer.start()

    # ------------------------------------------------------------ columns
    def _section_resized(self, idx: int, _old: int, _new: int) -> None:
        if not self._auto_resizing and (self.contextual or idx in (1, 2)) and self.header().underMouse():
            self._user_cols = True            # respect manual adjustments from now on

    def _columns_customised(self, custom: bool) -> None:
        """The user set the widths (kept as they are) or reset them (they follow the panel's width again)."""
        self._user_cols = custom
        self._fit_columns()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Keep the name column readable in narrow docks by trimming the other two first."""
        if self._user_cols:
            return
        avail = self.viewport().width()
        val, src = self._def_widths
        name_min = 110 if self.contextual else PROPERTY_MIN_WIDTH
        spare = avail - val - src - name_min
        if spare < 0:
            cut_src = min(-spare, src - 70)
            src -= max(0, cut_src)
            spare += max(0, cut_src)
            if spare < 0:
                val = max(min(val, 112), val + spare)
        self._auto_resizing = True
        try:
            self.setColumnWidth(1, val)
            self.setColumnWidth(2, src)
            if self.contextual:                # freely resizable: the name column is not a stretching one
                self.setColumnWidth(0, max(name_min, avail - val - src))
        finally:
            self._auto_resizing = False
