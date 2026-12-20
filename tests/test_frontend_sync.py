"""Phase 0: tools/sync_frontend.py parsers, the bundled frontend facts and the screen list."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import sync_frontend as sf  # noqa: E402

from mustard_studio.core import constants as c  # noqa: E402
from mustard_studio.core.assets import find_unusual_assets  # noqa: E402

FRONTEND = os.environ.get("MTS_FRONTEND_SRC", "")


def test_c_string_array_ignores_comments():
    src = 'static const char *const names[3] = {"a", /* "x", */ "b", // "y"\n "c"};'
    assert sf.c_string_array(src, "names") == ["a", "b", "c"]


def test_parse_screens(tmp_path):
    (tmp_path / "muxfoo.c").write_text("int muxfoo_main(void) {\n init_module(__func__);\n}\n")
    (tmp_path / "muxbar.c").write_text("void muxbar_main(const int a, const char *n) { init_module(__func__); }")
    (tmp_path / "muxcharge.c").write_text('int main(void) { init_module("muxcharge"); }')
    (tmp_path / "muxshare.c").write_text("void helper(void) {}\n// init_module(__func__);\n")
    assert sf.parse_screens(tmp_path) == ["muxbar", "muxcharge", "muxfoo"]


def test_parse_titles():
    src = ('{"muxapp", LANG_OFF(muxapp.title), lang_specific, "Applications"},\n'
           '{"muxapp", LANG_OFF(muxapp.third_party.title), lang_specific, "Third Party"},\n'
           '{"muxbtcon", LANG_OFF(muxbtcon.title), lang_specific, "Bluetooth Scan"},')
    assert sf.parse_titles(src) == {"muxapp": "Applications", "muxbtcon": "Bluetooth Scan"}


def test_parse_menu_styles_drops_theme_entry():
    src = 'static const char *const style_keys[] = {\n "theme", "list", "grid", "dial",\n};'
    assert sf.parse_menu_styles(src) == ["list", "grid", "dial"]


def test_parse_tweaks():
    src = '''
const char *const style_tweak_keys[2] = {"dx", "dy"};
const char *const style_number_keys[2] = {"size_pct", "tilt"};
const char *const style_cascade_keys[1] = {"fade"};
static const char *const item_keys[2] = {"explore", "apps"};
static const char *const motions[2] = {"default", "swing"};
void f(struct json root) { json_object_get(root, "swell"); json_object_get(root, "modules"); }
'''
    t = sf.parse_tweaks(src)
    assert t["numbers"] == ["size_pct", "tilt"]
    assert t["offsets"] == ["dx", "dy"]
    assert t["cascade"] == ["fade"] and t["items"] == ["explore", "apps"] and t["motions"] == ["default", "swing"]
    assert t["objects"] == ["swell"]


def test_parse_layout():
    src = '''
    const struct json mode = json_object_get(root, "mode");
    if (json_string_compare(mode, "slots") == 0) {}
    if (json_string_compare(mode, "items") == 0) {}
    out.x = layout_value(entry, "x", 0);
    out.slant = layout_value(entry, "slant", layout_value(root, "slant", 0));
    struct json art = json_object_get(entry, "art");
    if (!json_exists(art)) art = json_object_get(root, "art");
    out.art = json_string_compare(art, "cover") == 0 ? 1 : json_string_compare(art, "native") == 0;
    out.shadow = layout_flag(entry, root, "shadow");
    const struct json value = json_object_get(json_parse(data), "focus_zoom");
    const int scale = layout_number("mascot_scale", 0);
    '''
    lay = sf.parse_layout({"grid_layout.c": src})
    assert lay["modes"] == ["items", "slots"]
    assert lay["entry"] == ["art", "shadow", "slant", "x"]
    assert lay["root"] == ["focus_zoom", "mascot_scale", "mode"]
    assert lay["values"] == {"art": ["cover", "native"]}


def test_diff_reports_added_and_removed():
    lines = sf.diff_facts({"screens": {"a": "", "b": ""}}, {"screens": {"b": "", "c": ""}})
    assert lines == ["  screens: + c", "  screens: - a"]
    assert sf.diff_schema([{"section": "s", "key": "K", "type": "int"}], []) == ["  - [s] K"]


# ------------------------------------------------------------------------------- bundled facts (§7)

def test_bundled_facts_match_reference():
    f = c.FRONTEND_FACTS
    assert len(f["screens"]) == 78
    assert f["sounds"] == ["confirm", "back", "keypress", "navigate", "error", "muos", "reboot", "shutdown",
                           "startup", "info_open", "info_close", "option"]
    assert len(f["menu_styles"]) == 24 and f["menu_styles"][:3] == ["list", "grid", "carousel"]
    assert {"dial", "mascot", "slices", "crossbar"} <= set(f["menu_styles"])
    lay = f["layout_json"]
    assert {"x", "y", "w", "h", "radius", "glyph", "opacity", "angle", "rotate_x", "rotate_y", "depth",
            "art", "shadow", "border", "label", "label_width", "label_gap"} <= set(lay["entry"])
    assert {"mode", "focus_zoom", "motion", "mascot", "mascot_side", "mascot_bounce"} <= set(lay["root"])
    assert lay["values"]["text"] == ["across", "none", "upwards"]
    tw = f["style_tweaks"]
    assert tw["cascade"] == ["size", "spacing", "angle", "tilt", "fade"]
    assert "swell_pct" in tw["numbers"] and "dx" in tw["offsets"]


def test_modules_cover_frontend_screens():
    screens = set(c.FRONTEND_FACTS["screens"])
    assert set(c.MODULES) == screens | {"default"}
    assert all(c.MODULES[s] and not c.MODULES[s].startswith("mux") for s in screens)
    assert list(c.MODULES)[:3] == ["muxlaunch", "muxplore", "muxcollect"]
    assert {"muxbtall", "muxdanger", "muxwebcode", "muxsplash"} <= screens


def test_legacy_modules_stay_known():
    for old in ("muxcredits", "muxfavourite", "muxretro", "muxstart", "muxsysinfo"):
        assert old not in c.MODULES and old in c.KNOWN_MODULES
        assert c.module_title(old).endswith("(old)")
    assert c.current_module("muxsysinfo") == "muxdetail"
    assert c.current_module("muxcredits") == "muxcredits"
    assert c.current_module("muxlaunch") == "muxlaunch"
    # files for retired screens are not reported as unknown
    assert find_unusual_assets(["image/wall/muxsysinfo.png"]) == []
    assert find_unusual_assets(["image/wall/muxnope.png"]) != []


@pytest.mark.skipif(not FRONTEND, reason="set MTS_FRONTEND_SRC to a checkout, or to 'github' to download it")
def test_bundled_data_is_up_to_date():
    """The bundled data must match the frontend sources (meant for CI and before a release).

    ``MTS_FRONTEND_SRC=github`` downloads the pinned commit, so only real parser changes make this fail;
    ``python tools/sync_frontend.py --check`` compares against the newest frontend instead."""
    if FRONTEND == "github":
        pinned = json.loads(sf.FACTS_FILE.read_text(encoding="utf-8"))["frontend_commit"].split()[0]
        assert sf.main(["--ref", pinned, "--check"]) == 0
    else:
        assert sf.main([FRONTEND, "--check"]) == 0


def test_parse_systems_and_bundled_list():
    core = {"amiga": {"catalogue": "Commodore Amiga"}, "a2": {"catalogue": "Atari 2600"},
            "dup": {"catalogue": "Atari 2600"}, "x": {"name": "no catalogue"}}
    out = sf.parse_systems(core, "2606.0_Andromeda")
    assert out["systems"] == ["Atari 2600", "Commodore Amiga"]
    assert "2606.0_Andromeda" in out["source"]
    bundled = json.loads(sf.SYSTEMS_FILE.read_text(encoding="utf-8"))
    assert bundled["systems"] == sorted(bundled["systems"], key=str.lower) and len(bundled["systems"]) > 100
