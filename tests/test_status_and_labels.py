"""Status bar readout, the single Write to list, and buttons named after their action."""
import re
from pathlib import Path

import pytest
from conftest import make_theme
from PySide6.QtCore import QPointF, QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QInputDialog, QLabel, QMessageBox

from mustard_studio.core.project import ThemeProject
from mustard_studio.ui import ask

CONFIRM = ask.confirm            # the real one; conftest replaces it during tests
UI = Path(__file__).resolve().parents[1] / "mustard_studio" / "ui"


@pytest.fixture
def win(qtbot, monkeypatch, tmp_path, grid_dir):
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    w.resize(1440, 830)
    w.show()
    w._set_project(ThemeProject.open(grid_dir))
    qtbot.waitUntil(lambda: bool(w.ctl.elements) and not w.tasks.tasks, timeout=30000)
    yield w
    w.tasks.wait_all(10000)


def pick(w, data) -> None:
    c = w.target_combo
    i = next(i for i in range(c.count()) if c.itemData(i) == data)
    c.setCurrentIndex(i)
    c.activated.emit(i)


def test_selection_readout_shows_name_position_and_size(win):
    assert not win.s_sel.isVisible()
    el = next(e for e in win.ctl.elements if e.rect.width() > 0)
    win.ctl.select(el)
    assert win.s_sel.isVisible() and win.s_sel.name.toolTip() == el.name
    r = el.rect
    assert [v.text() for v in win.s_sel.figures.values] == [f"{n:.0f}" for n in (r.x(), r.y(), r.width(), r.height())]
    win.ctl.select(None)
    assert not win.s_sel.isVisible()


def test_nothing_moves_when_the_numbers_change(win, qtbot):
    win.ctl.select(next(e for e in win.ctl.elements if e.rect.width() > 0))
    win._cursor_moved(QPointF(1, 1))
    QApplication.processEvents()
    qtbot.waitUntil(lambda: bool(win.s_valid.text()), timeout=10000)      # its first counts take room
    qtbot.wait(100)
    before = win.s_sel.x(), win.s_mod.x()
    win._cursor_moved(QPointF(1279, 719))
    QApplication.processEvents()
    assert (win.s_sel.x(), win.s_mod.x()) == before
    win._cursor_moved(None)
    QApplication.processEvents()
    assert not win.s_pos.isVisible() and (win.s_sel.x(), win.s_mod.x()) == before


def test_status_bar_leaves_out_zoom_and_resolution_and_keeps_a_margin(win):
    sb = win.statusBar()
    sb.setSizeGripEnabled(False)                                  # as in a maximised window
    QApplication.processEvents()
    texts = " ".join(x.text() for x in sb.findChildren(QLabel) if x.isVisible())
    assert "Zoom" not in texts and "720" not in texts and "Saved" in texts
    assert sb.width() - win.s_mod.geometry().right() >= 10
    win.ctl.set_project(None)
    assert not win.s_mod.isVisible() and not win.s_sel.isVisible()


def test_resolution_details_stay_in_the_resolution_list(win):
    assert "folder present" in win.res_combo.toolTip()
    win.ctl.set_resolution("1920x1080")
    assert "scaled from" in win.res_combo.currentText() and "Scale ×" in win.res_combo.toolTip()


def test_default_alternative_is_named_in_the_list(win, qtbot):
    assert win.alt_combo.itemText(0) == f"Default ({win.ctl.resolver.active_alternative()})"
    win.ctl.write_file("active.txt", b"Black", "Edit active.txt")
    qtbot.waitUntil(lambda: win.alt_combo.itemText(0) == "Default (Black)", timeout=5000)


