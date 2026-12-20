"""Catalogue artwork: MustardOS lookup rules (frontend common/content/catalogue.c, common/ui/grid.c)."""
from conftest import make_theme

from mustard_studio.core.assets import ROLE_FORMATS, needs_conversion, suggest_path
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver
from mustard_studio.preview.screens import Navigator, build_screens, parse_sample_folders

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8"/></svg>'


def resolver(tmp_path, files, w=720, h=720):
    return ThemeResolver(ThemeProject.open(make_theme(tmp_path / "t", files)), w, h)


def test_svg_catalogue_art_is_found_and_preferred(tmp_path):
    r = resolver(tmp_path, {"catalogue/Folder/grid/Arcade.svg": SVG, "catalogue/Folder/grid/Arcade.png": b"x"})
    assert r.catalogue_image("Folder", "Arcade") == "catalogue/Folder/grid/Arcade.svg"


def test_every_device_format_is_accepted(tmp_path):
    r = resolver(tmp_path, {"catalogue/Folder/grid/Arcade.webp": b"x"})
    assert r.catalogue_image("Folder", "Arcade") == "catalogue/Folder/grid/Arcade.webp"


def test_default_svg_is_the_fallback(tmp_path):
    r = resolver(tmp_path, {"catalogue/Folder/grid/default.svg": SVG})
    assert r.catalogue_image("Folder", ["Commodore - Amiga", "Commodore Amiga"]) == \
        "catalogue/Folder/grid/default.svg"


def test_folder_name_then_system_name_and_case_ignored(tmp_path):
    files = {"catalogue/Folder/grid/commodore amiga.png": b"x", "catalogue/Folder/grid/default.png": b"x"}
    r = resolver(tmp_path, files)
    assert r.catalogue_image("Folder", ["Commodore - Amiga", "Commodore Amiga"]).lower() == \
        "catalogue/folder/grid/commodore amiga.png"
    files["catalogue/Folder/grid/Commodore - Amiga.png"] = b"x"
    r = resolver(tmp_path / "b", files)
    assert r.catalogue_image("Folder", ["Commodore - Amiga", "Commodore Amiga"]) == \
        "catalogue/Folder/grid/Commodore - Amiga.png"


def test_extension_is_the_outer_loop(tmp_path):
    # an SVG under the system name beats a PNG under the folder name, as on the device
    r = resolver(tmp_path, {"catalogue/Folder/grid/Commodore - Amiga.png": b"x",
                            "catalogue/Folder/grid/Commodore Amiga.svg": SVG})
    assert r.catalogue_image("Folder", ["Commodore - Amiga", "Commodore Amiga"]) == \
        "catalogue/Folder/grid/Commodore Amiga.svg"


def test_resolution_folder_first(tmp_path):
    r = resolver(tmp_path, {"catalogue/Folder/grid/Arcade.png": b"x",
                            "catalogue/Folder/grid/720x720/Arcade.png": b"x"})
    assert r.catalogue_image("Folder", "Arcade") == "catalogue/Folder/grid/720x720/Arcade.png"


def test_import_keeps_svg_for_catalogue_art():
    assert "svg" in ROLE_FORMATS["catalogue"]
    assert not needs_conversion("catalogue", "svg")
    assert suggest_path("catalogue", element="Arcade", ext="svg") == "catalogue/Folder/grid/Arcade.svg"


def test_sample_folders_carry_both_names():
    folders = build_screens()["muxplore"].items
    gb = next(i for i in folders if i.system == "Nintendo Game Boy")
    assert gb.catalogue == "Nintendo - Game Boy" and gb.label == "Nintendo Game Boy"


def test_user_sample_folders():
    assert parse_sample_folders("Commodore - Amiga = Commodore Amiga\n\n  DOS  \n") == \
        [("Commodore - Amiga", "Commodore Amiga"), ("DOS", "")]
    nav = Navigator()
    nav.set_sample_folders([("Commodore - Amiga", "")])
    items = nav.screens["muxplore"].items
    assert [(i.label, i.catalogue) for i in items] == [("Commodore - Amiga", "Commodore - Amiga")]
    nav.set_sample_folders(None)
    assert len(nav.screens["muxplore"].items) > 1


def test_preview_uses_svg_catalogue_and_blank_on_miss(qtbot, tmp_path):
    from mustard_studio.preview.renderer import render_to_image
    r = resolver(tmp_path, {"catalogue/Folder/grid/Nintendo - Game Boy.svg": SVG,
                            "scheme/muxplore.ini": "[grid]\nCOLUMN_COUNT = 3\nROW_COUNT = 3\n"})
    nav = Navigator()
    nav.jump("muxplore")
    _img, res = render_to_image(r, nav)
    cells = {e.name: e for e in res.elements if e.id.startswith("grid.cell")}
    gb = next(e for n, e in cells.items() if n.endswith("Nintendo Game Boy"))
    arcade = next(e for n, e in cells.items() if n.endswith("Arcade"))
    assert gb.asset_ref == "catalogue/Folder/grid/Nintendo - Game Boy.svg"
    assert arcade.asset_ref is None                                  # blank cell, as on the device
    assert arcade.asset_target == "catalogue/Folder/grid/Arcade.png"


def test_system_names_come_from_core_json():
    from mustard_studio.core.catalogue import closest_system, system_names
    names = system_names()
    assert "Nintendo Game Boy Advance" in names and "Atari 2600" in names and len(names) > 100
    assert closest_system("Atari - 2600") == "Atari 2600"
    assert closest_system("Commodore - Amiga") == "Commodore Amiga"
    assert closest_system("My own folder") is None


def test_svg_check_lists_what_plutosvg_skips():
    from mustard_studio.core.catalogue import svg_unsupported
    ok = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">'
          b'<title>x</title><g inkscape:label="a"><path d="M0 0h1v1z"/></g></svg>')
    assert svg_unsupported(ok) == []
    bad = (b'<svg xmlns="http://www.w3.org/2000/svg"><style>.a{fill:red}</style><defs><filter id="f"/></defs>'
           b'<text>Hi</text><rect class="a" filter="url(#f)" width="1" height="1"/></svg>')
    assert svg_unsupported(bad) == ["filter", "style", "text"]
    assert svg_unsupported(b"not xml") == ["(not valid XML)"]


def test_validation_reports_names_and_svg(tmp_path):
    from mustard_studio.core.validation import validate
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/default.ini": "[grid]\n",
        "catalogue/Folder/grid/Atari - 2600.svg": SVG,
        "catalogue/Folder/grid/Arcade.svg": SVG,
        "catalogue/Folder/grid/default.svg": '<svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>',
        "catalogue/Systems/grid/Arcade.png": b"x",
    }))
    issues = validate(p).issues
    cat = [i for i in issues if i.category == "catalogue"]
    names = next(i for i in cat if i.path == "catalogue/Folder/grid")
    assert names.severity == "info" and "Atari - 2600" in names.message and "Arcade" not in names.message
    assert any("catalogue/Systems/" in i.message for i in cat)
    svg = [i for i in issues if i.path == "catalogue/Folder/grid/default.svg"]
    assert svg and "<text>" in svg[0].message
