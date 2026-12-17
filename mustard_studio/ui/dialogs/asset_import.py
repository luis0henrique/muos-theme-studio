"""Asset import dialog with convention-aware naming and format conversion."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QSpinBox, QVBoxLayout)

from ...core.assets import ROLE_FORMATS, classify, needs_conversion, suggest_path
from ...core.constants import ALL_RESOLUTION_NAMES, ASSET_ROLES, MODULES
from ...preview.assets import decode_image

LAUNCH_ITEMS = ["default", "explore", "collection", "history", "apps", "info", "config", "reboot", "shutdown"]


class AssetImportDialog(QDialog):
    """Pick role/screen/resolution/variant; the conventional path is generated."""

    def __init__(self, project, source: Path, parent=None, role: str = "", module: str = "", element: str = "",
                 resolution: str = "", target: str = ""):
        super().__init__(parent)
        self.project = project
        self.source = Path(source)
        self.setWindowTitle(f"Import {self.source.name}")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.thumb = QLabel()
        self.thumb.setFixedSize(120, 120)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setProperty("role", "thumb")
        data = self.source.read_bytes()
        img = decode_image(data, self.source.name, (120, 120))
        if img is not None and not img.isNull():
            self.thumb.setPixmap(QPixmap.fromImage(img).scaled(118, 118, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.src_size = (img.width(), img.height()) if not self.source.suffix.lower() == ".svg" else None
        else:
            self.src_size = None
        top.addWidget(self.thumb)
        self.info = QLabel(f"<b>{self.source.name}</b><br>{len(data) / 1024:.1f} KiB")
        self.info.setWordWrap(True)
        top.addWidget(self.info, 1)
        lay.addLayout(top)
        form = QFormLayout()
        self.role = QComboBox()
        for k, label in ASSET_ROLES.items():
            if k != "other":
                self.role.addItem(label, k)
        self.role.addItem("Other (manual path)", "other")
        self.module = QComboBox()
        self.module.setEditable(True)
        for k, label in MODULES.items():
            self.module.addItem(f"{k} - {label}", k)
        self.element = QComboBox()
        self.element.setEditable(True)
        self.element.addItems(LAUNCH_ITEMS)
        self.resolution = QComboBox()
        self.resolution.addItem("Shared (theme root)", "")
        for r in ALL_RESOLUTION_NAMES:
            self.resolution.addItem(r, r)
        self.focused = QCheckBox("Focused / selected variant (_focused)")
        self.area = QComboBox()
        for a in ("", "header", "footer", "panel"):
            self.area.addItem(a or "main (lists and interface)", a)
        self.catalogue = QComboBox()
        self.catalogue.addItems(["Folder", "Application", "Collection"])
        self.convert = QCheckBox("Convert to a format MustardOS supports for this role")
        self.convert.setChecked(True)
        self.resize_box = QCheckBox("Resize into")
        self.rw, self.rh = QSpinBox(), QSpinBox()
        for s in (self.rw, self.rh):
            s.setRange(1, 4096)
        rrow = QHBoxLayout()
        rrow.addWidget(self.resize_box)
        rrow.addWidget(self.rw)
        rrow.addWidget(QLabel("×"))
        rrow.addWidget(self.rh)
        from ...core.assets import FIT_POLICIES, INTERPOLATIONS
        self.fit = QComboBox()
        for k, v in FIT_POLICIES.items():
            self.fit.addItem(v, k)
        self.fit.setToolTip("The aspect ratio is always kept. Only “Fill” removes pixels (it crops the edges).")
        self.interp = QComboBox()
        for k, v in INTERPOLATIONS.items():
            self.interp.addItem(v, k)
        self.interp.setCurrentIndex(2)
        self.interp.setToolTip("Resampling filter. Nearest keeps pixel art sharp.")
        rrow.addWidget(self.fit)
        rrow.addWidget(self.interp)
        self.path = QLineEdit()
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        form.addRow("Asset category", self.role)
        form.addRow("Target screen", self.module)
        form.addRow("Item / name", self.element)
        form.addRow("Resolution", self.resolution)
        form.addRow("", self.focused)
        form.addRow("Font area", self.area)
        form.addRow("Catalogue", self.catalogue)
        form.addRow("", self.convert)
        form.addRow(rrow)
        form.addRow("File path in theme", self.path)
        lay.addLayout(form)
        lay.addWidget(self.warn)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._manual = False
        for w in (self.role, self.module, self.resolution, self.area, self.catalogue):
            w.currentIndexChanged.connect(self._update)
        self.element.currentTextChanged.connect(self._update)
        self.module.currentTextChanged.connect(self._update)
        self.focused.toggled.connect(self._update)
        self.convert.toggled.connect(self._update)
        self.path.textEdited.connect(self._manual_edit)
        if target:
            info = classify(target)
            role, module, element, resolution = info.role, info.module, info.element, info.resolution
            self.focused.setChecked(info.focused)
        self._set_combo(self.role, role or self._guess_role())
        self._set_combo(self.module, module or "muxlaunch")
        if element:
            self.element.setCurrentText(element)
        self._set_combo(self.resolution, resolution)
        self._update()
        if target:
            self.path.setText(target)
            self._check()

    @staticmethod
    def _set_combo(combo, data) -> None:
        i = combo.findData(data)
        if i >= 0:
            combo.setCurrentIndex(i)
        elif combo.isEditable():
            combo.setEditText(str(data))

    def _guess_role(self) -> str:
        ext = self.source.suffix.lower()[1:]
        return {"ttf": "font", "otf": "font", "bin": "font", "wav": "sound", "mp4": "video", "bmp": "bootlogo"}.get(
            ext, "wall")

    def _manual_edit(self, _t) -> None:
        self._manual = True
        self._check()

    def _module(self) -> str:
        data = self.module.currentData()
        text = self.module.currentText()
        if data and text.startswith(data):
            return data
        return text.split(" - ")[0].strip()

    def _update(self, *_a) -> None:
        role = self.role.currentData()
        ext = self.source.suffix.lower()[1:]
        allowed = ROLE_FORMATS.get(role, [ext])
        out_ext = ext if (ext in allowed or not self.convert.isChecked()) else allowed[0]
        if role == "glyph" and ext not in allowed and self.convert.isChecked():
            out_ext = "png"
        self.out_ext = out_ext
        if not self._manual:
            p = suggest_path(role, self._module(), self.element.currentText().strip(), self.resolution.currentData(),
                             out_ext, self.focused.isChecked(), self.area.currentData() or "",
                             self.catalogue.currentText())
            if role == "font":
                p = p.rsplit(".", 1)[0] + f".{ext}"
            self.path.setText(p)
        if self.src_size and not self.resize_box.isChecked():
            self.rw.setValue(self.src_size[0])
            self.rh.setValue(self.src_size[1])
        if role == "wall" and self.resolution.currentData() and not self.resize_box.isChecked():
            w, h = (int(x) for x in self.resolution.currentData().split("x"))
            self.rw.setValue(w)
            self.rh.setValue(h)
        self._check()

    def _check(self) -> None:
        rel = self.path.text().strip()
        msgs = []
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
        role = self.role.currentData()
        if needs_conversion(role, ext):
            msgs.append(f"⚠ .{ext} is not supported by MustardOS for this role "
                        f"(supported: {', '.join(ROLE_FORMATS[role])}).")
        if self.project.find_nocase(rel):
            msgs.append(f"⚠ {self.project.find_nocase(rel)} already exists and will be replaced (undoable).")
        info = classify(rel)
        msgs.append(f"MustardOS will use it as: {info.describe()}")
        self.warn.setText("<br>".join(msgs))

    def result_data(self) -> tuple[str, bytes]:
        from ...core.assets import convert_image
        data = self.source.read_bytes()
        rel = self.path.text().strip().replace("\\", "/")
        ext = rel.rsplit(".", 1)[-1].lower()
        src_ext = self.source.suffix.lower()[1:]
        size = (self.rw.value(), self.rh.value()) if self.resize_box.isChecked() else None
        if src_ext == "svg" and ext != "svg":
            img = decode_image(data, self.source.name, size or (512, 512))
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            data, src_ext = bytes(ba), "png"
            size = None
        if src_ext != ext or size:
            if src_ext in ("png", "jpg", "jpeg", "bmp", "gif", "webp", "tga", "tif", "tiff", "ico") and \
                    ext in ("png", "jpg", "jpeg", "bmp", "webp"):
                data = convert_image(data, ext, size, fit=self.fit.currentData(),
                                     interpolation=self.interp.currentData())
        return rel, data
