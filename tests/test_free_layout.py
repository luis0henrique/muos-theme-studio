"""Phase 4: free layouts (layout/<screen>.json) and the highlight zoom, checked against grid_layout.c."""
import json
import shutil
from pathlib import Path

import pytest
from conftest import TEMPLATE, make_theme
from PySide6.QtCore import QRectF

from mustard_studio.core import layout_json
from mustard_studio.core.layout_switch import FREE, GRID, LIST, STYLE, current_layout, plan_layout
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

OFFICIAL = Path(__file__).resolve().parent / "fixtures" / "mustardos_official"
LAUNCH = ["explore", "collection", "history", "apps", "info", "config", "reboot", "shutdown"]

# Appendix B.1 of the handover (MustardOS 2612 format)
B1 = """{
  "mode": "items",
  "focus_zoom": 110,
  "label": "below",
  "radius_pct": 20,
  "items": {
    "explore":    { "x": 20,  "y": 20,  "w": 320, "h": 200 },
    "collection": { "x": 360, "y": 20,  "w": 150, "h": 95 },
    "history":    { "x": 360, "y": 125, "w": 150, "h": 95 },
    "apps":       { "x": 530, "y": 20,  "w": 150, "h": 200 },
    "info":       { "x": 20,  "y": 240, "w": 150, "h": 120, "angle": -3 },
    "config":     { "x": 190, "y": 240, "w": 150, "h": 120 },
    "reboot":     { "x": 360, "y": 240, "w": 150, "h": 120, "opacity": 200 },
    "shutdown":   { "x": 530, "y": 240, "w": 150, "h": 120, "opacity": 200 }
  }
}
"""
GRID_INI = "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 2\nLOCATION_X = 10\nLOCATION_Y = 50\nCELL_WIDTH = 100\nCELL_HEIGHT = 90\n"


def render(p, w=720, h=720, **opts):
    from mustard_studio.preview.renderer import RenderOptions, render_to_image
    from mustard_studio.preview.screens import Navigator
    r = ThemeResolver(p, w, h)
    img, res = render_to_image(r, Navigator(), RenderOptions(**opts))
    return img, {e.id: e for e in res.elements}, r


def theme(tmp_path, files):
    return ThemeProject.open(make_theme(tmp_path / "t", files))


def test_appendix_b_renders_with_the_right_geometry(qapp, tmp_path):
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": B1})
    _img, els, r = render(p)
    panel = els["grid"].rect
    assert (panel.left(), panel.top()) == (10, 50)
    data = json.loads(B1)["items"]
    for name in LAUNCH:
        e = data[name]
        assert els[f"grid.cell.{name}"].rect == QRectF(10 + e["x"], 50 + e["y"], e["w"], e["h"]), name
    explore = layout_json.resolve_entry(data["explore"], json.loads(B1), 100, 90, 10)
    assert explore.radius == 100 * 20 // 100 and explore.label == "below"        # radius_pct of min(w, h) / 2
    assert current_layout(r, "muxlaunch") == FREE
    assert "Placed by layout/muxlaunch.json" in els["grid.cell.explore"].note


def test_lookup_order_and_invalid_files(qapp, tmp_path):
    one = '{"mode": "items", "items": {"explore": {"x": 1}}}'
    two = '{"mode": "items", "items": {"explore": {"x": 2}}}'
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": one,
                         "720x720/layout/muxlaunch.json": two, "alternate/Alt/layout/muxlaunch.json": "{ broken",
                         "alternate/Alt.ini": "", "active.txt": "Alt"})
    r = ThemeResolver(p, 720, 720)
    assert r.alternative == "Alt"
    src = layout_json.find_layout(r, "muxlaunch")
    assert src.ref == "720x720/layout/muxlaunch.json"              # resolution folder first; invalid file skipped
    p.delete("720x720/layout/muxlaunch.json")
    assert layout_json.find_layout(ThemeResolver(p, 720, 720), "muxlaunch").ref == "layout/muxlaunch.json"
    # theme.json "modules.<screen>.layout" is the last place looked at
    q = theme(tmp_path / "q", {"theme.json": json.dumps({"modules": {"muxlaunch": {
        "scheme": {"grid": {"COLUMN_COUNT": 4, "ROW_COUNT": 2}}, "layout": {"mode": "items", "focus_zoom": 108}}}})})
    src = layout_json.find_layout(ThemeResolver(q, 640, 480), "muxlaunch")
    assert (src.ref, src.module, src.focus_zoom, src.target) == ("theme.json", "muxlaunch", 108,
                                                                 "theme.json#modules/muxlaunch")


