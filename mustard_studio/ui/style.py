"""Application palettes and preference storage."""
from __future__ import annotations

import json
import os
import tempfile
import time

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory


# Interface themes: stored name -> name shown in the menu and in Preferences. The first one is the default.
UI_THEMES = {"dark_muos": "Dark MuOS", "dark_blue": "Dark Blue", "light": "Light", "system": "System"}
DEFAULT_UI_THEME = "dark_muos"


def apply_ui_theme(app: QApplication, name: str) -> None:
    """Apply the editor's own look. The MustardOS preview never reads these colours."""
    from . import theme_colours as tc
    app.setStyle(QStyleFactory.create("Fusion"))
    if name == "system":
        light = app.style().standardPalette().color(QPalette.Window).lightness() > 128
        tc.set_theme("light" if light else "dark_blue")
        app.setPalette(app.style().standardPalette())
        app.setStyleSheet("")
        return
    tc.set_theme(name)
    t = tc.table()
    p = QPalette()
    roles = {QPalette.Window: "window", QPalette.WindowText: "text", QPalette.Base: "base",
             QPalette.AlternateBase: "alt_base", QPalette.ToolTipBase: "tooltip", QPalette.ToolTipText: "text",
             QPalette.Text: "text", QPalette.Button: "button", QPalette.ButtonText: "text",
             QPalette.Highlight: "accent_sel", QPalette.HighlightedText: "text", QPalette.PlaceholderText: "muted",
             QPalette.Link: "info", QPalette.Mid: "border", QPalette.Midlight: "border_strong",
             QPalette.Dark: "pressed", QPalette.Light: "hover", QPalette.Shadow: "base",
             QPalette.BrightText: "on_accent"}
    for role, name in roles.items():
        p.setColor(role, QColor(t[name][:7]))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor(t["disabled"]))
    p.setColor(QPalette.Inactive, QPalette.Highlight, QColor(t["accent_sel"]))
    app.setPalette(p)
    app.setStyleSheet(build_stylesheet(t))


# Shared metrics: one place for radii and paddings.
RADIUS = 4
CONTROL_HEIGHT = 24


