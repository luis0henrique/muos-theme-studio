"""Phase 5: splash screens, LEDs, music, in-game overlays, card art, mascot, random/video wallpapers, languages."""
import io
import json
import shutil
import struct
import wave

import pytest
from conftest import make_theme
from PIL import Image
from PySide6.QtCore import QRectF

from mustard_studio.core import extras
from mustard_studio.core.assets import classify, suggest_path
from mustard_studio.core.features import Scan, BY_ID
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver

GRID_INI = "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 2\nLOCATION_X = 10\nLOCATION_Y = 50\nCELL_WIDTH = 100\nCELL_HEIGHT = 90\n"


def png(colour="red", size=(20, 10)):
    buf = io.BytesIO()
    Image.new("RGBA", size, colour).save(buf, "PNG")
    return buf.getvalue()


def theme(tmp_path, files):
    return ThemeProject.open(make_theme(tmp_path / "t", {"720x720/scheme/global.ini": "", **files}))


def render(r, **device):
    from mustard_studio.preview.renderer import DeviceSettings, RenderOptions, render_to_image
    from mustard_studio.preview.screens import Navigator
    img, res = render_to_image(r, Navigator(), RenderOptions(device=DeviceSettings(**device)))
    return img, {e.id: e for e in res.elements}, res


