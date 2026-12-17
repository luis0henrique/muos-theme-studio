"""Project Explorer: hierarchical view of the theme's files."""
from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt, QUrl, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QLineEdit, QMenu, QTreeView, QVBoxLayout,
                               QWidget)

from ..core.assets import classify
from . import icons
from .controller import ProjectController
from .icons import icon


FILE_ICONS = {".ini": "file-settings", ".txt": "file-text", ".json": "file-code", ".png": "photo",
              ".bmp": "photo", ".jpg": "photo", ".jpeg": "photo", ".webp": "photo", ".gif": "photo",
              ".svg": "photo", ".bin": "typography", ".ttf": "typography", ".otf": "typography",
              ".wav": "volume", ".mp3": "volume", ".ogg": "volume", ".muxalt": "file-zip",
              ".muxzip": "file-zip", ".zip": "file-zip", ".mp4": "video"}


def file_icon(name: str) -> str:
    """Icon name for a file, by extension (same family as every other icon in the editor)."""
    dot = name.rfind(".")
    return FILE_ICONS.get(name[dot:].lower(), "file") if dot >= 0 else "file"


class FileModel(QStandardItemModel):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl

    def mimeData(self, indexes):  # noqa: N802
        md = QMimeData()
        urls = []
        for idx in indexes:
            rel = self.itemFromIndex(idx).data(Qt.UserRole)
            if rel and self.ctl.project:
                p = self.ctl.project.disk_path(rel)
                if p:
                    urls.append(QUrl.fromLocalFile(str(p)))
        md.setUrls(urls)
        return md


class ProjectExplorer(QWidget):
    openFile = Signal(str)
    renameRequested = Signal(str)
    deleteRequested = Signal(list)
    importRequested = Signal(str)       # folder
    exportFile = Signal(str)
    revealRequested = Signal(str)
    selectedFile = Signal(str)

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter files…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.rebuild)
        lay.addWidget(self.filter)
        self.view = QTreeView()
        self.model = FileModel(ctl)
        self.view.setModel(self.model)
        self.view.setHeaderHidden(True)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setDragEnabled(True)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._menu)
        self.view.doubleClicked.connect(self._activated)
        self.view.clicked.connect(self._clicked)
        lay.addWidget(self.view)
        ctl.projectChanged.connect(self.rebuild)
        ctl.contentChanged.connect(self._content_changed)

    def _content_changed(self, ev) -> None:
        if ev.kind in ("structure", "reload"):
            self.rebuild()
        else:
            self._mark_modified()

    def rebuild(self) -> None:
        expanded = self._expanded_paths()
        self.model.clear()
        proj = self.ctl.project
        if not proj:
            return
        root = QStandardItem(proj.display_name)
        root.setEditable(False)
        root.setData("", Qt.UserRole + 1)
        root.setIcon(icon("folder"))
        self.model.appendRow(root)
        folders: dict[str, QStandardItem] = {"": root}
        ft = self.filter.text().lower()
        for rel in proj.list_files():
            if ft and ft not in rel.lower():
                continue
            parts = rel.split("/")
            path = ""
            parent = root
            for part in parts[:-1]:
                path = f"{path}/{part}" if path else part
                if path not in folders:
                    it = QStandardItem(part)
                    it.setEditable(False)
                    it.setIcon(icon("folder"))
                    it.setData(path, Qt.UserRole + 1)
                    parent.appendRow(it)
                    folders[path] = it
                parent = folders[path]
            it = QStandardItem(parts[-1])
            it.setEditable(False)
            it.setData(rel, Qt.UserRole)
            it.setIcon(icon(file_icon(parts[-1])))
            info = classify(rel)
            it.setToolTip(f"{rel}\n{info.describe()}")
            parent.appendRow(it)
        self.view.expand(self.model.indexFromItem(root))
        for p in expanded:
            if p in folders:
                self.view.expand(self.model.indexFromItem(folders[p]))
        self._mark_modified()

    def _expanded_paths(self) -> list[str]:
        out = []

        def walk(item):
            for r in range(item.rowCount()):
                ch = item.child(r)
                if ch and ch.hasChildren() and self.view.isExpanded(self.model.indexFromItem(ch)):
                    out.append(ch.data(Qt.UserRole + 1))
                    walk(ch)
        root = self.model.invisibleRootItem()
        walk(root)
        return out

    def _mark_modified(self) -> None:
        proj = self.ctl.project
        if not proj:
            return
        modified = set(proj.overlay) | set(getattr(proj, "_ini_dirty", set()))

        def walk(item):
            for r in range(item.rowCount()):
                ch = item.child(r)
                rel = ch.data(Qt.UserRole)
                if rel:
                    f = ch.font()
                    f.setItalic(rel in modified)
                    ch.setFont(f)
                    ch.setText(rel.split("/")[-1] + (" ●" if rel in modified else ""))
                walk(ch)
        walk(self.model.invisibleRootItem())

    def selected_paths(self) -> list[str]:
        out = []
        for idx in self.view.selectionModel().selectedIndexes():
            rel = self.model.itemFromIndex(idx).data(Qt.UserRole)
            if rel:
                out.append(rel)
        return out

    def _clicked(self, idx) -> None:
        rel = self.model.itemFromIndex(idx).data(Qt.UserRole)
        if rel:
            self.selectedFile.emit(rel)

    def _activated(self, idx) -> None:
        rel = self.model.itemFromIndex(idx).data(Qt.UserRole)
        if rel:
            self.openFile.emit(rel)

    def select_path(self, rel: str) -> None:
        def walk(item):
            for r in range(item.rowCount()):
                ch = item.child(r)
                if ch.data(Qt.UserRole) == rel:
                    return ch
                found = walk(ch)
                if found:
                    return found
            return None
        it = walk(self.model.invisibleRootItem())
        if it:
            idx = self.model.indexFromItem(it)
            self.view.setCurrentIndex(idx)
            self.view.scrollTo(idx)

    def _menu(self, pos) -> None:
        idx = self.view.indexAt(pos)
        item = self.model.itemFromIndex(idx) if idx.isValid() else None
        rel = item.data(Qt.UserRole) if item else None
        folder = item.data(Qt.UserRole + 1) if item and not rel else (rel.rsplit("/", 1)[0] if rel and "/" in rel
                                                                       else "")
        m = QMenu(self)
        if rel:
            m.addAction(icon(icons.OPEN), "Open", lambda: self.openFile.emit(rel))
            m.addAction(icon(icons.RENAME), "Rename…", lambda: self.renameRequested.emit(rel))
            m.addAction(icon(icons.EXPORT), "Export file…", lambda: self.exportFile.emit(rel))
            m.addAction(icon(icons.REVEAL), "Show in system file manager", lambda: self.revealRequested.emit(rel))
            m.addSeparator()
            sel = self.selected_paths() or [rel]
            m.addAction(icon(icons.DELETE), f"Delete {len(sel)} file(s)…", lambda: self.deleteRequested.emit(sel))
            m.addSeparator()
        m.addAction(icon(icons.IMPORT), f"Import assets into {folder or 'theme root'}…",
                    lambda: self.importRequested.emit(folder or ""))
        m.exec(self.view.viewport().mapToGlobal(pos))
