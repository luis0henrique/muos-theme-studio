import zipfile

from conftest import TEMPLATE, make_theme

from mustard_studio.preview.lvgl_font import LvglFont


def test_lvgl_bin_font_parses():
    data = zipfile.ZipFile(TEMPLATE).read("720x720/font/header/default.bin")
    f = LvglFont(data)
    assert f.font_size == 28 and f.bpp == 4
    g, buf = f.alpha_bitmap(ord("M"))
    assert len(buf) == g.box_w * g.box_h and max(buf) == 255
    assert f.text_width("MAIN MENU") > f.text_width("MAIN")


def test_render_all_screens(qapp, grid_dir):
    from mustard_studio.core.project import ThemeProject
    from mustard_studio.core.resolver import ThemeResolver
    from mustard_studio.preview.renderer import render_to_image
    from mustard_studio.preview.screens import Navigator
    p = ThemeProject.open(grid_dir)
    for dev in ((720, 720), (640, 480), (1280, 720)):
        r = ThemeResolver(p, *dev)
        for screen in ("muxlaunch", "muxplore", "muxconfig", "muxapp", "muxinfo", "muxcollect", "muxhistory"):
            nav = Navigator()
            nav.jump(screen)
            img, res = render_to_image(r, nav)
            assert (img.width(), img.height()) == (r.width, r.height)
            assert any(e.id == "header" for e in res.elements)


def test_grid_layout_matches_scheme(qapp, grid_dir):
    from mustard_studio.core.project import ThemeProject
    from mustard_studio.core.resolver import ThemeResolver
    from mustard_studio.preview.renderer import render_to_image
    from mustard_studio.preview.screens import Navigator
    r = ThemeResolver(ThemeProject.open(grid_dir), 720, 720)
    img, res = render_to_image(r, Navigator())
    grid = next(e for e in res.elements if e.id == "grid")
    # 720x720 muxlaunch.ini: LOCATION_X=20, LOCATION_Y=135, 4 columns of 176, 2 rows of 220
    assert (grid.rect.left(), grid.rect.top(), grid.rect.width(), grid.rect.height()) == (20, 135, 704, 440)
    cells = [e for e in res.elements if e.kind == "cell"]
    assert len(cells) == 8
    assert cells[0].rect.width() == 150 and cells[0].rect.height() == 180


def test_carousel_detected(qapp, tmp_path):
    from mustard_studio.core.project import ThemeProject
    from mustard_studio.core.resolver import ThemeResolver
    from mustard_studio.preview.renderer import render_to_image
    from mustard_studio.preview.screens import Navigator
    p = ThemeProject.open(make_theme(tmp_path / "c", {"scheme/muxlaunch.ini":
        "[grid]\nCOLUMN_COUNT = 5\nROW_COUNT = 1\nCOLUMN_WIDTH = 120\nROW_HEIGHT = 120\nCELL_WIDTH = 100\nCELL_HEIGHT = 100\n"}))
    img, res = render_to_image(ThemeResolver(p, 640, 480), Navigator())
    cells = [e for e in res.elements if e.kind == "cell"]
    assert len(cells) == 5
    assert "Carousel" in next(e for e in res.elements if e.id == "grid").note