def rgb(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return c.red(), c.green(), c.blue()


# ---------------------------------------------------------------- file roles
@pytest.mark.parametrize("path,role,module,element", [
    ("music/Track One.ogg", "music", "", "Track One"),
    ("overlay/battery/battery_3.png", "pack", "battery", "3"),
    ("overlay/volume/default.png", "pack", "volume", "default"),
    ("720x720/image/menu/muxlaunch/explore.png", "cellart", "muxlaunch", "explore"),
    ("image/menu/muxlaunch/mascot.png", "mascot", "muxlaunch", "mascot"),
    ("image/menu/muxlaunch/walk_left/2.png", "mascot", "muxlaunch", "walk_left/2"),
    ("bootlogo.json", "splash", "", "bootlogo"),
    ("alternate/Deep Blue_shutdown.json", "splash", "Deep Blue", "shutdown"),
    ("alternate/rgb/Blue/colour_l", "led", "Blue", "colour_l"),
    ("rgb/colour_r", "led", "", "colour_r"),
    (".lab/state.json", "lab", "", "state.json"),
    ("alternate/Blue.json", "other", "", ""),
    ("image/German/wall/muxlaunch.png", "wall", "muxlaunch", ""),
])
def test_roles(path, role, module, element):
    info = classify(path)
    assert (info.role, info.module, info.element) == (role, module, element)
    assert info.describe()


@pytest.mark.parametrize("role,module,element", [
    ("music", "", "Song"), ("pack", "bright", "4"), ("cellart", "muxlaunch", "apps"),
    ("mascot", "muxlaunch", "mascot")])
def test_suggested_paths_are_recognised(role, module, element):
    info = classify(suggest_path(role, module, element, "", "mp3" if role == "music" else "png"))
    assert (info.role, info.element) == (role, element)


# -------------------------------------------------------------------- splash
def test_splash_rules(tmp_path):
    p = theme(tmp_path, {"bootlogo.json": '{"background_colour": "#102030", "png_recolour_alpha": "999"}',
                         "alternate/Blue.ini": "", "alternate/Blue_bootlogo.json": '{"background_colour": "nope"}',
                         "image/bootlogo.png": png(), "720x720/image/bootlogo.bmp": b"BM"})
    r = ThemeResolver(p)
    assert extras.load_splash(r, "bootlogo") == extras.Splash("102030", "", "FFFFFF", 255)
    assert extras.load_splash(r, "bootlogo", "Blue") == extras.Splash()          # replaces, is not merged
    assert extras.load_splash(r, "reboot", "Blue") == extras.Splash()
    assert extras.splash_image(r, "bootlogo") == "720x720/image/bootlogo.bmp"    # resolution before root


def test_splash_composite():
    s = extras.Splash("000000", "0000FE", "00FF00", 255)
    img = extras.compose_splash(s, (100, 101), png("red", (20, 10)))
    assert img.getpixel((0, 0)) == (0, 0, 0) and img.getpixel((0, 100)) == (0, 0, 254)
    assert img.getpixel((50, 50)) == (0, 255, 0)
    assert img.getpixel((50, 40)) != (0, 255, 0)                                  # natural size, centred
    half = extras.compose_splash(extras.Splash("000000", "", "00FF00", 128), (40, 40), png("red"))
    assert half.getpixel((20, 20)) == pytest.approx((128, 128, 0), abs=2)         # 128 -> 50 %


def test_splash_file_keeps_unknown_keys_and_format():
    old = b'{\r\n  "background_colour": "#AABBCC",\r\n  "note": "mine"\r\n}\r\n'
    out = extras.splash_bytes(extras.Splash("aabbcc", "112233"), old)
    assert b'"background_colour": "#AABBCC",\r\n' in out and b'"note": "mine"' in out
    assert extras.parse_splash(out).gradient == "112233"
    assert extras.parse_splash(extras.splash_bytes(extras.Splash("112233", "", "FF0000", 9))) == \
        extras.Splash("112233", "", "FF0000", 9)


# ---------------------------------------------------------------------- LEDs
def test_led_folder_follows_the_frontend(tmp_path):
    p = theme(tmp_path, {"rgb/colour_l": "FF0000\r\n", "alternate/Blue.ini": "", "active.txt": "Blue"})
    assert extras.load_leds(p) == ("FF0000", "FF0000")                  # a missing right side follows the left
    assert extras.load_leds(p, "Blue") == ("000000", "000000")          # no fallback to rgb/
    files = extras.led_files(p, "00ff00", "0000ff", "Blue")
    assert files["alternate/rgb/Blue/colour_l"] == b"00FF00" and files["alternate/rgb/Blue/mode"] == b"1"


# ------------------------------------------------------------ music, overlays
def test_music_and_packs(tmp_path):
    p = theme(tmp_path, {"music/a.ogg": b"x", "music/b.OPUS": b"x", "music/sub/c.ogg": b"x", "music/readme.txt": "",
                         "overlay/battery/battery_2.png": png(), "overlay/battery/battery_12.png": png()})
    assert extras.music_files(p) == ["music/a.ogg", "music/b.OPUS"]
    assert extras.free_name(p, "music/A.ogg") == "music/A (2).ogg"
    slots = extras.pack_slots(p, "battery")
    assert [s[0] for s in slots] == [str(i) for i in range(10)] + ["12", "Default"]
    assert [s[0] for s in slots if s[2]] == ["2", "12"]


# ---------------------------------------------------------- random wallpapers
def test_random_wallpapers_use_numbered_files_only(tmp_path):
    p = theme(tmp_path, {"720x720/image/wall/default.1.png": png("lime"), "720x720/image/wall/default.2.png": png(),
                         "720x720/image/wall/default.x.png": png(), "720x720/image/wall/default.png": png("blue"),
                         "image/wall/muxlaunch.1.png": png()})
    assert ThemeResolver(p).wallpaper("muxlaunch") == "720x720/image/wall/default.png"
    p.ini_set("720x720/scheme/global.ini", "misc", "RANDOM_BACKGROUND", "1")
    r = ThemeResolver(p)
    seen = []
    for i in range(3):
        r.random_pick = i
        seen.append(r.wallpaper("muxlaunch"))
    assert seen == ["720x720/image/wall/default.1.png", "720x720/image/wall/default.2.png",
                    "720x720/image/wall/default.1.png"]


# ----------------------------------------------------------- card art, mascot
def layout(**root):
    return json.dumps({"mode": "items", **root, "items": {
        "explore": {"x": 0, "y": 0, "w": 100, "h": 100}, "apps": {"x": 300, "y": 400, "w": 100, "h": 100}}})


def test_card_art(qapp, tmp_path):
    files = {"720x720/scheme/muxlaunch.ini": GRID_INI, "720x720/layout/muxlaunch.json": layout(art="cover"),
             "image/menu/muxlaunch/explore.png": png("lime", (200, 100))}
    img, els, _ = render(ThemeResolver(theme(tmp_path, files)))
    cell = els["grid.cell.explore"]
    assert cell.asset_role == "cellart" and cell.asset_ref == "image/menu/muxlaunch/explore.png"
    assert rgb(img, 60, 100) == (0, 255, 0) and rgb(img, 12, 52) == (0, 255, 0)      # fills the cell
    assert rgb(img, 115, 100) != (0, 255, 0)                                         # and is cropped to it
    assert els["grid.cell.apps"].asset_role == "grid"
    shutil.rmtree(tmp_path / "t")
    files["720x720/layout/muxlaunch.json"] = layout(art="native")
    files["image/menu/muxlaunch/explore_focused.png"] = png("red", (40, 20))
    img, els, _ = render(ThemeResolver(theme(tmp_path, files)))
    assert els["grid.cell.explore"].asset_ref.endswith("explore_focused.png")
    assert rgb(img, 60, 100) == (255, 0, 0) and rgb(img, 60, 130) != (255, 0, 0)


def test_mascot_position(qapp, tmp_path):
    files = {"720x720/scheme/muxlaunch.ini": GRID_INI, "720x720/layout/muxlaunch.json": layout(mascot=40),
             "image/menu/muxlaunch/mascot/1.png": png("red", (30, 20))}
    img, els, _ = render(ThemeResolver(theme(tmp_path, files)))
    assert els["mascot"].rect == QRectF(60 - 15, 150 + 5, 30, 20)                     # below, gap = size / 8
    assert rgb(img, 60, 165) == (255, 0, 0)
    shutil.rmtree(tmp_path / "t")
    files["720x720/layout/muxlaunch.json"] = layout(mascot=40, mascot_side="above", mascot_scale=200,
                                                    mascot_nudge=[3, 4])
    _img, els, _ = render(ThemeResolver(theme(tmp_path, files)))
    assert els["mascot"].rect == QRectF(60 - 30 + 3, 50 - 40 + 10 + 4, 60, 40)        # perched by a quarter


# ---------------------------------------------------------- video, languages
def test_video_placeholder_and_language_images(qapp, tmp_path):
    p = theme(tmp_path, {"image/wall/muxlaunch.mp4": b"not a video", "image/wall/muxlaunch.png": png("red"),
                         "image/German/wall/muxlaunch.png": png("blue")})
    assert extras.theme_languages(p) == ["English", "German"]
    assert ThemeResolver(p, language="German").wallpaper("muxlaunch") == "image/German/wall/muxlaunch.png"
    off, _, _ = render(ThemeResolver(p))
    on, _, res = render(ThemeResolver(p), video_wallpaper=True)
    assert rgb(off, 2, 640) == (255, 0, 0) and rgb(on, 2, 640) == (30, 32, 38)
    assert any("first frame" in n for n in res.notes)


def test_features_are_editable_now(tmp_path):
    p = theme(tmp_path, {"music/a.ogg": b"x", "image/menu/muxlaunch/explore.png": png(),
                         "image/menu/muxlaunch/mascot/1.png": png()})
    s = Scan(p)
    for fid in ("music", "splash_colours", "overlay_packs", "leds", "video_wallpaper"):
        assert BY_ID[fid].editable
    assert BY_ID["cell_art"].detect(s).evidence == ["image/menu/muxlaunch/explore.png"]
    assert BY_ID["mascot"].detect(s).evidence == ["image/menu/muxlaunch/mascot/1.png"]


# ------------------------------------------------------------------- dialogs
@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    from mustard_studio.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self: True)
    root = make_theme(tmp_path / "t", {
        "720x720/scheme/muxlaunch.ini": GRID_INI, "active.txt": "Blue", "alternate/Blue.ini": "",
        "image/bootlogo.png": png("red"), "bootlogo.json": '{"background_colour": "101010"}',
        "music/a.wav": b"x", "overlay/volume/volume_1.png": png(), "image/German/wall/default.png": png()})
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1200, 800)
    w.show()
    w.open_path(str(root))
    qtbot.waitUntil(lambda: w.ctl.project is not None and bool(w.ctl.elements))
    w.ctl.set_alternative("Blue")
    return w


