"""Fixes from testing a theme on an RG Cube XX with MustardOS 2606: version-aware keys, catalogue names,
folder order, reloading outside changes and the Scheme Editor's selection markers."""
from pathlib import Path

import pytest
from conftest import make_theme
from PySide6.QtWidgets import QMessageBox

from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8"/></svg>'


@pytest.fixture(autouse=True)
def _systems_file(tmp_path, monkeypatch):
    monkeypatch.setenv("MTS_SYSTEMS_FILE", str(tmp_path / "settings" / "systems.json"))
    from mustard_studio.core.catalogue import system_names
    system_names.cache_clear()
    yield
    system_names.cache_clear()


def theme(tmp_path, version="2606.0", extra=None):
    files = {"name.txt": "T", "version.txt": version,
             "scheme/muxplore.ini": "[grid]\nCOLUMN_COUNT = 3\nROW_COUNT = 3\nCELL_WIDTH = 200\nCELL_HEIGHT = 180\n"
                                    "CELL_DEFAULT_TEXT_ALPHA = 255\nCELL_FOCUS_TEXT_ALPHA = 255\n"
                                    "CELL_LABEL_LONG_MODE = 2\n"}
    files.update(extra or {})
    return ThemeProject.open(make_theme(tmp_path / "t", files))


# ------------------------------------------------------------------ keys a release ignores
def test_2612_keys_are_ignored_for_a_2606_theme(tmp_path):
    from mustard_studio.core.versions import key_ignored
    assert key_ignored("2606.0", "grid", "CELL_LABEL_LONG_MODE")
    assert not key_ignored("2612", "grid", "CELL_LABEL_LONG_MODE")
    assert not key_ignored("2606.0", "grid", "CELL_WIDTH")
    r = ThemeResolver(theme(tmp_path), 720, 720)
    assert r.value("muxplore", "grid", "CELL_LABEL_LONG_MODE") == 2                 # what the file says
    assert r.device_value("muxplore", "grid", "CELL_LABEL_LONG_MODE", 0) == 0       # what 2606 does: wrap


def test_validation_names_ignored_keys(tmp_path):
    from mustard_studio.core.validation import validate
    rep = validate(theme(tmp_path))
    hits = [i for i in rep.issues if i.key == "CELL_LABEL_LONG_MODE"]
    assert hits and hits[0].severity == "warning" and "2612" in hits[0].message
    rep = validate(theme(tmp_path / "n", version="2612"))
    assert not [i for i in rep.issues if i.key == "CELL_LABEL_LONG_MODE"]


# ------------------------------------------------------------------ system names
def test_system_suggestions_for_libretro_names():
    from mustard_studio.core.catalogue import SystemDatabase
    db = SystemDatabase()
    assert db.suggest("Nintendo - Game Boy") == "Nintendo Game Boy"
    assert db.suggest("gba") == "Nintendo Game Boy Advance"                    # core.json friendly name
    assert db.suggest("NEC - PC Engine CD - TurboGrafx CD") == "NEC PC Engine CD"
    assert db.suggest("Nintendo - Super Nintendo Entertainment System") == "Nintendo SNES - SFC"
    assert db.suggest("My Homebrew", ["My Homebrew"]) == "My Homebrew"


def test_system_lists_are_loaded_from_files_and_kept(tmp_path):
    from mustard_studio.core.catalogue import SystemDatabase, system_names
    (tmp_path / "catalogue.txt").write_text("Atari 2600\nMy Console\n\n", encoding="utf-8")
    db = SystemDatabase()
    assert db.import_list(tmp_path / "catalogue.txt") == 2
    assert db.add_custom("Pocket Thing") and not db.add_custom("atari 2600")
    again = SystemDatabase()                                              # saved in the settings folder
    assert "My Console" in again.names() and "Pocket Thing" in again.names()
    assert "My Console" in system_names()
    folder = tmp_path / "info" / "catalogue"
    (folder / "Sega Pico").mkdir(parents=True)
    assert again.import_list(folder) == 1 and "Sega Pico" in again.names()
    core = tmp_path / "core.json"
    core.write_text('{"x": {"catalogue": "Weird Box", "friendly": ["wbox"]}}', encoding="utf-8")
    again.import_list(core)
    assert again.suggest("WBox") == "Weird Box"
    again.remove_custom("Pocket Thing")
    assert "Pocket Thing" not in SystemDatabase().names()