def build_stylesheet(t: dict[str, str]) -> str:
    """Hover / pressed / selected / checked / focus states from the colour tokens."""
    c = {k: v[:7] for k, v in t.items()}
    return f"""
QToolTip {{ background:{c['tooltip']}; color:{c['text']}; border:1px solid {c['border_strong']}; padding:4px; }}
QDockWidget::title {{ background:{c['header_bg']}; padding:4px 6px; }}
QMainWindow::separator {{ background:{c['window']}; width:5px; height:5px; }}
QMainWindow::separator:hover {{ background:{c['accent']}; }}
QSplitter::handle {{ background:{c['window']}; }}
QSplitter::handle:hover {{ background:{c['accent']}; }}
QStatusBar {{ background:{c['header_bg']}; }}
QStatusBar::item {{ border:0; }}
QFrame[role="statusline"] {{ background:{c['border_strong']}; border:0; }}
QToolBar {{ border:0; spacing:2px; padding:1px; }}
QToolBar::separator {{ background:{c['border']}; width:1px; margin:4px 4px; }}
QToolButton {{ border:1px solid transparent; border-radius:{RADIUS}px; padding:3px 5px; }}
QToolButton:hover {{ background:{c['hover']}; border-color:{c['border']}; }}
QToolButton:pressed {{ background:{c['pressed']}; }}
QToolButton:checked {{ background:{c['accent_sel']}; border-color:{c['accent']}; }}
QToolButton:checked:hover {{ background:{c['accent_sel_hover']}; }}
QToolButton:focus {{ border-color:{c['accent']}; }}
QToolButton:disabled {{ color:{c['disabled']}; }}
QToolButton::menu-indicator {{ image:none; }}
QPushButton {{ background:{c['button']}; border:1px solid {c['border']}; border-radius:{RADIUS}px;
              padding:3px 12px; min-height:18px; }}
QPushButton:hover {{ background:{c['hover']}; border-color:{c['border_strong']}; }}
QPushButton:pressed {{ background:{c['pressed']}; }}
QPushButton:checked {{ background:{c['accent_sel']}; border-color:{c['accent']}; }}
QPushButton:default {{ border-color:{c['accent']}; }}
QPushButton:focus {{ border-color:{c['accent']}; }}
QPushButton:disabled {{ color:{c['disabled']}; background:{c['window']}; border-color:{c['border']}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox {{ selection-background-color:{c['accent_sel']};
              selection-color:{c['text']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{
              border:1px solid {c['accent']}; }}
QComboBox:hover, QAbstractSpinBox:hover, QLineEdit:hover {{ border:1px solid {c['border_strong']}; }}
QComboBox QAbstractItemView {{ border:1px solid {c['border_strong']}; selection-background-color:{c['accent_sel']};
              outline:0; }}
QTreeView, QListView, QTableView {{ outline:0; }}
QTreeView::item:hover, QListView::item:hover, QTableView::item:hover {{ background:{c['hover']}; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{
              background:{c['accent_sel']}; color:{c['text']}; }}
QTreeView::item:selected:hover, QListView::item:selected:hover {{ background:{c['accent_sel_hover']}; }}
QTreeView:focus, QListView:focus, QTableView:focus {{ border:1px solid {c['accent']}; }}
QHeaderView::section {{ background:{c['header_bg']}; border:0; border-right:1px solid {c['border']};
              border-bottom:1px solid {c['border']}; padding:3px 6px; }}
QHeaderView::section:hover {{ background:{c['hover']}; }}
QTabBar::tab {{ background:{c['window']}; border:1px solid {c['border']}; border-bottom:0; padding:4px 10px;
              border-top-left-radius:{RADIUS}px; border-top-right-radius:{RADIUS}px; margin-right:1px; }}
QTabBar::tab:hover {{ background:{c['hover']}; }}
QTabBar::tab:selected {{ background:{c['header_bg']}; border-bottom:2px solid {c['accent']}; }}
QTabBar::tab:!selected {{ color:{c['text_dim']}; }}
QMenu {{ border:1px solid {c['border_strong']}; padding:3px; }}
QMenu::item {{ padding:4px 22px 4px 8px; border-radius:{RADIUS - 1}px; }}
QMenu::item:selected {{ background:{c['accent_sel']}; }}
QMenu::item:disabled {{ color:{c['disabled']}; }}
QMenu::icon:checked {{ background:{c['accent_sel']}; border:1px solid {c['accent']}; border-radius:{RADIUS - 1}px; }}
QMenu::separator {{ height:1px; background:{c['border']}; margin:3px 6px; }}
QMenuBar::item:selected {{ background:{c['hover']}; border-radius:{RADIUS}px; }}
QCheckBox:focus, QRadioButton:focus {{ color:{c['accent_text']}; }}
QGroupBox {{ border:1px solid {c['border']}; border-radius:{RADIUS}px; margin-top:12px; padding-top:4px; }}
QGroupBox::title {{ subcontrol-origin:margin; left:8px; padding:0 3px; color:{c['text_dim']}; }}
QProgressBar {{ border:1px solid {c['border']}; border-radius:3px; background:{c['base']}; }}
QProgressBar::chunk {{ background:{c['accent']}; border-radius:2px; }}
QSlider::handle:horizontal {{ background:{c['accent']}; border-radius:5px; width:10px; margin:-4px 0; }}
QSlider::groove:horizontal {{ height:3px; background:{c['border_strong']}; border-radius:1px; }}
QSlider::sub-page:horizontal {{ background:{c['accent']}; border-radius:1px; }}
QScrollBar:vertical {{ background:{c['window']}; width:11px; margin:0; }}
QScrollBar:horizontal {{ background:{c['window']}; height:11px; margin:0; }}
QScrollBar::handle {{ background:{c['border_strong']}; border-radius:4px; min-height:24px; min-width:24px; margin:2px; }}
QScrollBar::handle:hover {{ background:{c['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:none; }}
*[tone="muted"] {{ color:{c['muted']}; }}
*[tone="dim"] {{ color:{c['text_dim']}; }}
*[tone="warning"] {{ color:{c['warning']}; }}
*[tone="error"] {{ color:{c['error']}; }}
*[tone="success"] {{ color:{c['success']}; }}
*[tone="info"] {{ color:{c['info']}; }}
*[tone="accent"] {{ color:{c['accent_text']}; }}
*[tone="readonly"] {{ color:{c['readonly']}; }}
QLabel[role="title"] {{ font-weight:bold; font-size:13px; }}
QLabel[role="badge"] {{ border:1px solid {c['border_strong']}; border-radius:3px; padding:0px 4px; font-size:10px; }}
QLabel[role="sechint"] {{ color:{c['muted']}; font-size:11px; }}
QWidget[role="sechead"] {{ border-bottom:1px solid {c['border']}; }}
QToolButton[role="section"], QToolButton[role="section"]:checked {{ background:transparent; border:0;
              border-radius:0; padding:5px 4px; font-weight:bold; text-align:left; color:{c['text_dim']}; }}
QToolButton[role="section"]:hover, QToolButton[role="section"]:checked:hover {{ background:{c['hover']};
              color:{c['text']}; }}
QToolButton[role="section"]:focus {{ color:{c['accent_text']}; }}
QPushButton[role="seg"] {{ border-radius:0; padding:3px 10px; }}
QPushButton[role="add"] {{ padding:0px 6px; min-height:0px; font-size:11px; color:{c['accent_text']}; }}
QWidget[role="featrow"]:hover {{ background:{c['hover']}; }}
QListWidget[role="screens"] {{ border:0; background:transparent; }}
QListWidget[role="screens"]::item {{ padding:4px 8px; border-radius:4px; }}
QListWidget[role="screens"]::item:selected {{ background:{c['accent_sel']}; color:{c['text']}; }}
QListWidget[role="screens"]::item:hover {{ background:{c['hover']}; }}
QLabel[role="thumb"] {{ background:{c['base']}; border:1px solid {c['border']}; border-radius:3px; }}
QLineEdit[invalid="true"] {{ border:1px solid {c['error']}; }}
QWidget#canvas_header {{ background:{c['header_bg']}; border-bottom:1px solid {c['border']}; }}
"""


