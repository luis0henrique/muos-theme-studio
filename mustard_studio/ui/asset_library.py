"""Asset Library: thumbnail browser with metadata and asset operations."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal, QMimeData, QUrl
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QVBoxLayout, QWidget, QAbstractItemView)

from ..core.assets import IMAGE_EXTS, classify, image_meta
from ..preview.assets import decode_image
from .controller import ProjectController
from . import icons
from .icons import icon
from .theme_colours import hex as tone_hex, set_tone

CATEGORIES = [("all", "All resources"), ("wall", "Wallpapers"), ("static", "Static artwork"),
              ("grid", "Grid images"), ("glyph", "Glyphs"), ("font", "Fonts"), ("sound", "Sounds"),
              ("video", "Video"), ("catalogue", "Catalogue art"), ("bootlogo", "Boot logos"),
              ("preview", "Previews"), ("screen", "Full-screen images"), ("overlay", "Screen overlays"),
              ("pack", "In-game overlays"), ("music", "Music"), ("cellart", "Card art"), ("mascot", "Mascot"), ("other", "Other")]


class AssetList(QListWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setDragEnabled(True)

    def mimeData(self, items):  # noqa: N802
        md = QMimeData()
        urls = []
        for it in items:
            p = self.ctl.project.disk_path(it.data(Qt.UserRole)) if self.ctl.project else None
            if p:
                urls.append(QUrl.fromLocalFile(str(p)))
        md.setUrls(urls)
        return md


class AssetLibrary(QWidget):
    openFile = Signal(str)
    replaceRequested = Signal(str)
    renameRequested = Signal(str)
    deleteRequested = Signal(list)
    duplicateRequested = Signal(str)
    toolsRequested = Signal(str)
    locateRequested = Signal(str)
    importRequested = Signal()

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.cat = QComboBox()
        self.cat.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cat.setMinimumContentsLength(5)
        for k, label in CATEGORIES:
            self.cat.addItem(label, k)
        self.cat.currentIndexChanged.connect(self.rebuild)
        self.res = QComboBox()
        self.res.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.res.setMinimumContentsLength(5)
        self.res.addItem("All resolutions", "")
        self.res.currentIndexChanged.connect(self.rebuild)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.setMinimumWidth(40)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._timer.start())
        top.addWidget(self.cat, 1)
        top.addWidget(self.res, 1)
        lay.addLayout(top)
        lay.addWidget(self.search)
        self.list = AssetList(ctl)
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(64, 64))
        self.list.setGridSize(QSize(96, 100))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemDoubleClicked.connect(lambda it: self.toolsRequested.emit(it.data(Qt.UserRole)))
        self.list.currentItemChanged.connect(self._show_meta)
        lay.addWidget(self.list, 1)
        self.meta = QLabel("")
        self.meta.setWordWrap(True)
        set_tone(self.meta, "dim")
        lay.addWidget(self.meta)
        self._thumb_cache: dict[str, QIcon] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.rebuild)
        self._pending: list[QListWidgetItem] = []
        self._loader = QTimer(self)
        self._loader.setInterval(0)
        self._loader.timeout.connect(self._load_some)
        ctl.projectChanged.connect(self._project_changed)
        ctl.contentChanged.connect(self._content_changed)

    def _project_changed(self) -> None:
        self._thumb_cache.clear()
        self.res.blockSignals(True)
        self.res.clear()
        self.res.addItem("All resolutions", "")
        self.res.addItem("Shared (root)", "-")
        if self.ctl.project:
            seen = sorted({f.split("/")[0] for f in self.ctl.project.list_files() if "x" in f.split("/")[0]
                           and f.split("/")[0].replace("x", "").isdigit()})
            for s in seen:
                self.res.addItem(s, s)
        self.res.blockSignals(False)
        self.rebuild()

    def _content_changed(self, ev) -> None:
        """A changed image gets a new thumbnail; the list itself is rebuilt only when files come or go."""
        for p in ev.paths:
            self._thumb_cache.pop(p, None)
        if ev.kind == "reload":
            self._thumb_cache.clear()
        if ev.kind in ("structure", "reload"):
            if self._visible_files() != [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]:
                self.rebuild()
                return
        changed = [it for i in range(self.list.count())
                   if (it := self.list.item(i)).data(Qt.UserRole) in ev.paths]
        if changed:
            self._pending += changed
            self._loader.start()
            if self.list.currentItem() in changed:
                self._show_meta(self.list.currentItem(), None)

    def _visible_files(self) -> list[str]:
        """Files that pass the category, resolution and search filters, in list order."""
        proj = self.ctl.project
        if not proj:
            return []
        out = []
        cat = self.cat.currentData()
        res = self.res.currentData()
        q = self.search.text().lower()
        for rel in proj.list_files():
            info = classify(rel)
            if cat != "all" and info.role != cat:
                continue
            if cat == "all" and rel.lower().endswith((".ini", ".txt", ".json", ".sh", ".html")):
                continue
            if res == "-" and info.resolution:
                continue
            if res and res != "-" and info.resolution != res:
                continue
            if q and q not in rel.lower():
                continue
            out.append(rel)
        if cat == "catalogue":
            # catalogue pictures by name (as shown), not by folder: box/, grid/ and resolution copies of one system
            # sit together, in the order MustardOS lists folders
            from ..preview.screens import natural_key
            out.sort(key=lambda r: (natural_key(r.rsplit("/", 1)[-1].rsplit(".", 1)[0]), r.lower()))
        return out

    def rebuild(self) -> None:
        self.list.clear()
        self._pending = []
        for rel in self._visible_files():
            info = classify(rel)
            it = QListWidgetItem(rel.split("/")[-1])
            it.setData(Qt.UserRole, rel)
            it.setToolTip(f"{rel}\n{info.describe()}")
            self.list.addItem(it)
            self._pending.append(it)
        self._loader.start()

    def _load_some(self) -> None:
        proj = self.ctl.project
        for _ in range(12):
            if not self._pending:
                self._loader.stop()
                return
            it = self._pending.pop(0)
            try:
                rel = it.data(Qt.UserRole)
            except RuntimeError:
                continue
            ext = rel.rsplit(".", 1)[-1].lower()
            icon = self._thumb_cache.get(rel)
            if icon is None:
                if ext in IMAGE_EXTS:
                    try:
                        img = decode_image(proj.read_bytes(rel), rel, (64, 64))
                    except Exception:
                        img = None
                    if img is not None and not img.isNull():
                        icon = QIcon(QPixmap.fromImage(img.scaled(64, 64, Qt.KeepAspectRatio,
                                                                  Qt.SmoothTransformation)))
                if icon is None:
                    from PySide6.QtWidgets import QFileIconProvider
                    from PySide6.QtCore import QFileInfo
                    icon = QFileIconProvider().icon(QFileInfo(rel))
                self._thumb_cache[rel] = icon
            it.setIcon(icon)

    def _show_meta(self, cur, _prev) -> None:
        if cur is None or not self.ctl.project:
            self.meta.setText("")
            return
        rel = cur.data(Qt.UserRole)
        info = classify(rel)
        data = self.ctl.project.read_bytes(rel)
        meta = image_meta(data, rel) if rel.rsplit(".", 1)[-1].lower() in IMAGE_EXTS else {"bytes": len(data)}
        bits = [f"<b>{rel}</b>", info.describe(), f"{meta['bytes'] / 1024:.1f} KiB"]
        if "width" in meta:
            bits.append(f"{meta['width']}×{meta['height']} {meta.get('mode', '')}"
                        f"{' with transparency' if meta.get('alpha') else ''}")
            if meta.get("real_format") and meta["real_format"].lower() not in (rel.rsplit('.', 1)[-1].lower(),
                                                                                 "jpeg" if rel.lower().endswith(
                                                                                     "jpg") else ""):
                bits.append(f"<span style='color:{tone_hex('error')}'>Content is {meta['real_format']} despite the extension"
                            "</span>")
        self.meta.setText("<br>".join(bits))

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        m = QMenu(self)
        if it:
            rel = it.data(Qt.UserRole)
            sel = [i.data(Qt.UserRole) for i in self.list.selectedItems()] or [rel]
            m.addAction(icon(icons.IMAGE_TOOLS), "Image tools / properties…", lambda: self.toolsRequested.emit(rel))
            m.addAction(icon(icons.REPLACE), "Replace with file…", lambda: self.replaceRequested.emit(rel))
            m.addAction(icon(icons.RENAME), "Rename…", lambda: self.renameRequested.emit(rel))
            m.addAction(icon(icons.DUPLICATE), "Duplicate", lambda: self.duplicateRequested.emit(rel))
            m.addAction(icon(icons.LOCATE), "Locate in project explorer", lambda: self.locateRequested.emit(rel))
            m.addAction(icon(icons.OPEN), "Open as text", lambda: self.openFile.emit(rel))
            m.addSeparator()
            m.addAction(icon(icons.DELETE), f"Delete {len(sel)}…", lambda: self.deleteRequested.emit(sel))
            m.addSeparator()
        m.addAction(icon(icons.IMPORT), "Import assets…", self.importRequested.emit)
        m.exec(self.list.viewport().mapToGlobal(pos))