def test_catalogue_rename_plan_keeps_focused_and_folder_names(tmp_path):
    from mustard_studio.ui.dialogs.catalogue_names import OK_FOLDER, OK_SYSTEM, UNKNOWN, classify, plan_renames
    from mustard_studio.core.catalogue import SystemDatabase
    p = theme(tmp_path, extra={"catalogue/Folder/grid/Nintendo - Game Boy.svg": SVG,
                               "catalogue/Folder/grid/Nintendo - Game Boy_focused.svg": SVG,
                               "catalogue/Folder/grid/720x720/Nintendo - Game Boy.png": b"x",
                               "catalogue/Folder/grid/Atari 2600.svg": SVG,
                               "catalogue/Folder/grid/Homebrew.svg": SVG,
                               "catalogue/Folder/grid/Sony PlayStation.svg": SVG})
    db = SystemDatabase()
    assert classify("Atari 2600", db, []) == (OK_SYSTEM, None)
    assert classify("Homebrew", db, ["homebrew"])[0] == OK_FOLDER
    assert classify("Nintendo - Game Boy", db, []) == (UNKNOWN, "Nintendo Game Boy")
    changes, problems = plan_renames(p, {"Nintendo - Game Boy": "Nintendo Game Boy",
                                         "Homebrew": "Sony PlayStation"})
    assert changes["catalogue/Folder/grid/Nintendo Game Boy.svg"] and \
        changes["catalogue/Folder/grid/Nintendo Game Boy_focused.svg"] and \
        changes["catalogue/Folder/grid/720x720/Nintendo Game Boy.png"] == b"x"
    assert changes["catalogue/Folder/grid/Nintendo - Game Boy.svg"] is None
    assert problems and "Sony PlayStation.svg already exists" in problems[0]


def test_sample_folders_are_listed_like_the_device():
    from mustard_studio.preview.screens import build_screens, natural_key
    labels = [i.label for i in build_screens()["muxplore"].items]
    assert labels == sorted(labels, key=natural_key)
    own = [i.label for i in build_screens(sample_folders=[("snes", ""), ("Atari 2600", ""), ("atari 800", "")])
           ["muxplore"].items]
    assert own == ["atari 800", "Atari 2600", "snes"]


# ------------------------------------------------------------------ reload outside changes
def test_reload_from_disk_picks_up_outside_changes(tmp_path):
    p = theme(tmp_path)
    root = p.root
    assert p.find_nocase("glyph/muxplore/new.png") is None
    before = p.disk_signature()
    (root / "glyph" / "muxplore").mkdir(parents=True)
    (root / "glyph" / "muxplore" / "new.png").write_bytes(b"png")
    (root / "scheme" / "muxplore.ini").write_text("[grid]\nCOLUMN_COUNT = 4\n", encoding="utf-8")
    p.get_ini("scheme/muxplore.ini")                    # a parsed copy from before
    assert p.disk_signature() != before
    events = []
    p.subscribe(events.append)
    assert p.reload_from_disk() == []
    assert p.find_nocase("glyph/muxplore/new.png") == "glyph/muxplore/new.png"
    assert p.get_ini("scheme/muxplore.ini").get("grid", "COLUMN_COUNT") == "4"
    assert events and events[-1].kind == "reload"


