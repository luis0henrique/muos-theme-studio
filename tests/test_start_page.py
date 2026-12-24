"""The start screen: full window without a project, recent projects, and closing a project safely."""
import os
import time

import pytest
from conftest import make_theme
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QToolButton

from mustard_studio.core.project import ThemeProject
from mustard_studio.ui import style
from mustard_studio.ui.start_page import ago, describe


@pytest.fixture
def win(qtbot, monkeypatch):
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(style, "is_temporary", lambda p: "Temp" in p)     # tests run inside the temporary folder
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    w.resize(1440, 820)
    w.show()
    yield w
    w.tasks.wait_all(10000)


@pytest.fixture
def theme(tmp_path):
    return make_theme(tmp_path / "Dark Vintage", {"version.txt": "2606", "640x480/scheme/global.ini":
                                                  "[background]\nBACKGROUND=000000\n"})


def _open(qtbot, w, path):
    w._set_project(ThemeProject.open(path))
    qtbot.wait(120)


def _shown(w):
    return {d.objectName() for d in w._docks() if d.isVisible()}


def _bars(w):
    return [b for b in (w.main_toolbar, w.preview_bar, w.preview_bar2, w.statusBar()) if b.isVisible()]


@pytest.mark.parametrize("workspace", ["simple", "advanced"])
def test_panels_appear_with_a_project_and_leave_with_it(win, qtbot, theme, workspace):
    win.set_workspace(workspace)
    assert win.stack.currentWidget() is win.welcome and win.menuBar().isVisible()
    assert not _shown(win) and not _bars(win)
    assert not win.panels_menu.isEnabled() and not win.a_reset_layout.isEnabled() and win.createPopupMenu() is None
    _open(qtbot, win, theme)
    first = _shown(win)
    assert ("dock_scheme" in {d.objectName() for d in win._docks() if not d.isHidden()}) == (workspace == "advanced")
    assert first and len(_bars(win)) == (4 if workspace == "advanced" else 3)
    assert win.panels_menu.isEnabled()
    win.close_project()
    assert not _shown(win) and not _bars(win)


def test_a_changed_layout_survives_the_start_screen(win, qtbot, theme):
    _open(qtbot, win, theme)
    win.d_explorer.hide()
    win.resizeDocks([win.d_scheme], [430], Qt.Horizontal)
    qtbot.wait(30)
    width = win.d_inspector.width()
    win.close_project()
    win._save_workspace_state()                  # what closing the program does
    saved = win.prefs.s.value("window_state")
    _open(qtbot, win, theme)
    assert win.d_explorer.isHidden() and not win.d_assets.isHidden() and abs(win.d_inspector.width() - width) <= 2
    win.d_explorer.show()
    assert win.restoreState(saved) and win.d_explorer.isHidden()


def test_scheme_editor_is_empty_after_closing_a_project(win, qtbot, theme):
    """Its rows stayed behind; moving the mouse over one raised 'NoneType' object has no attribute 'schema'."""
    _open(qtbot, win, theme)
    panel = win.scheme.panel
    assert panel._rows
    ident = next(iter(panel._rows))
    win.close_project()
    assert not panel._rows and not win.scheme.sections.count()
    panel._show_hover(ident)                     # a hover that was already on its way
    assert panel._hover is None
    _open(qtbot, win, theme)
    assert panel._rows


def test_no_panel_fails_without_a_project(win, qtbot, theme):
    win.set_workspace("advanced")
    _open(qtbot, win, theme)
    win.close_project()
    for d in win._docks():
        d.show()
        d.raise_()
        w = d.widget()
        for x in range(10, max(11, w.width()), 60):
            for y in range(10, max(11, w.height()), 40):
                child = w.childAt(x, y)
                if child is not None:
                    QTest.mouseMove(child, child.mapFrom(w, QPoint(x, y)))
        qtbot.wait(60)


