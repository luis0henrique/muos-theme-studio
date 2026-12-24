"""Tools → Catalogue Names: check the Folder pictures against the names MustardOS recognises and rename them.

MustardOS shows ``catalogue/Folder/<box|grid>/<name>`` for a content folder when ``<name>`` is the folder's own
name on the SD card, or the name of the system the folder is assigned to (frontend ``common/ui/grid.c``).  System
names always work once a folder is assigned, so they are the safe choice; pictures named after the user's own
folders (Device Settings → Sample folders) are left alone.  Only Folder pictures are checked: Application and
Collection pictures follow other names.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from ...core.catalogue import SystemDatabase, _key, folder_pictures, renamed_path, user_systems_file

OK_SYSTEM, OK_FOLDER, UNKNOWN = "system", "folder", "unknown"
STATUS_TEXT = {OK_SYSTEM: "✓ System name", OK_FOLDER: "✓ Your folder", UNKNOWN: "✗ Not recognised"}
FOLDER_NAME_TEXT = "? Folder name"
FOLDER_NAME_TIP = ("MustardOS knows this as a usual name for a content folder, not as a system name. The picture works "
                   "if a folder on your SD card has exactly this name, so it is not ticked for you.\n"
                   "Add your folders in Device Settings → Sample folders and it is recognised.")


def classify(name: str, db: SystemDatabase, own_folders: list[str]) -> tuple[str, str | None]:
    """(status, suggested name) for one picture name."""
    low = name.lower()
    if low in {n.lower() for n in db.names()}:
        return OK_SYSTEM, None
    if low in {f.lower() for f in own_folders}:
        return OK_FOLDER, None
    return UNKNOWN, db.suggest(name, own_folders)


def usual_folder_name(name: str, db: SystemDatabase) -> bool:
    """Is it a folder name MustardOS links to a system ("Ports", "MAME")? Such a picture may already work."""
    key = _key(name)
    return any(key in friendly and key != _key(system) for system, (friendly, _src) in db.entries().items())


def shared_targets(renames: dict[str, str]) -> dict[str, list[str]]:
    """{new name: [pictures]} for every new name that more than one picture would get."""
    groups: dict[str, list[str]] = {}
    for old, new in renames.items():
        groups.setdefault(new.strip().lower(), []).append(old)
    return {renames[olds[0]].strip(): olds for olds in groups.values() if len(olds) > 1}


def plan_renames(project, renames: dict[str, str]) -> tuple[dict[str, bytes | None], list[str]]:
    """File changes for {old picture name: new name} (all its files, focused ones included) and the problems
    that stopped some of them (the target already exists, or several pictures would get the same name)."""
    changes: dict[str, bytes | None] = {}
    problems: list[str] = []
    shared = shared_targets(renames)
    for new, olds in shared.items():
        problems.append(f"{', '.join(olds)} would get the same name ({new}): none of them was renamed. "
                        "Tick only one.")
    stopped = {old for olds in shared.values() for old in olds}
    groups = {g["name"]: g for g in folder_pictures(project.list_files())}
    for old, new in renames.items():
        g = groups.get(old)
        if g is None or old in stopped or not new.strip() or new.strip().lower() == old.lower():
            continue
        for f in g["files"] + g["focused"]:
            target = renamed_path(f, new.strip())
            hit = project.find_nocase(target)
            if hit and hit.lower() != f.lower():
                problems.append(f"{target} already exists: {f} was not renamed.")
                continue
            changes[target] = project.read_bytes(f)
            changes[f] = None
    return changes, problems


class CatalogueNamesDialog(QDialog):
    def __init__(self, win, parent=None):
        super().__init__(parent or win)
        self.win = win
        self.ctl = win.ctl
        self.db = SystemDatabase()
        self.setWindowTitle("Catalogue Names")
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        intro = QLabel(
            "MustardOS shows a picture from <code>catalogue/Folder/</code> for a content folder when the picture "
            "is named after the folder itself, or after the <b>system</b> the folder is assigned to (for example "
            "<i>Nintendo Game Boy</i>). System names work for any folder name, so they are the safe choice. "
            "Pictures named after your own folders (<i>Device Settings → Sample folders</i>) are kept as they are. "
            "Application and Collection pictures are not checked here.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        top = QHBoxLayout()
        self.only_problems = QCheckBox()
        self.only_problems.setChecked(True)
        self.only_problems.toggled.connect(self._fill)
        self.summary = QLabel()
        top.addWidget(self.only_problems)
        top.addStretch(1)
        top.addWidget(self.summary)
        lay.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Picture", "Status", "Rename to", "Files"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        from ..widgets import free_columns
        free_columns(self.tree, "catalogue_names", {0: 270, 1: 120, 2: 280})
        self.tree.itemChanged.connect(lambda *_a: self._update_button())
        lay.addWidget(self.tree, 1)
        self.clash = QLabel()
        self.clash.setWordWrap(True)
        self.clash.setProperty("tone", "warning")
        lay.addWidget(self.clash)
        buttons = QHBoxLayout()
        systems = QPushButton("System Lists…")
        systems.setToolTip("Add MustardOS lists (core.json, catalogue.txt, a MUOS/info/catalogue folder) or "
                           "systems of your own")
        systems.clicked.connect(self._manage_systems)
        buttons.addWidget(systems)
        buttons.addStretch(1)
        self.rename_btn = QPushButton("Rename Checked")
        self.rename_btn.clicked.connect(self._rename)
        buttons.addWidget(self.rename_btn)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self._fill()

    def own_folders(self) -> list[str]:
        from ...preview.screens import parse_sample_folders
        return [f for f, _s in parse_sample_folders(self.win.prefs.get("sample_folders", "") or "")]

    def _fill(self, *_a) -> None:
        self.tree.blockSignals(True)               # the button is updated once, at the end
        try:
            self._fill_rows()
        finally:
            self.tree.blockSignals(False)
        self._update_button()

    def _checked(self) -> dict[str, str]:
        """{picture name: new name} of the ticked rows that have a new name."""
        out = {}
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            combo = self.tree.itemWidget(it, 2)
            if it.checkState(0) == Qt.Checked and combo and combo.currentText().strip():
                out[it.data(0, Qt.UserRole)] = combo.currentText().strip()
        return out

    def _update_button(self) -> None:
        renames = self._checked()
        shared = shared_targets(renames)
        n = len(renames) - sum(len(olds) for olds in shared.values())
        self.rename_btn.setText(f"Rename Checked ({n})" if n else "Rename Checked")
        self.rename_btn.setEnabled(n > 0)
        self.clash.setText("\n".join(f"{', '.join(olds)} would get the same name ({new}). Tick only one of them."
                                     for new, olds in shared.items()))
        self.clash.setVisible(bool(shared))

    def _row_edited(self, item: QTreeWidgetItem, text: str) -> None:
        item.setCheckState(0, Qt.Checked if text.strip() else Qt.Unchecked)
        self._update_button()                      # also when the tick itself did not change

    def _fill_rows(self) -> None:
        self.tree.clear()
        proj = self.ctl.project
        if proj is None:
            return
        names = self.db.names()
        own = self.own_folders()
        counts = {OK_SYSTEM: 0, OK_FOLDER: 0, UNKNOWN: 0}
        for g in folder_pictures(proj.list_files()):
            status, suggestion = classify(g["name"], self.db, own)
            counts[status] += 1
            if self.only_problems.isChecked() and status != UNKNOWN:
                continue
            folder_name = status == UNKNOWN and usual_folder_name(g["name"], self.db)
            it = QTreeWidgetItem([g["name"], FOLDER_NAME_TEXT if folder_name else STATUS_TEXT[status], "", str(len(g["files"]) + len(g["focused"]))])
            it.setData(0, Qt.UserRole, g["name"])
            it.setToolTip(0, "\n".join(g["files"] + g["focused"]))
            it.setToolTip(3, "\n".join(g["files"] + g["focused"]))
            if folder_name:
                it.setToolTip(1, FOLDER_NAME_TIP)
            self.tree.addTopLevelItem(it)
            combo = QComboBox()
            combo.setEditable(True)
            combo.setInsertPolicy(QComboBox.NoInsert)
            choices = ([suggestion] if suggestion else []) + [n for n in own if n != suggestion] + \
                [n for n in names if n != suggestion]
            combo.addItem("")
            combo.addItems(choices)
            combo.setCurrentText(suggestion or "")
            combo.lineEdit().setPlaceholderText("Choose system…" if status == UNKNOWN else "")
            combo.setToolTip("A system name (or one of your own folder names). Leave empty to keep the name.")
            self.tree.setItemWidget(it, 2, combo)
            if status == UNKNOWN:
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                # ticked for the user only when the names differ in nothing but spaces, dashes or capitals
                sure = bool(suggestion) and _key(suggestion) == _key(g["name"])
                it.setCheckState(0, Qt.Checked if sure else Qt.Unchecked)
                combo.currentTextChanged.connect(lambda text, item=it: self._row_edited(item, text))
            else:
                combo.setEnabled(False)
        self.summary.setText(f"{counts[OK_SYSTEM]} system name(s) · {counts[OK_FOLDER]} your folder(s) · "
                             f"{counts[UNKNOWN]} not recognised")
        self.only_problems.setText(f"Show only pictures that need attention ({counts[UNKNOWN]} of "
                                   f"{sum(counts.values())})")

    def _rename(self) -> None:
        renames = self._checked()
        if not renames:
            return
        changes, problems = plan_renames(self.ctl.project, renames)
        if changes:
            self.ctl.apply_files(changes, f"Rename catalogue pictures ({sum(v is None for v in changes.values())} files)")
        if problems:
            QMessageBox.warning(self, "Catalogue Names", "\n".join(problems))
        self._fill()

    def _manage_systems(self) -> None:
        SystemListsDialog(self.db, self).exec()
        self.db.load()
        self._fill()


class SystemListsDialog(QDialog):
    """Where system names come from: the bundled MustardOS list, imported lists and the user's own systems."""

    def __init__(self, db: SystemDatabase, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("System Lists")
        self.resize(560, 460)
        lay = QVBoxLayout(self)
        info = QLabel(f"The bundled list comes from {db.bundled_source or 'MustardOS'}. Lists you add, and "
                      f"systems of your own, are kept in <code>{user_systems_file()}</code> and survive program "
                      "updates.")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(info)
        lay.addWidget(QLabel("Added lists"))
        self.lists = QListWidget()
        lay.addWidget(self.lists)
        row = QHBoxLayout()
        for text, slot in (("Add File…", self._add_file), ("Add Folder…", self._add_folder),
                           ("Remove", self._remove_list)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(QLabel("Your own systems"))
        self.custom = QListWidget()
        lay.addWidget(self.custom)
        row2 = QHBoxLayout()
        for text, slot in (("Add…", self._add_custom), ("Remove", self._remove_custom)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row2.addWidget(b)
        row2.addStretch(1)
        lay.addLayout(row2)
        self.total = QLabel()
        lay.addWidget(self.total)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    def _fill(self) -> None:
        self.lists.clear()
        for imp in self.db.imported:
            it = QListWidgetItem(f"{imp['source']}  ({len(imp['systems'])} systems)")
            it.setData(Qt.UserRole, imp["source"])
            self.lists.addItem(it)
        self.custom.clear()
        self.custom.addItems(self.db.custom)
        self.total.setText(f"{len(self.db.names())} system names known ({len(self.db.bundled)} bundled).")

    def _import(self, path: str) -> None:
        try:
            n = self.db.import_list(Path(path))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "System Lists", str(e))
            return
        QMessageBox.information(self, "System Lists", f"{n} system names read from {Path(path).name}.")
        self._fill()

    def _add_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Add a system list", "",
                                              "System lists (*.json *.txt);;All files (*)")
        if path:
            self._import(path)

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add a catalogue folder (MUOS/info/catalogue)")
        if path:
            self._import(path)

    def _remove_list(self) -> None:
        it = self.lists.currentItem()
        if it:
            self.db.remove_import(it.data(Qt.UserRole))
            self._fill()

    def _add_custom(self) -> None:
        name, ok = QInputDialog.getText(self, "Add a system", "System name (as the picture should be named):")
        if ok and name.strip():
            if not self.db.add_custom(name):
                QMessageBox.information(self, "System Lists", f"'{name.strip()}' is already known.")
            self._fill()

    def _remove_custom(self) -> None:
        it = self.custom.currentItem()
        if it:
            self.db.remove_custom(it.text())
            self._fill()
