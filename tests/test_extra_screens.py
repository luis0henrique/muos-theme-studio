"""General settings, passcode and charging screens, and typing on the on-screen keyboard."""
from conftest import make_theme
from PySide6.QtCore import QPointF, Qt

from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ThemeResolver
from mustard_studio.preview.screens import KEYBOARDS, Navigator, build_screens, keyboard_move


def resolver(tmp_path, ini="", w=720, h=720):
    files = {"scheme/default.ini": "[font]\nFONT_LIST_PAD_TOP = 0\n" + ini}
    return ThemeResolver(ThemeProject.open(make_theme(tmp_path / "t", files)), w, h)


def render(r, nav):
    from mustard_studio.preview.renderer import render_to_image
    return render_to_image(r, nav)


def element(res, el_id):
    return next(e for e in res.elements if e.id == el_id)


def press(nav, key):
    keys = [k for row in KEYBOARDS[nav.overlay.layout] for k in row]
    nav.overlay.selected = keys.index(key)
    nav.activate()


def test_general_settings_match_the_device():
    scr = build_screens()["muxtweakgen"]
    assert scr.title == "General"
    assert [i.label for i in scr.items] == ["Options  1 / 2", "Device Brightness", "Device Volume", "Audio Output",
                                            "Screenshot Hotkey", "Device Startup"]
    assert all(i.value for i in scr.items[1:])
    scr.set_section(1)
    assert [i.label for i in scr.items] == ["Additionals  2 / 2", "Date and Time", "Language", "Soundfont",
                                            "HDMI Output", "Device Lights", "Input Remap", "Passcode Settings",
                                            "Colour Temperature"]
    assert not any(i.value for i in scr.items)


def test_general_opens_from_configuration_and_its_hints_follow_the_row():
    nav = Navigator()
    nav.jump("muxconfig")
    assert nav.activate() == "muxtweakgen"
    assert nav.footer == [("lr", "Change"), ("b", "Back")]
    nav.activate()                                         # the page row has nothing to open
    assert nav.overlay is None and nav.screen.id == "muxtweakgen"
    nav.move(1)
    assert nav.footer == [("lr", "Change"), ("a", "Set"), ("b", "Back")]
    nav.page(1)
    nav.index = 7
    assert nav.footer == [("a", "Select"), ("b", "Back")]
    assert nav.activate() == "muxpasscfg"


def test_rows_without_a_value_keep_the_full_width(qtbot, tmp_path):
    r = resolver(tmp_path, "[misc]\nCONTENT_SIZE_TO_CONTENT = 1\n")
    nav = Navigator()
    nav.jump("muxtweakgen")
    nav.page(1)
    _img, res = render(r, nav)
    assert len({round(e.rect.width()) for e in res.elements if e.kind == "item"}) == 1


def test_code_is_typed_on_the_hex_keyboard(qtbot, tmp_path):
    nav = Navigator()
    nav.jump("muxpasscfg")
    nav.activate()
    assert nav.overlay.layout == "hex" and "Space" not in nav.overlay.options
    _img, res = render(resolver(tmp_path), nav)
    assert element(res, "keyboard") and len(nav.overlay.key_rects) == 17
    for key in "1A2B3C4":
        press(nav, key)
    assert nav.overlay.title == "1A2B3C"                    # six characters at most
    nav.backspace()
    press(nav, "OK")
    assert nav.focused_item().value == "01A2B3" and nav.overlay.text == "Passcode saved"
    nav.activate()
    nav.activate()
    assert nav.overlay.title == "01A2B3"
    nav.back()                                             # cancel keeps the code
    assert nav.overlay is None and nav.focused_item().value == "01A2B3"


def test_message_keyboard_changes_key_map():
    nav = Navigator()
    nav.jump("muxpasscfg")
    nav.move(1)
    nav.activate()
    press(nav, "abc")
    press(nav, "H")
    assert nav.overlay.layout == "text"                     # one capital, then lower case again
    press(nav, "i")
    for mode in ("abc", "ABC", "CAP"):
        press(nav, mode)
    assert nav.overlay.layout == "symbols"
    press(nav, "!")
    press(nav, "OK")
    assert nav.focused_item().value == "Hi!"


