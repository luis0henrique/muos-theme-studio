"""Tool windows: Font Manager, Glyph Browser, Resource Inspector, Sound player.

(The Colour Editor is a dockable panel: ui/colour_editor.py.)"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from ...core.assets import IMAGE_EXTS, classify, find_unusual_assets
from ...preview.assets import AssetCache, decode_image
from ..theme_colours import hex as tone_hex
from ..widgets import free_columns


def _close_box(dlg) -> QDialogButtonBox:
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(dlg.reject)
    return bb


class FontManagerDialog(QDialog):
    """Shows which font file MustardOS's lookup picks for each area of each screen."""

    SCREENS = ["muxlaunch", "muxplore", "muxapp", "muxconfig", "muxinfo", "muxcollect", "muxhistory", "muxcharge"]

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Font Manager")
        self.setMinimumSize(760, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Lookup order (frontend font.c): resolution folder then root; language → area "
                             "(header/footer/panel) → screen name → default; grid screens also try "
                             "'<area>/grid/'. Extensions: .ttf .otf .ttc .pcf .bdf, then LVGL .bin."))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Screen", "Area", "Font file used", "Size (px)", "Sample"])
        lay.addWidget(self.table, 1)
        self.files = QListWidget()
        self.files.setMaximumHeight(110)
        lay.addWidget(QLabel("Font files in the theme:"))
        lay.addWidget(self.files)
        row = QHBoxLayout()
        imp = QPushButton("Import font…")
        imp.clicked.connect(lambda: (parent.import_assets(role="font") if parent else None, self._fill()))
        row.addWidget(imp)
        row.addStretch(1)
        row.addWidget(_close_box(self))
        lay.addLayout(row)
        self.cache = AssetCache()
        self._fill()
        self.table.resizeColumnsToContents()
        free_columns(self.table, "font_manager")

    def _fill(self) -> None:
        r = self.ctl.resolver
        self.table.setRowCount(0)
        if r is None:
            return
        for module in self.SCREENS:
            grid = r.value(module, "grid", "COLUMN_COUNT", 0) > 0 and r.value(module, "grid", "ROW_COUNT", 0) > 0
            for area in (None, "header", "footer", "panel"):
                ref = r.font(module, area, grid=grid)
                size = r.font_size(module, area or "list", grid)
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(module))
                self.table.setItem(row, 1, QTableWidgetItem(area or "main"))
                self.table.setItem(row, 2, QTableWidgetItem(ref or "(bundled interface font: Noto Sans)"))
                note = " (fixed in .bin)" if ref and ref.endswith(".bin") else ""
                self.table.setItem(row, 3, QTableWidgetItem(f"{size}{note}"))
                img = QImage(360, 40, QImage.Format_ARGB32_Premultiplied)
                img.fill(QColor(30, 30, 34))
                p = QPainter(img)
                try:
                    fh = self.cache.font(r.read_ref(ref) if ref else None, ref or "", size)
                    fh.draw(p, 4, (40 - fh.line_height) / 2, "Explore Content 07:53 AaBb", QColor(235, 235, 235))
                finally:
                    p.end()
                lbl = QLabel()
                lbl.setPixmap(QPixmap.fromImage(img))
                self.table.setCellWidget(row, 4, lbl)
                self.table.setRowHeight(row, 44)
        self.files.clear()
        for f in self.ctl.project.list_files():
            if classify(f).role == "font":
                self.files.addItem(f)


