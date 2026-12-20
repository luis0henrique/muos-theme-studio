"""Acceptance scenarios A-F driven through the real editor objects (headless)."""
import zipfile

from PySide6.QtCore import QPointF, QRectF, Qt
from conftest import TEMPLATE, make_theme

from mustard_studio.core.project import ThemeProject
import pytest


@pytest.fixture(autouse=True)
def _no_modal_dialogs(monkeypatch, tmp_path):
    """Modal boxes would block a headless run: answer them automatically."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "settings"))
    QSettings.setDefaultFormat(QSettings.IniFormat)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Discard
                                                              if len(a) > 3 else QMessageBox.Yes))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)


def _window(qtbot):
    from mustard_studio.ui.main_window import MainWindow
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1400, 900)
    w.show()
    return w


def _idle(qtbot, w, timeout=30000):
    """Wait until every background task has finished and its result was applied."""
    qtbot.waitUntil(lambda: not w.tasks.tasks, timeout=timeout)
    qtbot.wait(20)


def _open(qtbot, w, path):
    w.open_path(str(path))
    _idle(qtbot, w)


def _render(qtbot, w):
    w.canvas._rerender()
    qtbot.wait(10)


def test_scenario_a_edit_existing_theme(qtbot, tmp_path):
    src = tmp_path / "Grid.muxthm"
    src.write_bytes(TEMPLATE.read_bytes())
    w = _window(qtbot)
    _open(qtbot, w, src)
    _render(qtbot, w)
    assert w.ctl.elements and w.explorer.model.rowCount() == 1
    grid = next(e for e in w.ctl.elements if e.id == "grid")
    w.ctl.select(grid)
    old_y = grid.rect.top()
    assert w.canvas.apply_geometry(grid, grid.rect, grid.rect.translated(0, 25))
    _render(qtbot, w)
    eff = w.ctl.resolver.effective("muxlaunch")[("grid", "LOCATION_Y")]
    assert eff.value == old_y + 25 and eff.layer.path == "720x720/scheme/muxlaunch.ini"
    assert next(e for e in w.ctl.elements if e.id == "grid").rect.top() == old_y + 25
    from mustard_studio.core.export import export_theme
    res = export_theme(w.ctl.project, tmp_path / "edited.muxthm")
    assert res.verified
    q = ThemeProject.open(res.path)
    assert q.get_ini("720x720/scheme/muxlaunch.ini").get("grid", "LOCATION_Y") == str(int(old_y + 25))
    w.ctl.undo.clear()
    w.ctl.project.overlay.clear()
    w.ctl.project._ini_dirty.clear()


def test_scenario_b_new_theme(qtbot, tmp_path):
    w = _window(qtbot)
    proj = ThemeProject.create_from_template(TEMPLATE, tmp_path / "New", "New Theme", "me", "1.0")
    w._set_project(proj)
    _render(qtbot, w)
    # colours
    w.ctl.set_value("grid", "CELL_FOCUS_BACKGROUND", "FF0000", merge=False)
    # wallpaper replacement through the asset pipeline
    from PIL import Image
    png = tmp_path / "wall.jpg"
    Image.new("RGB", (800, 800), (10, 120, 200)).save(png)
    from mustard_studio.ui.dialogs.asset_import import AssetImportDialog
    dlg = AssetImportDialog(proj, png, w, role="wall", module="muxlaunch", resolution="720x720")
    dlg.resize_box.setChecked(True)
    dlg._manual = False
    dlg._update()
    rel, data = dlg.result_data()
    assert rel == "720x720/image/wall/muxlaunch.png" and data.startswith(b"\x89PNG")
    w.ctl.write_file(rel, data, "wall")
    # layout + icon
    w.ctl.set_value("grid", "CELL_RADIUS", "4", merge=False)
    ico = tmp_path / "ic.png"
    Image.new("RGBA", (64, 64), (255, 255, 255, 255)).save(ico)
    w.ctl.write_file("glyph/muxconfig/general.png", ico.read_bytes(), "icon")
    _render(qtbot, w)
    assert w.ctl.resolver.wallpaper("muxlaunch") == rel
    w.generate_preview("720x720")
    assert proj.exists("720x720/preview.png")
    from mustard_studio.core.export import export_theme
    res = export_theme(proj, tmp_path / "new.muxthm")
    assert res.verified
    names = zipfile.ZipFile(res.path).namelist()
    assert "720x720/image/wall/muxlaunch.png" in names and "glyph/muxconfig/general.png" in names
    w.ctl.mark_saved()
    proj.overlay.clear()
    proj._ini_dirty.clear()


def test_scenario_c_navigation(qtbot, grid_dir):
    w = _window(qtbot)
    w._set_project(ThemeProject.open(grid_dir))
    _render(qtbot, w)
    w.ctl.set_mode("preview")
    w.canvas.setFocus()
    qtbot.keyClick(w.canvas, Qt.Key_Right)
    assert w.ctl.nav.index == 1
    qtbot.keyClick(w.canvas, Qt.Key_Left)
    qtbot.keyClick(w.canvas, Qt.Key_Return)
    assert w.ctl.nav.screen.module == "muxplore"
    qtbot.keyClick(w.canvas, Qt.Key_Escape)
    assert w.ctl.nav.screen.module == "muxlaunch"
    w.ctl.set_mode("edit")
    _render(qtbot, w)
    hdr = next(e for e in w.ctl.elements if e.id == "header")
    centre = w.canvas.to_widget(hdr.rect.center())
    qtbot.mouseClick(w.canvas, Qt.LeftButton, pos=centre.toPoint())
    assert w.ctl.selected is not None and w.ctl.nav.screen.module == "muxlaunch"
    qtbot.keyClick(w.canvas, Qt.Key_Right)     # in edit mode arrows nudge, not navigate
    assert w.ctl.nav.index == 0


def test_scenario_d_sync_and_undo(qtbot, grid_dir):
    w = _window(qtbot)
    w._set_project(ThemeProject.open(grid_dir))
    _render(qtbot, w)
    w.canvas.set_zoom(1.0)            # whole-pixel mouse moves map 1:1 to theme pixels
    _render(qtbot, w)
    grid = next(e for e in w.ctl.elements if e.id == "grid")
    w.ctl.select(grid)
    # drag with the mouse: press, move, release
    start = QPointF(w.canvas.to_widget(grid.rect.center()).toPoint())
    qtbot.mousePress(w.canvas, Qt.LeftButton, pos=start.toPoint())
    w.canvas._snap_lines = []
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    end = start + QPointF(round(30 * w.canvas._scale_xy()[0]), 0)
    ev = QMouseEvent(QEvent.MouseMove, end, end, Qt.NoButton, Qt.LeftButton, Qt.ControlModifier)
    w.canvas.mouseMoveEvent(ev)
    qtbot.mouseRelease(w.canvas, Qt.LeftButton, pos=end.toPoint())
    doc = w.ctl.project.get_ini("720x720/scheme/muxlaunch.ini")
    assert doc.get("grid", "LOCATION_X") == "50"
    # edit same key in the raw editor
    w.raw.open_file("720x720/scheme/muxlaunch.ini")
    tab = w.raw.tabs.currentWidget()
    tab.editor.setPlainText(tab.editor.toPlainText().replace("LOCATION_X = 50", "LOCATION_X = 70"))
    tab.apply()
    qtbot.wait(20)
    _render(qtbot, w)
    assert next(e for e in w.ctl.elements if e.id == "grid").rect.left() == 70
    w.ctl.undo.undo()
    qtbot.wait(20)
    _render(qtbot, w)
    assert next(e for e in w.ctl.elements if e.id == "grid").rect.left() == 50
    w.ctl.undo.undo()
    qtbot.wait(20)
    _render(qtbot, w)
    assert next(e for e in w.ctl.elements if e.id == "grid").rect.left() == 20
    qtbot.wait(600)                   # longer than the raw editor's live-sync delay
    assert w.ctl.undo.count() == 2 and w.ctl.undo.index() == 0, "a stale live-sync re-applied old text"
    tab.load()
    assert "LOCATION_X = 20" in tab.editor.toPlainText()
    assert not w.ctl.project.is_modified()


def test_scenario_e_resolutions(qtbot, grid_dir):
    w = _window(qtbot)
    w._set_project(ThemeProject.open(grid_dir))
    r = w.ctl.resolver
    assert r.choice.dim == "720x720"
    w.ctl.set_forced_resolution("640x480")
    assert w.ctl.resolver.choice.dim == "640x480"
    assert w.ctl.resolver.wallpaper("muxlaunch") is None
    w.ctl.set_forced_resolution(None)
    w.ctl.set_value("header", "HEADER_HEIGHT", "60", file="720x720/scheme/default.ini", merge=False)
    assert w.ctl.resolver.value("muxlaunch", "header", "HEADER_HEIGHT") == 60
    w.ctl.set_forced_resolution("640x480")
    assert w.ctl.resolver.value("muxlaunch", "header", "HEADER_HEIGHT") == 44


def test_scenario_f_data_preservation(qtbot, tmp_path):
    files = {"scheme/global.ini": "[grid]\nLOCATION_X = 1\nMY_CUSTOM_KEY = hello\n\n[custom_section]\nA=1\n",
             "secret/notes.bin": b"\x00\xffbinary", "name.txt": "Keep"}
    d = make_theme(tmp_path / "t", files)
    w = _window(qtbot)
    w._set_project(ThemeProject.open(d))
    w.ctl.set_value("header", "HEADER_HEIGHT", "50", file="scheme/global.ini", merge=False)
    from mustard_studio.core.export import export_theme
    res = export_theme(w.ctl.project, tmp_path / "f.muxthm")
    q = ThemeProject.open(res.path)
    text = q.read_bytes("scheme/global.ini").decode()
    assert "MY_CUSTOM_KEY = hello" in text and "[custom_section]\nA=1" in text
    assert text.startswith("[grid]\nLOCATION_X = 1\nMY_CUSTOM_KEY = hello\n")
    assert q.read_bytes("secret/notes.bin") == b"\x00\xffbinary"
    w.ctl.undo.clear()
    w.ctl.project.overlay.clear()
    w.ctl.project._ini_dirty.clear()


def test_scenario_json_theme_shadowed_write_is_fixed(qtbot, tmp_path):
    """Phase 1: the official JSON-only theme opens editable; an edit hidden by the active alternative's JSON
    is reported and the one-click answer writes it where the device reads it."""
    import shutil
    from pathlib import Path
    src = tmp_path / "MustardOS"
    shutil.copytree(Path(__file__).resolve().parent / "fixtures" / "mustardos_official", src)
    w = _window(qtbot)
    _open(qtbot, w, src)
    w.ctl.set_resolution("720x720")
    r = w.ctl.resolver
    eff = r.effective(w.ctl.module)[("help", "HELP_BORDER")]
    assert eff.layer.editable and eff.layer.path == "alternate/muOS.json"
    w.ctl.set_value("help", "HELP_BORDER", "00FF00", file="720x720/theme.json")   # dialog answers Yes
    qtbot.wait(20)
    assert w.ctl.resolver.effective(w.ctl.module)[("help", "HELP_BORDER")].raw == "00FF00"
    assert '"border": "#00FF00"' in w.ctl.project.get_text("alternate/muOS.json")
    w.ctl.undo.undo()
    w.ctl.undo.undo()
    assert w.ctl.resolver.effective(w.ctl.module)[("help", "HELP_BORDER")].raw != "00FF00"


def test_scenario_features_panel_lists_groups_and_marks(qtbot, tmp_path):
    import shutil
    from pathlib import Path
    from PySide6.QtCore import QSettings
    src = tmp_path / "MustardOS"
    shutil.copytree(Path(__file__).resolve().parent / "fixtures" / "mustardos_official", src)
    w = _window(qtbot)
    _open(qtbot, w, src)
    w.features.refresh()
    tree = w.features.tree
    groups = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert groups == ["Appearance", "Layout", "Sound and music", "Boot and power", "Variants and extras"]
    layout = tree.topLevelItem(1)
    rows = {layout.child(i).data(0, 0x0100)[1]: layout.child(i) for i in range(layout.childCount())}
    assert rows["menu_style"].text(0).startswith("●") and "2612" in rows["menu_style"].text(1)
    assert rows["free_layout"].text(0).startswith("○") and rows["free_layout"].text(1) == "2612"
    assert "view only" in rows["mascot"].text(1)
    assert "Used" in w.features.summary.text() or "used" in w.features.summary.text()
    # groups collapse and stay collapsed after a refresh
    layout.setExpanded(False)
    w.features.refresh()
    assert not tree.topLevelItem(1).isExpanded()
    assert QSettings().value("features/open/Layout", True, type=bool) is False
    # scheme rows: set values bold, defaults plain, problems marked ⚠ (no circle markers)
    item = w.scheme.panel._rows.get(("header", "HEADER_TEXT"), (None,))[0]
    if item is not None:
        assert item.text(0)[0] not in "●○"


def test_scenario_simple_workspace_layout_switch(qtbot, tmp_path):
    """Phase 3 acceptance: a new user lands in Simple and switches the main menu between list, grid and carousel
    with one click each; the preview and the files follow the MustardOS rules."""
    import os
    from PySide6.QtCore import QSettings
    from mustard_studio.core.layout_switch import current_layout
    QSettings(os.environ["MTS_SETTINGS_FILE"], QSettings.IniFormat).remove("workspace")     # a new user
    src = tmp_path / "Grid.muxthm"
    src.write_bytes(TEMPLATE.read_bytes())
    w = _window(qtbot)
    assert w.workspace == "simple"
    assert w.d_simple_left.isVisible() and w.d_simple_right.isVisible() and w.inspector.isVisible()
    assert not w.d_explorer.isVisible() and not w.d_scheme.isVisible() and not w.preview_bar2.isVisible()
    _open(qtbot, w, src)
    w.simple_left.refresh()
    assert w.ctl.nav.screen.module == "muxlaunch"
    panel = w.screen_panel
    for mode in ("list", "carousel", "grid"):
        qtbot.mouseClick(panel.mode_buttons[mode], Qt.LeftButton)                 # one click
        qtbot.wait(20)
        assert current_layout(w.ctl.resolver, "muxlaunch") == mode
        assert panel.mode_buttons[mode].isChecked()
        _render(qtbot, w)
        cells = [e for e in w.ctl.elements if e.id.startswith("grid.cell.")]
        assert (len(cells) == 0) == (mode == "list"), mode
        if mode == "carousel":
            assert len(cells) == 5
    # every switch is one undo step
    w.ctl.undo.undo()
    assert current_layout(w.ctl.resolver, "muxlaunch") == "carousel"
    # grid size from the panel
    w.ctl.undo.redo()
    panel.cols.setValue(3)
    panel.rows.setValue(3)
    panel._size_edited()
    assert (w.ctl.resolver.value("muxlaunch", "grid", "COLUMN_COUNT"),
            w.ctl.resolver.value("muxlaunch", "grid", "ROW_COUNT")) == (3, 3)
    # "Changes apply to" drives where canvas and inspector edits go
    panel.scope.setCurrentIndex(panel.scope.findData("all"))
    assert w.ctl.target_for("header", "HEADER_TEXT").endswith("default.ini")
    # screens list jumps; the screen panel follows
    item = next(w.simple_left.screens.item(i) for i in range(w.simple_left.screens.count())
                if w.simple_left.screens.item(i).data(Qt.UserRole) == "muxinfo")
    w.simple_left._screen_clicked(item)
    assert w.ctl.nav.screen.module == "muxinfo" and not panel.mode_buttons["grid"].isEnabled()
    # features: sections collapse and the choice is remembered; switching workspaces keeps each layout
    sec = w.simple_left.groups["Layout"]
    sec.set_open(False)
    assert not sec.body.isVisible() and QSettings().value(sec.key, True, type=bool) is False
    assert w.simple_left.rows["grid"].state.status == "used"
    w.set_workspace("advanced")
    assert w.d_explorer.isVisible() and not w.d_simple_left.isVisible()
    w.set_workspace("simple")
    assert w.d_simple_left.isVisible() and not w.d_explorer.isVisible()


def test_scenario_inspector_keeps_scroll_after_edit(qtbot, tmp_path):
    """Changing a value in the Properties Inspector re-renders the preview; the list must stay where it was."""
    src = tmp_path / "Grid.muxthm"
    src.write_bytes(TEMPLATE.read_bytes())
    w = _window(qtbot)
    w.resize(1200, 600)
    _open(qtbot, w, src)
    _render(qtbot, w)
    el = max(w.ctl.elements, key=lambda e: len(e.all_keys()))
    w.ctl.select(el)
    props = w.inspector.props
    bar = props.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    pos = bar.value()
    (sec, key), (_item, editor, _src) = list(props._rows.items())[-1]
    props._edited(sec, key, "1" if editor.value() != "1" else "2") if hasattr(editor, "value") else \
        props._edited(sec, key, "1")
    _render(qtbot, w)
    assert w.ctl.selected is not None and w.ctl.selected is not el     # re-rendered element, same id
    assert bar.value() == min(pos, bar.maximum()) and bar.value() > 0, (bar.value(), pos, bar.maximum())
