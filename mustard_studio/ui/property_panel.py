"""Property table: shows scheme keys with their effective value, source layer and
override/reset actions. Used by the Properties Inspector and the Scheme Editor.

Names are shown in readable form ("Help Background Alpha"); the INI section and
key are always available in the tooltip and are what is read and written.
"""
from __future__ import annotations

import html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QGuiApplication
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QMenu, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QWidget)

from ..core.display_names import compact_name, display_names, matches, ordered, section_prefix
from ..core.scheme_schema import GROUP_LABELS, SchemeField
from . import theme_colours as tc
from .controller import ProjectController
from .icons import icon
from .widgets import ElidedLabel, ValueEditor

VALUE_COLUMN_WIDTH = 150      # swatch + hex, or slider + 0-255 field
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


class PropertyPanel(QTreeWidget):
    openFile = Signal(str, str, str)     # path, section, key

    def __init__(self, ctl: ProjectController, parent=None, grouped: bool = False, ordered_view: bool = True):
        super().__init__(parent)
        self.ctl = ctl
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
        self.setColumnWidth(1, VALUE_COLUMN_WIDTH)
        # wide enough for "ClassicDark.ini" plus the ⋯ button; longer names are elided with a tooltip
        self.setColumnWidth(2, fm.horizontalAdvance("ClassicDark.ini") + 34)
        self.setTextElideMode(Qt.ElideRight)
        self._def_widths = (VALUE_COLUMN_WIDTH, fm.horizontalAdvance("ClassicDark.ini") + 34)
        self._user_cols = False
        self._auto_resizing = False
        hdr.sectionResized.connect(self._section_resized)
        self._row_h = self.fontMetrics().height() + 10     # header rows match editor rows
        self.setRootIsDecorated(grouped)
        self.setAlternatingRowColors(True)
        # Rows hold editor widgets of different heights; let each row size to its editor.
        self.setUniformRowHeights(False)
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
        it.setSizeHint(0, QSize(-1, self._row_h))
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
            editor = ValueEditor(f)
            editor.edited.connect(lambda text, s=sec, k=key: self._edited(s, k, text))
            self.setItemWidget(item, 1, editor)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(4, 0, 0, 0)
            hl.setSpacing(0)
            src = ElidedLabel()
            btn = QToolButton()
            btn.setIcon(icon("dots"))
            btn.setAutoRaise(True)
            btn.setToolTip("Overrides, reset, open the file…")
            btn.setFixedSize(22, 20)
            btn.clicked.connect(lambda _c=False, s=sec, k=key, b=btn: self._menu(s, k, b))
            hl.addWidget(src, 1)
            hl.addWidget(btn)
            self.setItemWidget(item, 2, holder)
            self._rows[(sec, key)] = (item, editor, src)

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
            editor.set_value(e.raw)
            if e.layer is None:
                src.setText("")                   # built-in default: left blank so the theme's own values stand out
                tc.set_tone(src, "muted")
                src.setToolTip("Built-in MustardOS default (not set by the theme)")
            else:
                src.setText(_short_source(e.layer.path))
                tc.set_tone(src, "" if e.layer.editable else "readonly")
                tip = f"Effective value from {e.layer.label}<br><code>{html.escape(e.layer.path)}</code>"
                if e.shadowed:
                    tip += "<br>Overrides: " + ", ".join(f"{l.path} = {v}" for l, v in e.shadowed)
                if not e.layer.editable:
                    tip += "<br>(read-only layer)"
                src.setToolTip(tip)
            newer = r.ignored_by_target(sec, key)
            tip = self._tooltip(e.field, e)
            if newer:
                tip += (f"<br><span style='color:{tc.hex('warning')}'>Read only by MustardOS 2612: the theme's "
                        f"version.txt ({html.escape(r.target_version())}) targets a release that ignores this "
                        "setting, so the preview and the device use the built-in behaviour.</span>")
            item.setToolTip(0, tip)
            editor.setToolTip(tip)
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

    def _edited(self, sec: str, key: str, text: str) -> None:
        if self.ctl.project is None:
            return
        f = self.ctl.resolver.schema.get(sec, key)
        if f and f.type == "hex":
            text = text.upper()
        self.ctl.set_value(sec, key, text, file=self._target(sec, key))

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
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    # ------------------------------------------------------------ columns
    def _section_resized(self, idx: int, _old: int, _new: int) -> None:
        if not self._auto_resizing and idx in (1, 2) and self.header().underMouse():
            self._user_cols = True            # respect manual adjustments from now on

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Keep the name column readable in narrow docks by trimming the other two first."""
        if self._user_cols:
            return
        avail = self.viewport().width()
        val, src = self._def_widths
        spare = avail - val - src - PROPERTY_MIN_WIDTH
        if spare < 0:
            cut_src = min(-spare, src - 70)
            src -= max(0, cut_src)
            spare += max(0, cut_src)
            if spare < 0:
                val = max(112, val + spare)
        self._auto_resizing = True
        try:
            self.setColumnWidth(1, val)
            self.setColumnWidth(2, src)
        finally:
            self._auto_resizing = False

    def header_state(self) -> bytes:
        return bytes(self.header().saveState())

    def restore_header_state(self, data) -> None:
        if data:
            try:
                self.header().restoreState(data)
                self._user_cols = True
            except Exception:  # noqa: BLE001 - outdated state: keep the defaults
                pass
