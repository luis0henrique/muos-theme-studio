"""Advanced raw INI/text editor with highlighting, line numbers, search/replace
and live validation. Edits are applied to the shared project (undoable)."""
from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QPainter, QSyntaxHighlighter, QTextCharFormat,
                           QTextCursor, QTextDocument, QTextFormat)
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QSplitter, QTabWidget, QTextEdit, QVBoxLayout,
                               QWidget, QComboBox)

from ..core.ini_document import IniDocument
from ..core.scheme_schema import LEGACY_KEYS, load_schema, parse_device_value
from . import theme_colours as tc
from .controller import ProjectController


class IniHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.schema = load_schema()
        self.f_section = QTextCharFormat()
        self.f_section.setForeground(QColor("#e5c07b"))
        self.f_section.setFontWeight(QFont.Bold)
        self.f_key = QTextCharFormat()
        self.f_key.setForeground(QColor("#61afef"))
        self.f_unknown = QTextCharFormat()
        self.f_unknown.setForeground(QColor("#c678dd"))
        self.f_unknown.setFontItalic(True)
        self.f_value = QTextCharFormat()
        self.f_value.setForeground(QColor("#98c379"))
        self.f_comment = QTextCharFormat()
        self.f_comment.setForeground(QColor("#7f848e"))
        self.f_bad = QTextCharFormat()
        self.f_bad.setUnderlineStyle(QTextCharFormat.WaveUnderline)
        self.f_bad.setUnderlineColor(QColor("#ff5555"))
        self.section = ""

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        # find the section this block belongs to
        block = self.currentBlock().previous()
        section = ""
        while block.isValid():
            t = block.text()
            if t.startswith("["):
                section = t[1:-1] if t.endswith("]") else t[1:]
                break
            block = block.previous()
        if text.startswith("["):
            self.setFormat(0, len(text), self.f_section)
            return
        if text.lstrip().startswith((";", "#")):
            self.setFormat(0, len(text), self.f_comment)
            return
        if "=" in text:
            k, v = text.split("=", 1)
            key = k.strip(" ")
            field = self.schema.get(section, key)
            fmt = self.f_key if field or (section, key) in LEGACY_KEYS else self.f_unknown
            self.setFormat(0, len(k), fmt)
            self.setFormat(len(k) + 1, len(v), self.f_value)
            if field:
                val, problem = parse_device_value(field, v)
                if val is None and problem:
                    self.setFormat(len(k) + 1, len(v), self.f_bad)
            if not key.isascii():
                self.setFormat(0, len(k), self.f_bad)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):  # noqa: N802
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event):  # noqa: N802
        self.editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSize(10)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.area = LineNumberArea(self)
        self.blockCountChanged.connect(lambda _n: self.setViewportMargins(self.line_number_width(), 0, 0, 0))
        self.updateRequest.connect(self._update_area)
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)
        self.error_lines: dict[int, str] = {}

    def line_number_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_area(self, rect, dy):
        if dy:
            self.area.scroll(0, dy)
        else:
            self.area.update(0, rect.y(), self.area.width(), rect.height())

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_width(), cr.height()))

    def paint_line_numbers(self, event):
        p = QPainter(self.area)
        p.fillRect(event.rect(), QColor(40, 42, 48))
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                ln = num + 1
                p.setPen(QColor("#ff6b6b") if ln in self.error_lines else QColor(120, 125, 135))
                p.drawText(0, top, self.area.width() - 4, self.fontMetrics().height(), Qt.AlignRight, str(ln))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            num += 1

    def mark_errors(self, lines: dict[int, str]) -> None:
        self.error_lines = lines
        sels = []
        for ln in lines:
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor(110, 30, 30, 90))
            sel.format.setProperty(QTextFormat.FullWidthSelection, True)
            block = self.document().findBlockByNumber(ln - 1)
            sel.cursor = QTextCursor(block)
            sels.append(sel)
        self.setExtraSelections(sels)
        self.area.update()

    def goto_line(self, ln: int) -> None:
        block = self.document().findBlockByNumber(max(0, ln - 1))
        c = QTextCursor(block)
        self.setTextCursor(c)
        self.centerCursor()
        self.setFocus()


