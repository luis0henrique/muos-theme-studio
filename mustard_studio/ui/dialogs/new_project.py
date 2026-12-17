"""New Project wizard (single page with sections)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from ...core.constants import ALL_RESOLUTION_NAMES, DEVICE_PROFILES
from ...core.resolver import BUNDLED_DIR

TEMPLATE_DIR = BUNDLED_DIR.parent / "templates"


def available_templates() -> list[Path]:
    return sorted(p for p in TEMPLATE_DIR.glob("*") if p.suffix.lower() in (".muxthm", ".zip") or p.is_dir())


class NewProjectDialog(QDialog):
    def __init__(self, parent=None, default_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("New Theme Project")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit("My Theme")
        self.author = QLineEdit()
        self.version = QLineEdit("1.0")
        self.mos_version = QComboBox()
        self.mos_version.addItems(["Current (frontend 2026-11)", "2508 (Goose)", "Other / unknown"])
        self.mos_version.setToolTip("Recorded in the project; the preview follows the current frontend source.")
        self.notes = QPlainTextEdit()
        self.notes.setMaximumHeight(70)
        self.location = QLineEdit(default_dir)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.location, 1)
        row.addWidget(browse)
        self.device = QComboBox()
        for p in DEVICE_PROFILES:
            self.device.addItem(f"{p.name} ({p.resolution})", p.key)
        self.template = QComboBox()
        for t in available_templates():
            self.template.addItem(t.stem, str(t))
        if self.template.count() == 0:
            self.template.addItem("(no template found)", "")
        btn_tpl = QPushButton("Other template…")
        btn_tpl.clicked.connect(self._other_template)
        trow = QHBoxLayout()
        trow.addWidget(self.template, 1)
        trow.addWidget(btn_tpl)
        form.addRow("Theme name", self.name)
        form.addRow("Author / credits", self.author)
        form.addRow("Version", self.version)
        form.addRow("Target MustardOS", self.mos_version)
        form.addRow("Description / notes", self.notes)
        form.addRow("Project folder", row)
        form.addRow("Device profile", self.device)
        form.addRow("Template", trow)
        lay.addLayout(form)
        box = QGroupBox("Supported resolutions (resolution folders kept from the template)")
        grid = QGridLayout(box)
        self.res_checks = {}
        for i, res in enumerate(ALL_RESOLUTION_NAMES):
            c = QCheckBox(res)
            c.setChecked(res in ("640x480", "720x480", "720x576", "720x720", "1024x768", "1280x720"))
            self.res_checks[res] = c
            grid.addWidget(c, i // 4, i % 4)
        lay.addWidget(box)
        note = QLabel("The default template is the official <b>MustardOS-Grid</b> theme, copied unmodified "
                      "except for name.txt / credits.txt / version.txt.")
        note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose a parent folder for the project", self.location.text())
        if d:
            self.location.setText(d)

    def _other_template(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Template theme", "", "Themes (*.muxthm *.zip)")
        if f:
            self.template.addItem(Path(f).stem, f)
            self.template.setCurrentIndex(self.template.count() - 1)

    def _accept(self) -> None:
        from PySide6.QtWidgets import QMessageBox
        if not self.name.text().strip() or not self.location.text().strip():
            QMessageBox.warning(self, "New project", "Please enter a name and a project folder.")
            return
        if not self.template.currentData():
            QMessageBox.warning(self, "New project", "The MustardOS-Grid template is not available. Choose a "
                                                     "template archive with 'Other template…'.")
            return
        self.accept()

    def values(self) -> dict:
        name = self.name.text().strip()
        folder = Path(self.location.text().strip()) / "".join(c if c.isalnum() or c in " ._-" else "_" for c in name)
        return {"name": name, "author": self.author.text().strip(), "version": self.version.text().strip(),
                "notes": self.notes.toPlainText(), "project_dir": folder, "template": Path(self.template.currentData()),
                "device": self.device.currentData(), "target_version": self.mos_version.currentText(),
                "resolutions": [r for r, c in self.res_checks.items() if c.isChecked()]}