# ------------------------------------------------------------------ Scheme Editor
@pytest.fixture
def win(qtbot, monkeypatch):
    for name in ("question", "information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Yes))
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    yield w
    w.ctl.project = None


def _idle(qtbot, w):
    qtbot.waitUntil(lambda: not w.tasks.tasks, timeout=30000)
    qtbot.wait(30)


def test_object_and_colour_selection_are_marked_separately(qtbot, win, tmp_path):
    win._set_project(theme(tmp_path, extra={"scheme/default.ini": "[list]\nLIST_DEFAULT_TEXT = 123456\n"}))
    _idle(qtbot, win)
    win.ctl.screen_jump("muxplore")
    _idle(qtbot, win)
    sch = win.scheme
    cell = next(e for e in win.ctl.elements if e.id.startswith("grid.cell"))
    win.ctl.select(cell)
    keys = win._object_keys(cell)
    assert ("grid", "CELL_WIDTH") in keys and ("font", "FONT_PANEL_SIZE") in keys and ("glyph", "GRID") in keys
    assert sch.panel.object_keys == keys
    assert sch.sections.currentItem().data(0x0100) == "grid"            # jumped to the category with the keys
    row = sch.panel._rows[("grid", "CELL_WIDTH")][0]
    assert row.text(0).startswith("▸ ")
    assert "▸" in sch.sections.currentItem().text()
    # the colour selection is independent: both markers can show, and clearing one keeps the other
    win.colours.refresh()
    assert win.colours.select_colour("123456")
    assert sch._colour_keys and sch.panel.object_keys
    win.colours.clear_selection()
    assert not sch._colour_keys and sch.panel.object_keys == keys
    win.ctl.select(None)
    assert not sch.panel.object_keys
    # a 2612-only key is tagged and dimmed for this 2606 theme
    row = sch.panel._rows[("grid", "CELL_LABEL_LONG_MODE")][0]
    assert row.text(0).endswith("2612") and row.font(0).italic()


def test_compact_names_are_display_only():
    from mustard_studio.core.display_names import compact_name, section_prefix
    assert compact_name("LIST_DEFAULT_BACKGROUND_ALPHA", "LIST", drop_state=True) == "BG Alpha"
    assert compact_name("BAR_PROGRESS_ACTIVE_BACKGROUND", "BAR") == "Prog Active BG"
    assert compact_name("LIST_DEFAULT", "LIST", drop_state=True) == "Default"
    assert section_prefix(["OSK_A", "OSK_B", "OSK_C", "X"]) == "OSK"
    assert section_prefix(["A_X", "B_Y"]) == ""


# ---------------------------------------------------------------- grid label size 0 on 2606 (Dark Vintage report)

def _label_theme(tmp_path, version, height):
    root = tmp_path / f"t{version}{height}"
    (root / "720x720" / "scheme").mkdir(parents=True)
    (root / "version.txt").write_text(version)
    (root / "720x720" / "scheme" / "default.ini").write_text("[misc]\nCONTENT_HEIGHT = 500\n")
    (root / "720x720" / "scheme" / "muxplore.ini").write_text(
        "[grid]\nCOLUMN_COUNT = 3\nROW_COUNT = 3\nCURRENT_ITEM_LABEL_ALIGNMENT = 2\n"
        f"CURRENT_ITEM_LABEL_WIDTH = 704\nCURRENT_ITEM_LABEL_HEIGHT = {height}\nCURRENT_ITEM_LABEL_OFFSET_Y = 590\n"
        "CURRENT_ITEM_LABEL_TEXT_ALPHA = 255\nCURRENT_ITEM_LABEL_BACKGROUND_ALPHA = 128\n"
        "[meta]\nMETA_CUT = 1\n[misc]\nCONTENT_WIDTH = 700\n")
    return ThemeProject.open(root)


def test_label_size_zero_warned_only_for_2606_and_no_false_version_warnings(tmp_path):
    from mustard_studio.core.validation import validate
    old = validate(_label_theme(tmp_path, "2606.0", 0))
    msgs = [i.message for i in old.issues if i.category == "version"]
    assert any("CURRENT_ITEM_LABEL_HEIGHT = 0 hides" in m for m in msgs)
    assert not any("META_CUT" in m or "CONTENT_WIDTH" in m for m in msgs)     # not 2612 keys
    assert not any("hides" in i.message for i in validate(_label_theme(tmp_path, "2606.0", 40)).issues)
    assert not any("hides" in i.message for i in validate(_label_theme(tmp_path, "2612.0", 0)).issues)


def test_label_size_zero_collapses_in_2606_preview(tmp_path, qtbot):
    from mustard_studio.preview.renderer import render_to_image
    from mustard_studio.preview.screens import Navigator
    for version, collapsed in (("2606.0", True), ("2612.0", False)):
        r = ThemeResolver(_label_theme(tmp_path, version, 0), 720, 720)
        nav = Navigator()
        nav.jump("muxplore")
        _img, res = render_to_image(r, nav)
        label = next(e for e in res.elements if e.id == "grid.label")
        assert ("collapse" in label.note) == collapsed
        assert (label.rect.height() < 10) == collapsed


def test_validation_export_formats(tmp_path):
    from mustard_studio.core.validation import ValidationReport, export_report
    rep = ValidationReport()
    rep.add("warning", "version", 'Label | "zero"', "720x720/scheme/muxplore.ini", line=4)
    rep.add("info", "image", "note", "a.png")
    txt = export_report(rep, "txt", "Dark Vintage")
    assert "Dark Vintage" in txt and "[WARNING] version" in txt and "muxplore.ini:4" in txt
    csv_text = export_report(rep, "csv", include_info=False)
    import csv
    import io
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0][0] == "Severity" and len(rows) == 2 and rows[1][2] == 'Label | "zero"'
    assert "\\|" in export_report(rep, "md")