class GlyphBrowserDialog(QDialog):
    """Glyph folders with custom vs bundled fallback status."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.main = parent
        self.setWindowTitle("Glyph Browser")
        self.setMinimumSize(780, 540)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.folder = QComboBox()
        self.folder.currentIndexChanged.connect(self._fill)
        self.only_custom = QComboBox()
        self.only_custom.addItems(["All glyphs", "Only theme glyphs", "Only bundled fallbacks"])
        self.only_custom.currentIndexChanged.connect(self._fill)
        top.addWidget(QLabel("Folder:"))
        top.addWidget(self.folder, 1)
        top.addWidget(self.only_custom)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(48, 48))
        self.list.setGridSize(QSize(110, 90))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.list, 1)
        lay.addWidget(QLabel("Double-click a glyph to edit or replace it (a bundled glyph is overridden by adding a "
                             "file to the theme). Missing glyphs fall back to the bundled MustardOS theme on the device."))
        lay.addWidget(_close_box(self))
        r = ctl.resolver
        folders = set()
        if r.bundled_theme:
            folders |= {p.name for p in (r.bundled_theme / "glyph").iterdir() if p.is_dir()}
        for f in ctl.project.list_files():
            info = classify(f)
            if info.role == "glyph":
                folders.add(info.module)
        for name in sorted(folders):
            self.folder.addItem(name)
        i = self.folder.findText(ctl.module)
        if i >= 0:
            self.folder.setCurrentIndex(i)

    def _fill(self) -> None:
        r = self.ctl.resolver
        folder = self.folder.currentText()
        self.list.clear()
        names = set()
        if r.bundled_theme and (r.bundled_theme / "glyph" / folder).is_dir():
            names |= {p.stem for p in (r.bundled_theme / "glyph" / folder).iterdir() if p.is_file()}
        for f in self.ctl.project.list_files():
            info = classify(f)
            if info.role == "glyph" and info.module == folder:
                names.add(info.element)
        mode = self.only_custom.currentIndex()
        for n in sorted(names):
            ref = r.glyph_file(folder, n)
            bundled = bool(ref and ref.startswith("<bundled>"))
            if (mode == 1 and bundled) or (mode == 2 and not bundled):
                continue
            it = QListWidgetItem(n + ("\n(bundled)" if bundled else ""))
            it.setData(Qt.UserRole, (folder, n, ref))
            it.setToolTip(ref or "not found")
            if ref:
                try:
                    img = decode_image(r.read_ref(ref), ref, (48, 48))
                    if img is not None:
                        it.setIcon(QIcon(QPixmap.fromImage(img)))
                except Exception:
                    pass
            if bundled:
                it.setForeground(QColor(tone_hex("muted")))
            self.list.addItem(it)

    def _open(self, it) -> None:
        folder, name, ref = it.data(Qt.UserRole)
        if not self.main or not ref:
            return
        bundled = ref.startswith("<")
        self.main.image_tools(f"glyph/{folder}/{name}.png" if bundled else ref, ref if bundled else "", parent=self)
        row, scroll = self.list.row(it), self.list.verticalScrollBar().value()
        self._fill()
        self.list.setCurrentRow(row)
        self.list.verticalScrollBar().setValue(scroll)


class ResourceInspectorDialog(QDialog):
    """What the current screen loads, from where, and which files follow no convention."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Resource Inspector")
        self.setMinimumSize(820, 520)
        lay = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Resource", "Resolved file", "Origin"])
        free_columns(self.tree, "resource_inspector", {0: 220, 1: 380})
        lay.addWidget(self.tree, 1)
        lay.addWidget(_close_box(self))
        self._fill()

    def _fill(self) -> None:
        r = self.ctl.resolver
        module = self.ctl.module
        top = QTreeWidgetItem([f"Current screen: {module} @ {r.choice.dim}", "", r.choice.reason])
        self.tree.addTopLevelItem(top)
        rows = [("Scheme layers", " → ".join(l.path for l in r.layers(module)) or "(defaults)", "")]
        item = self.ctl.nav.focused_item()
        el = item.glyph if item else "default"
        for label, ref in (("Wallpaper", r.wallpaper(module, el)), ("Video wallpaper", r.video_wallpaper(module)),
                           ("Static artwork", r.static_image(module, el)),
                           ("Main font", r.font(module, None)), ("Header font", r.font(module, "header")),
                           ("Footer font", r.font(module, "footer")), ("Overlay", r.overlay_image(module))):
            rows.append((label, ref or "(none)", self._origin(ref)))
        for name in ("network_active", "capacity_80", "bluetooth_active"):
            ref = r.glyph_icon("header", name)
            rows.append((f"Header glyph {name}", ref or "(none)", self._origin(ref)))
        for name in ("a", "b", "x", "y", "menu"):
            ref = r.glyph_icon("footer", name)
            rows.append((f"Footer glyph {name}", ref or "(none)", self._origin(ref)))
        for it in self.ctl.nav.screen.items[:12]:
            ref = r.glyph_file(module, it.glyph)
            rows.append((f"List glyph {it.glyph}", ref or "(none)", self._origin(ref)))
            if module == "muxlaunch":
                img, foc = r.grid_images(module, it.glyph)
                rows.append((f"Grid image {it.glyph}", img or "(none)", self._origin(img)))
        for a, b, c in rows:
            QTreeWidgetItem(top, [a, b, c])
        top.setExpanded(True)
        odd = QTreeWidgetItem(["Files that follow no MustardOS naming convention", "", ""])
        self.tree.addTopLevelItem(odd)
        for f, why in find_unusual_assets(self.ctl.project.list_files()):
            QTreeWidgetItem(odd, [f, why, "kept as-is"])
        unknown = QTreeWidgetItem(["Unknown scheme keys on this screen", "", ""])
        self.tree.addTopLevelItem(unknown)
        for layer, sec, key in r.unknown_keys(module):
            QTreeWidgetItem(unknown, [f"[{sec}] {key}", layer.path, "not read by the current frontend"])

    @staticmethod
    def _origin(ref) -> str:
        if not ref:
            return ""
        if ref.startswith("<bundled>"):
            return "bundled MustardOS fallback"
        if ref.startswith("<muxalt"):
            return "packaged alternative"
        return "theme"


