import json
import zipfile
from io import BytesIO

from conftest import make_theme

from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver


def proj(tmp_path, files):
    return ThemeProject.open(make_theme(tmp_path / "t", files))


def test_layering_resolution_file_replaces_root(tmp_path):
    p = proj(tmp_path, {
        "scheme/global.ini": "[grid]\nLOCATION_X = 1\nLOCATION_Y = 2\n",
        "720x720/scheme/global.ini": "[grid]\nLOCATION_X = 10\n",
        "scheme/default.ini": "[grid]\nCELL_WIDTH = 100\n",
        "720x720/scheme/muxlaunch.ini": "[grid]\nCELL_WIDTH = 150\n",
    })
    r = ThemeResolver(p, 720, 720)
    eff = r.effective("muxlaunch")
    assert eff[("grid", "LOCATION_X")].value == 10
    # root global.ini is NOT merged when the resolution folder has its own global.ini
    assert eff[("grid", "LOCATION_Y")].is_default
    assert eff[("grid", "CELL_WIDTH")].value == 150
    assert eff[("grid", "CELL_WIDTH")].layer.path == "720x720/scheme/muxlaunch.ini"
    assert r.effective("muxplore")[("grid", "CELL_WIDTH")].value == 100


def test_alternative_wins_and_invalid_values_are_skipped(tmp_path):
    p = proj(tmp_path, {
        "scheme/global.ini": "[background]\nBACKGROUND = 112233\nBACKGROUND_ALPHA = 200\n",
        "scheme/muxlaunch.ini": "[background]\nBACKGROUND_ALPHA = 100 \n",
        "alternate/Dark.ini": "[background]\nBACKGROUND = 000000\n",
        "active.txt": "Dark",
    })
    r = ThemeResolver(p, 640, 480)
    eff = r.effective("muxlaunch")
    assert r.alternative == "Dark"
    assert eff[("background", "BACKGROUND")].value == 0
    assert eff[("background", "BACKGROUND")].layer.kind == "alternative"
    a = eff[("background", "BACKGROUND_ALPHA")]
    assert a.value == 200 and a.problems   # trailing space -> device keeps previous layer value


def test_resolution_fallback_same_aspect_then_first(tmp_path):
    p = proj(tmp_path, {"640x480/scheme/default.ini": "[a]\n", "1024x768/scheme/default.ini": "[a]\n",
                        "720x480/scheme/default.ini": "[a]\n"})
    r = ThemeResolver(p, 720, 720)
    assert r.choice.folder == "640x480"           # no 1:1 folder -> first available in frontend order
    r = ThemeResolver(p, 1280, 960)
    assert r.choice.folder == "640x480"           # 4:3 aspect match (first in order)
    p2 = proj(tmp_path / "b", {"1024x768/scheme/default.ini": "[a]\n", "720x480/scheme/default.ini": "[a]\n"})
    r = ThemeResolver(p2, 640, 480)
    assert r.choice.folder == "1024x768"
    assert abs(r.choice.scale_x - 640 / 1024) < 1e-6


def test_muxalt_overlays_files(tmp_path):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("scheme/global.ini", "[header]\nHEADER_HEIGHT = 77\n")
        zf.writestr("image/wall/default.png", b"\x89PNGfake")
    p = proj(tmp_path, {"scheme/global.ini": "[header]\nHEADER_HEIGHT = 40\n",
                        "alternate/Neon.muxalt": buf.getvalue(), "active.txt": "Neon\n"})
    r = ThemeResolver(p, 640, 480)
    assert r.value("muxlaunch", "header", "HEADER_HEIGHT") == 77
    assert r.wallpaper("muxlaunch").startswith("<muxalt:Neon>")
    assert not r.effective("muxlaunch")[("header", "HEADER_HEIGHT")].layer.editable


def test_asset_lookup_order(tmp_path):
    p = proj(tmp_path, {"image/wall/default.png": b"a", "720x720/image/wall/muxlaunch/explore.png": b"b",
                        "image/static/muxlaunch/default.png": b"c", "glyph/muxlaunch/explore.png": b"d"})
    r = ThemeResolver(p, 720, 720, bundled_theme=None)
    assert r.wallpaper("muxlaunch", "explore") == "720x720/image/wall/muxlaunch/explore.png"
    assert r.wallpaper("muxlaunch", "apps") == "image/wall/default.png"
    assert r.wallpaper("muxconfig") == "image/wall/default.png"
    assert r.static_image("muxlaunch", "apps") == "image/static/muxlaunch/default.png"
    assert r.grid_images("muxlaunch", "explore")[0] == "glyph/muxlaunch/explore.png"


def test_bundled_glyph_fallback(tmp_path):
    p = proj(tmp_path, {"scheme/global.ini": "[a]\n"})
    r = ThemeResolver(p, 640, 480)
    assert r.glyph_icon("footer", "a").startswith("<bundled>/")


def test_font_lookup(tmp_path):
    p = proj(tmp_path, {"font/default.bin": b"x", "720x720/font/header/default.ttf": b"y",
                        "font/muxlaunch.ttf": b"z"})
    r = ThemeResolver(p, 720, 720)
    assert r.font("muxlaunch", "header") == "720x720/font/header/default.ttf"
    assert r.font("muxlaunch", None) == "font/muxlaunch.ttf"
    assert r.font("muxconfig", "footer") == "font/default.bin"


def test_theme_json_layer(tmp_path):
    data = {"scheme": {"background": {"background": "#102030", "gradient": {"color": "#405060"}},
                       "grid": {"location": {"x": 12}}}}
    p = proj(tmp_path, {"theme.json": json.dumps(data)})
    r = ThemeResolver(p, 640, 480)
    eff = r.effective("muxlaunch")
    assert eff[("background", "BACKGROUND")].value == 0x102030
    assert eff[("background", "BACKGROUND_GRADIENT_COLOR")].value == 0x405060
    assert eff[("grid", "LOCATION_X")].value == 12


def test_edit_target_policies(tmp_path):
    p = proj(tmp_path, {"scheme/global.ini": "[grid]\nLOCATION_X = 1\n",
                        "720x720/scheme/default.ini": "[grid]\nCELL_WIDTH = 2\n"})
    r = ThemeResolver(p, 720, 720)
    assert r.edit_target("muxlaunch", "grid", "LOCATION_X") == "scheme/global.ini"
    assert r.edit_target("muxlaunch", "grid", "LOCATION_X", "module") == "720x720/scheme/muxlaunch.ini"
    assert r.edit_target("muxlaunch", "grid", "CELL_HEIGHT") == "720x720/scheme/default.ini"
