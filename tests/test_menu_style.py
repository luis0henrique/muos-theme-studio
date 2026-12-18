"""Phase 6: main menu styles ([misc] MENU_STYLE_NAME), their adjustments and the switcher."""
import json
from types import SimpleNamespace

import pytest
from conftest import make_theme
from PySide6.QtCore import QRectF

from mustard_studio.core import menu_style as ms
from mustard_studio.core.features import BY_ID, PROBLEM, UNUSED, USED, Scan
from mustard_studio.core.layout_switch import (CAROUSEL, FREE, GRID, LIST, STYLE, current_layout, free_layout,
                                               plan_layout, plan_style)
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

GRID_INI = "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 2\nLOCATION_X = 10\nLOCATION_Y = 50\nCELL_WIDTH = 100\nCELL_HEIGHT = 90\n"
NAMED = "[misc]\nMENU_STYLE_NAME = {}\n"
LAUNCH = "640x480/scheme/muxlaunch.ini"
FREE_JSON = '{"mode": "items", "items": {"explore": {"x": 5, "y": 5, "w": 90, "h": 90}}}'


def theme(tmp_path, files=None):
    return ThemeProject.open(make_theme(tmp_path / "t", {LAUNCH: GRID_INI, **(files or {})}))


def resolver(p, alternative=None):
    return ThemeResolver(p, 640, 480, None, alternative)


def render(r, index=0, **opts):
    from mustard_studio.preview.renderer import RenderOptions, render_to_image
    from mustard_studio.preview.screens import Navigator
    nav = Navigator()
    nav.index = index
    return render_to_image(r, nav, RenderOptions(**opts), scale_to_device=False)


# ----------------------------------------------------------------- geometry
def test_geometry_follows_the_frontend_formulas():
    flat = {("header", "HEADER_HEIGHT"): 40, ("footer", "FOOTER_HEIGHT"): 40}

    def value(s, k):
        return flat.get((s, k), 0)
    # orbit: nine slots, the highlighted one min(H*0.28, W*0.16) wide, centred on W/2
    orbit = ms.build("orbit", value, 640, 480)
    slots = orbit.layout["slots"]
    assert orbit.slots and len(slots) == 9 and slots[4]["w"] == 102
    assert slots[3]["w"] == slots[5]["w"] < 102
    assert slots[3]["rotate_y"] == -slots[5]["rotate_y"] != 0
    # tiles: two columns of (640 - 2*38.4 - 3*9.6) / 4 plus one gap
    tiles = list(ms.build("tiles", value, 640, 480).layout["items"].values())
    assert len(tiles) == 8 and tiles[0]["w"] in (276, 277) and tiles[2]["w"] in (133, 134)
    # slices: five-degree steps are visible in the lean, height * tan(slant)
    slices = ms.build("slices", value, 640, 480, {"slant": 45})
    assert slices.layout["slant"] == 480


@pytest.mark.parametrize("key", list(ms.STYLES))
@pytest.mark.parametrize("size", [(640, 480), (1280, 720), (720, 720)])
def test_every_style_builds_at_every_shape(key, size):
    st = ms.build(key, lambda _s, _k: 0, *size)
    assert st.title and (st.layout is None) == (key == "list")
    assert set(st.numbers) == {n.key for n in ms.NUMBERS if n.option in ms.OFFERED[key]}


def test_adjustments_change_the_geometry():
    def width(tweaks):
        return ms.build("grid", lambda s, k: {"HEADER_HEIGHT": 40, "FOOTER_HEIGHT": 40}.get(k, 0), 640, 480,
                        tweaks).layout["items"]["explore"]["w"]
    assert width({"size_pct": 60}) < width({}) == width({"size_pct": 100})


def test_names():
    assert ms.canonical("theme") == "" == ms.canonical("no such style") == ms.canonical(None)
    assert all(ms.canonical(k) == k for k in ms.STYLES)


@pytest.mark.parametrize("key", list(ms.STYLES))
def test_every_style_renders(qapp, tmp_path, key):
    _img, res = render(resolver(theme(tmp_path, {LAUNCH: GRID_INI + NAMED.format(key)})))
    assert res.style.key == key
    assert any(e.kind == ("item" if key == "list" else "cell") for e in res.elements)