class SoundPlayer:
    """Plays a .wav file from the explorer: stops the previous one, starts at once (see media.EffectPool)."""

    def __init__(self):
        from ..media import EffectPool
        self._pool = EffectPool()

    @property
    def available(self) -> bool:
        return self._pool.available

    def play(self, path: str) -> bool:
        return self._pool.play(path, exclusive=True)


class MuxzipDialog(QDialog):
    """Inspect and edit the nested assets.muxzip (catalogue artwork) as one undoable change."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        from ...core import archive
        self.ctl = ctl
        self.setWindowTitle("assets.muxzip")
        self.setMinimumSize(700, 480)
        self.entries: dict[str, bytes] = {}
        hit = ctl.project.find_nocase("assets.muxzip")
        self.rel = hit or "assets.muxzip"
        if hit:
            self.entries = archive.read_zip_bytes(ctl.project.read_bytes(hit))
        self.original = dict(self.entries)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Optional archive installed with the theme (catalogue/Application|Folder|Collection/"
                             "grid[/&lt;resolution&gt;]/&lt;name&gt;[_focused].png). It must not contain a wrapping "
                             "folder; validated separately from the theme."))
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ListMode)
        self.list.setIconSize(QSize(32, 32))
        self.list.itemDoubleClicked.connect(self._edit)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for label, fn in (("Add / replace image…", self._add), ("Remove", self._remove),
                          ("Extract…", self._extract)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()

    def _fill(self) -> None:
        self.list.clear()
        for name in sorted(self.entries, key=str.lower):
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            if name.lower().endswith(".png"):
                img = decode_image(self.entries[name], name, (32, 32))
                if img is not None:
                    it.setIcon(QIcon(QPixmap.fromImage(img)))
            self.list.addItem(it)

    def _edit(self, it) -> None:
        from .image_tools import ImageToolsDialog
        name = it.data(Qt.UserRole)
        if name.rsplit(".", 1)[-1].lower() not in IMAGE_EXTS:
            return
        dlg = ImageToolsDialog(name, self.entries[name], self, taken=self.entries.__contains__)
        if dlg.exec() and dlg.changed():
            for rel, data in dlg.changes().items():
                self.entries.pop(rel, None)
                if data is not None:
                    self.entries[rel] = data
            self._fill()

    def _add(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QInputDialog
        from ...core.assets import convert_image
        f, _ = QFileDialog.getOpenFileName(self, "Catalogue image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not f:
            return
        cat, ok = QInputDialog.getItem(self, "Catalogue", "Catalogue type:", ["Folder", "Application", "Collection"],
                                       0, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "Name", "System/folder/app name (e.g. 'Nintendo Game Boy' or "
                                                      "'default_focused'):")
        if not ok or not name.strip():
            return
        res, ok = QInputDialog.getItem(self, "Resolution", "Resolution subfolder:",
                                       ["(none)", "640x480", "720x480", "720x576", "720x720", "1024x768",
                                        "1280x720", "1920x1080"], 0, False)
        if not ok:
            return
        sub = "" if res == "(none)" else f"{res}/"
        from pathlib import Path
        data = Path(f).read_bytes()
        if not f.lower().endswith(".png"):
            data = convert_image(data, "png")
        self.entries[f"catalogue/{cat}/grid/{sub}{name.strip()}.png"] = data
        self._fill()

    def _remove(self) -> None:
        for it in self.list.selectedItems():
            self.entries.pop(it.data(Qt.UserRole), None)
        self._fill()

    def _extract(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        it = self.list.currentItem()
        if not it:
            return
        name = it.data(Qt.UserRole)
        f, _ = QFileDialog.getSaveFileName(self, "Extract", name.split("/")[-1])
        if f:
            from pathlib import Path
            Path(f).write_bytes(self.entries[name])

    def result_bytes(self) -> bytes | None:
        import io
        import zipfile
        if self.entries == self.original:
            return None
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
            for name in sorted(self.entries):
                zf.writestr(name, self.entries[name])
        return buf.getvalue()
