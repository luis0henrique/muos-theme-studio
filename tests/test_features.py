"""Phase 2: the feature catalogue and its statuses."""
import json
from pathlib import Path

import pytest
from conftest import make_theme

from mustard_studio.core.features import BY_ID, FEATURES, GROUPS, PROBLEM, UNUSED, USED, detect_all
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

EXPECTED = json.loads((Path(__file__).resolve().parent / "fixtures" / "feature_status.json").read_text("utf-8"))


def states(path, w=640, h=480):
    p = ThemeProject.open(Path(path))
    return {f.id: st for f, st in detect_all(p, ThemeResolver(p, w, h))}


def test_catalogue_is_well_formed():
    assert len({f.id for f in FEATURES}) == len(FEATURES)
    assert {f.group for f in FEATURES} <= set(GROUPS)
    assert all(f.min_version in ("", "2612") for f in FEATURES)
    assert BY_ID["free_layout"].needs_newer and BY_ID["free_layout"].editable
    assert not BY_ID["cell_art"].editable


@pytest.mark.parametrize("name", sorted(EXPECTED["themes"]))
def test_real_theme_statuses_match_the_hand_checked_table(real_theme, name):
    got = states(real_theme(name))
    want = EXPECTED["themes"][name]
    assert {k: st.status for k, st in got.items()} == want["status"]
    for fid, note in want["notes"].items():
        assert got[fid].note == note, fid


def test_detection_on_small_themes(tmp_path):
    root = make_theme(tmp_path / "t", {
        "scheme/default.ini": "[grid]\nCOLUMN_COUNT = 5\nROW_COUNT = 1\n[misc]\nRANDOM_BACKGROUND = 1\n",
        "image/grid/muxlaunch/explore_focused.png": b"x",
        "image/English/wall/muxlaunch.png": b"x",
        "music/track.ogg": b"x",
        "layout/muxlaunch.json": '{"mode": "items", "focus_zoom": 110}',
        "layout/muxplore.json": '{"mode": ',
        "bootlogo.json": '{"background_colour": "#000000"}',
        "sound/clank.wav": b"x",
        "active.txt": "Gone",
        "alternate/Dark.ini": "[header]\nHEADER_TEXT = FFFFFF\n",
        ".lab/state": b"x",
        "image/menu/muxlaunch/mascot/1.png": b"x",
    })
    st = states(root)
    assert st["carousel"].status == USED and st["grid"].status == UNUSED
    assert st["random_wallpaper"].status == USED
    assert st["focus_images"].status == USED
    assert st["language_images"].status == USED and st["language_images"].note == "English"
    assert st["music"].status == USED and st["music"].note == "1 track"
    assert st["free_layout"].status == PROBLEM and "not valid JSON" in st["free_layout"].note
    assert st["highlight_zoom"].status == USED
    assert st["splash_colours"].status == USED
    assert st["sounds"].status == PROBLEM
    assert st["alternatives"].status == PROBLEM and "Gone" in st["alternatives"].note
    assert st["theme_lab"].status == USED and st["mascot"].status == USED and st["cell_art"].status == UNUSED
    assert st["colours"].status == USED and "INI files" in st["colours"].note


def test_invalid_scheme_value_is_a_problem(tmp_path):
    root = make_theme(tmp_path / "t", {"scheme/default.ini": "[background]\nBACKGROUND_ALPHA = 100 \n"})
    assert states(root)["colours"].status == PROBLEM
