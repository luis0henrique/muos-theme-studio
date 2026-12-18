"""Phase 3: the Layout switcher (list / grid / carousel) writes the right keys to the right file."""
import shutil
from pathlib import Path

import pytest
from conftest import make_theme

from mustard_studio.core.layout_switch import (CAROUSEL, FREE, GRID, LIST, current_layout, mode_of, plan_layout,
                                               scope_policy)
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

OFFICIAL = Path(__file__).resolve().parent / "fixtures" / "mustardos_official"


def apply(p, plan):
    for target, sec, key, val in plan.changes:
        p.scheme_set(target, sec, key, val)


@pytest.mark.parametrize("cols,rows,mode", [(0, 2, LIST), (4, 0, LIST), (4, 2, GRID), (5, 1, CAROUSEL),
                                            (1, 3, CAROUSEL), (4, 1, GRID), (1, 1, GRID), (3, 3, GRID)])
def test_mode_rules_match_the_frontend(cols, rows, mode):
    assert mode_of(cols, rows) == mode


def test_ini_theme_switches_only_the_main_menu(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/default.ini": "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 3\n",
        "scheme/muxlaunch.ini": "[header]\nHEADER_TEXT = FFFFFF\n",
    }))
    r = ThemeResolver(p, 640, 480)
    assert current_layout(r, "muxlaunch") == GRID
    for mode in (LIST, CAROUSEL, GRID):
        plan = plan_layout(ThemeResolver(p, 640, 480), "muxlaunch", mode)
        assert plan.files == ["scheme/muxlaunch.ini"]
        apply(p, plan)
        r = ThemeResolver(p, 640, 480)
        assert current_layout(r, "muxlaunch") == mode
        assert current_layout(r, "muxplore") == GRID           # other screens untouched
    assert p.get_text("scheme/default.ini") == "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 3\n"


def test_json_theme_writes_the_screen_section(tmp_path):
    shutil.copytree(OFFICIAL, tmp_path / "M")
    p = ThemeProject.open(tmp_path / "M")
    r = ThemeResolver(p, 720, 720)
    assert scope_policy(r, "screen") == "json-screen"
    assert current_layout(r, "muxlaunch") == GRID
    plan = plan_layout(r, "muxlaunch", CAROUSEL)
    assert {t for t, *_ in plan.changes} == {"720x720/theme.json#modules/muxlaunch"}
    apply(p, plan)
    r = ThemeResolver(p, 720, 720)
    assert current_layout(r, "muxlaunch") == CAROUSEL and r.value("muxlaunch", "grid", "COLUMN_COUNT") == 5
    plan = plan_layout(r, "muxlaunch", GRID, 3, 2)
    apply(p, plan)
    assert counts_of(p, 720, 720) == (3, 2)


def counts_of(p, w, h):
    r = ThemeResolver(p, w, h)
    return r.value("muxlaunch", "grid", "COLUMN_COUNT"), r.value("muxlaunch", "grid", "ROW_COUNT")


def test_a_hiding_layer_receives_the_write(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/muxlaunch.ini": "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 2\n",
        "alternate/Dark.ini": "[grid]\nCOLUMN_COUNT = 4\n",
        "active.txt": "Dark",
    }))
    plan = plan_layout(ThemeResolver(p, 640, 480), "muxlaunch", LIST)
    assert plan.changes == [("alternate/Dark.ini", "grid", "COLUMN_COUNT", "0")] and plan.notes
    apply(p, plan)
    assert current_layout(ThemeResolver(p, 640, 480), "muxlaunch") == LIST


def test_carousel_count_is_odd_and_a_free_layout_needs_a_grid(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {"scheme/muxlaunch.ini": "[grid]\nCOLUMN_COUNT = 0\n",
                                                      "layout/muxlaunch.json": '{"mode": "items"}'}))
    r = ThemeResolver(p, 640, 480)
    assert current_layout(r, "muxlaunch") == LIST          # the frontend reads layouts only for grids
    plan = plan_layout(r, "muxlaunch", CAROUSEL, 4)
    assert ("scheme/muxlaunch.ini", "grid", "COLUMN_COUNT", "5") in plan.changes
    apply(p, plan)
    assert current_layout(ThemeResolver(p, 640, 480), "muxlaunch") == FREE