class FileTab(QWidget):
    def __init__(self, ctl: ProjectController, rel: str, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.rel = rel
        self.is_ini = rel.lower().endswith(".ini")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Vertical)
        self.editor = CodeEditor()
        if self.is_ini:
            self.hl = IniHighlighter(self.editor.document())
        self.issues = QListWidget()
        self.issues.setMaximumHeight(140)
        self.issues.itemActivated.connect(lambda it: self.editor.goto_line(it.data(Qt.UserRole)))
        split.addWidget(self.editor)
        split.addWidget(self.issues)
        split.setStretchFactor(0, 1)
        lay.addWidget(split)
        self._applying = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self.apply)
        self.load()
        self.editor.textChanged.connect(self._changed)

    def load(self) -> None:
        text = ""
        if self.ctl.project and self.ctl.project.exists(self.rel):
            text = self.ctl.project.read_bytes(self.rel).decode("utf-8", errors="replace")
        if text != self.editor.toPlainText():
            self._applying = True
            cur = self.editor.textCursor().position()
            sb = self.editor.verticalScrollBar().value()
            self.editor.setPlainText(text)
            c = self.editor.textCursor()
            c.setPosition(min(cur, len(text)))
            self.editor.setTextCursor(c)
            self.editor.verticalScrollBar().setValue(sb)
            self._applying = False
        self.validate()

    def _changed(self) -> None:
        if not self._applying:
            self._timer.start()
            self.validate()

    def discard_pending(self) -> None:
        """Forget a not-yet-applied live edit (e.g. the user pressed Undo meanwhile)."""
        self._timer.stop()

    def apply(self) -> None:
        self._timer.stop()               # an explicit apply supersedes the pending live-sync
        if self.ctl.project is None:
            return
        text = self.editor.toPlainText()
        cur = self.ctl.project.read_bytes(self.rel).decode("utf-8", errors="replace") \
            if self.ctl.project.exists(self.rel) else None
        if cur is not None and IniDocument.parse(cur).to_text() == text if self.is_ini else cur == text:
            return
        self._applying = True
        try:
            if self.is_ini:
                # keep the file's original newline style
                doc = IniDocument.parse(text)
                if cur is not None:
                    doc.newline = IniDocument.parse(cur).newline
                    doc.trailing_newline = text.endswith("\n") or IniDocument.parse(cur).trailing_newline
                self.ctl.set_ini_text(self.rel, doc.to_text())
            else:
                self.ctl.write_file(self.rel, text.encode("utf-8"), f"Edit {self.rel}")
        finally:
            self._applying = False

    def validate(self) -> None:
        self.issues.clear()
        if self.rel.lower().endswith(".json"):
            self._validate_json()
            return
        if not self.is_ini:
            return
        doc = IniDocument.parse(self.editor.toPlainText())
        schema = load_schema()
        errors: dict[int, str] = {}
        for iss in doc.issues():
            self._issue(iss.lineno, iss.severity, iss.message)
            if iss.severity == "error":
                errors[iss.lineno] = iss.message
        for line in doc.lines:
            if line.kind != "kv":
                continue
            f = schema.get(line.section, line.key)
            if f is None:
                if (line.section, line.key) in LEGACY_KEYS:
                    self._issue(line.lineno, "info", f"[{line.section}] {line.key}: "
                                + LEGACY_KEYS[(line.section, line.key)])
                elif line.section:
                    self._issue(line.lineno, "warning",
                                f"Unknown key [{line.section}] {line.key} (not read by the current frontend)")
                continue
            val, problem = parse_device_value(f, line.value)
            if problem:
                sev = "error" if val is None else "warning"
                self._issue(line.lineno, sev, f"{line.key}: {problem}"
                            + (" - the device will ignore this value" if val is None else ""))
                if val is None:
                    errors[line.lineno] = problem
        self.editor.mark_errors(errors)
        if self.issues.count() == 0:
            it = QListWidgetItem("✔ No problems found")
            it.setForeground(tc.colour("success"))
            self.issues.addItem(it)

    def _issue(self, ln: int, sev: str, msg: str) -> None:
        icon = {"error": "✖", "warning": "⚠", "info": "ℹ"}[sev]
        it = QListWidgetItem(f"{icon} Line {ln}: {msg}")
        it.setData(Qt.UserRole, ln)
        it.setForeground(tc.colour({"error": "error", "warning": "warning", "info": "info"}[sev]))
        self.issues.addItem(it)

    def _validate_json(self) -> None:
        from ..core.json_document import JsonDocument
        try:
            JsonDocument(self.editor.toPlainText())
        except ValueError as exc:
            text = str(exc)
            ln = int(text.split()[1].rstrip(":")) if text.startswith("line ") else 1
            self._issue(ln, "error", f"{text.split(': ', 1)[-1]} - MustardOS ignores this whole file until it is fixed")
            self.editor.mark_errors({ln: text})
            return
        self.editor.mark_errors({})
        it = QListWidgetItem("✔ Valid JSON")
        it.setForeground(tc.colour("success"))
        self.issues.addItem(it)

    def goto_key(self, section: str, key: str, module: str | None = None) -> None:
        if self.rel.lower().endswith(".json"):
            from ..core.json_document import JsonDocument
            try:
                doc = JsonDocument(self.editor.toPlainText())
            except ValueError:
                return
            path = doc.scheme_path(section, key, module)
            node = doc.node(path[:-1]) if path else None
            member = node.get(path[-1]) if node is not None else None
            if member is not None:
                self.editor.goto_line(doc.text.count("\n", 0, member.key_start) + 1)
            return
        doc = IniDocument.parse(self.editor.toPlainText())
        for line in doc.lines:
            if line.kind == "kv" and line.section == section and line.key == key:
                self.editor.goto_line(line.lineno)
                return


