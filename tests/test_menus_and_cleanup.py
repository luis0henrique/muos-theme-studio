"""Menu icons and states, right-click as Back, Batch Rename, Catalogue Names safety and window size."""
import sys
from pathlib import Path

import pytest
from conftest import make_theme
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from mustard_studio.core.project import ThemeProject


@pytest.fixture
def win(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MTS_SYSTEMS_FILE", str(tmp_path / "settings" / "systems.json"))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    w.resize(1440, 700)
    w.show()
    yield w
    w.tasks.wait_all(10000)


def open_theme(qtbot, w, path) -> None:
    w._set_project(ThemeProject.open(path))
    qtbot.waitUntil(lambda: not w.tasks.tasks, timeout=30000)
    qtbot.waitUntil(lambda: bool(w.ctl.elements), timeout=10000)


def menu(w, title):
    return next(a.menu() for a in w.menuBar().actions() if a.text().replace("&", "") == title)


# ------------------------------------------------------------------ menus
def test_only_main_commands_show_an_icon_in_menus(win):
    from mustard_studio.ui.icons import ACTION_ICONS, MENU_ICONS
    assert MENU_ICONS <= set(ACTION_ICONS)
    for a in (win.a_undo, win.a_cut, win.a_delete, win.a_prefs, win.a_fit, win.a_mode, win.a_validate, win.a_glyphs):
        assert a.isIconVisibleInMenu() and not a.icon().isNull(), a.text()
    for a in (win.a_dup, win.a_rename, win.a_select_all, win.a_grid, win.a_sounds, win.a_simple, win.a_advanced,
              win.a_meta, win.a_alts, win.a_batch, win.a_leds):
        assert not a.isIconVisibleInMenu(), a.text()
    win._set_ui_theme("light")                                     # icons are set again: the rule stays
    assert not win.a_grid.isIconVisibleInMenu()
    assert all(d.toggleViewAction().icon().isNull() for d in win._docks())


def test_shortcuts_are_real_key_combinations(win):
    assert win.a_prefs.shortcut().toString() == "Ctrl+,"
    assert win.a_exit.shortcut().toString() == "Ctrl+Q"
    assert not [a.text() for a in win.all_actions if a.shortcut().toString() in ("Settings", "Exit")]


def test_a_saved_special_key_name_is_not_used_as_shortcut(qtbot, monkeypatch):
    from mustard_studio.ui import main_window
    from mustard_studio.ui.style import Preferences
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    Preferences().set("shortcuts", {"act_exit": "Exit", "act_validatetheme": "F8"})
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    assert w.a_exit.shortcut().toString() == "Ctrl+Q" and w.a_validate.shortcut().toString() == "F8"


def test_menus_grey_out_what_cannot_work_now(qtbot, win, grid_dir):
    open_theme(qtbot, win, grid_dir)
    edit = menu(win, "Edit")
    win.explorer.view.clearSelection()
    win.ctl.select(None)
    edit.aboutToShow.emit()
    assert not any(a.isEnabled() for a in (win.a_copy, win.a_paste, win.a_cut, win.a_dup, win.a_rename, win.a_delete))
    assert win.a_select_all.isEnabled()
    edit.aboutToHide.emit()
    assert win.a_copy.isEnabled() and win.a_rename.isEnabled()     # shortcuts work after a new selection
    win.ctl.select(next(e for e in win.ctl.elements if e.kind == "cell"))
    win.copy_properties()
    edit.aboutToShow.emit()
    assert win.a_copy.isEnabled() and win.a_paste.isEnabled()
    edit.aboutToHide.emit()
    view = menu(win, "View")
    view.aboutToShow.emit()
    assert not win.a_clear_guides.isEnabled() and not win.a_random.isEnabled()
    view.aboutToHide.emit()
    assert not win.a_random.isEnabled()                            # this theme has no random wallpapers


def test_keyboard_toggle_shows_its_state(qtbot, win, grid_dir):
    open_theme(qtbot, win, grid_dir)
    win.a_keyboard.trigger()
    assert win.a_keyboard.isChecked()
    win.ctl.nav.back()
    win.ctl.previewChanged.emit()
    assert not win.a_keyboard.isChecked()


# ------------------------------------------------------------------ preview
def test_right_click_goes_back_in_preview_only(qtbot, win, grid_dir):
    open_theme(qtbot, win, grid_dir)
    menus = []
    win.canvas.requestContext.disconnect(win._canvas_context)
    win.canvas.requestContext.connect(lambda *a: menus.append(a))
    win.ctl.set_mode("preview")
    win.ctl.nav.activate()
    assert len(win.ctl.nav.stack) == 2
    qtbot.mouseClick(win.canvas, Qt.RightButton, pos=win.canvas.rect().center())
    assert len(win.ctl.nav.stack) == 1 and not menus
    qtbot.mouseClick(win.canvas, Qt.RightButton, pos=win.canvas.rect().center())
    assert len(win.ctl.nav.stack) == 1                             # the main menu has no previous screen
    win.ctl.set_mode("edit")
    qtbot.mouseClick(win.canvas, Qt.RightButton, pos=win.canvas.rect().center())
    assert len(menus) == 1


# ------------------------------------------------------------------ dialogs
def test_batch_rename_counts_and_never_overwrites(qtbot):
    from mustard_studio.ui.dialogs.misc import BatchRenameDialog
    files = ["a/Icon1.png", "a/Icon2.png", "a/Other.png"]
    d = BatchRenameDialog(files, existing=files + ["a/Pic2.png"])
    qtbot.addWidget(d)
    assert not d.ok.isEnabled() and d.count.text() == "No file names match"
    d.find.setText("Icon")
    d.repl.setText("Pic")
    assert d.mapping() == {"a/Icon1.png": "a/Pic1.png"}
    assert d.count.text() == "1 file will be renamed · 1 skipped" and d.ok.isEnabled()
    d.find.setText("icon")
    assert not d.mapping()
    d.case.setChecked(False)
    assert d.mapping() == {"a/Icon1.png": "a/Pic1.png"}
    d.find.setText("1")
    d.repl.setText("2")
    assert not d.mapping() and not d.ok.isEnabled()                # Icon2.png is there already
    d.find.setText("Other")
    d.repl.setText("a/b")
    assert not d.mapping()                                         # not a file name
    both = BatchRenameDialog(["x1.png", "x2.png"])
    qtbot.addWidget(both)
    both.find.setText("x1")
    both.repl.setText("x3")
    assert both.mapping() == {"x1.png": "x3.png"}
    same = BatchRenameDialog(["-a.png", "a-.png"])
    qtbot.addWidget(same)
    same.find.setText("-")
    assert not same.mapping() and len(same.plan()[1]) == 2         # both would become a.png


def test_renaming_only_capitals_keeps_the_file_on_windows(tmp_path, monkeypatch):
    p = ThemeProject.open(make_theme(tmp_path / "t", {"name.txt": "T", "glyph/Icon.png": b"data"}))
    if sys.platform != "win32":                                    # look files up like Windows does
        def real(path):
            return next((q for q in path.parent.iterdir() if q.name.lower() == path.name.lower()), None) \
                if path.parent.is_dir() else None
        read, is_file = Path.read_bytes, Path.is_file
        monkeypatch.setattr(Path, "is_file", lambda self: bool(real(self)) and is_file(real(self)))
        monkeypatch.setattr(Path, "read_bytes", lambda self: read(real(self) or self))
        monkeypatch.setattr("mustard_studio.core.project.sys.platform", "win32")
    before = p.snapshot("glyph/icon.png")
    p.write_bytes("glyph/icon.png", p.read_bytes("glyph/Icon.png"))
    p.delete("glyph/Icon.png")
    assert [f for f in p.list_files() if f.startswith("glyph/")] == ["glyph/icon.png"]
    p.restore_state("glyph/icon.png", before)                      # undo
    p.restore_state("glyph/Icon.png", b"data")
    assert [f for f in p.list_files() if f.startswith("glyph/")] == ["glyph/Icon.png"] and not p.overlay


def test_catalogue_names_are_not_ticked_when_unsure(qtbot, win, tmp_path):
    from mustard_studio.ui.dialogs.catalogue_names import CatalogueNamesDialog, plan_renames
    names = ("Nintendo - Game Boy", "Ports", "CPS1", "CPS2", "Nintendo Wii")
    open_theme(qtbot, win, make_theme(tmp_path / "c", {"name.txt": "C", **{
        f"catalogue/Folder/grid/{n}.png": n.encode() for n in names}}))
    d = CatalogueNamesDialog(win)
    qtbot.addWidget(d)
    rows = {d.tree.topLevelItem(i).text(0): d.tree.topLevelItem(i) for i in range(d.tree.topLevelItemCount())}
    assert set(rows) == set(names)
    assert d._checked() == {"Nintendo - Game Boy": "Nintendo Game Boy"}
    assert d.rename_btn.text() == "Rename Checked (1)"
    assert "Folder name" in rows["Ports"].text(1) and "Not recognised" in rows["Nintendo Wii"].text(1)
    assert d.tree.itemWidget(rows["Nintendo Wii"], 2).lineEdit().placeholderText() == "Choose system…"
    rows["CPS1"].setCheckState(0, Qt.Checked)
    assert d.rename_btn.text() == "Rename Checked (2)"
    rows["CPS2"].setCheckState(0, Qt.Checked)
    assert "CPS1, CPS2" in d.clash.text() and d.rename_btn.text() == "Rename Checked (1)"
    changes, problems = plan_renames(win.ctl.project, d._checked())
    assert problems and "catalogue/Folder/grid/Arcade.png" not in changes
    assert changes["catalogue/Folder/grid/Nintendo Game Boy.png"] == b"Nintendo - Game Boy"
    d.tree.itemWidget(rows["CPS2"], 2).setCurrentText("Capcom Two")
    assert not d.clash.text() and d.rename_btn.text() == "Rename Checked (3)"


def test_alternatives_show_state_badges(qtbot, win, tmp_path):
    from mustard_studio.ui.dialogs.misc import AlternativesDialog
    from mustard_studio.ui.widgets import BadgeDelegate
    open_theme(qtbot, win, make_theme(tmp_path / "a", {"name.txt": "A", "active.txt": "Dark",
                                                       "alternate/Dark.ini": "[grid]\n",
                                                       "alternate/Light.ini": "[grid]\n"}))
    win.ctl.set_alternative("Light")
    d = AlternativesDialog(win.ctl, win)
    qtbot.addWidget(d)
    rows = {d.list.item(i).text(): [t for t, _c in d.list.item(i).data(BadgeDelegate.ROLE)]
            for i in range(d.list.count())}
    assert rows == {"Dark": ["Default"], "Light": ["Previewing"]}
    d.show()
    assert not d.grab().isNull()


def test_compare_resolutions_opens(qtbot, win, grid_dir):
    from mustard_studio.ui.dialogs.compare import ResolutionCompareDialog
    open_theme(qtbot, win, grid_dir)
    d = ResolutionCompareDialog(win.ctl, win)                      # an error in a slot fails the test
    qtbot.addWidget(d)
    assert not d.lview.pixmap().isNull() and not d.rview.pixmap().isNull()


# ------------------------------------------------------------------ window
def test_switching_workspaces_does_not_stretch_the_window(qtbot, win, grid_dir):
    open_theme(qtbot, win, grid_dir)
    for ws in ("simple", "advanced", "simple", "advanced"):
        win.set_workspace(ws)
        qtbot.wait(30)
        assert win.height() == 700, ws