def test_free_columns_are_interactive_and_remembered(qtbot):
    from PySide6.QtWidgets import QHeaderView, QTreeWidget
    from mustard_studio.ui.widgets import free_columns
    t = QTreeWidget()
    t.setHeaderLabels(["A", "B", "C"])
    free_columns(t, "test_cols", {0: 150, 1: 90})
    h = t.header()
    assert all(h.sectionResizeMode(c) == QHeaderView.Interactive for c in range(3))
    assert h.sectionSize(0) == 150
    h.resizeSection(0, 210)
    from mustard_studio.ui.style import Preferences
    Preferences().s.setValue("columns/test_cols", bytes(h.saveState().toBase64()).decode("ascii"))
    t2 = QTreeWidget()
    t2.setHeaderLabels(["A", "B", "C"])
    free_columns(t2, "test_cols", {0: 150, 1: 90})
    assert t2.header().sectionSize(0) == 210
    t2._free_columns[1]()            # reset
    assert t2.header().sectionSize(0) == 150


# ---------------------------------------------------------------- counter drag, font source, sounds, centre guide

def test_right_aligned_counter_drags_with_the_mouse(tmp_path, qtbot):
    from mustard_studio.preview.renderer import render_to_image
    from mustard_studio.preview.screens import Navigator
    for align, factor in ((0, 1.0), (2, -1.0)):
        files = {"scheme/default.ini": "[font]\nFONT_LIST_PAD_TOP = 0\n",
                 "scheme/muxplore.ini": f"[counter]\nCOUNTER_ALIGNMENT = {align}\nCOUNTER_PADDING_SIDE = 20\n"
                                        "COUNTER_TEXT_ALPHA = 255\n"}
        r = ThemeResolver(ThemeProject.open(make_theme(tmp_path / f"c{align}", files)), 720, 720)
        nav = Navigator()
        nav.jump("muxplore")
        _img, res = render_to_image(r, nav)
        counter = next(e for e in res.elements if e.id == "counter")
        assert counter.x[0].factor == factor


