import zipfile
from pathlib import Path

from conftest import TEMPLATE, example_themes, make_theme
import pytest

from mustard_studio.core.assets import classify, suggest_path
from mustard_studio.core.export import ExportOptions, export_theme
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.validation import apply_fix, validate


def test_export_roundtrip_preserves_everything(tmp_path, grid_dir):
    (grid_dir / "unknown_dir").mkdir()
    (grid_dir / "unknown_dir" / "keep.me").write_bytes(b"opaque")
    p = ThemeProject.open(grid_dir)
    p.ini_set("720x720/scheme/muxlaunch.ini", "grid", "LOCATION_Y", "140")
    res = export_theme(p, tmp_path / "out.muxthm")
    assert res.verified, res.verify_messages
    q = ThemeProject.open(res.path)
    assert q.get_ini("720x720/scheme/muxlaunch.ini").get("grid", "LOCATION_Y") == "140"
    assert q.read_bytes("unknown_dir/keep.me") == b"opaque"
    src = zipfile.ZipFile(TEMPLATE)
    for name in src.namelist():
        if name.endswith("/") or name == "720x720/scheme/muxlaunch.ini":
            continue
        assert q.read_bytes(name) == src.read(name), name
    names = zipfile.ZipFile(res.path).namelist()
    assert "name.txt" in names and not any(n.endswith(".mtsproj") for n in names)


def test_export_excludes_resolution(tmp_path, grid_dir):
    p = ThemeProject.open(grid_dir)
    res = export_theme(p, tmp_path / "o.zip", ExportOptions(fmt="zip", exclude_resolutions=["1280x720"]))
    assert res.path.suffix == ".zip"
    assert not any(n.startswith("1280x720/") for n in zipfile.ZipFile(res.path).namelist())


def test_validation_finds_real_problems(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/global.ini": "[grid]\nROW_COUNT = 2 \n[misc]\nОNAVIGATION_TYPE = 1\n[background]\nBACKGROUND = #FFFFFF\n",
        "active.txt": "Missing",
        "glyph/muxlaunch/explore.psd": b"x",
        "image/wall/default.png": b"\xff\xd8\xff\xe0jpeg",
    }))
    rep = validate(p)
    msgs = " | ".join(i.message for i in rep.issues)
    assert "trailing whitespace" in msgs
    assert "non-ASCII" in msgs
    assert "'#'" in msgs
    assert "active.txt names 'Missing'" in msgs
    assert "Glyph format .psd" in msgs
    assert "JPEG data" in msgs
    trim = next(i for i in rep.issues if i.fix == "trim")
    changes = apply_fix(p, trim)
    assert b"ROW_COUNT = 2\n" in changes["scheme/global.ini"]


def test_template_validates_clean(grid_dir):
    rep = validate(ThemeProject.open(grid_dir))
    assert not rep.errors, [i.message for i in rep.errors]


@pytest.mark.parametrize("rel", ["720x720/image/wall/muxlaunch/explore.png", "image/static/muxlaunch/apps.png",
                                 "image/grid/muxlaunch/config_focused.png", "glyph/muxconfig/general.svg",
                                 "font/header/default.ttf", "sound/navigate.wav", "640x480/image/bootlogo.bmp"])
def test_naming_roundtrip(rel):
    info = classify(rel)
    ext = rel.rsplit(".", 1)[1]
    again = suggest_path(info.role, info.module or "default", info.element, info.resolution, ext, info.focused,
                         info.area)
    assert again == rel


@pytest.mark.parametrize("theme", example_themes(), ids=lambda p: p.name)
def test_example_theme_roundtrip(tmp_path, theme):
    """Optional regression fixtures: set MTS_EXAMPLE_THEMES to a folder of community themes."""
    p = ThemeProject.open(theme)
    files = p.list_files()
    out = export_theme(p, tmp_path / "x.muxthm")
    assert out.verified, out.verify_messages
    q = ThemeProject.open(out.path)
    assert q.list_files() == files
    for f in files:
        assert q.read_bytes(f) == p.read_bytes(f)