def test_keyboard_focus_stays_in_its_row_and_reaches_ok():
    assert keyboard_move(9, 1, 0) == 0 and keyboard_move(0, -1, 0) == 9
    assert keyboard_move(14, 0, 1, "hex") == 16 and keyboard_move(16, 0, -1, "hex") == 14
    assert keyboard_move(15, 0, 1, "hex") == 0 and keyboard_move(2, 0, -1, "hex") == 16


def test_passcode_rollers(qtbot, tmp_path):
    r = resolver(tmp_path, "[roll]\nROLL_SELECT_BACKGROUND = 00FF00\nROLL_BACKGROUND = 0000FF\nROLL_RADIUS = 0\n"
                           "ROLL_SELECT_RADIUS = 0\n")
    nav = Navigator()
    nav.jump("muxpass")
    nav.move(1)
    img, res = render(r, nav)
    rollers = [e for e in res.elements if e.kind == "roller"]
    assert len(rollers) == 6 and all((e.rect.width(), e.rect.height()) == (80, 320) for e in rollers)

    def band(e):
        return img.pixelColor(int(e.rect.left()) + 4, int(e.rect.center().y())).name()
    assert band(rollers[1]) == "#00ff00" and band(rollers[0]) == "#0000ff"
    nav.focused_item().step(-1)
    assert nav.focused_item().value == "F"


def test_charging_screen(qtbot, tmp_path):
    r = resolver(tmp_path, "[charging]\nCHARGER_BACKGROUND = 102030\nCHARGER_Y_POS = 100\n")
    nav = Navigator()
    nav.jump("muxcharge")
    img, res = render(r, nav)
    panel = element(res, "charge")
    assert (panel.rect.top(), panel.rect.height()) == (370, 180) and panel.movable
    assert not any(e.id.startswith(("header", "footer", "list")) for e in res.elements)
    assert img.pixelColor(5, 5).name() == "#102030"         # the colour also covers the rest of the screen


def test_charging_while_on_only_changes_the_battery(qtbot, tmp_path):
    r = resolver(tmp_path, "[battery]\nBATTERY_ACTIVE = 00FF00\n")
    nav = Navigator()
    nav.jump("muxconfig")
    _img, before = render(r, nav)
    nav.status.charging = True
    _img, after = render(r, nav)
    assert [e.id for e in before.elements] == [e.id for e in after.elements]
    status = element(after, "header.status")
    assert "capacity_charging_80" in status.asset_target and ("battery", "BATTERY_ACTIVE") in status.props
    assert ("battery", "BATTERY_NORMAL") in element(before, "header.status").props


def test_preview_keys_and_clicks(qtbot, tmp_path):
    from mustard_studio.ui.main_window import MainWindow
    w = MainWindow()
    qtbot.addWidget(w)
    w.ctl.set_project(ThemeProject.open(make_theme(tmp_path / "t", {"scheme/default.ini": "[misc]\n"})))
    w.ctl.set_mode("preview")
    nav, canvas = w.ctl.nav, w.canvas
    w.ctl.screen_jump("muxtweakgen")
    canvas._preview_key(Qt.Key_Down)
    canvas._preview_key(Qt.Key_Right)
    assert nav.focused_item().value == "51%" and canvas.sounds.last == "option"
    w.ctl.screen_jump("muxpass")
    canvas._preview_key(Qt.Key_Down)
    assert nav.screen.items[0].value == "1"
    w.ctl.screen_jump("muxpasscfg")
    canvas._preview_key(Qt.Key_Return)
    canvas._rerender()
    rect = nav.overlay.key_rects[0]
    canvas._preview_click(canvas.rect_to_widget(rect).center())
    assert nav.overlay.title == "A"
    canvas._preview_key(Qt.Key_Backspace)
    assert nav.overlay.title == ""
    canvas._preview_click(QPointF(1, 1))
    canvas._preview_key(Qt.Key_Escape)
    assert nav.overlay is None and nav.screen.id == "muxpasscfg"