def test_one_button_size_changes_only_that_button(qapp, tmp_path):
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": B1})
    _img, before, _r = render(p)
    p.scheme_set("layout/muxlaunch.json", "layout/items/collection", "w", "180")
    _img, after, _r = render(p)
    for name in LAUNCH:
        b, a = before[f"grid.cell.{name}"].rect, after[f"grid.cell.{name}"].rect
        assert (a.width() == 180) if name == "collection" else (a == b), name
    text = p.get_text("layout/muxlaunch.json")
    diff = [(x, y) for x, y in zip(B1.splitlines(), text.splitlines()) if x != y]
    assert diff == [('    "collection": { "x": 360, "y": 20,  "w": 150, "h": 95 },',
                     '    "collection": { "x": 360, "y": 20,  "w": 180, "h": 95 },')]


def test_canvas_geometry_writes_the_layout_entry(qapp, tmp_path):
    from mustard_studio.preview.elements import KeyBinding
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": B1})
    _img, els, _r = render(p)
    cell = els["grid.cell.apps"]
    assert all(isinstance(b, KeyBinding) and b.target == "layout/muxlaunch.json" for b in cell.x + cell.w)
    assert [b.base for b in cell.x + cell.y + cell.w + cell.h] == [530, 20, 150, 200]


def test_zoom_shows_in_preview_mode_only(qapp, tmp_path):
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": B1})
    edit, els, _r = render(p)
    prev, _els, _r = render(p, preview=True)
    explore = els["grid.cell.explore"].rect             # highlighted item; 110 % grows it by 16 px each side
    outside = (int(explore.right()) + 8, int(explore.center().y()))
    assert edit.pixel(*outside) != prev.pixel(*outside)
    far = (5, 700)
    assert edit.pixel(*far) == prev.pixel(*far)


def test_switch_to_free_keeps_every_cell_where_it_was(qapp, tmp_path):
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI})
    _img, grid_els, r = render(p, 640, 480)
    plan = plan_layout(r, "muxlaunch", FREE, items=LAUNCH)
    assert list(plan.new_files) == ["layout/muxlaunch.json"] and not plan.changes
    plan.apply(p)
    _img, free_els, r = render(p, 640, 480)
    assert current_layout(r, "muxlaunch") == FREE
    for name in LAUNCH:
        assert free_els[f"grid.cell.{name}"].rect == grid_els[f"grid.cell.{name}"].rect, name
    assert json.loads(p.get_text("layout/muxlaunch.json"))["mode"] == "items"
    # back to a grid: the layout file goes, so the device shows the grid again
    plan = plan_layout(r, "muxlaunch", GRID)
    assert plan.delete_files == ["layout/muxlaunch.json"]
    plan.apply(p)
    assert not p.exists("layout/muxlaunch.json") and current_layout(ThemeResolver(p, 640, 480), "muxlaunch") == GRID


