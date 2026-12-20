"""Item counter, volume / brightness bar and on-screen keyboard in the preview."""
from conftest import make_theme

from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver
from mustard_studio.preview.screens import KEYBOARD_ROWS, Navigator, keyboard_move


def resolver(tmp_path, files):
    files = {"scheme/default.ini": "[font]\nFONT_LIST_PAD_TOP = 0\n", **files}
    return ThemeResolver(ThemeProject.open(make_theme(tmp_path / "t", files)), 720, 720)


def render(r, nav):
    from mustard_studio.preview.renderer import render_to_image
    return render_to_image(r, nav)


def test_counter_on_content_screens(qtbot, tmp_path):
    r = resolver(tmp_path, {"scheme/muxplore.ini": "[counter]\nCOUNTER_ALIGNMENT = 2\nCOUNTER_PADDING_SIDE = 20\n"
                                                    "COUNTER_PADDING_TOP = 50\nCOUNTER_TEXT_ALPHA = 255\n"})
    nav = Navigator()
    nav.jump("muxplore")
    _img, res = render(r, nav)
    counter = next(e for e in res.elements if e.id == "counter")
    assert counter.rect.top() == 50
    assert abs(counter.rect.right() - (r.width - 20)) < 1
    nav.jump("muxlaunch")
    _img, res = render(r, nav)
    assert not any(e.id == "counter" for e in res.elements)


def test_volume_and_brightness_bar(qtbot, tmp_path):
    r = resolver(tmp_path, {})
    nav = Navigator()
    nav.jump("muxplore")
    for kind, level, glyph in (("volume", 60, "volume_2"), ("brightness", 90, "bright_3"), ("volume", 0, "volume_0")):
        nav.status.progress, nav.status.progress_level = kind, level
        _img, res = render(r, nav)
        bar = next(e for e in res.elements if e.id == "bar")
        assert bar.asset_target == f"glyph/bar/{glyph}.png"
        assert bar.rect.height() == 42 and bar.rect.top() == r.height - 96
    nav.status.progress = ""
    _img, res = render(r, nav)
    assert not any(e.id == "bar" for e in res.elements)


def test_keyboard_overlay_and_navigation(qtbot, tmp_path):
    r = resolver(tmp_path, {})
    nav = Navigator()
    nav.jump("muxcollect")
    nav.show_keyboard("New collection")
    assert nav.overlay is not None and nav.overlay.kind == "keyboard"
    _img, res = render(r, nav)
    kb = next(e for e in res.elements if e.id == "keyboard")
    assert abs(kb.rect.width() - r.width * 5 // 6) < 1
    assert sum(len(row) for row in KEYBOARD_ROWS) == 43
    assert keyboard_move(0, 0, 1) == 10 and keyboard_move(41, 0, 1) == 4 and keyboard_move(41, 0, -1) == 34
    nav.show_keyboard("New collection")
    assert nav.overlay is None


def test_content_options_pages_and_values(qtbot, tmp_path):
    from mustard_studio.preview.screens import build_screens
    scr = build_screens()["muxoption"]
    assert scr.items[0].kind == "section" and scr.items[0].label == "Options  1 / 3"
    assert scr.items[1].label == "Content Core" and scr.items[1].value
    nav = Navigator()
    nav.jump("muxoption")
    assert nav.page(1) and nav.screen.items[0].label == "Display  2 / 3"
    assert nav.page(-2) and nav.screen.items[0].label == "Information  3 / 3"
    r = resolver(tmp_path, {})
    _img, res = render(r, nav)
    header = next(e for e in res.elements if e.id == "list.item.0")
    assert header.asset_target == "glyph/section/left.png"


def test_settings_lists_match_2606():
    from mustard_studio.preview.screens import build_screens
    s = build_screens()
    assert [i.glyph for i in s["muxinfo"].items] == ["news", "activity", "screenshot", "space", "tester", "detail",
                                                     "credit", "reload", "third"]
    assert [i.label for i in s["muxconfig"].items][3:5] == ["Profiles", "Cores"]


def test_size_to_content_keeps_value_rows_full_width(qtbot, tmp_path):
    r = resolver(tmp_path, {"scheme/default.ini": "[misc]\nCONTENT_SIZE_TO_CONTENT = 1\n"})
    nav = Navigator()
    nav.jump("muxoption")
    _img, res = render(r, nav)
    rows = [e for e in res.elements if e.id.startswith("list.item.")]
    assert len({round(e.rect.width()) for e in rows}) == 1          # header and value rows: full width
    nav.jump("muxconfig")
    _img, res = render(r, nav)
    rows = [e for e in res.elements if e.id.startswith("list.item.")]
    assert len({round(e.rect.width()) for e in rows}) > 1           # plain rows still fit their text
