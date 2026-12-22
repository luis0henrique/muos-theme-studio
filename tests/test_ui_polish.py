"""UI refinement update: acceptance tests A-I."""
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QMessageBox
from conftest import EXAMPLES, TEMPLATE, make_theme

from mustard_studio.core.alternatives import alternative_files, plan_new_alternative, validate_name
from mustard_studio.core.colour_usage import collect, plan_replace
from mustard_studio.core.display_names import display_names, friendly_name, matches, ordered
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver
from mustard_studio.core.scheme_schema import load_schema


@pytest.fixture
def win(qtbot, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    w.resize(1440, 860)
    w.show()
    yield w
    w.tasks.wait_all(10000)


def idle(qtbot, w):
    qtbot.waitUntil(lambda: not w.tasks.tasks, timeout=30000)
    qtbot.wait(30)


def alt_theme(tmp_path) -> Path:
    return make_theme(tmp_path / "alt", {
        "name.txt": "Alt test",
        "active.txt": "Dark",
        "scheme/default.ini": "[help]\nHELP_BACKGROUND = 101010\nHELP_BORDER = A89984\nHELP_CONTENT = A89984\n"
                              "HELP_RADIUS = 18\n[header]\nHEADER_TEXT = A89984\n",
        "alternate/Dark.ini": "[help]\nHELP_TITLE = EBDBB2\nHELP_BORDER = 333333\n",
        "alternate/Dark_bootlogo.bmp": b"BM" + b"\0" * 60,
        "alternate/rgb/Dark/rgbconf.sh": "#!/bin/sh\n",
        "alternate/Light.ini": "[help]\nHELP_TITLE = 000000\n",
    })


# ------------------------------------------------------------------ Test A
def test_a_friendly_names():
    assert friendly_name("BLUETOOTH_ACTIVE_ALPHA") == "Bluetooth Active Alpha"
    assert friendly_name("OSK_ITEM_RADIUS") == "OSK Item Radius"
    assert friendly_name("HELP_BACKGROUND_ALPHA") == "Help Background Alpha"
    assert friendly_name("HELP_RADIUS") == "Help Radius"
    assert friendly_name("BACKGROUND_GRADIENT") == "Background Gradient"
    assert friendly_name("HEADER_TEXT_ALPHA") == "Header Text Alpha"
    s = load_schema()
    names = display_names(list(s.fields))
    assert len(set(names.values())) == len(names)          # never two indistinguishable rows
    f = s.get("help", "HELP_BACKGROUND_ALPHA")
    assert matches(f, "help background") and matches(f, "HELP_BACKGROUND_ALPHA") and matches(f, "help.help_b")


def test_a_logical_order_keeps_pairs_together():
    s = load_schema()
    seq = [f.key for _g, f in ordered([f for f in s.fields if f.section == "list"], s)]
    for colour in ("LIST_DEFAULT_BACKGROUND", "LIST_FOCUS_TEXT", "LIST_DEFAULT_SHADOW_COLOUR"):
        alpha = colour.replace("_COLOUR", "") + "_ALPHA"
        assert seq.index(alpha) == seq.index(colour) + 1
    assert sorted(seq) == sorted(f.key for f in s.fields if f.section == "list")   # nothing lost


def test_a_scheme_editor_names_tooltips_and_saving(qtbot, win, tmp_path):
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    idle(qtbot, win)
    sch = win.scheme
    sch.reveal(("help", "HELP_RADIUS"))
    item = sch.panel._rows[("help", "HELP_RADIUS")][0]
    # compact readable name: the section word is not repeated ("Radius" in [help]); set values are bold
    assert item.text(0) == "Radius" and item.font(0).bold() == (not sch.panel._status.get(("help", "HELP_RADIUS")) and
                                                               not win.ctl.resolver.effective(win.ctl.module)[
                                                                   ("help", "HELP_RADIUS")].is_default)
    win._toggle_compact(False)
    item = sch.panel._rows[("help", "HELP_RADIUS")][0]
    assert item.text(0) == "Help Radius"
    win._toggle_compact(True)
    item = sch.panel._rows[("help", "HELP_RADIUS")][0]
    assert "help.HELP_RADIUS" in item.toolTip(0) and "Defined in" in item.toolTip(0)
    sch.panel.open_editor(("help", "HELP_RADIUS")).spin.setValue(22)
    doc = win.ctl.project.get_ini("scheme/default.ini")
    assert doc.get("help", "HELP_RADIUS") == "22"
    assert "HELP_RADIUS = 22" in win.ctl.project.read_bytes("scheme/default.ini").decode()


# ------------------------------------------------------------------ Test B
def test_b_new_alternative_copies_active(tmp_path):
    p = ThemeProject.open(alt_theme(tmp_path))
    r = ThemeResolver(p, 640, 480)
    kinds = dict(r.list_alternatives())
    assert r.active_alternative() == "Dark"
    assert validate_name(p, "dark", list(kinds)) and validate_name(p, "a/b", list(kinds))
    plan = plan_new_alternative(p, "Dark Blue", "Dark", kinds)
    assert set(plan.files) == {"alternate/Dark Blue.ini", "alternate/Dark Blue_bootlogo.bmp",
                               "alternate/rgb/Dark Blue/rgbconf.sh"}
    assert not any(f.startswith(("scheme/", "640x480/")) for f in plan.files)   # shared files not duplicated
    assert plan_new_alternative(p, "Plain", "", kinds).files["alternate/Plain.ini"].startswith(b";")
    assert alternative_files(p, "Dark") == ["alternate/Dark.ini", "alternate/Dark_bootlogo.bmp",
                                            "alternate/rgb/Dark/rgbconf.sh"]


def test_b_alternative_workflow_ui(qtbot, win, tmp_path, monkeypatch):
    from mustard_studio.ui.dialogs import misc
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    idle(qtbot, win)
    src_eff = {k: e.raw for k, e in ThemeResolver(win.ctl.project, 640, 480, alternative="Dark")
               .effective("muxlaunch").items()}
    dlg = misc.AlternativesDialog(win.ctl, win)
    monkeypatch.setattr(misc.NewAlternativeDialog, "exec", lambda self: (self.name.setText("Dark Blue"), 1)[1])
    dlg._new()
    assert win.ctl.alternative == "Dark Blue"
    new_eff = {k: e.raw for k, e in win.ctl.resolver.effective("muxlaunch").items()}
    assert new_eff == src_eff                                     # renders like the source
    win.ctl.set_value("help", "HELP_TITLE", "112233", file="alternate/Dark Blue.ini", merge=False)
    assert b"HELP_TITLE = EBDBB2" in win.ctl.project.read_bytes("alternate/Dark.ini")
    assert win.ctl.project.read_bytes("active.txt") == b"Dark"   # active.txt untouched
    from mustard_studio.core.export import export_theme
    res = export_theme(win.ctl.project, tmp_path / "out.muxthm")
    names = zipfile.ZipFile(res.path).namelist()
    assert "alternate/Dark Blue.ini" in names and "alternate/rgb/Dark Blue/rgbconf.sh" in names
    q = ThemeProject.open(res.path)
    assert b"HELP_TITLE = 112233" in q.read_bytes("alternate/Dark Blue.ini")


@pytest.mark.skipif(not (Path(EXAMPLES) / "MuxRemix-Grid.zip").is_file() if EXAMPLES else True,
                    reason="example themes not available")
def test_b_muxremix_classicdark(tmp_path):
    p = ThemeProject.open(Path(EXAMPLES) / "MuxRemix-Grid.zip")
    r = ThemeResolver(p, 720, 720)
    plan = plan_new_alternative(p, "ClassicDark Copy", r.active_alternative(), dict(r.list_alternatives()))
    assert plan.files["alternate/ClassicDark Copy.ini"] == p.read_bytes("alternate/ClassicDark.ini")


# ------------------------------------------------------------------ Test C
def test_c_inspector_geometry_is_compact(qtbot, win, grid_dir):
    win._set_project(ThemeProject.open(grid_dir))
    idle(qtbot, win)
    win.canvas._rerender()
    win.ctl.select(next(e for e in win.ctl.elements if e.id == "grid"))
    qtbot.wait(30)
    grid = win.inspector.geo_grid
    win.resizeDocks([win.d_inspector], [300], Qt.Horizontal)          # a narrow panel
    qtbot.wait(30)
    g = grid.grid
    pos = {n: g.getItemPosition(g.indexOf(s))[:2] for n, s in win.inspector.spins.items()}
    assert pos == {"X": (0, 1), "Y": (0, 3), "W": (1, 1), "H": (1, 3)}       # X/Y row, W/H row
    win.resizeDocks([win.d_inspector], [640], Qt.Horizontal)          # a wide panel
    qtbot.wait(30)
    assert {g.getItemPosition(g.indexOf(s))[0] for s in win.inspector.spins.values()} == {0}
    sp = win.inspector.spins["X"]
    assert sp.width() < 130 and sp.minimum() <= -4000 and sp.maximum() >= 4000
    sp.setValue(-1500)
    assert sp.value() == -1500 and sp.text() == "-1500"


# ------------------------------------------------------------------ Test D
def _wheel(w, dy=-120):
    p = QPointF(8, 6)
    ev = QWheelEvent(p, QPointF(w.mapToGlobal(p.toPoint())), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                     Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)


def test_d_wheel_scrolls_panel_not_value(qtbot, win, tmp_path):
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    idle(qtbot, win)
    win.d_scheme.raise_()
    sch = win.scheme
    sch.reveal(("list", "LIST_DEFAULT_RADIUS"))
    panel = sch.panel
    panel.verticalScrollBar().setValue(0)
    ident = next(i for i, f in ((i, win.ctl.resolver.schema.get(*i)) for i in panel._rows)
                 if f.type in ("int", "uint") and not f.enum and not f.is_alpha)
    panel._show_hover(ident)                                           # the row under the mouse
    spin = panel._hover.editor.spin
    before = spin.value()
    undo_before = win.ctl.undo.count()
    _wheel(spin)
    qtbot.wait(20)
    assert int(win.ctl.resolver.effective(win.ctl.module)[ident].raw) == before and win.ctl.undo.count() == undo_before
    assert panel.verticalScrollBar().value() > 0                       # the panel scrolled instead
    spin = panel.open_editor(ident).spin
    qtbot.waitUntil(spin.hasFocus, timeout=2000)
    _wheel(spin)                                                       # intentional: focused field
    assert spin.value() != before
    win.ctl.undo.undo()
    qtbot.wait(20)


# ------------------------------------------------------------------ Test E
def test_e_colour_groups_only_colours(tmp_path):
    p = ThemeProject.open(alt_theme(tmp_path))
    r = ThemeResolver(p, 640, 480, alternative="")
    groups = collect(r, ["muxlaunch"])
    assert {u.key for u in groups["A89984"]} == {"HELP_BORDER", "HELP_CONTENT", "HEADER_TEXT"}
    assert all(len(h) == 6 for h in groups)                             # 18 (radius) is never a "colour"
    rows = plan_replace(r, groups["A89984"], "source", lambda s, k: "scheme/default.ini")
    assert {row.path for row in rows} == {"scheme/default.ini"}


def test_e_bulk_replace_one_undo(qtbot, win, tmp_path, monkeypatch):
    from mustard_studio.ui import colour_editor as ce
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    win.ctl.set_alternative("")
    idle(qtbot, win)
    panel = win.colours
    win.d_colours.show()
    win.d_colours.raise_()
    panel.refresh()
    assert panel.select_colour("A89984")
    assert panel.uses.topLevelItemCount() == 3
    assert win.scheme.panel.highlight == {("help", "HELP_BORDER"), ("help", "HELP_CONTENT"),
                                          ("header", "HEADER_TEXT")}
    monkeypatch.setattr(ce, "pick_colour", lambda *a: "4477AA")
    monkeypatch.setattr(ce.BulkReplaceDialog, "exec", lambda self: 1)
    n0 = win.ctl.undo.count()
    panel.edit_selected()
    assert win.ctl.undo.count() == n0 + 1
    eff = win.ctl.resolver.effective("muxlaunch")
    assert {eff[k].raw for k in (("help", "HELP_BORDER"), ("help", "HELP_CONTENT"), ("header", "HEADER_TEXT"))} \
        == {"4477AA"}
    assert panel.current_hex() == "4477AA"
    win.ctl.undo.undo()
    qtbot.wait(30)
    eff = win.ctl.resolver.effective("muxlaunch")
    assert eff[("help", "HELP_BORDER")].raw == "A89984" and eff[("header", "HEADER_TEXT")].raw == "A89984"


def test_e_alternative_scope_leaves_shared_files(qtbot, win, tmp_path):
    from mustard_studio.ui.colour_editor import BulkReplaceDialog
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    win.ctl.set_alternative("Dark")
    idle(qtbot, win)
    groups = collect(win.ctl.resolver, ["muxlaunch"])
    dlg = BulkReplaceDialog(win.ctl, "A89984", "123456", groups["A89984"], ["muxlaunch"], win)
    dlg.mode.setCurrentIndex(dlg.mode.findData("alternative"))
    assert {row.path for row in dlg.rows} == {"alternate/Dark.ini"}
    assert dlg.apply()
    assert b"A89984" in win.ctl.project.read_bytes("scheme/default.ini")        # shared file untouched
    assert b"HELP_CONTENT = 123456" in win.ctl.project.read_bytes("alternate/Dark.ini")


# ------------------------------------------------------------------ Test F
def test_f_scheme_splitter_initialised(qtbot, win, tmp_path):
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    idle(qtbot, win)
    win.d_scheme.raise_()
    qtbot.wait(30)
    sch = win.scheme
    left, right = sch.split.sizes()
    assert abs(left - sch.sections.sizeHint().width()) <= 4      # correct from the first layout pass
    assert sch.sections.width() == left                          # no empty strip next to the list
    win.resizeDocks([win.d_scheme], [700], Qt.Horizontal)
    qtbot.wait(30)
    assert sch.split.sizes()[0] == left                          # extra width goes to the table
    win.d_inspector.raise_()
    win.d_scheme.raise_()
    qtbot.wait(30)
    assert sch.split.sizes()[0] == left
    sch.restore_layout({"split": "00ff", "header": "zz"})        # garbage → defaults kept
    assert sch.split.sizes()[0] == left


# ------------------------------------------------------------------ Test G
def test_g_side_panels_resize_and_persist(qtbot, win, tmp_path):
    win._set_project(ThemeProject.open(alt_theme(tmp_path)))
    idle(qtbot, win)
    for d in win._docks():
        if d.isVisible() and win.dockWidgetArea(d) in (Qt.LeftDockWidgetArea, Qt.RightDockWidgetArea):
            assert d.minimumSizeHint().width() <= 240, d.objectName()
    assert win.centralWidget().minimumSizeHint().width() <= 240
    win.resizeDocks([win.d_explorer, win.d_inspector], [200, 640], Qt.Horizontal)
    qtbot.wait(30)
    assert abs(win.d_explorer.width() - 200) <= 6 and abs(win.d_inspector.width() - 640) <= 6
    state = win.saveState()
    win.resizeDocks([win.d_explorer], [300], Qt.Horizontal)
    qtbot.wait(20)
    win.restoreState(state)
    qtbot.wait(30)
    assert abs(win.d_explorer.width() - 200) <= 6


# ------------------------------------------------------------------ Test H
def test_h_toolbar_icons_and_menus(qtbot, win):
    from mustard_studio.ui.icons import missing_action_icons
    texts = [a.text().replace("&", "") for a in win.main_toolbar.actions() if not a.isSeparator()]
    assert texts[-5:] == ["Manage Resolutions…", "Manage Alternatives…", "", "Simple", "Advanced"]
    assert "Generate Preview Image…" not in texts
    project_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&Project")
    assert win.a_preview_img in project_menu.actions()
    assert missing_action_icons(win.all_actions) == []
    assert all(not a.icon().isNull() for a in win.all_actions)
    keys = [a.shortcut().toString() for a in win.all_actions if not a.shortcut().isEmpty()]
    assert len(keys) == len(set(keys)), "duplicate shortcuts"
    dock_tabs = [d.windowTitle() for d in (win.d_inspector, win.d_colours, win.d_scheme, win.d_device)]
    assert dock_tabs == ["Properties Inspector", "Colour Editor", "Scheme Editor", "Device Settings"]


def test_h_ui_theme_does_not_touch_preview(qtbot, win, grid_dir):
    win._set_project(ThemeProject.open(grid_dir))
    idle(qtbot, win)
    dark = win.canvas.render_clean_image()
    win._set_ui_theme("light")
    light = win.canvas.render_clean_image()
    win._set_ui_theme("dark")
    assert dark == light


def test_g_layout_restored_after_restart(qtbot, monkeypatch):
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w1 = main_window.MainWindow()
    w1.resize(1400, 860)
    w1.show()
    qtbot.wait(30)
    w1.resizeDocks([w1.d_explorer, w1.d_inspector], [210, 600], Qt.Horizontal)
    qtbot.wait(30)
    widths = (w1.d_explorer.width(), w1.d_inspector.width())
    w1.close()
    w2 = main_window.MainWindow()
    qtbot.addWidget(w2)
    # The offscreen test platform cannot restore window geometry, so give the new window the old
    # size and re-apply the saved state the way the constructor does on a real desktop.
    w2.resize(1400, 860)
    w2.show()
    qtbot.wait(30)
    assert w2.prefs.get("layout_version", 0) == main_window.LAYOUT_VERSION
    w2.restoreState(w2.prefs.s.value("window_state"))
    qtbot.wait(50)
    assert abs(w2.d_explorer.width() - widths[0]) <= 6 and abs(w2.d_inspector.width() - widths[1]) <= 6, (widths, w2.d_explorer.width(), w2.d_inspector.width(), w2.size(), w1.size())