def test_recent_list_rules(win, tmp_path):
    p = win.prefs
    a, b = str(tmp_path / "A.muxthm"), str(tmp_path / "B")
    p.set("recent", [a, str(tmp_path / "Temp" / "x"), b, a + os.sep])
    assert p.recent() == [a, b] and p.recent_time(a) is None
    p.add_recent(b)
    p.add_recent(str(tmp_path / "Temp" / "y"))
    assert p.recent() == [b, a] and time.time() - p.recent_time(b) < 60
    p.remove_recent([b])
    assert p.recent() == [a] and p.recent_time(b) is None
    for i in range(15):
        p.add_recent(str(tmp_path / str(i)))
    assert len(p.recent()) == 12


def test_temporary_paths():
    import tempfile
    assert style.is_temporary(os.path.join(tempfile.gettempdir(), "claude", "x"))
    assert style.is_temporary(r"C:\Users\Luis\AppData\Local\Temp\claude\s\x.muxthm")
    assert not style.is_temporary(r"D:\Themes\Template\x") and not style.is_temporary(tempfile.gettempdir() + "x")


def test_rows(win, qtbot, theme, tmp_path, monkeypatch):
    opened, shown = [], []
    monkeypatch.setattr(win, "open_path", opened.append)
    monkeypatch.setattr(win, "show_in_folder", shown.append)
    gone = str(tmp_path / ("long folder name " * 12) / "HyruleOS.zip")
    other = str(tmp_path / "Other.muxthm")
    for p in (other, gone, str(theme)):
        win.prefs.add_recent(p)
    page = win.welcome
    page.refresh()
    qtbot.wait(20)
    row, missing, _o = page.rows
    assert (row.name, row.badges) == ("Dark Vintage", ["FOLDER"]) and not row.missing and row.time.text() == "Just now"
    assert (missing.name, missing.badges) == ("HyruleOS", ["ZIP", "MISSING"])
    body = page.scroll.widget()
    assert body.width() <= page.scroll.viewport().width()             # a long path never needs a scroll bar
    QTest.mouseClick(row, Qt.LeftButton)
    assert opened == [str(theme)]
    row._show_buttons = lambda: None
    row.buttons.show()
    reveal, remove = row.buttons.findChildren(QToolButton)
    reveal.click()
    assert shown == [str(theme)] and opened == [str(theme)]
    page.filter.setText("hyrule")
    assert [r.isVisible() for r in page.rows] == [False, True, False]
    page.filter.setText("nothing like it")
    assert page.empty.isVisible()
    page.filter.clear()
    menu = {a.text(): a for a in page.row_menu(missing).actions()}
    assert not menu["Open"].isEnabled() and menu["Remove Missing Items"].isEnabled()
    menu["Remove Missing Items"].trigger()
    assert win.prefs.recent() == [str(theme)]
    page.rows[0].removed.emit(str(theme))
    assert not page.rows and page.empty.isVisible() and not page.clear_button.isVisible()
    win.prefs.add_recent(str(theme))
    page.refresh()
    page.clear_button.click()
    assert not win.prefs.recent()


def test_opening_from_the_start_screen(win, qtbot, theme):
    win.open_path(str(theme))
    qtbot.waitUntil(lambda: win.ctl.project is not None, timeout=10000)
    assert not win.start_view and win.prefs.recent() == [str(theme)]
    win.close_project()
    assert [r.name for r in win.welcome.rows] == ["Dark Vintage"]


def test_names_and_times():
    assert describe(r"D:\Themes\MuxRemix-Vintage.muxthm") == ("MuxRemix-Vintage", "MUXTHM", "file")
    assert describe(r"D:\Themes\Muvbox.Dark")[:2] == ("Muvbox.Dark", "FOLDER")
    assert describe("/home/x/My.mtsproj")[:2] == ("My", "PROJECT")
    noon = time.mktime((2026, 6, 15, 12, 0, 0, 0, 0, -1))
    hour, day = 3600, 86400
    assert [ago(noon - s, noon) for s in (5, 60, 2 * hour, day, 3 * day, 15 * day, 70 * day, 800 * day)] == [
        "Just now", "1 minute ago", "2 hours ago", "Yesterday", "3 days ago", "2 weeks ago", "2 months ago",
        "2 years ago"]
    assert ago(None) == ""