def test_splash_dialog(win, qtbot):
    from mustard_studio.ui.dialogs.extras import SplashDialog
    ctl = win.ctl
    before = {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()}
    d = SplashDialog(ctl, "bootlogo", win)
    qtbot.addWidget(d)
    assert d.scope.currentData() == "Blue" and d.splash.background == "101010"     # falls back to the theme's file
    d._set(background="0000FF")
    d.gradient_on.setChecked(True)
    d._set(gradient="00FF00")
    assert d.image.pixelColor(0, 0).name() == "#0000ff"
    d.roles.buttons["shutdown"].click()
    assert d.splash == extras.Splash()
    d.accept()
    changed = {f for f in ctl.project.list_files() if before.get(f) != ctl.project.read_bytes(f)}
    assert changed == {"alternate/Blue_bootlogo.json"}
    assert extras.load_splash(ctl.resolver, "bootlogo", "Blue").gradient == "00FF00"
    ctl.undo.undo()
    assert {f: ctl.project.read_bytes(f) for f in ctl.project.list_files()} == before


def test_led_dialog(win, qtbot):
    from mustard_studio.ui.dialogs.extras import LedDialog
    d = LedDialog(win.ctl, win)
    qtbot.addWidget(d)
    d.left.set_colour("ff8200")
    d.left.picked.emit("FF8200")
    d.accept()
    assert win.ctl.project.read_bytes("alternate/rgb/Blue/colour_r") == b"FF8200"


