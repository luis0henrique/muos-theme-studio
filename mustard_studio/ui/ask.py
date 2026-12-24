"""Small questions whose main button says what it does ("Rename", "Delete") instead of "OK" or "Yes".

Call these through the module (``ask.confirm(...)``): the tests replace them there.
"""
from __future__ import annotations

from PySide6.QtWidgets import QDialogButtonBox, QInputDialog, QMessageBox


def confirm(parent, title: str, text: str, action: str, cancel: str = "Cancel") -> bool:
    """True when the user picks the action. Esc and closing the window count as cancel."""
    box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    yes = box.addButton(action, QMessageBox.AcceptRole)
    no = box.addButton(cancel, QMessageBox.RejectRole)
    box.setDefaultButton(yes)
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() is yes


def _run(dlg: QInputDialog, title: str, label: str, action: str) -> tuple[str, bool]:
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setOkButtonText(action)
    ok = bool(dlg.exec())
    return (dlg.textValue() if ok else ""), ok


def text(parent, title: str, label: str, action: str, value: str = "") -> tuple[str, bool]:
    """Like QInputDialog.getText."""
    dlg = QInputDialog(parent)
    dlg.setTextValue(value)
    return _run(dlg, title, label, action)


def item(parent, title: str, label: str, items: list[str], action: str) -> tuple[str, bool]:
    """Like QInputDialog.getItem, for a fixed list."""
    dlg = QInputDialog(parent)
    dlg.setComboBoxItems(items)
    dlg.setComboBoxEditable(False)
    return _run(dlg, title, label, action)


def action_buttons(action: str) -> QDialogButtonBox:
    """[action] [Cancel] for a dialog. The main button is still ``button(QDialogButtonBox.Ok)``."""
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(action)
    return bb
