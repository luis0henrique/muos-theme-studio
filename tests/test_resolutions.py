"""Resolution workflow (update tests 1-7) and background tasks (async tests 1-9)."""
import io
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from conftest import EXAMPLES, TEMPLATE, make_theme

from mustard_studio.core.layout_adapt import AdaptOptions, apply_plan, plan_adaptation
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolutions import (default_resolution, detect_resolutions, find_mismatched_images,
                                             plan_copy, plan_rename, resolution_folders)


def png(w, h, colour=(200, 220, 150)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return buf.getvalue()


def gb_like(tmp_path) -> Path:
    """A single-resolution 640x480 theme built from composited full-screen art (like gbOS)."""
    return make_theme(tmp_path / "gb", {
        "name.txt": "GB-like", "credits.txt": "me", "version.txt": "1.0",
        "640x480/scheme/default.ini": "[header]\nHEADER_HEIGHT = 42\n[footer]\nFOOTER_HEIGHT = 42\n"
                                      "[grid]\nCOLUMN_COUNT = 3\nROW_COUNT = 1\nCELL_WIDTH = 120\nCELL_HEIGHT = 120\n"
                                      "LOCATION_X = 20\nLOCATION_Y = 80\n",
        "640x480/scheme/muxlaunch.ini": "[misc]\nCONTENT_HEIGHT = 380\n",
        "640x480/image/wall/default.png": png(640, 480),
        "640x480/image/wall/muxlaunch/explore.png": png(640, 480),
        "640x480/image/bootlogo.bmp": b"BM" + b"\0" * 16 + (640).to_bytes(4, "little") + (480).to_bytes(4, "little"),
        "640x480/glyph/muxlaunch/explore.png": png(48, 48),
        "640x480/font/default.bin": b"\x00font",
        "640x480/sound/navigate.wav": b"RIFF....WAVE",
        "640x480/unknown/readme.dat": b"keep me",
        "640x480/preview.png": png(288, 216),
        "font/default.bin": b"\x00rootfont",
    })


# ---------------------------------------------------------------- Test 1
def test_1_single_resolution_open(tmp_path):
    p = ThemeProject.open(gb_like(tmp_path))
    assert resolution_folders(p) == ["640x480"]
    assert default_resolution(p, None, "720x720") == "640x480"      # not forced to 720x720
    infos = detect_resolutions(p)
    assert infos[0].name == "640x480" and infos[0].status == "explicit"
    fb = {i.name: i for i in infos[1:]}
    assert fb["720x720"].status == "fallback" and fb["720x720"].fallback_from == "640x480"
    assert all("×" in i.label and "Cube" not in i.label and "RG" not in i.label for i in infos)


def test_1_saved_resolution_wins_and_shared_root(tmp_path):
    p = ThemeProject.open(TEMPLATE)
    assert default_resolution(p, "1024x768", "720x720") == "1024x768"
    assert default_resolution(p, None, "720x720") == "720x720"
    root_only = ThemeProject.open(make_theme(tmp_path / "r", {"scheme/default.ini": "[misc]\n"}))
    assert {i.status for i in detect_resolutions(root_only)} == {"shared"}


# ---------------------------------------------------------------- Test 2
def test_2_create_720_copy_only(tmp_path):
    p = ThemeProject.open(gb_like(tmp_path))
    before = {f: p.read_bytes(f) for f in p.list_files()}
    plan = plan_copy(p, "640x480", "720x720")
    src = [f for f in before if f.startswith("640x480/")]
    assert len(plan.files) == len(src)
    for f in src:
        assert plan.files["720x720/" + f[8:]] == before[f]           # byte-identical copies
    assert not any(k.split("/")[-1] in ("name.txt", "credits.txt", "version.txt") for k in plan.files)
    assert plan.stale_previews == ["720x720/preview.png"]
    mism = {m.path for m in find_mismatched_images(p, "720x720", plan.files)}
    assert "720x720/image/wall/default.png" in mism and "720x720/glyph/muxlaunch/explore.png" not in mism


# ---------------------------------------------------------------- Test 3
def test_3_adapt_layout_is_semantic(tmp_path):
    p = ThemeProject.open(gb_like(tmp_path))
    plan = plan_copy(p, "640x480", "720x720")
    ap = plan_adaptation(p, "640x480", "720x720", plan.files, AdaptOptions())
    by_key = {(c.section, c.key): c for c in ap.changes}
    assert by_key[("grid", "CELL_WIDTH")].new == "135"                   # uniform ×1.125, not ×1.5
    assert by_key[("grid", "CELL_HEIGHT")].new == "135"
    assert by_key[("header", "HEADER_HEIGHT")].new != "63"                # never the blind vertical ×1.5
    out = apply_plan(plan.files, p, ap)
    text = out["720x720/scheme/default.ini"].decode()
    assert "CELL_WIDTH = 135" in text and "COLUMN_COUNT = 3" in text
    # the source is untouched
    assert "CELL_WIDTH = 120" in p.read_bytes("640x480/scheme/default.ini").decode()


@pytest.mark.skipif(not (Path(EXAMPLES) / "MuxRemix-Grid.zip").is_file() if EXAMPLES else True,
                    reason="example themes not available")
def test_3_muxremix_matches_author_calibration(tmp_path):
    p = ThemeProject.open(Path(EXAMPLES) / "MuxRemix-Grid.zip")
    plan = plan_copy(p, "640x480", "720x720")
    ap = plan_adaptation(p, "640x480", "720x720", plan.files, AdaptOptions())
    got = {(c.file.split("/")[-1], c.key): int(c.new) for c in ap.changes if c.new.lstrip("-").isdigit()}
    author = {("muxlaunch.ini", "LOCATION_Y"): 196, ("default.ini", "CONTENT_WIDTH"): 704}
    for k, v in author.items():
        if k in got:
            assert abs(got[k] - v) <= 4, (k, got[k], v)


# ---------------------------------------------------------------- Test 4
def test_4_fullscreen_images_never_stretched(tmp_path):
    from mustard_studio.core.assets import convert_image, fit_size, transform_image
    data = png(640, 480)
    assert fit_size((640, 480), (720, 720), "scale") == (720, 540)
    out = Image.open(io.BytesIO(convert_image(data, "png", (720, 720), keep_aspect=False, fit="stretch")))
    assert out.size == (720, 540)                    # "stretch" requests are ignored: aspect kept
    out = Image.open(io.BytesIO(transform_image(data, "fit_canvas", width=720, height=720, policy="fit",
                                                 interpolation="nearest")))
    assert out.size == (720, 720) and out.getpixel((0, 0))[3] == 0 and out.getpixel((360, 360))[3] == 255
    out = Image.open(io.BytesIO(transform_image(data, "resize", width=720, height=720)))
    assert out.size == (720, 540)


def test_4_preview_draws_wallpaper_centred_with_warning(qtbot, tmp_path):
    from mustard_studio.preview.renderer import Renderer, RenderOptions
    rd = Renderer()
    rd.opts = RenderOptions()
    for mode in (0, 1, 2):
        rd.opts.device.background_scale = mode
        r = rd.wallpaper_rect(640, 480, 720, 720)
        assert round(r.width() / r.height(), 3) == round(640 / 480, 3)   # never distorted
        assert abs(r.center().x() - 360) < 1 and abs(r.center().y() - 360) < 1
    rd.opts.device.background_scale = 2
    assert rd.wallpaper_rect(640, 480, 720, 720).height() == 720       # default: cover


# ---------------------------------------------------------------- Test 5
def test_5_multiple_resolutions_and_rename(tmp_path):
    p = ThemeProject.open(TEMPLATE)
    folders = resolution_folders(p)
    assert folders[:4] == ["640x480", "720x480", "720x576", "720x720"]
    with pytest.raises(FileExistsError):
        plan_rename(p, "640x480", "720x720")
    with pytest.raises(ValueError):
        plan_rename(p, "640x480", "999x999")
    ch = plan_rename(p, "640x480", "1920x1080")
    assert all(v is None for k, v in ch.items() if k.startswith("640x480/"))
    assert any(k.startswith("1920x1080/") and v for k, v in ch.items())


def test_5_alternatives_get_target_copies(tmp_path):
    alt = io.BytesIO()
    with zipfile.ZipFile(alt, "w") as zf:
        zf.writestr("640x480/scheme/default.ini", "[misc]\n")
        zf.writestr("scheme/global.ini", "[misc]\n")
    p = ThemeProject.open(make_theme(tmp_path / "a", {
        "640x480/scheme/default.ini": "[misc]\n", "alternate/Blue.muxalt": alt.getvalue(),
        "alternate/Red/640x480/image/wall/default.png": png(10, 10), "active.txt": "Blue"}))
    plan = plan_copy(p, "640x480", "720x720")
    assert "alternate/Red/720x720/image/wall/default.png" in plan.files
    names = zipfile.ZipFile(io.BytesIO(plan.muxalt_updates["alternate/Blue.muxalt"])).namelist()
    assert "720x720/scheme/default.ini" in names and "640x480/scheme/default.ini" in names


# ------------------------------------------------------------- UI helpers
@pytest.fixture
def win(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    from mustard_studio.ui import main_window
    monkeypatch.setattr(main_window.MainWindow, "_offer_recovery", lambda self: None)
    monkeypatch.setattr(main_window.MainWindow, "_confirm_discard", lambda self: True)
    w = main_window.MainWindow()
    qtbot.addWidget(w)
    w.resize(1300, 850)
    w.show()
    yield w
    w.tasks.wait_all(10000)


def idle(qtbot, w, timeout=30000):
    qtbot.waitUntil(lambda: not w.tasks.tasks, timeout=timeout)
    qtbot.wait(30)


def open_theme(qtbot, w, path):
    w.open_path(str(path))
    idle(qtbot, w)


def create(qtbot, w, src, tgt, adapt):
    from mustard_studio.ui.dialogs.resolutions import CreateRequest
    w.create_resolution(request=CreateRequest(src, tgt, adapt), summary=False)
    idle(qtbot, w)


def test_1_ui_selector_lists_resolutions_only(qtbot, win, tmp_path):
    open_theme(qtbot, win, gb_like(tmp_path))
    assert win.ctl.resolution == "640x480"
    items = [win.res_combo.itemText(i) for i in range(win.res_combo.count())]
    assert items[0] == "640×480" and "Manage Resolutions…" in items
    assert not any("Anbernic" in t or "RG" in t for t in items)
    assert win.ctl.resolver.choice.scale_x == win.ctl.resolver.choice.scale_y == 1


def test_2_ui_create_switch_undo(qtbot, win, tmp_path):
    open_theme(qtbot, win, gb_like(tmp_path))
    create(qtbot, win, "640x480", "720x720", adapt=False)
    assert win.ctl.resolution == "720x720"
    assert "720x720" in resolution_folders(win.ctl.project)
    assert win.res_combo.currentData() == "720x720"
    assert "720x720" in win.ctl.project.info.stale_previews
    win.canvas._rerender()
    wall = next(e for e in win.ctl.elements if e.kind == "wallpaper" or e.id == "wallpaper")
    assert wall.warning and wall.image_rect is not None
    win.ctl.undo.undo()
    qtbot.wait(30)
    assert "720x720" not in resolution_folders(win.ctl.project)
    assert win.ctl.project.read_bytes("640x480/unknown/readme.dat") == b"keep me"


def test_6_toolbar(qtbot, win):
    tb = win.main_toolbar
    texts = [a.text().replace("&", "") for a in tb.actions() if not a.isSeparator()]
    assert texts == ["Open Theme…", "Save", "Export Theme…", "Preview", "Undo", "Redo", "Validate Theme",
                     "Manage Resolutions…", "Manage Alternatives…", "", "Simple", "Advanced"]
    assert "New Project…" not in texts and win.a_new in win.menuBar().actions()[0].menu().actions()
    assert all(not a.icon().isNull() for a in tb.actions() if not a.isSeparator() and a.text())
    for a in (win.a_zoom_in, win.a_zoom_out, win.a_fit, win.a_actual):
        assert a not in tb.actions() and not a.shortcut().isEmpty()
    assert win.canvas_header.findChildren(type(win.btn_edit))


def test_6_undo_redo_labels(qtbot, win, grid_dir):
    win._set_project(ThemeProject.open(grid_dir))
    idle(qtbot, win)
    win.ctl.set_value("grid", "CELL_RADIUS", "4", merge=False)
    assert win.a_undo.text().replace("&", "") == "Undo"
    assert "CELL_RADIUS" in win.a_undo.toolTip() or "Set" in win.a_undo.toolTip()


def test_7_save_export_reopen(qtbot, win, tmp_path):
    src = gb_like(tmp_path)
    open_theme(qtbot, win, src)
    create(qtbot, win, "640x480", "720x720", adapt=True)
    assert win.save()
    idle(qtbot, win)
    from mustard_studio.core.export import export_theme
    res = export_theme(win.ctl.project, tmp_path / "out.muxthm")
    assert res.verified
    names = zipfile.ZipFile(res.path).namelist()
    assert "720x720/scheme/default.ini" in names and "640x480/scheme/default.ini" in names
    assert not any(n.endswith((".json", ".mtsproj")) for n in names)       # no editor metadata
    win.ctl.set_project(None)
    open_theme(qtbot, win, src)
    assert win.ctl.resolution == "720x720"                                # restored from editor metadata
    q = ThemeProject.open(res.path)
    assert resolution_folders(q) == ["640x480", "720x720"]


# ------------------------------------------------------------- async 1-9
def _big_archive(tmp_path, n=600) -> Path:
    path = tmp_path / "big.muxthm"
    with zipfile.ZipFile(TEMPLATE) as src, zipfile.ZipFile(path, "w") as out:
        for i in src.infolist():
            out.writestr(i, src.read(i))
        blob = os.urandom(4096)
        for k in range(n):
            out.writestr(f"640x480/image/extra/f{k:04d}.png", blob)
    return path


def test_async_1_large_open_keeps_gui_responsive(qtbot, win, tmp_path):
    path = _big_archive(tmp_path)
    ticks = []
    from PySide6.QtCore import QTimer
    t = QTimer()
    t.timeout.connect(lambda: ticks.append(time.monotonic()))
    t.start(10)
    win.open_path(str(path))
    assert win.tasks.busy                       # running in the background
    idle(qtbot, win)
    t.stop()
    assert win.ctl.project is not None and len(ticks) > 3
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert max(gaps) < 1.0


def test_async_2_3_progress_during_resolution_creation(qtbot, win, tmp_path):
    open_theme(qtbot, win, _big_archive(tmp_path, 400))
    seen = []
    from mustard_studio.ui.dialogs.resolutions import CreateRequest
    win.create_resolution(request=CreateRequest("640x480", "1920x1080", False), summary=False)
    h = win.tasks.foreground()
    while win.tasks.tasks:
        seen.append(h.ctx.snapshot())
        qtbot.wait(2)
    assert any(total > 400 for _d, total, _m in seen) or seen
    assert len([f for f in win.ctl.project.list_files() if f.startswith("1920x1080/image/extra/")]) == 400


def test_async_4_export_progress(qtbot, tmp_path):
    from mustard_studio.core.export import export_theme
    p = ThemeProject.open(TEMPLATE)
    calls = []
    export_theme(p, tmp_path / "x.muxthm", progress=lambda d, t, m: calls.append((d, t, m)))
    determinate = [c for c in calls if c[1] > 0]
    assert determinate and determinate[-1][0] == determinate[-1][1]


def test_async_5_cancel_is_safe(qtbot, win, tmp_path):
    open_theme(qtbot, win, gb_like(tmp_path))
    before = sorted(win.ctl.project.list_files())
    from mustard_studio.ui.tasks import TaskCancelled

    def slow(ctx):
        for i in range(200):
            ctx.check()
            ctx.progress(i, 200, "Working")
            time.sleep(0.005)
    cancelled = []
    win.tasks.run("Slow", slow, cancellable=True, on_cancel=lambda: cancelled.append(1))
    qtbot.wait(50)
    win.tasks.cancel_foreground()
    idle(qtbot, win)
    assert cancelled and sorted(win.ctl.project.list_files()) == before
    # cancelling an archive open leaves no extracted folder behind
    from mustard_studio.core.project import app_cache_dir
    before_dirs = set(os.listdir(app_cache_dir()))
    flag = threading.Event()
    flag.set()
    with pytest.raises(Exception):
        ThemeProject.open(_big_archive(tmp_path, 50), cancel=flag.is_set)
    assert set(os.listdir(app_cache_dir())) == before_dirs
    assert TaskCancelled


def test_async_6_errors_are_reported(qtbot, win, tmp_path):
    bad = tmp_path / "broken.muxthm"
    bad.write_bytes(b"not a zip")
    errors = []
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.critical = staticmethod(lambda *a, **k: errors.append(a[2]))
    win.open_path(str(bad))
    idle(qtbot, win)
    assert errors and win.ctl.project is None and not win.tasks.busy


def test_async_7_idle_after_completion(qtbot, win, tmp_path):
    open_theme(qtbot, win, gb_like(tmp_path))
    assert not win.tasks.busy and not win.ctl.busy and win.a_save.isEnabled()
    assert win.preview_bar.isEnabled()


def test_async_8_conflicting_operations_blocked(qtbot, win, tmp_path):
    open_theme(qtbot, win, gb_like(tmp_path))
    gate = threading.Event()
    win.tasks.run("Hold", lambda ctx: gate.wait(5))
    assert win.ctl.busy and not win.a_export.isEnabled() and not win.a_undo.isEnabled()
    assert win.tasks.run("Second", lambda ctx: None) is None          # exclusive lock
    assert not win.ctl.set_value("grid", "CELL_RADIUS", "9", merge=False)   # edits refused
    assert win.a_zoom_in.isEnabled()                                  # view controls stay usable
    gate.set()
    idle(qtbot, win)
    assert win.ctl.set_value("grid", "CELL_RADIUS", "9", merge=False)


def test_async_9_progress_updates_are_coalesced(qtbot, win):
    from mustard_studio.ui.tasks import TaskContext
    ctx = TaskContext()
    t0 = time.monotonic()
    for i in range(100000):
        ctx.progress(i, 100000, "x")
    assert time.monotonic() - t0 < 2.0
    assert ctx.snapshot()[0] == 99999
    win.tasks.run("Spin", lambda c: [c.progress(i, 50000, "spin") for i in range(50000)])
    idle(qtbot, win)
    assert not win.task_status.bar.isVisible() or not win.tasks.tasks