def test_music_dialog_is_one_undo_step(win, qtbot, tmp_path):
    from mustard_studio.ui.dialogs.extras import MusicDialog
    src = tmp_path / "in"
    src.mkdir()
    (src / "a.wav").write_bytes(b"y")
    (src / "notes.txt").write_bytes(b"y")
    d = MusicDialog(win.ctl, win)
    qtbot.addWidget(d)
    d.add_files([str(src / "a.wav"), str(src / "notes.txt")])
    assert d.tracks() == ["music/a (2).wav", "music/a.wav"]
    d.list.clearSelection()
    d.list.setCurrentRow(1)
    d._remove()
    d.accept()
    assert extras.music_files(win.ctl.project) == ["music/a (2).wav"]
    win.ctl.undo.undo()
    assert extras.music_files(win.ctl.project) == ["music/a.wav"]


def test_music_player_plays_a_wav(qtbot, tmp_path):
    from mustard_studio.ui.media import MusicPlayer
    f = tmp_path / "s.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<h", 0) * 2000)
    pl = MusicPlayer()
    if not pl.available:
        pytest.skip("QtMultimedia missing")
    pl.play("s", str(f))
    assert pl.track == "s"
    pl.stop()
    assert pl.track == ""


def test_overlay_dialog(win, qtbot):
    from mustard_studio.ui.dialogs.extras import OverlayPackDialog
    d = OverlayPackDialog(win.ctl, win)
    qtbot.addWidget(d)
    d.kinds.buttons["volume"].click()
    assert d.list.count() == 11
    d.set_picture("overlay/volume/volume_0.png", png("blue"))
    d.set_picture("overlay/volume/volume_1.png", None)
    d.accept()
    assert [s[0] for s in extras.pack_slots(win.ctl.project, "volume") if s[2]] == ["0"]


def test_edit_buttons_language_and_bad_video(win, qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(type(win), "edit_music", lambda self: opened.append("music"))
    win.set_workspace("simple")
    qtbot.waitUntil(lambda: "music" in win.simple_left.rows)
    row = win.simple_left.rows["music"]
    assert row.add is None and row.edit is not None
    row.edit.click()
    assert opened == ["music"]
    assert win.simple_left.rows["power_images"].add is not None
    c = win.language_combo
    assert [c.itemData(i) for i in range(c.count())] == ["English", "German"]
    c.setCurrentIndex(1)
    assert win.ctl.resolver.language == "German"
    win.ctl.project.write_bytes("image/wall/muxlaunch.mp4", b"broken")
    win._video_check.setChecked(True)
    qtbot.wait(300)                                   # a broken video leaves the placeholder, no crash
    assert win.ctl.resolver.video_wallpaper("muxlaunch")