class RawEditor(QWidget):
    def __init__(self, ctl: ProjectController, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        self.files = QComboBox()
        self.files.setMinimumWidth(240)
        self.files.activated.connect(lambda _i: self.open_file(self.files.currentText()))
        bar.addWidget(QLabel("Open:"))
        bar.addWidget(self.files, 1)
        self.section_jump = QComboBox()
        self.section_jump.setToolTip("Jump to section")
        self.section_jump.activated.connect(self._jump_section)
        bar.addWidget(self.section_jump)
        lay.addLayout(bar)
        find = QHBoxLayout()
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with")
        self.case = QCheckBox("Aa")
        self.case.setToolTip("Match case")
        from .icons import icon
        b_next = QPushButton(icon("search"), "Find next")
        b_rep = QPushButton(icon("replace"), "Replace")
        b_all = QPushButton("Replace all")
        b_next.clicked.connect(self.find_next)
        self.find_edit.returnPressed.connect(self.find_next)
        b_rep.clicked.connect(self.replace_one)
        b_all.clicked.connect(self.replace_all)
        for w in (self.find_edit, self.case, b_next, self.replace_edit, b_rep, b_all):
            find.addWidget(w)
        lay.addLayout(find)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._update_sections())
        lay.addWidget(self.tabs, 1)
        ctl.projectChanged.connect(self._project_changed)
        ctl.contentChanged.connect(self._content_changed)
        # Undo/redo must win over typing that has not been synced yet; otherwise the pending
        # live-sync timer could re-apply the old text right after the undo.
        ctl.undo.indexChanged.connect(self._undo_moved)

    def _project_changed(self) -> None:
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.deleteLater()
        self._refresh_file_list()

    def _refresh_file_list(self) -> None:
        self.files.clear()
        if self.ctl.project:
            for f in self.ctl.project.list_files():
                if f.lower().endswith((".ini", ".txt", ".json", ".sh", ".html")):
                    self.files.addItem(f)

    def _content_changed(self, ev) -> None:
        if ev.kind in ("structure", "reload"):
            self._refresh_file_list()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if not tab._applying and (not ev.paths or tab.rel in ev.paths):
                tab.load()
        self._update_sections()

    def open_file(self, rel: str, section: str | None = None, key: str | None = None) -> None:
        from ..core.json_document import split_target
        rel, module = split_target(rel or "")
        if not rel or not self.ctl.project:
            return
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).rel == rel:
                self.tabs.setCurrentIndex(i)
                break
        else:
            tab = FileTab(self.ctl, rel)
            self.tabs.addTab(tab, rel.split("/")[-1])
            self.tabs.setTabToolTip(self.tabs.count() - 1, rel)
            self.tabs.setCurrentWidget(tab)
        if section is not None and key is not None:
            self.tabs.currentWidget().goto_key(section, key, module)
        self._update_sections()

    def _undo_moved(self, _index: int) -> None:
        if not self.ctl.undo.canRedo():
            return                       # a new edit was pushed: keep the user's pending typing
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if not tab._applying:
                tab.discard_pending()

    def _close_tab(self, i: int) -> None:
        tab = self.tabs.widget(i)
        tab._timer.stop()
        tab.apply()
        self.tabs.removeTab(i)
        tab.deleteLater()

    def _update_sections(self) -> None:
        self.section_jump.clear()
        tab = self.tabs.currentWidget()
        if not tab:
            return
        for i, line in enumerate(tab.editor.toPlainText().split("\n"), 1):
            if line.startswith("["):
                self.section_jump.addItem(line, i)

    def _jump_section(self, _i) -> None:
        tab = self.tabs.currentWidget()
        if tab:
            tab.editor.goto_line(self.section_jump.currentData())

    def _flags(self):
        return QTextDocument.FindCaseSensitively if self.case.isChecked() else QTextDocument.FindFlag(0)

    def find_next(self) -> bool:
        tab = self.tabs.currentWidget()
        if not tab or not self.find_edit.text():
            return False
        if not tab.editor.find(self.find_edit.text(), self._flags()):
            c = tab.editor.textCursor()
            c.movePosition(QTextCursor.Start)
            tab.editor.setTextCursor(c)
            return tab.editor.find(self.find_edit.text(), self._flags())
        return True

    def replace_one(self) -> None:
        tab = self.tabs.currentWidget()
        if not tab:
            return
        c = tab.editor.textCursor()
        if c.hasSelection() and (c.selectedText() == self.find_edit.text() or
                                 (not self.case.isChecked() and c.selectedText().lower() == self.find_edit.text().lower())):
            c.insertText(self.replace_edit.text())
        self.find_next()

    def replace_all(self) -> None:
        tab = self.tabs.currentWidget()
        if not tab or not self.find_edit.text():
            return
        flags = 0 if self.case.isChecked() else re.IGNORECASE
        text = re.sub(re.escape(self.find_edit.text()), lambda _m: self.replace_edit.text(),
                      tab.editor.toPlainText(), flags=flags)
        c = tab.editor.textCursor()
        c.select(QTextCursor.Document)
        c.insertText(text)
