"""Smaller dialogs: export, metadata, alternatives, preferences, shortcuts, batch rename."""
from __future__ import annotations

import os
import re
from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QKeySequenceEdit, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QHeaderView)

from ...core.constants import ALL_RESOLUTION_NAMES
from ..widgets import BadgeDelegate


# --------------------------------------------------------------------- export
class ExportDialog(QDialog):
    def __init__(self, project, report_summary: str, parent=None, default_path: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Export Theme")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.fmt = QComboBox()
        self.fmt.addItem("MustardOS theme (.muxthm)", "muxthm")
        self.fmt.addItem("ZIP archive (.zip)", "zip")
        self.fmt.addItem("Extracted folder (development)", "folder")
        self.path = QLineEdit(default_path)
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(b)
        form.addRow("Format", self.fmt)
        form.addRow("Destination", row)
        lay.addLayout(form)
        box = QGroupBox("Include resolutions")
        grid = QGridLayout(box)
        self.res = {}
        present = sorted({f.split("/")[0] for f in project.list_files() if f.split("/")[0] in ALL_RESOLUTION_NAMES})
        for i, r in enumerate(present):
            c = QCheckBox(r)
            c.setChecked(True)
            self.res[r] = c
            grid.addWidget(c, i // 4, i % 4)
        if not present:
            grid.addWidget(QLabel("The theme has no resolution folders."), 0, 0)
        lay.addWidget(box)
        lbl = QLabel(f"Validation: <b>{report_summary}</b><br>Theme files are written at the archive root, editor "
                     "project data is never included, and the archive is re-opened to verify it after writing.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.fmt.currentIndexChanged.connect(self._fix_ext)

    def _fix_ext(self) -> None:
        p = self.path.text()
        fmt = self.fmt.currentData()
        base, ext = os.path.splitext(p)
        if fmt == "folder":
            self.path.setText(base if ext.lower() in (".muxthm", ".zip") else p)
        else:
            self.path.setText((base if ext.lower() in (".muxthm", ".zip") else p) + "." + fmt)

    def _browse(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        if self.fmt.currentData() == "folder":
            d = QFileDialog.getExistingDirectory(self, "Export folder")
            if d:
                self.path.setText(d)
        else:
            f, _ = QFileDialog.getSaveFileName(self, "Export theme", self.path.text(),
                                               "MustardOS theme (*.muxthm);;ZIP (*.zip)")
            if f:
                self.path.setText(f)

    def excluded(self) -> list[str]:
        return [r for r, c in self.res.items() if not c.isChecked()]


# ------------------------------------------------------------------- metadata
class MetadataDialog(QDialog):
    FILES = [("name.txt", "Theme name"), ("version.txt", "Version"), ("credits.txt", "Credits")]

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Theme Metadata")
        self.setMinimumWidth(480)
        self.project = project
        lay = QFormLayout(self)
        self.edits = {}
        for rel, label in self.FILES:
            if rel == "credits.txt":
                e = QPlainTextEdit(project.get_text(rel) or "")
                e.setMaximumHeight(120)
            elif rel == "version.txt":
                e = self._version_box((project.get_text(rel) or "").strip())
            else:
                e = QLineEdit((project.get_text(rel) or "").strip())
            self.edits[rel] = e
            lay.addRow("Made for" if rel == "version.txt" else label, e)
            if rel == "version.txt":
                self.version_note = QLabel()
                self.version_note.setWordWrap(True)
                lay.addRow("", self.version_note)
                e.currentTextChanged.connect(self._version_changed)
                self._version_changed(e.currentText())
        legacy = [f for f in project.list_files() if f.lower() in ("theme_name.txt",)]
        if legacy:
            lay.addRow(QLabel(f"<i>Note: {legacy[0]} is not read by MustardOS; name.txt is.</i>"))
        self.notes = QPlainTextEdit(project.info.notes)
        self.notes.setMaximumHeight(80)
        lay.addRow("Editor notes (not exported)", self.notes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def _version_box(self, current: str) -> QComboBox:
        from ...core.versions import VERSIONS
        box = QComboBox()
        box.setEditable(True)
        box.setToolTip("Written to version.txt. MustardOS loads the theme only on firmware that accepts this "
                       "version; otherwise the device uses its built-in theme.")
        for version, label in VERSIONS:
            box.addItem(version)
            box.setItemData(box.count() - 1, label, Qt.ToolTipRole)
        box.setCurrentText(current)
        return box

    def _version_changed(self, text: str) -> None:
        from ...core.versions import NEWEST, VERSIONS, family, is_known, newer_features
        text = text.strip()
        if not text:
            note = "No version: MustardOS will not load the theme."
        elif not is_known(text):
            note = "No MustardOS release accepts this version."
        else:
            note = dict(VERSIONS)[family(text)] + "."
            if family(text) != NEWEST:
                used = [name for name, _f in newer_features(self.project)]
                if used:
                    note += f" This theme uses features that need {NEWEST}: " + "; ".join(used) + "."
        self.version_note.setText(note)

    def changes(self) -> dict[str, bytes]:
        out = {}
        for rel, e in self.edits.items():
            text = e.toPlainText() if isinstance(e, QPlainTextEdit) else \
                e.currentText() if isinstance(e, QComboBox) else e.text()
            cur = self.project.get_text(rel)
            if (cur or "").strip() != text.strip():
                if cur is None and not text.strip():
                    continue
                keep_nl = "\n" if (cur or "").endswith("\n") else ""
                out[rel] = (text.rstrip("\n") + keep_nl).encode("utf-8")
        return out


# --------------------------------------------------------------- alternatives
class NewAlternativeDialog(QDialog):
    """Name the new alternative and choose its starting point (the active one by default)."""

    def __init__(self, ctl, kinds: dict[str, str], source: str = "", title: str = "New Alternative", parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.kinds = kinds
        self.setWindowTitle(title)
        r = ctl.resolver
        active = r.active_alternative()
        lay = QFormLayout(self)
        lay.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.source = QComboBox()
        if active and active in kinds:
            self.source.addItem(f"{active}  (active.txt)", active)
        if r.alternative and r.alternative != active and r.alternative in kinds:
            self.source.addItem(f"{r.alternative}  (previewed)", r.alternative)
        for name in kinds:
            if self.source.findData(name) < 0:
                self.source.addItem(name, name)
        self.source.addItem("Theme defaults (no alternative)", "")
        if source and self.source.findData(source) >= 0:
            self.source.setCurrentIndex(self.source.findData(source))
        self.name = QLineEdit()
        base = self.source.currentData() or "New"
        self.name.setText(self._free_name(f"{base} Copy"))
        self.name.selectAll()
        self.preview = QCheckBox("Preview it after creating")
        self.preview.setChecked(True)
        self.make_default = QCheckBox("Set as default (active.txt)")
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setProperty("tone", "dim")
        lay.addRow("Start from", self.source)
        lay.addRow("Name", self.name)
        lay.addRow("", self.preview)
        lay.addRow("", self.make_default)
        lay.addRow(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText("Create")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.name.textChanged.connect(self._validate)
        self.source.currentIndexChanged.connect(self._validate)
        self.setMinimumWidth(420)
        self._validate()

    def _free_name(self, want: str) -> str:
        n, i = want, 2
        while any(n.lower() == k.lower() for k in self.kinds):
            n = f"{want} {i}"
            i += 1
        return n

    def _validate(self) -> None:
        from ...core.alternatives import validate_name
        err = validate_name(self.ctl.project, self.name.text(), list(self.kinds))
        src = self.source.currentData()
        kind = self.kinds.get(src, "")
        what = {"ini": "its INI overrides and companion files are copied",
                "muxalt": "the package is copied (packages are read-only in the editor)",
                "folder": "its folder is copied", "json": "its theme.json overrides are copied"}.get(kind, "")
        text = (f"Starts as an exact copy of “{src}”: {what}. Shared theme files are not duplicated, and "
                f"“{src}” is not changed." if src else
                "Starts with no overrides, so it looks exactly like the theme itself.")
        from ..theme_colours import hex as tone_hex
        self.info.setText(f"<span style='color:{tone_hex('error')}'>{err}</span>" if err else text)
        self.ok.setEnabled(err is None)


class AlternativesDialog(QDialog):
    """Compact manager: list on the left, actions on the right, details below."""

    KIND_ICON = {"ini": "file-settings", "muxalt": "file-zip", "folder": "folder", "json": "file-code"}
    KIND_TEXT = {"ini": "INI overrides", "muxalt": "packaged (.muxalt)", "folder": "folder", "json": "theme.json"}

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Manage Alternatives")
        self.setMinimumSize(440, 280)
        self.resize(560, 340)
        lay = QVBoxLayout(self)
        lay.setSpacing(6)
        intro = QLabel("Alternatives are applied after the theme's own schemes. <b>INI</b> alternatives change "
                       "scheme values; <b>.muxalt</b> packages are extracted over the theme on the device.")
        intro.setWordWrap(True)
        intro.setProperty("tone", "dim")
        lay.addWidget(intro)
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.setItemDelegate(BadgeDelegate(self.list))
        self.list.currentItemChanged.connect(lambda *_a: self._update_buttons())
        self.list.itemDoubleClicked.connect(lambda *_a: self._preview())
        body.addWidget(self.list, 1)
        col = QVBoxLayout()
        col.setSpacing(4)
        from ..icons import icon
        self.buttons = {}
        for key, label, ic, fn, tip in (
                ("new", "New…", "plus", self._new, "New INI alternative starting from the active one"),
                ("dup", "Duplicate…", "copy", self._dup, "Copy the selected alternative"),
                ("ren", "Rename…", "cursor-text", self._rename, "Rename the selected alternative"),
                ("del", "Delete", "trash", self._delete, "Delete the selected alternative's files"),
                ("def", "Set Default", "star", self._default, "Write the selected name to active.txt"),
                ("pre", "Preview", "eye", self._preview, "Show the selected alternative in the preview")):
            b = QPushButton(icon(ic), label)
            b.setAutoDefault(False)          # Enter must not trigger New… by accident
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.buttons[key] = b
            col.addWidget(b)
            if key in ("del",):
                col.addSpacing(6)
        col.addStretch(1)
        body.addLayout(col)
        lay.addLayout(body, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
        self._fill()

    def kinds(self) -> dict[str, str]:
        return dict(self.ctl.resolver.list_alternatives())

    def _fill(self, select: str | None = None) -> None:
        from ..icons import icon
        keep = select or self._cur()[0]
        self.list.clear()
        r = self.ctl.resolver
        active = r.active_alternative()
        for name, kind in r.list_alternatives():
            tags = [("Default", "accent_text")] if name == active else []
            if name == r.alternative:
                tags.append(("Previewing", "success"))
            it = QListWidgetItem(icon(self.KIND_ICON.get(kind, "file")), name)
            it.setData(Qt.UserRole, (name, kind))
            it.setData(BadgeDelegate.ROLE, tags)
            it.setData(Qt.AccessibleTextRole, ", ".join([name] + [t for t, _tone in tags]))
            if name == active:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.list.addItem(it)
            if name == keep:
                self.list.setCurrentItem(it)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self._update_buttons()

    def _cur(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else (None, None)

    def _update_buttons(self) -> None:
        name, kind = self._cur()
        for k in ("dup", "ren", "del", "def", "pre"):
            self.buttons[k].setEnabled(name is not None)
        if name is None:
            self.detail.setText("No alternatives yet. Use New… to create one from the current look.")
            return
        from ...core.alternatives import alternative_files
        files = alternative_files(self.ctl.project, name)
        r = self.ctl.resolver
        self.detail.setText(f"<b>{name}</b> · {self.KIND_TEXT.get(kind, kind)} · {len(files)} file(s)"
                            + (" · default (active.txt)" if name == r.active_alternative() else ""))
        self.detail.setToolTip("\n".join(files))

    def _create(self, source: str, title: str) -> None:
        from ...core.alternatives import plan_new_alternative
        kinds = self.kinds()
        dlg = NewAlternativeDialog(self.ctl, kinds, source, title, self)
        if not dlg.exec():
            return
        plan = plan_new_alternative(self.ctl.project, dlg.name.text(), dlg.source.currentData(), kinds)
        files = dict(plan.files)
        if dlg.make_default.isChecked():
            files["active.txt"] = plan.name.encode("utf-8")
        src = f" from {plan.source}" if plan.source else ""
        if not self.ctl.apply_files(files, f"New alternative {plan.name}{src}"):
            return
        if dlg.preview.isChecked():
            self.ctl.set_alternative(plan.name)
        self._fill(select=plan.name)
        if plan.notes:
            QMessageBox.information(self, "New alternative", "\n\n".join(plan.notes))

    def _new(self) -> None:
        self._create(self.ctl.resolver.active_alternative(), "New Alternative")

    def _dup(self) -> None:
        name, _kind = self._cur()
        if name:
            self._create(name, "Duplicate Alternative")

    def _rename(self) -> None:
        from ...core.alternatives import plan_rename, validate_name
        name, kind = self._cur()
        if not name:
            return
        new, ok = QInputDialog.getText(self, "Rename alternative", "New name:", text=name)
        if not ok or new.strip() == name:
            return
        err = validate_name(self.ctl.project, new, list(self.kinds()), allow=name)
        if err:
            QMessageBox.warning(self, "Rename alternative", err)
            return
        new = new.strip()
        self.ctl.apply_files(plan_rename(self.ctl.project, name, new, self.ctl.resolver.active_alternative()),
                             f"Rename alternative {name} to {new}")
        if self.ctl.alternative == name:
            self.ctl.set_alternative(new)
        self._fill(select=new)

    def _delete(self) -> None:
        from ...core.alternatives import alternative_files
        name, kind = self._cur()
        if not name:
            return
        files = alternative_files(self.ctl.project, name)
        if QMessageBox.question(self, "Delete alternative", f"Delete {len(files)} file(s) of “{name}”? "
                                "This can be undone until you save.\n\n" + "\n".join(files[:12])) \
                == QMessageBox.Yes:
            self.ctl.delete_files(files, f"Delete alternative {name}")
            if self.ctl.alternative == name:
                self.ctl.set_alternative(None)
            self._fill()

    def _default(self) -> None:
        name, kind = self._cur()
        if name:
            self.ctl.write_file("active.txt", name.encode("utf-8"), f"Set default alternative to {name}")
            self._fill(select=name)

    def _preview(self) -> None:
        name, kind = self._cur()
        if name is not None:
            self.ctl.set_alternative(name)
            self._fill(select=name)


# ---------------------------------------------------------------- preferences
class PreferencesDialog(QDialog):
    def __init__(self, prefs, parent=None):
        super().__init__(parent)
        self.prefs = prefs
        self.setWindowTitle("Preferences")
        lay = QFormLayout(self)
        self.ui_theme = QComboBox()
        self.ui_theme.addItems(["dark", "light", "system"])
        self.ui_theme.setCurrentText(prefs.get("ui_theme", "dark"))
        self.autosave = QSpinBox()
        self.autosave.setRange(0, 120)
        self.autosave.setSuffix(" min (0 = off)")
        self.autosave.setValue(int(prefs.get("autosave_minutes", 0)))
        self.recovery = QSpinBox()
        self.recovery.setRange(10, 600)
        self.recovery.setSuffix(" s")
        self.recovery.setValue(int(prefs.get("recovery_seconds", 30)))
        self.grid = QSpinBox()
        self.grid.setRange(2, 200)
        self.grid.setValue(int(prefs.get("grid_size", 10)))
        self.snap = QCheckBox("Snap to edges, centres, guides and grid")
        self.snap.setChecked(bool(prefs.get("snap", True)))
        self.bundled = QCheckBox("Fall back to bundled MustardOS glyphs (like the device)")
        self.bundled.setChecked(bool(prefs.get("bundled_fallback", True)))
        lay.addRow("Interface theme", self.ui_theme)
        lay.addRow("Autosave", self.autosave)
        lay.addRow("Crash recovery snapshot every", self.recovery)
        lay.addRow("Canvas grid size (px)", self.grid)
        lay.addRow(self.snap)
        lay.addRow(self.bundled)
        from ...core.constants import RESOLUTION_NAMES
        self.pref_res = QComboBox()
        for r in RESOLUTION_NAMES:
            self.pref_res.addItem(r.replace("x", "×"), r)
        self.pref_res.setCurrentIndex(max(0, self.pref_res.findData(prefs.get("preferred_resolution", "720x720"))))
        self.pref_res.setToolTip("Used when a theme is opened for the first time, only if the theme has that "
                                 "resolution folder; otherwise the theme's first folder is used.")
        lay.addRow("Preferred resolution", self.pref_res)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def values(self) -> dict:
        return {"ui_theme": self.ui_theme.currentText(), "autosave_minutes": self.autosave.value(),
                "recovery_seconds": self.recovery.value(), "grid_size": self.grid.value(),
                "snap": self.snap.isChecked(), "bundled_fallback": self.bundled.isChecked(),
                "preferred_resolution": self.pref_res.currentData()}


# ------------------------------------------------------------------ shortcuts
class ShortcutsDialog(QDialog):
    def __init__(self, actions: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")
        self.setMinimumSize(560, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Double-click a shortcut to change it. Canvas: arrows nudge 1px, Shift+arrows 10px, "
                             "Alt+arrows resize, Shift-drag constrains, Ctrl-drag disables snapping, middle/Alt-drag "
                             "pans. Preview mode: arrows, Enter/A, Esc/Backspace/B or right-click = back, "
                             "Space = help."))
        self.table = QTableWidget(len(actions), 2)
        self.table.setHorizontalHeaderLabels(["Command", "Shortcut"])
        from ..widgets import free_columns
        free_columns(self.table, "shortcuts", {0: 340})
        self.actions = actions
        for i, a in enumerate(actions):
            self.table.setItem(i, 0, QTableWidgetItem(a.text().replace("&", "")))
            ed = QKeySequenceEdit(a.shortcut())
            self.table.setCellWidget(i, 1, ed)
        lay.addWidget(self.table)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def apply(self) -> dict[str, str]:
        out = {}
        for i, a in enumerate(self.actions):
            seq = self.table.cellWidget(i, 1).keySequence()
            a.setShortcut(seq)
            out[a.objectName()] = seq.toString()
        return out


# --------------------------------------------------------------- batch rename
class BatchRenameDialog(QDialog):
    """Rename many files at once, with a live preview. Renames that would overwrite a file are listed but skipped."""

    def __init__(self, files: list[str], parent=None, existing: list[str] | None = None):
        super().__init__(parent)
        self.files = files
        self.existing = list(files if existing is None else existing)
        self.setWindowTitle("Batch Rename")
        self.setMinimumSize(620, 420)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.find = QLineEdit()
        self.repl = QLineEdit()
        self.lower = QCheckBox("Lower-case file names")
        self.case = QCheckBox("Case-sensitive")
        self.case.setToolTip("Find only text with the same capital and small letters")
        self.case.setChecked(True)
        form.addRow("Find (in file name)", self.find)
        form.addRow("Replace with", self.repl)
        checks = QHBoxLayout()
        checks.setSpacing(16)
        checks.addWidget(self.lower)
        checks.addWidget(self.case)
        checks.addStretch(1)
        form.addRow(checks)
        lay.addLayout(form)
        self.preview = QTableWidget(0, 2)
        self.preview.setHorizontalHeaderLabels(["Current", "New"])
        self.preview.setEditTriggers(QTableWidget.NoEditTriggers)
        from ..widgets import free_columns
        free_columns(self.preview, "batch_rename", {0: 300})
        lay.addWidget(self.preview, 1)
        self.count = QLabel()
        self.count.setProperty("tone", "dim")
        lay.addWidget(self.count)
        for w in (self.find, self.repl):
            w.textChanged.connect(self._update)
        for w in (self.lower, self.case):
            w.toggled.connect(self._update)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._update()

    def plan(self) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
        """({old path: new path}, {old path: (new path, why it is skipped)})."""
        wanted, bad = {}, set()
        find, repl = self.find.text(), self.repl.text()
        pattern = re.compile(re.escape(find), 0 if self.case.isChecked() else re.IGNORECASE)
        for f in self.files:
            d, _, n = f.rpartition("/")
            new = pattern.sub(lambda _m: repl, n) if find else n
            if self.lower.isChecked():
                new = new.lower()
            if new != n:
                wanted[f] = f"{d}/{new}" if d else new
                if not new.strip(". ") or new[-1] in ". " or re.search(r'[\\/:*?"<>|]', new):
                    bad.add(f)
        taken = {f.lower() for f in self.existing}
        targets = Counter(new.lower() for new in wanted.values())
        good, skipped = {}, {}
        for old, new in wanted.items():
            if old in bad:
                skipped[old] = (new, "not a valid file name")
            elif targets[new.lower()] > 1:
                skipped[old] = (new, "same name as another file here")
            elif new.lower() != old.lower() and new.lower() in taken:
                skipped[old] = (new, "already exists")
            else:
                good[old] = new
        return good, skipped

    def mapping(self) -> dict[str, str]:
        return self.plan()[0]

    def _update(self) -> None:
        from .. import theme_colours as tc
        good, skipped = self.plan()
        self.preview.setRowCount(len(good) + len(skipped))
        rows = [(a, b, "") for a, b in good.items()] + [(a, b, why) for a, (b, why) in skipped.items()]
        for i, (a, b, why) in enumerate(rows):
            cells = QTableWidgetItem(a), QTableWidgetItem(f"Skipped, {why}: {b}" if why else b)
            for col, cell in enumerate(cells):
                if why:
                    cell.setForeground(tc.colour("warning" if col else "muted"))
                self.preview.setItem(i, col, cell)
        n = len(good)
        text = f"{n} file{'' if n == 1 else 's'} will be renamed" if n or skipped else "No file names match"
        self.count.setText(text + (f" · {len(skipped)} skipped" if skipped else ""))
        self.ok.setEnabled(n > 0)