def test_tilt_projection():
    from mustard_studio.preview.renderer import tilt_projection
    cell = QRectF(0, 0, 100, 100)

    def entry(**kw):
        return SimpleNamespace(**{"rotate_x": 0, "rotate_y": 0, "angle": 0, "perspective": 0, "depth": 0, **kw})
    flat = tilt_projection(cell, entry())
    assert (flat(0, 0).x(), flat(100, 100).y()) == pytest.approx((0, 100))
    turned = tilt_projection(cell, entry(rotate_y=40))
    left = turned(0, 100).y() - turned(0, 0).y()
    right = turned(100, 100).y() - turned(100, 0).y()
    assert left != pytest.approx(right) and turned(100, 0).x() - turned(0, 0).x() < 100


# ---------------------------------------------------------------- switching
def test_switching_to_a_style_and_back(tmp_path):
    p = theme(tmp_path, {"640x480/layout/muxlaunch.json": FREE_JSON})
    r = resolver(p)
    assert current_layout(r, "muxlaunch") == FREE
    plan = plan_style(r, "dock")
    assert plan.files == [LAUNCH]
    plan.apply(p)
    r = resolver(p)
    assert current_layout(r, "muxlaunch") == STYLE and ms.named_style(r) == "dock"
    assert free_layout(r, "muxlaunch") is None
    assert p.exists("640x480/layout/muxlaunch.json")          # the theme's own layout stays underneath
    assert plan_style(r, "dock").empty
    plan_layout(r, "muxlaunch", GRID).apply(p)
    r = resolver(p)
    assert current_layout(r, "muxlaunch") == GRID
    assert "MENU_STYLE_NAME" not in p.get_text(LAUNCH)


@pytest.mark.parametrize("mode", [LIST, GRID, CAROUSEL])
def test_every_mode_leaves_the_style_in_all_layers(tmp_path, mode):
    p = theme(tmp_path, {LAUNCH: GRID_INI + NAMED.format("dock"), "alternate/Blue.ini": NAMED.format("fan")})
    r = resolver(p, "Blue")
    assert ms.named_style(r) == "fan"
    plan = plan_layout(r, "muxlaunch", mode)
    assert {LAUNCH, "alternate/Blue.ini"} <= set(plan.files)
    plan.apply(p)
    assert current_layout(resolver(p, "Blue"), "muxlaunch") == mode


def test_unknown_style_is_refused(tmp_path):
    with pytest.raises(ValueError):
        plan_style(resolver(theme(tmp_path)), "nope")


# -------------------------------------------------------------- adjustments
def test_adjustments_file_comes_and_goes(tmp_path):
    p = theme(tmp_path, {LAUNCH: GRID_INI + NAMED.format("dock")})
    rel, text = ms.save_tweaks(resolver(p), "dock", {"size_pct": 120})
    assert rel == "theme.json"
    assert json.loads(text) == {"modules": {"muxlaunch": {"styles": {"dock": {"size_pct": 120}}}}}
    p.set_text(rel, text)
    r = resolver(p)
    assert not r.uses_json()                    # the theme still keeps its colours in INI files
    assert ms.find_tweaks(r, "dock") == ("theme.json", {"size_pct": 120})
    assert ms.save_tweaks(r, "dock", {"size_pct": 120}) is None
    assert ms.save_tweaks(r, "dock", {}) == ("theme.json", None)


def test_adjustments_keep_the_rest_of_theme_json(tmp_path):
    before = {"scheme": {"grid": {"ROW_COUNT": 2}},
              "modules": {"muxlaunch": {"styles": {"dock": {"size_pct": 120, "slots": {"0": {"dx": 4}}}}}}}
    p = theme(tmp_path, {"theme.json": json.dumps(before, indent=2)})
    r = resolver(p)
    assert r.uses_json()
    _rel, text = ms.save_tweaks(r, "dock", {"slots": {"0": {"dx": 4}}})
    del before["modules"]["muxlaunch"]["styles"]["dock"]["size_pct"]
    assert json.loads(text) == before