class Preferences:
    """Thin wrapper over QSettings with JSON values."""

    DEFAULTS = {"ui_theme": DEFAULT_UI_THEME, "autosave_minutes": 0, "recovery_seconds": 30, "grid_size": 10, "snap": True,
                "bundled_fallback": True, "recent": [], "recent_times": {}, "shortcuts": {}, "colour_presets": []}

    def __init__(self):
        custom = os.environ.get("MTS_SETTINGS_FILE")
        if custom:
            self.s = QSettings(custom, QSettings.IniFormat)
        else:
            self.s = QSettings(QSettings.IniFormat, QSettings.UserScope, "MustardOS Theme Studio",
                               "MustardOS Theme Studio")

    def get(self, key: str, default=None):
        v = self.s.value(key)
        if v is None:
            return self.DEFAULTS.get(key, default) if default is None else default
        try:
            return json.loads(v) if isinstance(v, str) else v
        except ValueError:
            return v

    def set(self, key: str, value) -> None:
        self.s.setValue(key, json.dumps(value))

    def ui_theme(self) -> str:
        """The interface theme, always a key of UI_THEMES. Settings from before Dark MuOS can hold "dark": it was
        the default then, saved with every change in Preferences, so it means today's default."""
        name = self.get("ui_theme")
        return name if name in UI_THEMES else DEFAULT_UI_THEME

    # -------------------------------------------------------- recent projects
    MAX_RECENT = 12

    def recent(self) -> list[str]:
        """Recent projects, newest first, without temporary files and repeated spellings of one path."""
        out, seen = [], set()
        for p in self.get("recent", []):
            p = os.path.normpath(p)
            key = os.path.normcase(p)
            if key not in seen and not is_temporary(p):
                seen.add(key)
                out.append(p)
        return out[:self.MAX_RECENT]

    def recent_time(self, path: str) -> float | None:
        """When a recent project was last opened; None if that was before the times were kept."""
        return self.get("recent_times", {}).get(os.path.normcase(path))

    def add_recent(self, path: str) -> None:
        path = os.path.normpath(path)
        if is_temporary(path):
            return
        key = os.path.normcase(path)
        times = self.get("recent_times", {}) | {key: time.time()}
        self._set_recent([path] + [p for p in self.recent() if os.path.normcase(p) != key], times)

    def remove_recent(self, paths: list[str]) -> None:
        gone = {os.path.normcase(os.path.normpath(p)) for p in paths}
        self._set_recent([p for p in self.recent() if os.path.normcase(p) not in gone], self.get("recent_times", {}))

    def clear_recent(self) -> None:
        self._set_recent([], {})

    def _set_recent(self, paths: list[str], times: dict[str, float]) -> None:
        paths = paths[:self.MAX_RECENT]
        keep = {os.path.normcase(p) for p in paths}
        self.set("recent", paths)
        self.set("recent_times", {k: t for k, t in times.items() if k in keep})


def is_temporary(path: str) -> bool:
    """Inside the system's folder for temporary files, which is emptied from time to time."""
    p = os.path.normcase(os.path.normpath(path))
    if "/appdata/local/temp/" in p.replace("\\", "/").lower():
        return True
    temp = tempfile.gettempdir()
    return any(p.startswith(os.path.normcase(t).rstrip("\\/") + os.sep) for t in {temp, os.path.realpath(temp)})