def test_write_to_is_only_in_the_toolbar_and_covers_every_editor(win):
    assert not hasattr(win.scheme, "target")
    assert [x for x in win.findChildren(QLabel) if x.text().strip() == "Write to"]
    assert len([x for x in win.findChildren(QLabel) if x.text().strip() == "Write to"]) == 1
    rel = "global.ini" if win.ctl.project.exists("global.ini") else next(
        f for f in win.ctl.project.list_files() if f.endswith("default.ini"))
    pick(win, ("file", rel))
    assert win.ctl.target_for("grid", "CELL_WIDTH") == rel
    assert win.scheme.panel._target("grid", "CELL_WIDTH") == rel
    assert win.inspector.props._target("grid", "CELL_WIDTH") == rel
    pick(win, ("policy", "global"))
    assert win.ctl.policy.file == "" and win.ctl.policy.target == "global"


def test_a_chosen_file_is_dropped_when_it_cannot_apply(win, tmp_path, qtbot):
    rel = next(f for f in win.ctl.project.list_files() if f.endswith("default.ini"))
    pick(win, ("file", rel))
    win.ctl.delete_files([rel], "Delete")
    qtbot.waitUntil(lambda: win.ctl.policy.file == "", timeout=5000)
    assert win.target_combo.currentData() == ("policy", "source")
    rel = next(f for f in win.ctl.project.list_files() if f.endswith(".ini") and "scheme/" in f)
    pick(win, ("file", rel))
    win.set_workspace("simple")                                   # Write to is not shown there
    assert win.ctl.policy.file == "" and win.target_combo.currentData() == ("policy", "source")
    win.set_workspace("advanced")
    pick(win, ("file", rel))
    win._set_project(ThemeProject.open(make_theme(tmp_path / "other", {"720x720/scheme/default.ini": "[grid]\n"})))
    assert win.ctl.policy.file == ""


def test_asset_library_has_one_name_and_keeps_its_shortcut_id(win):
    assert win.a_assetmgr.text().replace("&", "") == win.d_assets.windowTitle() == "Asset Library"
    assert win.a_assetmgr.objectName() == "act_assetmanager" and not win.a_assetmgr.icon().isNull()


def test_no_dialog_has_a_plain_ok_or_yes_button():
    """New dialogs use ask.*, or set their own text on the Ok button."""
    for f in UI.rglob("*.py"):
        if f.name == "ask.py":
            continue
        s = f.read_text(encoding="utf-8")
        assert "QInputDialog.get" not in s, f.name
        for m in re.finditer(r"QMessageBox\.question\((.*?)\n\n|QMessageBox\.Yes", s, re.S):
            assert "QMessageBox.Save" in m.group(0), f.name       # Save / Discard / Cancel name their action
        boxes = len(re.findall(r"= QDialogButtonBox\(QDialogButtonBox\.Ok", s))
        named = len(re.findall(r"(?:\.button\(QDialogButtonBox\.Ok\)|self\.ok)\.setText\(", s))
        assert named >= boxes, f.name


def test_confirm_names_its_buttons_and_esc_cancels(qtbot):
    seen = []

    def click(n):
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        seen.append([b.text() for b in box.buttons()])
        box.buttons()[n].click() if n is not None else box.reject()
    for n in (0, 1, None):
        QTimer.singleShot(50, lambda n=n: click(n))
        seen.append(CONFIRM(None, "Delete", "Delete 1 file(s)?", "Delete"))
    assert sorted(seen[0]) == ["Cancel", "Delete"]
    assert seen[1::2].count(True) == 1 and seen[5] is False


def test_text_and_list_questions(qtbot):
    def accept():
        dlg = QApplication.activeModalWidget()
        assert isinstance(dlg, QInputDialog)
        labels.append(dlg.okButtonText())
        dlg.accept()
    labels = []
    QTimer.singleShot(50, accept)
    assert ask.text(None, "Rename", "New name:", "Rename", "old") == ("old", True)
    QTimer.singleShot(50, accept)
    assert ask.item(None, "Play", "Sound:", ["a", "b"], "Play") == ("a", True)
    QTimer.singleShot(50, lambda: QApplication.activeModalWidget().reject())
    assert ask.text(None, "Rename", "New name:", "Rename", "old") == ("", False)
    assert labels == ["Rename", "Play"]
    assert ask.action_buttons("Export").button(QDialogButtonBox.Ok).text() == "Export"