# --------------------------------------------------------------- navigation
def test_navigation():
    def st(key):
        return ms.build(key, lambda _s, _k: 0, 640, 480)
    cells = {i: (i % 4 * 100, i // 4 * 100, i % 4 * 100 + 90, i // 4 * 100 + 90) for i in range(8)}
    assert ms.navigate(st("grid"), 0, 8, 1, 0, cells) == 1
    assert ms.navigate(st("grid"), 1, 8, 0, 1, cells) == 5
    assert ms.navigate(st("grid"), 3, 8, 1, 0, cells) == 0       # wraps inside the row
    assert ms.navigate(st("carousel"), 7, 8, 1, 0, {}) == 0
    assert ms.navigate(st("paged"), 2, 8, 0, 1, {}) == 2
    assert ms.navigate(st("list"), 2, 8, 1, 0, {}) == 2


# ----------------------------------------------------------------- features
def test_feature_status(tmp_path):
    def state(name):
        p = theme(tmp_path / name, {LAUNCH: GRID_INI + NAMED.format(name)})
        return BY_ID["menu_style"].detect(Scan(p, resolver(p)))
    assert state("dock").status == USED and state("dock").note == ms.TITLES["dock"]
    assert state("theme").status == UNUSED
    assert state("wobbly").status == PROBLEM
    assert BY_ID["menu_style"].editable and BY_ID["style_tweaks"].editable


# ----------------------------------------------------------------------- UI
@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    from mustard_studio.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self: True)
    root = make_theme(tmp_path / "t", {LAUNCH: GRID_INI})
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1200, 800)
    w.show()
    w.open_path(str(root))
    qtbot.waitUntil(lambda: w.ctl.project is not None and bool(w.ctl.elements))
    return w


def settle(win, qtbot, style):
    qtbot.waitUntil(lambda: (win.ctl.menu_style.key if win.ctl.menu_style else "") == style)


def test_picker_is_one_undo_step(win, qtbot):
    ctl, panel = win.ctl, win.screen_panel
    before = {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()}
    assert panel.switch(STYLE)
    settle(win, qtbot, "carousel")
    assert panel.styles.currentData() == "carousel" and not panel.styles.isHidden()
    assert panel.switch_style("dock")
    settle(win, qtbot, "dock")
    ctl.undo.undo()
    settle(win, qtbot, "carousel")
    ctl.undo.undo()
    settle(win, qtbot, "")
    assert {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()} == before
    qtbot.waitUntil(panel.styles.isHidden)
    ctl.screen_jump("muxapp")
    qtbot.waitUntil(lambda: not panel.mode_buttons[STYLE].isEnabled())


def test_dpad_moves_through_a_style(win, qtbot):
    ctl = win.ctl
    win.screen_panel.switch_style("grid")
    settle(win, qtbot, "grid")
    ctl.nav.index = 0
    ctl.move_focus(0, 1)
    assert ctl.nav.index == 4
    ctl.move_focus(1, 0)
    assert ctl.nav.index == 5


def test_adjust_dialog(win, qtbot):
    from mustard_studio.ui.dialogs.menu_style import StyleDialog
    ctl = win.ctl
    win.screen_panel.switch_style("grid")
    settle(win, qtbot, "grid")
    before = {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()}
    d = StyleDialog(ctl, win)
    qtbot.addWidget(d)
    assert d.plan().empty
    d._set("size_pct", 80, 100)
    names = d.rows["option/names"][0][1]
    names.setCurrentIndex(names.findData(1))
    names.activated.emit(names.currentIndex())
    assert not d.rows["name_x"][0][1].isEnabled()             # no name bar, nothing to place
    d.users.select("0")
    d.accept()
    data = json.loads(ctl.project.get_text("theme.json"))["modules"]["muxlaunch"]["styles"]["grid"]
    assert data["size_pct"] == 80 and data["options"]
    assert ms.active(ctl.resolver).options["names"] == 1
    assert ctl.resolver.value("muxlaunch", "misc", "MENU_STYLE", -1) == 0
    ctl.undo.undo()
    assert {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()} == before


def test_resetting_the_dialog_removes_the_file(win, qtbot):
    from mustard_studio.ui.dialogs.menu_style import StyleDialog
    ctl = win.ctl
    win.screen_panel.switch_style("dock")
    settle(win, qtbot, "dock")
    for change in (lambda d: d._set("size_pct", 80, 100), lambda d: d._reset_all()):
        d = StyleDialog(ctl, win)
        qtbot.addWidget(d)
        change(d)
        d.accept()
    assert not ctl.project.exists("theme.json")


@pytest.mark.parametrize("key", list(ms.STYLES))
def test_dialog_and_icon_for_every_style(win, qtbot, key):
    from PySide6.QtGui import QColor

    from mustard_studio.ui.dialogs.menu_style import StyleDialog
    from mustard_studio.ui.style_icons import style_icon
    assert not style_icon(key, QColor("white"), QColor("red")).isNull()
    win.screen_panel.switch_style(key)
    settle(win, qtbot, key)
    d = StyleDialog(win.ctl, win)
    qtbot.addWidget(d)
    d._draw()
    assert d.plan().empty and not d.preview.pixmap().isNull()
