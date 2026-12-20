"""Validation results panel with navigation and safe automatic fixes."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.validation import Issue, ValidationReport, apply_fix, validate
from . import theme_colours as tc
from .controller import ProjectController

COLOURS = {"error": "error", "warning": "warning", "info": "info"}     # theme colour tokens
ICONS = {"error": "✖", "warning": "⚠", "info": "ℹ"}


class ValidationPanel(QWidget):
    openFile = Signal(str, str, str, int)
    generatePreview = Signal(str)
    countsChanged = Signal(int, int)

    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        from .icons import icon
        self.run_btn = QPushButton(icon("circle-check"), "Validate theme")
        self.run_btn.clicked.connect(self.run)
        self.fix_btn = QPushButton(icon("tool"), "Apply fix…")
        self.fix_btn.clicked.connect(self._fix_selected)
        self.fix_btn.setEnabled(False)
        self.show_info = QCheckBox("Show notices")
        self.show_info.setChecked(True)
        self.show_info.toggled.connect(lambda _c: self._populate())
        self.summary = QLabel("")
        bar.addWidget(self.run_btn)
        bar.addWidget(self.fix_btn)
        self.export_btn = QPushButton(icon("file-export"), "Export…")
        self.export_btn.setToolTip("Save the results as a text, CSV (spreadsheet) or Markdown file")
        self.export_btn.clicked.connect(self.export)
        self.export_btn.setEnabled(False)
        bar.addWidget(self.export_btn)
        bar.addWidget(self.show_info)
        bar.addWidget(self.summary, 1)
        lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "Category", "Message", "File", "Line"])
        from .widgets import free_columns
        free_columns(self.tree, "validation", {0: 30, 1: 90, 2: 640, 3: 240})
        self.tree.setRootIsDecorated(False)
        self.tree.itemDoubleClicked.connect(self._open)
        self.tree.currentItemChanged.connect(self._sel)
        lay.addWidget(self.tree)
        self.report = ValidationReport()

    def run(self) -> ValidationReport:
        if not self.ctl.project:
            return ValidationReport()
        return self.set_report(validate(self.ctl.project))

    def set_report(self, report: ValidationReport) -> ValidationReport:
        """Show a report computed elsewhere (e.g. by a background task)."""
        self.report = report
        self._populate()
        self.countsChanged.emit(len(self.report.errors), len(self.report.warnings))
        return self.report

    def _populate(self) -> None:
        self.tree.clear()
        order = {"error": 0, "warning": 1, "info": 2}
        for iss in sorted(self.report.issues, key=lambda i: (order[i.severity], i.path, i.line)):
            if iss.severity == "info" and not self.show_info.isChecked():
                continue
            it = QTreeWidgetItem([ICONS[iss.severity], iss.category, iss.message + (f"  [fix available]"
                                                                                    if iss.fix else ""),
                                  iss.path, str(iss.line or "")])
            for c in range(5):
                it.setForeground(c, tc.colour(COLOURS[iss.severity]))
            it.setToolTip(2, iss.message)
            it.setData(0, Qt.UserRole, iss)
            self.tree.addTopLevelItem(it)
        self.summary.setText(self.report.summary())
        self.export_btn.setEnabled(bool(self.report.issues))

    def export(self, path: str = "") -> str:
        """Write the results to a file (asks for one when path is empty); returns the path written."""
        from PySide6.QtWidgets import QFileDialog
        from pathlib import Path
        from ..core.validation import export_report
        name = ""
        if self.ctl.project is not None:
            name = getattr(getattr(self.ctl.project, "info", None), "name", "") or ""
        if not path:
            start = f"{name or 'theme'} validation.txt"
            path, _f = QFileDialog.getSaveFileName(self, "Export Validation Results", start,
                                                   "Text (*.txt);;CSV spreadsheet (*.csv);;Markdown (*.md)")
            if not path:
                return ""
        suffix = Path(path).suffix.lower().lstrip(".")
        fmt = suffix if suffix in ("csv", "md") else "txt"
        text = export_report(self.report, fmt, name, include_info=self.show_info.isChecked())
        Path(path).write_text(text, encoding="utf-8-sig" if fmt == "csv" else "utf-8")
        return path

    def _sel(self, cur, _prev) -> None:
        iss = cur.data(0, Qt.UserRole) if cur else None
        self.fix_btn.setEnabled(bool(iss and iss.fix))

    def _open(self, item) -> None:
        iss: Issue = item.data(0, Qt.UserRole)
        if iss.path and self.ctl.project and self.ctl.project.exists(iss.path):
            self.openFile.emit(iss.path, iss.section, iss.key, iss.line)

    def _fix_selected(self) -> None:
        cur = self.tree.currentItem()
        if not cur:
            return
        iss: Issue = cur.data(0, Qt.UserRole)
        if iss.fix.startswith("preview:"):
            self.generatePreview.emit(iss.fix.split(":", 1)[1])
            return
        changes = apply_fix(self.ctl.project, iss)
        if not changes:
            return
        desc = "\n".join(f"• {'delete' if v is None else 'write'} {k}" for k, v in list(changes.items())[:15])
        if QMessageBox.question(self, "Apply fix", f"{iss.fix_label}\n\nThe following changes will be made "
                                                   f"(undoable):\n{desc}") != QMessageBox.Yes:
            return
        self.ctl.apply_files(changes, iss.fix_label or "Validation fix")
        self.run()