def test_font_source_system_and_file(tmp_path, qtbot):
    from mustard_studio.core.resolver import BUNDLED_FONT
    from mustard_studio.preview.renderer import DeviceSettings, RenderOptions, render_to_image
    from mustard_studio.preview.screens import Navigator
    if not BUNDLED_FONT.exists():
        pytest.skip("bundled font missing")
    r = ThemeResolver(ThemeProject.open(make_theme(tmp_path / "f", {"scheme/default.ini": "[font]\n"})), 720, 720)
    nav = Navigator()
    for ds in (DeviceSettings(font_source="system"), DeviceSettings(font_source="file", font_file=str(BUNDLED_FONT)),
               DeviceSettings(font_source="file", font_file=str(tmp_path / "missing.ttf"))):
        img, _res = render_to_image(r, nav, RenderOptions(device=ds))
        assert not img.isNull()


def test_navigation_sounds_follow_preview_keys(tmp_path, qtbot):
    from PySide6.QtCore import Qt
    from mustard_studio.ui.canvas import PreviewCanvas
    from mustard_studio.ui.controller import ProjectController
    ctl = ProjectController()
    ctl.set_project(ThemeProject.open(make_theme(tmp_path / "s", {"scheme/default.ini": "[font]\n"})))
    c = PreviewCanvas(ctl)
    qtbot.addWidget(c)
    c._preview_key(Qt.Key_Space)
    assert c.sounds.last == "info_open"
    c._preview_key(Qt.Key_B)
    assert c.sounds.last == "info_close"
    c.sounds.enabled = False
    assert c.sounds.play("navigate") is False


def test_exact_centre_gets_strong_guides(tmp_path, qtbot):
    from PySide6.QtCore import QRectF
    from mustard_studio.ui.canvas import PreviewCanvas
    from mustard_studio.ui.controller import ProjectController
    ctl = ProjectController()
    ctl.set_project(ThemeProject.open(make_theme(tmp_path / "g", {"scheme/default.ini": "[font]\n"})))
    c = PreviewCanvas(ctl)
    qtbot.addWidget(c)
    W, H = ctl.resolver.width, ctl.resolver.height
    c._snap_lines = [("v", W / 2)]
    c._mark_centred(QRectF(W / 2 - 50, 10, 100, 40))
    assert ("vc", W / 2) in c._snap_lines and ("v", W / 2) not in c._snap_lines
    assert not any(k == "hc" for k, _v in c._snap_lines)
    c._snap_lines = []
    c._mark_centred(QRectF(W / 2 - 49, H / 2 - 20, 100, 40))
    assert c._snap_lines == [("hc", H / 2)]
    c.grab()      # paints the lines without errors


def test_sound_button_shows_mute_state(qtbot):
    from mustard_studio.ui.main_window import MainWindow
    w = MainWindow()
    qtbot.addWidget(w)
    assert not w.btn_sounds.isCheckable()          # a plain button: only the icon changes
    w.a_sounds.trigger()                  # mute (the header button is disabled until a theme is open)
    assert not w.a_sounds.isChecked() and w.a_sounds.iconText() == "Muted"
    assert w.canvas.sounds.enabled is False
    w.a_sounds.trigger()                  # on again
    assert w.a_sounds.iconText() == "Sounds on" and w.canvas.sounds.enabled


def test_short_sounds_are_padded_for_playback(tmp_path, monkeypatch):
    import wave
    from mustard_studio.ui.media import MIN_SOUND_SECONDS, playable_wav
    short = tmp_path / "navigate.wav"
    with wave.open(str(short), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(44100)
        w.writeframes(b"\x10\x00" * 2 * 800)                 # about 18 ms
    padded = playable_wav(str(short))
    assert padded != str(short)
    with wave.open(padded, "rb") as w:
        assert w.getnframes() >= int(44100 * MIN_SOUND_SECONDS) - 1
        assert w.readframes(800) == b"\x10\x00" * 2 * 800    # the sound itself is unchanged
    long = tmp_path / "startup.wav"
    with wave.open(str(long), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
        w.writeframes(bytes(2 * 8000))
    assert playable_wav(str(long)) == str(long)
    junk = tmp_path / "bad.wav"
    junk.write_bytes(b"not a wav")
    assert playable_wav(str(junk)) == str(junk)
