"""Interface themes (Dark MuOS, Dark Blue, Light, System) and the program icon."""
import json

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon

from mustard_studio.app import APP_ICON
from mustard_studio.ui import theme_colours as tc
from mustard_studio.ui.start_page import BRAND
from mustard_studio.ui.style import UI_THEMES, Preferences


@pytest.fixture
def win(qtbot):
    from mustard_studio.ui.main_window import MainWindow
    w = MainWindow()
    qtbot.addWidget(w)
    yield w
    w._set_ui_theme("dark_muos")                 # the colours are shared by the whole test run


@pytest.mark.parametrize("stored, used", [(None, "dark_muos"), ("dark", "dark_muos"), ("dark_blue", "dark_blue"),
                                          ("light", "light"), ("system", "system"), ("gone", "dark_muos")])
def test_stored_theme(stored, used):
    prefs = Preferences()
    if stored is not None:
        prefs.set("ui_theme", stored)
    assert prefs.ui_theme() == used


def test_menu_and_preferences_agree(win):
    from mustard_studio.ui.dialogs.misc import PreferencesDialog
    assert [a.text() for a in win._theme_actions.values()] == ["Dark MuOS", "Dark Blue", "Light", "System"]
    assert win._theme_actions["dark_muos"].isChecked() and win.prefs.s.value("ui_theme") is None
    win._theme_actions["dark_blue"].trigger()
    assert tc.table() is tc.DARK_BLUE and json.loads(win.prefs.s.value("ui_theme")) == "dark_blue"
    dlg = PreferencesDialog(win.prefs, win)
    assert dlg.ui_theme.currentText() == "Dark Blue"
    dlg.ui_theme.setCurrentIndex(dlg.ui_theme.findText("Light"))
    win.prefs.set("ui_theme", dlg.values()["ui_theme"])
    win._apply_prefs()
    assert tc.table() is tc.LIGHT and win._theme_actions["light"].isChecked()
    for name in UI_THEMES:
        win._set_ui_theme(name)


def test_dark_muos_has_the_start_screen_colours():
    t, brand = tc.DARK_MUOS, BRAND["dark"]
    assert (t["accent"], t["base"], t["window"]) == (brand["brand"], brand["page"], brand["card"])
    assert all(set(table) == set(t) for table in tc.TABLES.values())


def test_dark_muos_marks_do_not_look_like_the_accent():
    hues = {k: QColor(tc.DARK_MUOS[k]).hslHue() for k in ("accent", "warning", "error", "success", "info", "readonly")}
    values = sorted(hues.values())
    gaps = [b - a for a, b in zip(values, values[1:])] + [values[0] + 360 - values[-1]]
    assert min(gaps) >= 15, hues


def test_program_icon(qtbot):
    icon = QIcon(str(APP_ICON))
    assert {16, 24, 32, 48, 256} <= {s.width() for s in icon.availableSizes()}
    img = icon.pixmap(QSize(256, 256)).toImage()
    solid = {img.pixelColor(x, y).name() for x in range(0, img.width(), 3) for y in range(0, img.height(), 3)
             if img.pixelColor(x, y).alpha() == 255}
    assert solid == {BRAND["dark"]["brand"]} and img.pixelColor(0, 0).alpha() == 0
