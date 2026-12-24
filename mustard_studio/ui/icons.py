"""Central icon registry: Tabler Icons (MIT, see resources/icons/LICENSE-tabler-icons.txt).

Every icon in the editor comes from here, so one action always has the same
picture wherever it appears (toolbar, menu, context menu, dialog). The SVGs
use ``stroke="currentColor"``; it is replaced with a colour from the active
palette so icons stay readable in the dark and light interface themes.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ICON_DIR = Path(__file__).resolve().parents[2] / "resources" / "icons"

# QAction objectName -> icon file (without .svg).  Same action, same icon, everywhere.
ACTION_ICONS = {
    "act_newproject": "file-plus", "act_openproject": "file-description", "act_opentheme": "folder-open",
    "act_openthemefolder": "folder", "act_save": "device-floppy", "act_saveas": "file-arrow-right",
    "act_saveacopy": "copy", "act_exporttheme": "file-export", "act_importassets": "file-import",
    "act_closeproject": "square-x", "act_exit": "logout", "act_undo": "arrow-back-up",
    "act_redo": "arrow-forward-up", "act_copyproperties": "clipboard-copy", "act_pasteproperties": "clipboard",
    "act_cutfile": "cut", "act_duplicatefile": "copy", "act_deletefile": "trash", "act_renamefile": "cursor-text",
    "act_selectallfiles": "select-all", "act_preferences": "settings", "act_zoomin": "zoom-in",
    "act_zoomout": "zoom-out", "act_fittowindow": "maximize", "act_actualsize100": "zoom-reset",
    "act_showgrid": "grid-dots", "act_showguides": "ruler-2", "act_showrulers": "ruler",
    "act_showelementboundaries": "border-outer", "act_snapping": "magnet", "act_clearguides": "eraser",
    "act_resetworkspacelayout": "layout", "act_ws_simple": "layout", "act_ws_advanced": "layout-dashboard",
    "act_previewmode": "player-play", "act_projectsettings": "adjustments",
    "act_thememetadata": "tags", "act_manageresolutions": "dimensions", "act_newresolution": "square-plus",
    "act_compareresolutionssidebyside": "columns-2", "act_managealternatives": "palette",
    "act_validatetheme": "circle-check", "act_generatepreviewimage": "photo",
    "act_generatepreviewsforallresolutions": "photo-plus", "act_savescreenshotofpreview": "camera",
    "act_assetmanager": "library-photo", "act_schemeeditor": "list-details", "act_coloureditor": "color-swatch",
    "act_fontmanager": "typography", "act_glyphbrowser": "icons", "act_batchrename": "forms",
    "act_resourceinspector": "list-search", "act_comparewithscreenshot": "git-compare",
    "act_editassetsmuxzip": "file-zip", "act_playinterfacesound": "volume", "act_documentation": "book",
    "act_bootandpowerscreens": "power", "act_backgroundmusic": "music", "act_ingameoverlays": "battery-2",
    "act_ledcolours": "bulb", "act_nextrandomwallpaper": "arrows-shuffle", "act_onscreenkeyboard": "keyboard", "act_reloadfilesfromdisk": "restore", "act_navigationsounds": "volume", "act_compactpropertynames": "typography", "act_cataloguenames": "tags",
    "act_mustardosthemedocsonline": "world-www", "act_keyboardshortcuts": "keyboard", "act_about": "info-circle",
}

# Actions that also show their icon inside a menu: the frequent ones and the main tools. The others are text only
# there, which keeps the left column free for checkmarks; a toolbar still shows their icon.
# Right-click menus follow the same rule: an icon for the main actions, none for rename, duplicate, locate...
MENU_ICONS = {
    "act_newproject", "act_openproject", "act_opentheme", "act_save", "act_exporttheme", "act_importassets",
    "act_undo", "act_redo", "act_cutfile", "act_copyproperties", "act_pasteproperties", "act_deletefile",
    "act_preferences", "act_zoomin", "act_zoomout", "act_fittowindow", "act_actualsize100", "act_previewmode",
    "act_resetworkspacelayout", "act_projectsettings", "act_validatetheme", "act_generatepreviewimage",
    "act_assetmanager", "act_schemeeditor", "act_fontmanager", "act_glyphbrowser", "act_coloureditor",
    "act_documentation",
}

# Names for actions that are not QActions (context menus, dialog buttons).
OPEN = "file-code"
RENAME = "cursor-text"
DELETE = "trash"
DUPLICATE = "copy"
LOCATE = "folder-search"
REPLACE = "replace"
IMPORT = "file-import"
EXPORT = "file-export"
REVEAL = "external-link"
IMAGE_TOOLS = "adjustments-horizontal"
ADD = "plus"
PREVIEW = "eye"
DEFAULT = "star"
SWITCH = "arrows-exchange"
INSPECT = "list-search"
EDIT_COLOUR = "color-picker"


def _palette_colours() -> tuple[str, str]:
    app = QApplication.instance()
    pal = app.palette() if app else QPalette()
    return pal.color(QPalette.WindowText).name(), pal.color(QPalette.Disabled, QPalette.WindowText).name()


@lru_cache(maxsize=512)
def _pixmap(name: str, colour: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = ICON_DIR / f"{name}.svg"
    if name == "blank" or not p.exists():
        return pm
    data = p.read_text(encoding="utf-8").replace("currentColor", colour)
    r = QSvgRenderer(QByteArray(data.encode("utf-8")))
    qp = QPainter(pm)
    r.render(qp, QRectF(0, 0, size, size))
    qp.end()
    return pm


@lru_cache(maxsize=512)
def _icon(name: str, normal: str, disabled: str) -> QIcon:
    ic = QIcon()
    for size in (16, 20, 24, 32):
        ic.addPixmap(_pixmap(name, normal, size), QIcon.Normal)
        ic.addPixmap(_pixmap(name, disabled, size), QIcon.Disabled)
    return ic


def icon(name: str, tone: str | None = None) -> QIcon:
    """An icon in the current text colour, or in a colour token (e.g. tone="accent")."""
    normal, disabled = _palette_colours()
    if tone:
        from . import theme_colours as tc
        normal = tc.hex(tone)
    return _icon(name, normal, disabled)


def apply_action_icons(actions) -> None:
    for a in actions:
        name = ACTION_ICONS.get(a.objectName())
        if name:
            a.setIcon(icon(name))
            a.setIconVisibleInMenu(a.objectName() in MENU_ICONS)


def missing_action_icons(actions) -> list[str]:
    return [a.objectName() for a in actions if not a.isSeparator() and a.objectName() not in ACTION_ICONS]


def clear_cache() -> None:
    _pixmap.cache_clear()
    _icon.cache_clear()