def test_switch_to_free_from_a_list_makes_a_grid_that_fits_every_item(qapp, tmp_path):
    p = theme(tmp_path, {"scheme/muxlaunch.ini": "[grid]\nCOLUMN_COUNT = 0\nCELL_WIDTH = 100\nCELL_HEIGHT = 90\n"})
    r = ThemeResolver(p, 640, 480)
    plan = plan_layout(r, "muxlaunch", FREE, items=LAUNCH)
    assert ("scheme/muxlaunch.ini", "grid", "COLUMN_COUNT", "4") in plan.changes
    plan.apply(p)
    r = ThemeResolver(p, 640, 480)
    assert current_layout(r, "muxlaunch") == FREE
    assert set(json.loads(p.get_text("layout/muxlaunch.json"))["items"]) == set(LAUNCH)
    with pytest.raises(ValueError):
        plan_layout(r, "muxplore", FREE, items=["folder"])


def test_official_theme_layout_in_theme_json(qapp, tmp_path):
    shutil.copytree(OFFICIAL, tmp_path / "M")
    p = ThemeProject.open(tmp_path / "M")
    r = ThemeResolver(p, 720, 720)
    assert current_layout(r, "muxlaunch") == STYLE             # it names the Grid menu style
    plan = plan_layout(r, "muxlaunch", FREE, items=LAUNCH)
    assert list(plan.new_files) == ["720x720/layout/muxlaunch.json"]
    plan.apply(p)
    assert current_layout(ThemeResolver(p, 720, 720), "muxlaunch") == FREE
    assert current_layout(ThemeResolver(p, 640, 480), "muxlaunch") != FREE      # pixels are per resolution


def test_export_contains_the_layout_file(tmp_path):
    from mustard_studio.core.export import ExportOptions, export_files
    p = theme(tmp_path, {"scheme/muxlaunch.ini": GRID_INI, "layout/muxlaunch.json": B1})
    assert "layout/muxlaunch.json" in export_files(p, ExportOptions())


def test_ui_free_layout_drag_zoom_and_undo(qtbot, tmp_path):
    """Simple workspace: Free in one click, drag one item, set the zoom, undo each step."""
    from test_ui_scenarios import _open, _render, _window
    from mustard_studio.core.layout_switch import current_layout as cur
    src = tmp_path / "Grid.muxthm"
    src.write_bytes(TEMPLATE.read_bytes())
    w = _window(qtbot)
    w.set_workspace("simple")
    _open(qtbot, w, src)
    _render(qtbot, w)
    before = {e.id: QRectF(e.rect) for e in w.ctl.elements if e.id.startswith("grid.cell.")}
    panel = w.screen_panel
    assert panel.mode_buttons["free"].isEnabled()
    panel.mode_buttons["free"].click()
    _render(qtbot, w)
    assert cur(w.ctl.resolver, "muxlaunch") == "free" and panel.mode_buttons["free"].isChecked()
    after = {e.id: e.rect for e in w.ctl.elements if e.id.startswith("grid.cell.")}
    assert after == before
    assert panel.zoom.isVisible()
    # move and resize one item through the canvas geometry path
    cell = next(e for e in w.ctl.elements if e.id == "grid.cell.apps")
    new = QRectF(cell.rect.left() + 30, cell.rect.top() + 10, cell.rect.width() + 20, cell.rect.height())
    assert w.canvas.apply_geometry(cell, cell.rect, new)
    _render(qtbot, w)
    moved = {e.id: e.rect for e in w.ctl.elements if e.id.startswith("grid.cell.")}
    assert moved["grid.cell.apps"] == new
    assert all(moved[k] == before[k] for k in before if k != "grid.cell.apps")
    # highlight zoom: one step, sets the animation time when it is 0
    panel.zoom.setValue(115)
    r = w.ctl.resolver
    from mustard_studio.core.layout_json import find_layout
    assert find_layout(r, "muxlaunch").focus_zoom == 115
    assert int(r.value("muxlaunch", "grid", "CELL_ANIMATION_TIME")) > 0
    w.ctl.undo.undo()
    assert find_layout(w.ctl.resolver, "muxlaunch").focus_zoom == 0
    w.ctl.undo.undo()                       # the drag
    w.ctl.undo.undo()                       # the switch to Free
    assert cur(w.ctl.resolver, "muxlaunch") != "free"
