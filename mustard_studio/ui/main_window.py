"""Main application window: menus, toolbars, docks, project lifecycle."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QImage
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDockWidget, QFileDialog, QFormLayout, QTabWidget,
                               QHBoxLayout, QInputDialog, QLabel, QLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QSizePolicy, QSplitter, QStackedWidget, QToolBar, QVBoxLayout,
                               QWidget)

from .. import __version__
from ..core.assets import IMAGE_EXTS, classify
from ..core.constants import CATALOGUE_FORMATS, MODULES
from ..core.resolutions import detect_resolutions, pretty
from ..core.export import ExportOptions, export_theme
from ..core.project import ThemeProject, app_cache_dir
from ..core.validation import validate
from ..preview.screens import SCENARIOS
from .asset_library import AssetLibrary
from .canvas import PreviewCanvas
from .controller import ProjectController
from .dialogs.asset_import import AssetImportDialog
from .dialogs.image_tools import ImageToolsDialog
from .dialogs.misc import (AlternativesDialog, BatchRenameDialog, ExportDialog, MetadataDialog,
                           PreferencesDialog, ShortcutsDialog)
from .dialogs.new_project import NewProjectDialog
from .dialogs.tools import (FontManagerDialog, GlyphBrowserDialog, MuxzipDialog,
                            ResourceInspectorDialog, SoundPlayer)
from .explorer import ProjectExplorer
from .colour_editor import ColourEditorPanel
from .guards import install_wheel_guard
from . import icons
from .icons import apply_action_icons, icon
from .widgets import AdaptiveBar, ChipLabel
from .inspector import Inspector
from .raw_editor import RawEditor
from .scheme_editor import SchemeEditor
from .style import Preferences, apply_ui_theme
from .tasks import TaskManager, TaskStatusWidget
from .theme_colours import set_tone
from .validation_panel import ValidationPanel
from .features_panel import FeaturesPanel
from .media import VideoFrames
from .simple import ScreenPanel, SimpleSidebar

DOCS_ONLINE = "https://muos.dev/themes/structure"
LAYOUT_VERSION = 4
DOCK_MIN_WIDTH = 160          # docks can be narrowed this far; their contents wrap or scroll
# Qt's standard keys for these are names of special keyboard keys on Windows ("Settings", "Exit"), which the menu
# would show as if they were shortcuts. Older settings files can still hold them.
SPECIAL_KEY_NAMES = {"Settings", "Exit"}
SCREENS = ["muxlaunch", "muxplore", "muxcollect", "muxhistory", "muxapp", "muxinfo", "muxconfig", "muxoption"]


class WelcomePage(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        # An explicit minimum keeps this page from setting the minimum width of the
        # central area (and therefore how far the side panels can be widened).
        self.setMinimumSize(1, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 32, 40, 32)
        title = QLabel("<h1>MustardOS Theme Studio</h1><p>Visual theme editor for MustardOS "
                       f"(muOS) handhelds • version {__version__}</p>")
        title.setWordWrap(True)
        lay.addWidget(title)
        row = QHBoxLayout()
        col = QVBoxLayout()
        for text, fn, ic in (("Create New Theme…", win.new_project, "file-plus"),
                             ("Open Theme (.muxthm / .zip)…", win.open_archive, "folder-open"),
                             ("Open Theme Folder…", win.open_folder, "folder"),
                             ("Open Project (.mtsproj)…", win.open_project_file, "file-description"),
                             ("Documentation", win.show_docs, "book")):
            b = QPushButton(icon(ic), text)
            b.setMinimumHeight(34)
            b.setMinimumWidth(0)
            b.setStyleSheet("text-align:left; padding-left:12px;")
            b.clicked.connect(fn)
            col.addWidget(b)
        col.addStretch(1)
        row.addLayout(col, 1)
        rc = QVBoxLayout()
        rc.addWidget(QLabel("<b>Recent projects</b>"))
        self.recent = QListWidget()
        self.recent.itemActivated.connect(lambda it: win.open_path(it.data(Qt.UserRole)))
        rc.addWidget(self.recent)
        row.addLayout(rc, 2)
        lay.addLayout(row, 1)
        self.refresh()

    def refresh(self) -> None:
        self.recent.clear()
        for p in self.win.prefs.get("recent", []):
            it = QListWidgetItem(p)
            it.setData(Qt.UserRole, p)
            if not os.path.exists(p):
                it.setForeground(Qt.gray)
                it.setToolTip("Missing")
            self.recent.addItem(it)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        install_wheel_guard()             # no accidental value changes while scrolling panels
        self.prefs = Preferences()
        apply_ui_theme(QApplication.instance(), self.prefs.get("ui_theme", "dark"))    # icons take its colours
        self.ctl = ProjectController(self)
        self.tasks = TaskManager(self)
        self.sound = SoundPlayer()
        self.setWindowTitle("MustardOS Theme Studio")
        self._fit_to_screen(1500, 940)
        self.setDockNestingEnabled(True)
        self._build_central()
        self._build_docks()
        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_statusbar()
        self._connect()
        self._apply_prefs()
        for d in (self.d_simple_left, self.d_simple_right):
            d.hide()
        self._default_state = self.saveState()
        geo = self.prefs.s.value("geometry")
        if isinstance(geo, QByteArray):
            self.restoreGeometry(geo)          # Qt keeps this one on the screen by itself
        if self.prefs.get("layout_version", 0) == LAYOUT_VERSION:
            self.scheme.restore_layout(self.prefs.get("scheme_layout", None))
        self.workspace = ""
        # Simple is the default for new users; a chosen workspace is remembered
        self.set_workspace(self.prefs.get("workspace", "simple"), save=False)
        self._recovery_timer = QTimer(self)
        self._recovery_timer.timeout.connect(self._write_recovery)
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._autosave)
        self._restart_timers()
        self._update_enabled()
        QTimer.singleShot(200, self._offer_recovery)

    def _fit_to_screen(self, width: int, height: int) -> None:
        """Resize the window, but never beyond the usable screen area (title bar and borders included)."""
        area = self.screen().availableGeometry()
        frame = self.frameGeometry().size() - self.size()
        # before the window is first shown Qt does not know its frame yet: reserve a usual title bar
        self.resize(min(width, area.width() - max(frame.width(), 16)),
                    min(height, area.height() - max(frame.height(), 40)))

    # ================================================================== build
    def _build_central(self) -> None:
        self.stack = QStackedWidget()
        self.welcome = WelcomePage(self)
        editor = QWidget()
        lay = QVBoxLayout(editor)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.preview_bar = QToolBar("Preview target")
        self.preview_bar2 = QToolBar("Preview screen")
        self.canvas = PreviewCanvas(self.ctl)
        self.canvas_header = AdaptiveBar()
        self.canvas_header.setObjectName("canvas_header")
        self.canvas_header.setAttribute(Qt.WA_StyledBackground, True)
        lay.addWidget(self.canvas_header)
        lay.addWidget(self.canvas, 1)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(editor)
        self.setCentralWidget(self.stack)

    # feature id -> what "+ Add" does in the Simple workspace (more come with later updates)
    FEATURE_ADD = {"alternatives": "manage_alternatives", "resolutions": "_add_resolution",
                   "grid": "_add_grid", "carousel": "_add_carousel", "free_layout": "_add_free_layout",
                   "highlight_zoom": "_add_highlight_zoom", "menu_style": "_add_menu_style"}
    # features with an editor of their own: "Edit" in Simple, double-click in the Theme Features panel
    FEATURE_EDIT = {"boot_logo": "edit_splash", "power_images": "_edit_power", "splash_colours": "edit_splash",
                    "music": "edit_music", "overlay_packs": "edit_overlay_packs", "leds": "edit_leds",
                    "menu_style": "edit_menu_style", "style_tweaks": "edit_menu_style"}
    FEATURE_ADD = FEATURE_EDIT | FEATURE_ADD

    def edit_feature(self, feature_id: str) -> None:
        if self.ctl.project and not self.ctl.busy and feature_id in self.FEATURE_EDIT:
            getattr(self, self.FEATURE_EDIT[feature_id])()

    def edit_splash(self, role: str = "bootlogo") -> None:
        from .dialogs.extras import SplashDialog
        SplashDialog(self.ctl, role, self).exec()

    def _edit_power(self) -> None:
        self.edit_splash("reboot")

    def edit_music(self) -> None:
        from .dialogs.extras import MusicDialog
        MusicDialog(self.ctl, self).exec()

    def edit_overlay_packs(self) -> None:
        from .dialogs.extras import OverlayPackDialog
        OverlayPackDialog(self.ctl, self).exec()

    def edit_leds(self) -> None:
        from .dialogs.extras import LedDialog
        LedDialog(self.ctl, self).exec()

    def add_feature(self, feature_id: str) -> None:
        slot = self.FEATURE_ADD.get(feature_id)
        if slot:
            getattr(self, slot)()

    def _add_resolution(self) -> None:
        self.manage_resolutions(add=True)

    def _add_grid(self) -> None:
        self.ctl.screen_jump("muxlaunch")
        self.screen_panel.switch("grid")

    def _add_carousel(self) -> None:
        self.ctl.screen_jump("muxlaunch")
        self.screen_panel.switch("carousel")

    def _add_free_layout(self) -> None:
        self.ctl.screen_jump("muxlaunch")
        self.screen_panel.switch("free")

    def _add_menu_style(self) -> None:
        self.ctl.screen_jump("muxlaunch")
        self.screen_panel.switch("style")

    def edit_menu_style(self) -> None:
        """Adjust the main menu style; picks one first when the theme names none."""
        from ..core.menu_style import named_style
        from .dialogs.menu_style import StyleDialog
        self.ctl.screen_jump("muxlaunch")
        if not named_style(self.ctl.resolver):
            self.screen_panel.switch("style")
        if named_style(self.ctl.resolver):
            StyleDialog(self.ctl, self).exec()

    def _add_highlight_zoom(self) -> None:
        from ..core.layout_json import FOCUS_ZOOM_DEFAULT
        self._add_free_layout()
        self.screen_panel.refresh()
        self.screen_panel.zoom.setValue(FOCUS_ZOOM_DEFAULT)

    # -------------------------------------------------------------- workspaces

    def _state_key(self, workspace: str) -> str:
        return "window_state" if workspace == "advanced" else f"window_state_{workspace}"

    def set_workspace(self, workspace: str, save: bool = True) -> None:
        """Simple (screens, features, layout switcher) or Advanced (every panel). Each keeps its own layout."""
        # Halfway through a switch the panels of both workspaces are shown. Their combined minimum height must
        # not reach the window: it would grow past the screen (QWindowsWindow::setGeometry warning).
        self.layout().setSizeConstraint(QLayout.SetNoConstraint)
        try:
            self._switch_workspace(workspace, save)
        finally:
            self.layout().setSizeConstraint(QLayout.SetDefaultConstraint)

    def _switch_workspace(self, workspace: str, save: bool) -> None:
        workspace = "advanced" if workspace == "advanced" else "simple"
        if save and self.workspace:
            self.prefs.s.setValue(self._state_key(self.workspace), self.saveState())
        self.workspace = workspace
        self.prefs.set("workspace", workspace)
        simple = workspace == "simple"
        state = self.prefs.s.value(self._state_key(workspace)) \
            if self.prefs.get("layout_version", 0) == LAYOUT_VERSION else None
        if isinstance(state, QByteArray) and self.restoreState(state):
            pass
        elif simple:
            self._simple_default_layout()
        else:
            self.restoreState(self._default_state)
            for d in self._docks():
                d.setVisible(d.objectName() not in ("dock_simple_left", "dock_simple_right"))
        self._place_inspector(simple)
        for d in self._docks():
            if d.objectName() in ("dock_simple_left", "dock_simple_right"):
                d.setVisible(simple)
            elif simple:
                d.hide()
        self.preview_bar2.setVisible(not simple)
        for a in self._advanced_tools:
            if simple:
                self.main_toolbar.removeAction(a)
            elif a not in self.main_toolbar.actions():
                self.main_toolbar.insertAction(self._ws_sep, a)
        self.a_simple.setChecked(simple)
        self.a_advanced.setChecked(not simple)
        self._hide_stale_tab_bars()
        self.canvas_header.setVisible(True)

    def _simple_default_layout(self) -> None:
        for d in self._docks():
            d.setVisible(d.objectName() in ("dock_simple_left", "dock_simple_right"))
            if d.isVisible() and d.isFloating():
                d.setFloating(False)
        self.resizeDocks([self.d_simple_left, self.d_simple_right], [290, 380], Qt.Horizontal)
        self.simple_split.setSizes([170, 700])

    def _hide_stale_tab_bars(self) -> None:
        """Qt can leave a dock tab bar on screen when every dock in that tab group is hidden."""
        from PySide6.QtWidgets import QTabBar
        shown = {d.windowTitle() for d in self._docks() if d.isVisible()}
        for tb in self.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
            titles = {tb.tabText(i) for i in range(tb.count())}
            if titles and len(titles & shown) < 2:
                tb.hide()

    def _place_inspector(self, simple: bool) -> None:
        """One Properties Inspector: under the Screen panel in Simple, its own dock in Advanced."""
        if simple and self.inspector.parent() is not self.simple_split:
            self.d_inspector.setWidget(None)
            self.simple_split.addWidget(self.inspector)
            self.simple_split.setSizes([170, 700])
        elif not simple and self.d_inspector.widget() is not self.inspector:
            self.d_inspector.setWidget(self.inspector)
        self.inspector.show()

    def _dock(self, title: str, widget: QWidget, area, name: str) -> QDockWidget:
        d = QDockWidget(title, self)
        d.setObjectName(name)
        d.setWidget(widget)
        # Every dock can be narrowed to this; contents must wrap or scroll below it.
        d.setMinimumWidth(DOCK_MIN_WIDTH)
        self.addDockWidget(area, d)
        return d

    def _docks(self) -> list[QDockWidget]:
        names = ("d_simple_left", "d_simple_right", "d_explorer", "d_features", "d_assets", "d_inspector",
                 "d_colours", "d_scheme", "d_raw", "d_valid", "d_device")
        return [d for d in (getattr(self, n, None) for n in names)
                if d is not None]

    def _build_docks(self) -> None:
        self.explorer = ProjectExplorer(self.ctl)
        self.assets = AssetLibrary(self.ctl)
        self.inspector = Inspector(self.ctl)
        self.scheme = SchemeEditor(self.ctl)
        self.scheme.panel.compact = bool(self.prefs.get("compact_names", True))
        self.raw = RawEditor(self.ctl)
        self.validation = ValidationPanel(self.ctl)
        self.d_explorer = self._dock("Project Explorer", self.explorer, Qt.LeftDockWidgetArea, "dock_explorer")
        self.d_assets = self._dock("Asset Library", self.assets, Qt.LeftDockWidgetArea, "dock_assets")
        self.features = FeaturesPanel(self.ctl)
        self.features.editors = set(self.FEATURE_EDIT)
        self.features.editFeature.connect(self.edit_feature)
        self.d_features = self._dock("Theme Features", self.features, Qt.LeftDockWidgetArea, "dock_features")
        self.d_inspector = self._dock("Properties Inspector", self.inspector, Qt.RightDockWidgetArea,
                                      "dock_inspector")
        self.d_scheme = self._dock("Scheme Editor", self.scheme, Qt.RightDockWidgetArea, "dock_scheme")
        self.d_raw = self._dock("INI Editor", self.raw, Qt.BottomDockWidgetArea, "dock_raw")
        self.d_valid = self._dock("Validation", self.validation, Qt.BottomDockWidgetArea, "dock_validation")
        self.d_device = self._dock("Device Settings", self._device_settings_widget(),
                                   Qt.RightDockWidgetArea, "dock_device")
        self.colours = ColourEditorPanel(self.ctl)
        self.d_colours = self._dock("Colour Editor", self.colours, Qt.RightDockWidgetArea, "dock_colours")
        # Simple workspace (docs/mockups/simple_workspace.html)
        self.simple_left = SimpleSidebar(self.ctl, addable=set(self.FEATURE_ADD), editors=set(self.FEATURE_EDIT))
        self.simple_left.editFeature.connect(self.edit_feature)
        self.simple_left.addFeature.connect(self.add_feature)
        self.d_simple_left = self._dock("Screens and features", self.simple_left, Qt.LeftDockWidgetArea,
                                        "dock_simple_left")
        self.screen_panel = ScreenPanel(self.ctl)
        self.screen_panel.adjustStyle.connect(self.edit_menu_style)
        self.simple_split = QSplitter(Qt.Vertical)
        self.simple_split.setChildrenCollapsible(False)
        self.simple_split.addWidget(self.screen_panel)
        self.d_simple_right = self._dock("Screen", self.simple_split, Qt.RightDockWidgetArea, "dock_simple_right")
        self.splitDockWidget(self.d_explorer, self.d_assets, Qt.Vertical)
        self.tabifyDockWidget(self.d_explorer, self.d_features)
        self.d_explorer.raise_()
        # Properties Inspector | Colour Editor | Scheme Editor | Device Settings
        self.tabifyDockWidget(self.d_inspector, self.d_colours)
        self.tabifyDockWidget(self.d_colours, self.d_scheme)
        self.tabifyDockWidget(self.d_scheme, self.d_device)
        self.setTabPosition(Qt.RightDockWidgetArea, QTabWidget.South)
        self.d_inspector.raise_()
        self.tabifyDockWidget(self.d_raw, self.d_valid)
        self.d_raw.raise_()
        self.resizeDocks([self.d_explorer, self.d_inspector], [250, 510], Qt.Horizontal)
        self.resizeDocks([self.d_raw], [230], Qt.Vertical)

    def _device_settings_widget(self) -> QWidget:
        from PySide6.QtWidgets import QScrollArea
        w = QWidget()
        f = QFormLayout(w)
        f.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)     # controls keep their natural width
        f.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        f.setContentsMargins(8, 6, 8, 6)
        f.setVerticalSpacing(5)

        def heading(text):
            lb = QLabel(f"<b>{text}</b>")
            lb.setWordWrap(True)
            return lb
        w.setToolTip("The user's Customisation settings on the device. They change the preview only; "
                     "nothing is written to the theme.")
        ds = self.ctl.device_settings
        f.addRow(heading("Resolution scaling (MustardOS Display settings)"))
        ts = QComboBox()
        for label, v in (("No scaling", 0), ("Scale, keep aspect ratio (default)", 1), ("Stretch to screen", 2)):
            ts.addItem(label, v)
        ts.setCurrentIndex(ds.theme_scaling)
        ts.setToolTip("How MustardOS draws a theme folder whose resolution differs from the screen. "
                      "Only affects resolutions without their own folder.")
        ts.currentIndexChanged.connect(lambda _i: (setattr(ds, "theme_scaling", ts.currentData()),
                                                   self.ctl.invalidate()))
        f.addRow("Theme scaling", ts)
        bs = QComboBox()
        for label, v in (("Native size, centred", 0), ("Fit inside screen", 1), ("Cover screen (default)", 2)):
            bs.addItem(label, v)
        bs.setCurrentIndex(ds.background_scale)
        bs.setToolTip("How MustardOS draws a wallpaper whose size differs from the screen. Aspect ratio is always "
                      "kept; the image file is never changed.")
        bs.currentIndexChanged.connect(lambda _i: (setattr(ds, "background_scale", bs.currentData()),
                                                   self.ctl.previewChanged.emit()))
        f.addRow("Background scaling", bs)
        self._scaling_widgets = (ts, bs)
        vw = QCheckBox()
        vw.setToolTip("Shows the first frame of a video wallpaper, as if the user had turned videos on.")
        vw.toggled.connect(lambda v: (setattr(ds, "video_wallpaper", v), self.ctl.previewChanged.emit()))
        self._video_check = vw
        f.addRow("Video wallpapers", vw)
        self.language_combo = QComboBox()
        self.language_combo.setToolTip("Device language. The theme's own pictures and fonts for it are used.")
        self.language_combo.currentIndexChanged.connect(
            lambda _i: self.ctl.set_language(self.language_combo.currentData()))
        f.addRow("Language", self.language_combo)
        fs = QComboBox()
        for label, v in (("Theme fonts (default)", "theme"), ("MustardOS font (Noto Sans)", "system"),
                         ("Font file on this computer…", "file")):
            fs.addItem(label, v)
        fs.setToolTip("The device's Customisation font option. Theme fonts (.ttf, .otf and .bin from the theme's "
                      "font folders) are always drawn as the device draws them; the other choices preview the "
                      "MustardOS font or try any .ttf, .otf or .bin file before you add it to the theme.")

        def font_changed(_i, combo=fs):
            v = combo.currentData()
            if v == "file":
                path, _f = QFileDialog.getOpenFileName(self, "Preview a Font", ds.font_file or "",
                                                       "Fonts (*.ttf *.otf *.bin);;All files (*)")
                if not path:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(combo.findData(ds.font_source))
                    combo.blockSignals(False)
                    return
                ds.font_file = path
                combo.setToolTip(f"Previewing {path}")
            ds.font_source = v
            self.ctl.previewChanged.emit()
        fs.currentIndexChanged.connect(font_changed)
        self._font_source_combo = fs
        f.addRow("Font", fs)
        self._fill_languages()
        f.addRow(heading("Interface"))

        def glyph_combo(attr):
            c = QComboBox()
            for label, v in (("Theme setting", -2), ("Native size", -1), ("Automatic", 0), ("16 px", 16),
                             ("24 px", 24), ("32 px", 32), ("48 px", 48), ("64 px", 64)):
                c.addItem(label, v)
            c.currentIndexChanged.connect(lambda _i: (setattr(ds, attr, c.currentData()),
                                                      self.ctl.previewChanged.emit()))
            return c
        for label, attr in (("List glyph size", "glyph_size_list"), ("Header glyph size", "glyph_size_header"),
                            ("Footer glyph size", "glyph_size_footer"), ("Grid glyph size", "glyph_size_grid")):
            f.addRow(label, glyph_combo(attr))
        for label, attr in (("Show clock", "show_clock"), ("Show network icon", "show_network"),
                            ("Show battery icon", "show_battery"), ("Show bluetooth icon", "show_bluetooth"),
                            ("Show header title", "show_title"), ("Show menu label (grid)", "menu_label")):
            c = QCheckBox()
            c.setChecked(getattr(ds, attr))
            c.toggled.connect(lambda v, a=attr: (setattr(ds, a, v), self.ctl.previewChanged.emit()))
            if attr == "show_title":
                c.setToolTip("The device's Customisation › Header Title option. MustardOS hides the screen name "
                             "by default, so the header title appears only for users who switch it on.")
            f.addRow(label, c)
        bat = QComboBox()
        for v in (100, 80, 50, 20, 10):
            bat.addItem(f"{v}%", v)
        bat.setCurrentIndex(1)
        bat.currentIndexChanged.connect(lambda _i: (setattr(self.ctl.nav.status, "battery", bat.currentData()),
                                                    self.ctl.previewChanged.emit()))
        f.addRow("Battery level", bat)
        chg = QCheckBox()
        chg.toggled.connect(lambda v: (setattr(self.ctl.nav.status, "charging", v), self.ctl.previewChanged.emit()))
        f.addRow("Charging", chg)
        net = QCheckBox()
        net.setChecked(True)
        net.toggled.connect(lambda v: (setattr(self.ctl.nav.status, "network", v), self.ctl.previewChanged.emit()))
        f.addRow("Wi-Fi connected", net)
        cnt = QCheckBox()
        cnt.setChecked(ds.item_counter)
        cnt.setToolTip("The folder and file counter (\"3 / 18\") that MustardOS shows on content screens when the "
                       "user turns it on. Styled by the theme's [counter] keys.")
        cnt.toggled.connect(lambda v: (setattr(ds, "item_counter", v), self.ctl.previewChanged.emit()))
        f.addRow("Item counter", cnt)
        bar = QComboBox()
        for label, v in (("None", ""), ("Volume", "volume"), ("Brightness", "brightness")):
            bar.addItem(label, v)
        bar.setToolTip("Show the bar MustardOS draws while the volume or brightness changes ([bar] keys and "
                       "glyph/bar pictures).")
        lvl = QComboBox()
        for v in (0, 30, 60, 100):
            lvl.addItem(f"{v}%", v)
        lvl.setCurrentIndex(2)
        lvl.setToolTip("Level shown on the bar. It also picks the glyph: _0 at 0%, _1 up to 35%, _2 up to 70%, "
                       "_3 above.")
        bar.currentIndexChanged.connect(lambda _i: (setattr(self.ctl.nav.status, "progress", bar.currentData()),
                                                    self.ctl.previewChanged.emit()))
        lvl.currentIndexChanged.connect(lambda _i: (setattr(self.ctl.nav.status, "progress_level", lvl.currentData()),
                                                    self.ctl.previewChanged.emit()))
        f.addRow("Volume/brightness bar", bar)
        f.addRow("Bar level", lvl)
        self._status_widgets = (bat, chg, net, bar, lvl)
        f.addRow(heading("Content"))
        folders_btn = QPushButton("Sample folders…")
        folders_btn.setToolTip("Use the names of your own content folders in Explore Content, so the preview "
                               "finds the same catalogue pictures (catalogue/Folder/grid) as your device.")
        folders_btn.clicked.connect(self.edit_sample_folders)
        self._sample_folders_btn = folders_btn
        f.addRow("Explore Content", folders_btn)
        self._apply_sample_folders(self.prefs.get("sample_folders", ""))
        area = QScrollArea()
        area.setWidget(w)
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        return area

    def reload_from_disk(self, quiet: bool = False) -> None:
        """File → Reload Files from Disk, and automatically when the window is activated after outside changes."""
        proj = self.ctl.project
        if proj is None:
            return
        kept = proj.reload_from_disk()
        self._disk_sig = proj.disk_signature()
        self.ctl.invalidate()
        msg = "Files reloaded from disk"
        if kept:
            msg += f" ({len(kept)} file(s) with unsaved edits kept as edited: {', '.join(kept[:3])}" + \
                   ("…" if len(kept) > 3 else "") + ")"
        self.statusBar().showMessage(msg, 6000)

    def _toggle_sounds(self, on: bool) -> None:
        self.prefs.set("nav_sounds", bool(on))
        self.canvas.sounds.enabled = bool(on)
        self._show_sound_state()
        self.statusBar().showMessage("Navigation sounds on" if on else "Navigation sounds muted", 2500)

    def _toggle_compact(self, on: bool) -> None:
        self.prefs.set("compact_names", bool(on))
        self.scheme.set_compact(bool(on))

    def _remember_disk(self, *_a) -> None:
        """Note the files on disk (after opening or saving) so later outside changes can be told apart."""
        proj = self.ctl.project
        self._disk_sig = proj.disk_signature() if proj is not None and proj.source_kind == "directory" else None

    def _check_outside_changes(self) -> None:
        proj = self.ctl.project
        if proj is None or proj.source_kind != "directory":
            return
        sig = proj.disk_signature()
        old = getattr(self, "_disk_sig", None)
        self._disk_sig = sig
        if old is not None and old != sig:
            self.reload_from_disk()

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.ActivationChange and self.isActiveWindow():
            QTimer.singleShot(0, self._check_outside_changes)

    def catalogue_names(self) -> None:
        if self.ctl.project is None:
            return
        from .dialogs.catalogue_names import CatalogueNamesDialog
        CatalogueNamesDialog(self).exec()

    def toggle_keyboard(self) -> None:
        self.ctl.nav.show_keyboard()
        self.ctl.previewChanged.emit()

    def _apply_sample_folders(self, text: str) -> None:
        from ..preview.screens import parse_sample_folders
        folders = parse_sample_folders(text)
        self.ctl.nav.set_sample_folders(folders or None)
        self._sample_folders_btn.setText(f"Sample folders ({len(folders)})…" if folders else "Sample folders…")
        self.ctl.previewChanged.emit()

    def edit_sample_folders(self) -> None:
        """Let the user list their SD content folders (optionally with the system each is assigned to)."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout
        dlg = QDialog(self)
        dlg.setWindowTitle("Sample folders")
        lay = QVBoxLayout(dlg)
        info = QLabel("One content folder per line, named exactly as on your SD card. MustardOS looks for "
                      "<i>catalogue/Folder/grid/&lt;folder name&gt;</i>, then the name of the system the folder "
                      "is assigned to, then <i>default</i>. To preview the second step too, add the system "
                      "after an equals sign:<br><tt>Commodore - Amiga = Commodore Amiga</tt><br>"
                      "Leave the list empty to use the built-in sample folders.")
        info.setWordWrap(True)
        lay.addWidget(info)
        ed = QPlainTextEdit(self.prefs.get("sample_folders", "") or "")
        ed.setPlaceholderText("Commodore - Amiga = Commodore Amiga\nNintendo - Game Boy\nArcade")
        lay.addWidget(ed)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.resize(520, 420)
        if dlg.exec():
            text = ed.toPlainText()
            self.prefs.set("sample_folders", text)
            self._apply_sample_folders(text)

    def _fill_languages(self) -> None:
        from ..core.extras import theme_languages
        langs = theme_languages(self.ctl.project) if self.ctl.project else ["English"]
        c = self.language_combo
        if [c.itemData(i) for i in range(c.count())] == langs:
            return
        c.blockSignals(True)
        c.clear()
        for lang in langs:
            c.addItem(lang, lang)
        c.setCurrentIndex(max(0, c.findData(self.ctl.language)))
        c.setEnabled(len(langs) > 1)
        c.blockSignals(False)
        self.ctl.set_language(c.currentData())

    def _act(self, text, slot=None, shortcut=None, name=None, checkable=False, tip=None) -> QAction:
        a = QAction(text, self)
        a.setObjectName(name or ("act_" + "".join(c for c in text.lower() if c.isalnum())))
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if slot:
            a.triggered.connect(slot)
        a.setCheckable(checkable)
        if tip:
            a.setStatusTip(tip)
            a.setToolTip(tip)
        self.all_actions.append(a)
        return a

    def _build_actions(self) -> None:
        self.all_actions: list[QAction] = []
        A = self._act
        self.a_new = A("&New Project…", self.new_project, QKeySequence.New)
        self.a_open = A("&Open Project…", self.open_project_file, QKeySequence.Open)
        self.a_open_archive = A("Open &Theme…", self.open_archive, "Ctrl+Shift+O",
                               tip="Open a MustardOS theme (.muxthm or .zip)")
        self.a_open_folder = A("Open Theme &Folder…", self.open_folder)
        self.a_save = A("&Save", self.save, QKeySequence.Save)
        self.a_save_as = A("Save &As…", self.save_as, QKeySequence.SaveAs)
        self.a_save_copy = A("Save a &Copy…", self.save_copy)
        self.a_export = A("&Export Theme…", self.export, "Ctrl+E")
        self.a_import = A("&Import Assets…", lambda: self.import_assets(), "Ctrl+I")
        self.a_close = A("&Close Project", self.close_project, QKeySequence.Close)
        self.a_exit = A("E&xit", self.close, "Ctrl+Q")
        # Plain "Undo"/"Redo" labels; the tooltip names the step (createUndoAction would put it in the label).
        self.a_undo = A("&Undo", self.ctl.undo.undo, QKeySequence.Undo, name="act_undo")
        self.a_redo = A("&Redo", self.ctl.undo.redo, QKeySequence.Redo, name="act_redo")
        self.ctl.undo.canUndoChanged.connect(lambda _v: self._update_undo_actions())
        self.ctl.undo.canRedoChanged.connect(lambda _v: self._update_undo_actions())
        self.ctl.undo.undoTextChanged.connect(lambda _t: self._update_undo_actions())
        self.ctl.undo.redoTextChanged.connect(lambda _t: self._update_undo_actions())
        self.a_copy = A("&Copy Properties", self.copy_properties, QKeySequence.Copy)
        self.a_paste = A("&Paste Properties", self.paste_properties, QKeySequence.Paste)
        self.a_cut = A("Cu&t File", self.cut_file, QKeySequence.Cut)
        self.a_dup = A("&Duplicate File", self.duplicate_selected, "Ctrl+D")
        self.a_delete = A("&Delete File", self.delete_selected, QKeySequence.Delete)
        self.a_rename = A("Re&name File…", self.rename_selected, "F2")
        self.a_select_all = A("Select &All Files", lambda: self.explorer.view.selectAll(), QKeySequence.SelectAll)
        self.a_prefs = A("Pre&ferences…", self.preferences, "Ctrl+,")
        self.a_zoom_in = A("Zoom &In", lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25), QKeySequence.ZoomIn)
        self.a_zoom_out = A("Zoom &Out", lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25), QKeySequence.ZoomOut)
        self.a_fit = A("&Fit to Window", self.canvas.fit_to_window, "Ctrl+0")
        self.a_actual = A("&Actual Size (100%)", lambda: self.canvas.set_zoom(1.0), "Ctrl+1")
        self.a_grid = A("Show &Grid", self._toggle_view, "Ctrl+'", checkable=True)
        self.a_guides = A("Show G&uides", self._toggle_view, "Ctrl+;", checkable=True)
        self.a_rulers = A("Show &Rulers", self._toggle_view, "Ctrl+R", checkable=True)
        self.a_bounds = A("Show Element &Boundaries", self._toggle_view, "Ctrl+B", checkable=True)
        self.a_snap = A("&Snapping", self._toggle_view, "Ctrl+Alt+S", checkable=True)
        self.a_clear_guides = A("Clear Guides", self.clear_guides)
        self.a_reset_layout = A("Reset Workspace Layout", self.reset_layout)
        self.a_simple = A("Simple", lambda: self.set_workspace("simple"), checkable=True, name="act_ws_simple",
                          tip="Screens, theme features and the essentials of the selected item")
        self.a_advanced = A("Advanced", lambda: self.set_workspace("advanced"), checkable=True,
                            name="act_ws_advanced", tip="Every panel: files, assets, scheme keys, INI editor, "
                                                         "validation and device settings")
        grp = QActionGroup(self)
        grp.addAction(self.a_simple)
        grp.addAction(self.a_advanced)
        self.a_mode = A("Preview", self.toggle_mode, "F5", checkable=True, name="act_previewmode",
                        tip="Switch between Editing Mode and Preview Mode (interactive navigation)")
        self.a_settings = A("Project &Settings…", self.project_settings)
        self.a_meta = A("Theme &Metadata…", self.edit_metadata, "Ctrl+M")
        self.a_res = A("Manage &Resolutions…", self.manage_resolutions, "Ctrl+Shift+R", name="act_manageresolutions",
                       tip="Add, duplicate, rename, remove or inspect resolution folders")
        self.a_new_res = A("New Resolution…", lambda: self.manage_resolutions(add=True))
        self.a_compare_res = A("Compare Resolutions Side by Side…", self.compare_resolutions)
        self.a_alts = A("Manage &Alternatives…", self.manage_alternatives, name="act_managealternatives",
                        tip="Create, duplicate, rename, delete and preview theme alternatives")
        self.a_validate = A("&Validate Theme", self.run_validation, "F7")
        self.a_preview_img = A("Generate &Preview Image…", lambda: self.generate_preview(None), "Ctrl+Shift+P")
        self.a_preview_all = A("Generate Previews for All Resolutions", self.generate_all_previews)
        self.a_screenshot = A("Save Screenshot of Preview…", self.save_screenshot)
        self.a_assetmgr = A("&Asset Manager", lambda: self._show_dock(self.d_assets))
        self.a_schemeed = A("&Scheme Editor", lambda: self._show_dock(self.d_scheme))
        self.a_fonts = A("&Font Manager…", lambda: FontManagerDialog(self.ctl, self).exec())
        self.a_glyphs = A("&Glyph Browser…", lambda: GlyphBrowserDialog(self.ctl, self).exec())
        self.a_colours = A("&Colour Editor", lambda: self._show_dock(self.d_colours), "Ctrl+Shift+C",
                           tip="Colours used by the theme; change every use of a colour at once")
        self.a_batch = A("&Batch Rename…", self.batch_rename)
        self.a_resinspect = A("&Resource Inspector…", lambda: ResourceInspectorDialog(self.ctl, self).exec())
        self.a_compare = A("Compare with &Screenshot…", self.compare_screenshot)
        self.a_muxzip = A("Edit assets.&muxzip…", self.edit_muxzip)
        self.a_splash = A("B&oot and Power Screens…", lambda: self.edit_splash())
        self.a_music = A("Background &Music…", lambda: self.edit_music())
        self.a_packs = A("&In-game Overlays…", lambda: self.edit_overlay_packs())
        self.a_leds = A("&LED Colours…", lambda: self.edit_leds())
        self.a_random = A("Next Random &Wallpaper", lambda: self.ctl.next_random_wallpaper(),
                          tip="Show another of the theme's numbered wallpapers")
        self.a_compact = A("Compact Property &Names", self._toggle_compact, checkable=True,
                           tip="Shorter names in the Scheme Editor (BG for Background, no repeated section or state "
                               "words). Only the display changes: files and keys keep their names")
        self.a_sounds = A("Navigation &Sounds", self._toggle_sounds, checkable=True,
                          tip="Play the theme's sound/*.wav files in Preview mode as the device does (navigate, "
                              "confirm, back, help…). Untick to mute")
        self.a_reload = A("&Reload Files from Disk", lambda: self.reload_from_disk(), "Ctrl+Alt+R",
                          tip="Pick up pictures, fonts and other files changed outside the editor (unsaved edits are "
                              "kept)")
        self.a_keyboard = A("On-screen &Keyboard", self.toggle_keyboard, checkable=True,
                            tip="Show or hide the on-screen keyboard ([keyboard] keys), as when naming a collection")
        self.a_catnames = A("&Catalogue Names…", self.catalogue_names,
                            tip="Check that the Folder pictures are named the way MustardOS recognises, and rename them")
        self.a_play = A("Play Interface &Sound…", self.play_sound)
        self.a_docs = A("&Documentation", self.show_docs, QKeySequence.HelpContents)
        self.a_online = A("MustardOS Theme Docs (online)", lambda: QDesktopServices.openUrl(QUrl(DOCS_ONLINE)))
        self.a_keys = A("&Keyboard Shortcuts…", self.edit_shortcuts)
        self.a_about = A("&About", self.about)
        for a in (self.a_grid, self.a_guides, self.a_rulers, self.a_bounds, self.a_snap):
            a.blockSignals(True)
        self.a_guides.setChecked(True)
        self.a_rulers.setChecked(True)
        self.a_bounds.setChecked(True)
        self.a_snap.setChecked(True)
        for a in (self.a_grid, self.a_guides, self.a_rulers, self.a_bounds, self.a_snap):
            a.blockSignals(False)
        custom = self.prefs.get("shortcuts", {})
        for a in self.all_actions:
            if a.objectName() in custom and custom[a.objectName()] not in SPECIAL_KEY_NAMES:
                a.setShortcut(QKeySequence(custom[a.objectName()]))

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_open, self.a_open_archive, self.a_open_folder):
            m.addAction(a)
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        for a in (self.a_save, self.a_save_as, self.a_save_copy, self.a_export):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_import)
        m.addAction(self.a_reload)
        m.addSeparator()
        m.addAction(self.a_close)
        m.addAction(self.a_exit)
        m = mb.addMenu("&Edit")
        m.aboutToShow.connect(self._edit_menu_state)
        m.aboutToHide.connect(self._update_enabled)
        for a in (self.a_undo, self.a_redo):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_cut, self.a_copy, self.a_paste, self.a_dup, self.a_delete, self.a_rename,
                  self.a_select_all):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_prefs)
        m = mb.addMenu("&View")
        m.aboutToShow.connect(self._view_menu_state)
        m.aboutToHide.connect(self._update_enabled)
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_actual):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_grid, self.a_guides, self.a_rulers, self.a_bounds, self.a_snap, self.a_clear_guides):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_mode)
        m.addAction(self.a_random)
        m.addAction(self.a_keyboard)
        m.addAction(self.a_compact)
        self.a_compact.setChecked(bool(self.prefs.get("compact_names", True)))
        m.addAction(self.a_sounds)
        self.a_sounds.setChecked(bool(self.prefs.get("nav_sounds", True)))
        self.canvas.sounds.enabled = self.a_sounds.isChecked()
        self._show_sound_state()
        m.addSeparator()
        m.addAction(self.a_simple)
        m.addAction(self.a_advanced)
        panels = m.addMenu("Toggle &Panels")
        for d in self._docks():
            panels.addAction(d.toggleViewAction())
        theme_menu = m.addMenu("Interface Theme")
        grp = QActionGroup(self)
        for mode in ("dark", "light", "system"):
            a = theme_menu.addAction(mode.capitalize())
            a.setCheckable(True)
            a.setChecked(self.prefs.get("ui_theme", "dark") == mode)
            grp.addAction(a)
            a.triggered.connect(lambda _c=False, md=mode: self._set_ui_theme(md))
        m.addAction(self.a_reset_layout)
        m = mb.addMenu("&Project")
        for a in (self.a_settings, self.a_meta, self.a_res, self.a_new_res, self.a_compare_res, self.a_alts):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_validate, self.a_preview_img, self.a_preview_all, self.a_screenshot):
            m.addAction(a)
        m = mb.addMenu("&Tools")
        for a in (self.a_assetmgr, self.a_schemeed, self.a_fonts, self.a_glyphs, self.a_colours, self.a_batch,
                  self.a_resinspect, self.a_muxzip, self.a_catnames, self.a_compare, self.a_play):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_splash, self.a_music, self.a_packs, self.a_leds):
            m.addAction(a)
        m = mb.addMenu("&Help")
        for a in (self.a_docs, self.a_online, self.a_keys, self.a_about):
            m.addAction(a)

    def _build_toolbars(self) -> None:
        tb = QToolBar("Main")
        tb.setObjectName("tb_main")
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        self.main_toolbar = tb
        self._apply_icons()
        # New Project lives in the File menu only.
        for a in (self.a_open_archive, self.a_save, self.a_export, self.a_mode):
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.a_undo)
        tb.addAction(self.a_redo)
        tb.addSeparator()
        tb.addAction(self.a_validate)
        tb.addAction(self.a_res)
        tb.addAction(self.a_alts)
        self._advanced_tools = [self.a_validate, self.a_res, self.a_alts]   # menus only in Simple
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._ws_sep = tb.addWidget(spacer)
        tb.addAction(self.a_simple)
        tb.addAction(self.a_advanced)
        self._build_canvas_header()
        self.addToolBarBreak()
        self.addToolBar(self.preview_bar)
        self.addToolBar(self.preview_bar2)
        self.preview_bar2.setObjectName("tb_preview2")
        pb = self.preview_bar
        pb.setObjectName("tb_preview")
        pb.addWidget(QLabel(" Resolution "))
        self.res_combo = QComboBox()
        self.res_combo.setObjectName("res_combo")
        self.res_combo.setToolTip("Screen resolution being previewed and edited. Folders in the theme are listed "
                                  "first; the rest show how MustardOS would scale an existing folder.")
        self.res_combo.activated.connect(self._res_changed)
        self.res_combo.setMinimumWidth(230)
        pb.addWidget(self.res_combo)
        pb.addWidget(QLabel("  Alternative "))
        self.alt_combo = QComboBox()
        self.alt_combo.currentIndexChanged.connect(self._alt_changed)
        self.alt_combo.setMinimumWidth(150)
        pb.addWidget(self.alt_combo)
        pb = self.preview_bar2
        pb.addWidget(QLabel(" Screen "))
        self.screen_combo = QComboBox()
        for s in SCREENS:
            self.screen_combo.addItem(f"{MODULES.get(s, s)} ({s})", s)
        self.screen_combo.currentIndexChanged.connect(
            lambda _i: self.ctl.screen_jump(self.screen_combo.currentData()) if not self._syncing else None)
        self.screen_combo.setMaximumWidth(230)
        pb.addWidget(self.screen_combo)
        pb.addWidget(QLabel("  Data "))
        self.scenario_combo = QComboBox()
        for k, v in SCENARIOS.items():
            self.scenario_combo.addItem(v, k)
        self.scenario_combo.currentIndexChanged.connect(self._scenario_changed)
        pb.addWidget(self.scenario_combo)
        pb.addWidget(QLabel("  Write to "))
        self.target_combo = QComboBox()
        for label, v in (("Where defined (smart)", "source"), ("This screen", "module"),
                         ("default.ini", "default"), ("global.ini", "global")):
            self.target_combo.addItem(label, v)
        self.target_combo.setToolTip("Which scheme file receives visual edits from the canvas")
        self.target_combo.currentIndexChanged.connect(self._target_combo_changed)
        self._syncing_target = False
        pb.addWidget(self.target_combo)
        self._syncing = False

    def _target_combo_changed(self, _i: int) -> None:
        if self.target_combo.currentData() == "file":       # shown while the Scheme Editor writes to one file
            return
        self.ctl.policy.target = self.target_combo.currentData()
        self.ctl.policy.scope = ""            # the Advanced choice replaces the Simple "Changes apply to"
        if hasattr(self, "scheme") and not self._syncing_target:
            self.scheme.panel.explicit_target = None     # one setting: the Scheme Editor's selector follows
            self.scheme._refresh_targets()

    def _scheme_target_changed(self, _i: int) -> None:
        """The Scheme Editor's Write to and the toolbar's are one setting; a single file shows as 'Custom'."""
        self._syncing_target = True
        try:
            kind, val = self.scheme.target.currentData()
            i = self.target_combo.findData(val if kind == "policy" else "file")
            if i < 0 and kind == "file":
                self.target_combo.addItem("One file (Scheme Editor)", "file")
                i = self.target_combo.count() - 1
            self.target_combo.setCurrentIndex(i)
            if kind != "file":
                j = self.target_combo.findData("file")
                if j >= 0:
                    self.target_combo.removeItem(j)
        finally:
            self._syncing_target = False

    def _apply_icons(self) -> None:
        """All action icons come from the central registry (icons.ACTION_ICONS)."""
        apply_action_icons(self.all_actions)
        if hasattr(self, "_hdr_buttons"):
            for btn, name in self._hdr_buttons:
                btn.setIcon(icon(name))
        self._show_sound_state()

    def _show_sound_state(self) -> None:
        """Speaker icon and label for the navigation sounds: on, or muted (crossed-out, warning colour)."""
        a = getattr(self, "a_sounds", None)
        if a is None:
            return
        on = a.isChecked()
        from .icons import ICON_DIR
        off = "volume-off" if (ICON_DIR / "volume-off.svg").exists() else "volume"   # older icon sets
        ic = icon("volume") if on else icon(off)
        a.setIconText("Sounds on" if on else "Muted")
        a.setToolTip(("Navigation sounds are on: the theme's sound/*.wav files play in Preview mode. Click to mute."
                      if on else "Navigation sounds are muted. Click to hear the theme's sounds in Preview mode."))
        b = getattr(self, "btn_sounds", None)
        if b is not None:
            b.setIcon(ic)
            b.setToolTip(a.toolTip())

    def _update_undo_actions(self) -> None:
        try:
            u = self.ctl.undo
            u.canUndo()
        except RuntimeError:        # window is being destroyed
            return
        self.a_undo.setEnabled(u.canUndo() and self.ctl.project is not None and not self.tasks.busy)
        self.a_redo.setEnabled(u.canRedo() and self.ctl.project is not None and not self.tasks.busy)
        ks_u = self.a_undo.shortcut().toString(QKeySequence.NativeText)
        ks_r = self.a_redo.shortcut().toString(QKeySequence.NativeText)
        self.a_undo.setToolTip(f"Undo {u.undoText()} ({ks_u})" if u.canUndo() else f"Nothing to undo ({ks_u})")
        self.a_redo.setToolTip(f"Redo {u.redoText()} ({ks_r})" if u.canRedo() else f"Nothing to redo ({ks_r})")
        self.a_undo.setStatusTip(self.a_undo.toolTip())
        self.a_redo.setStatusTip(self.a_redo.toolTip())

    def _build_canvas_header(self) -> None:
        """Mode and zoom controls that belong to the canvas, above it."""
        from PySide6.QtWidgets import QButtonGroup, QFrame, QToolButton
        h = QHBoxLayout(self.canvas_header)
        h.setContentsMargins(6, 3, 6, 3)
        h.setSpacing(2)
        self._hdr_buttons = []
        self.mode_group = QButtonGroup(self)
        self.btn_edit = QToolButton()
        self.btn_edit.setText("Edit")
        self.btn_preview = QToolButton()
        self.btn_preview.setText("Preview")
        for b, ic, tip in ((self.btn_edit, "pencil", "Editing Mode: select, move and resize elements"),
                           (self.btn_preview, "eye", "Preview Mode: navigate the interface like on the device (F5). "
                            "Right-click goes back")):
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            self.mode_group.addButton(b)
            self._hdr_buttons.append((b, ic))
            h.addWidget(b)
        self.btn_edit.setChecked(True)
        self.btn_edit.clicked.connect(lambda: self.ctl.set_mode("edit"))
        self.btn_preview.clicked.connect(lambda: self.ctl.set_mode("preview"))

        def sep():
            f = QFrame()
            f.setFrameShape(QFrame.VLine)
            f.setFrameShadow(QFrame.Sunken)
            h.addSpacing(6)
            h.addWidget(f)
            h.addSpacing(6)
        sep()

        def tool(action):
            b = QToolButton()
            b.setDefaultAction(action)
            b.setAutoRaise(True)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
            h.addWidget(b)
            return b
        tool(self.a_zoom_out)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setToolTip("Canvas zoom (view only; it never changes the theme)")
        h.addWidget(self.zoom_label)
        tool(self.a_zoom_in)
        tool(self.a_fit)
        tool(self.a_actual)
        sep()
        # navigation sounds: the button shows the current state (speaker / crossed-out speaker)
        # a plain button (not a checked toggle): only its icon changes, speaker or crossed-out speaker
        self.btn_sounds = QToolButton()
        self.btn_sounds.setAutoRaise(True)
        self.btn_sounds.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.btn_sounds.setObjectName("sound_toggle")
        self.btn_sounds.clicked.connect(self.a_sounds.trigger)
        h.addWidget(self.btn_sounds)
        h.addStretch(1)
        self.res_chip = ChipLabel("")
        self.res_chip.setObjectName("res_chip")
        h.addWidget(self.res_chip)
        b = tool(self.a_compare_res)
        b.setToolTip("Compare two resolutions side by side")
        self.canvas_header.text_buttons = [self.btn_edit, self.btn_preview]
        self.canvas_header.optional = [self.zoom_label]
        self.canvas_header.elastic = [self.res_chip]
        self._apply_icons()

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.s_device = QLabel()
        self.s_screen = QLabel()
        self.s_sel = QLabel()
        self.s_pos = QLabel()
        self.s_zoom = QLabel()
        self.s_mod = QLabel()
        self.s_valid = QLabel()
        for w in (self.s_device, self.s_screen, self.s_sel, self.s_pos, self.s_zoom, self.s_valid, self.s_mod):
            w.setContentsMargins(6, 0, 6, 0)
            sb.addPermanentWidget(w)
        self.task_status = TaskStatusWidget(self.tasks)
        sb.addPermanentWidget(self.task_status)       # right-most: progress lives bottom-right
        self.tasks.exclusiveChanged.connect(self._busy_changed)
        self.tasks.message.connect(lambda m: sb.showMessage(m, 5000))

    def _connect(self) -> None:
        c = self.ctl
        c.projectChanged.connect(self._project_changed)
        c.dirtyChanged.connect(self._dirty_changed)
        c.dirtyChanged.connect(lambda dirty: None if dirty else self._remember_disk())
        c.selectionChanged.connect(self._sel_changed)
        c.previewChanged.connect(self._preview_changed)
        c.contentChanged.connect(lambda ev: self._fill_languages() if ev.kind != "content" else None)
        c.contentChanged.connect(lambda _ev: self.canvas.sounds.set_project(self.ctl.project, force=True))
        c.projectChanged.connect(lambda *_a: self.canvas.sounds.set_project(self.ctl.project, force=True))
        self.videos = VideoFrames(self)
        self.videos.ready.connect(self.canvas.schedule_render)
        c.render_options.video_frame = lambda ref: self.videos.frame(c.project, ref) if c.project else None
        c.modeChanged.connect(self._mode_changed)
        c.message.connect(lambda m: self.statusBar().showMessage(m, 5000))
        c.shadowedWrite.connect(self._shadowed_write)
        self.canvas.zoomChanged.connect(self._zoom_changed)
        c.resolutionChanged.connect(lambda _r: (self._fill_preview_combos(), QTimer.singleShot(30, self.canvas.fit_to_window)))
        self.canvas.cursorMoved.connect(self._cursor_moved)
        self.canvas.assetDropped.connect(self._asset_dropped)
        self.canvas.requestContext.connect(self._canvas_context)
        self.inspector.replaceAsset.connect(self.replace_element_asset)
        self.inspector.editAsset.connect(self.edit_element_image)
        self.inspector.locateFile.connect(self._locate)
        self.colours.highlightChanged.connect(self.scheme.highlight)
        c.selectionChanged.connect(lambda el: self.scheme.show_object(self._object_keys(el)))
        self.scheme.target.activated.connect(self._scheme_target_changed)
        self.colours.revealRequested.connect(self._reveal_property)
        self.inspector.geometryEdited.connect(
            lambda el, rect: self.canvas.apply_geometry(el, el.rect, rect, text=f"Set geometry of {el.name}"))
        self.inspector.props.openFile.connect(self._open_in_raw)
        self.scheme.openFile.connect(self._open_in_raw)
        self.explorer.openFile.connect(self._open_file)
        self.features.openFile.connect(self._locate)
        self.explorer.renameRequested.connect(self.rename_file)
        self.explorer.deleteRequested.connect(self.delete_files)
        self.explorer.importRequested.connect(lambda folder: self.import_assets(folder=folder))
        self.explorer.exportFile.connect(self.export_single_file)
        self.explorer.revealRequested.connect(self.reveal)
        self.assets.openFile.connect(self._open_file)
        self.assets.replaceRequested.connect(lambda rel: self.replace_asset_path(rel))
        self.assets.renameRequested.connect(self.rename_file)
        self.assets.deleteRequested.connect(self.delete_files)
        self.assets.duplicateRequested.connect(self.duplicate_file)
        self.assets.toolsRequested.connect(self.image_tools)
        self.assets.locateRequested.connect(self._locate)
        self.assets.importRequested.connect(lambda: self.import_assets())
        self.validation.openFile.connect(self._open_issue)
        self.validation.generatePreview.connect(self.generate_preview)
        self.validation.countsChanged.connect(lambda e, w: self.s_valid.setText(f"✖ {e}  ⚠ {w}"))

    # Settings that change an element without being bound to it on the canvas: its font and glyph size.
    _OBJECT_EXTRAS = (
        (("list",), "LIST", "LIST"), (("grid", "current_label"), "PANEL", "GRID"),
        (("header", "status", "title"), "HEADER", "HEADER"), (("footer", "nav"), "FOOTER", "FOOTER"),
        (("message", "notification"), "MESSAGE", ""),
    )

    def _object_keys(self, el) -> set:
        """Every scheme key that affects a canvas element: its own keys plus its font and glyph-size keys."""
        if el is None:
            return set()
        keys = set(el.all_keys())
        r = self.ctl.resolver
        head = el.id.split(".")[0]
        for prefixes, font, glyph in self._OBJECT_EXTRAS:
            if head in prefixes:
                if r is not None:
                    keys |= {f.ident for f in r.schema.in_section("font") if f.key.startswith(f"FONT_{font}_")}
                    if glyph and r.schema.get("glyph", glyph):
                        keys.add(("glyph", glyph))
                break
        return keys

    def _reveal_property(self, ident) -> None:
        """Colour Editor → Scheme Editor: show the property (the Colour Editor stays visible if floating)."""
        self.d_scheme.show()
        self.d_scheme.raise_()
        self.scheme.reveal(ident)

    def _zoom_changed(self, z: float) -> None:
        self.s_zoom.setText(f"Zoom {z * 100:.0f}%")
        self.zoom_label.setText(f"{z * 100:.0f}%")

    def _busy_changed(self, busy: bool) -> None:
        self.ctl.set_busy(busy)
        self._update_enabled()

    def _apply_prefs(self) -> None:
        apply_ui_theme(QApplication.instance(), self.prefs.get("ui_theme", "dark"))
        from .icons import clear_cache
        clear_cache()
        self._apply_icons()
        self.ctl.preferred_resolution = str(self.prefs.get("preferred_resolution", "720x720"))
        self.canvas.grid_size = int(self.prefs.get("grid_size", 10))
        self.canvas.snap_enabled = bool(self.prefs.get("snap", True))
        self.a_snap.setChecked(self.canvas.snap_enabled)
        self.ctl.use_bundled = bool(self.prefs.get("bundled_fallback", True))

    def _restart_timers(self) -> None:
        self._recovery_timer.start(max(10, int(self.prefs.get("recovery_seconds", 30))) * 1000)
        mins = int(self.prefs.get("autosave_minutes", 0))
        if mins > 0:
            self._autosave_timer.start(mins * 60 * 1000)
        else:
            self._autosave_timer.stop()

    # ============================================================== lifecycle
    def _confirm_discard(self) -> bool:
        if not self.ctl.is_dirty():
            return True
        r = QMessageBox.question(self, "Unsaved changes",
                                 f"Save changes to '{self.ctl.project.display_name}' before closing?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        dlg = NewProjectDialog(self, str(Path.home() / "MustardOS Themes"))
        if not dlg.exec():
            return
        v = dlg.values()
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            proj = ThemeProject.create_from_template(v["template"], v["project_dir"], v["name"], v["author"],
                                                     v["version"], v["notes"], v["resolutions"], v["device"])
            proj.info.target_version = v["target_version"]
            proj.save_editor_state()
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "New project", f"Could not create the project:\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        self._set_project(proj)
        self.prefs.add_recent(str(proj.project_file))

    def open_archive(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Open theme archive", "",
                                           "MustardOS themes (*.muxthm *.zip);;All files (*)")
        if f:
            self.open_path(f)

    def open_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Open extracted theme folder")
        if d:
            self.open_path(d)

    def open_project_file(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Open project", "",
                                           "Theme Studio projects (*.mtsproj);;MustardOS themes (*.muxthm *.zip)")
        if f:
            self.open_path(f)

    def open_path(self, path: str) -> None:
        """Open a theme. Extraction runs in the background; the window stays responsive."""
        if not os.path.exists(path):
            QMessageBox.warning(self, "Open", f"Not found:\n{path}")
            return
        if not self._confirm_discard():
            return

        def work(ctx):
            proj = ThemeProject.open(Path(path), progress=ctx.callback, cancel=ctx.cancelled)
            ctx.progress(0, 0, "Scanning theme…")
            proj.list_files()                         # builds the file index off the GUI thread
            return proj

        def done(proj):
            self._set_project(proj)
            self.prefs.add_recent(str(Path(path).resolve()))
            if proj.import_warnings:
                QMessageBox.information(self, "Imported with notes", "\n\n".join(proj.import_warnings))

        self.tasks.run("Open theme", work, on_done=done, cancellable=True,
                       message=f"Opening {Path(path).name}…",
                       on_error=lambda m, _tb: QMessageBox.critical(self, "Open theme",
                                                                   f"Could not open the theme:\n{m}"))

    def _set_project(self, proj: ThemeProject | None) -> None:
        self.ctl.set_project(proj)
        self.stack.setCurrentIndex(1 if proj else 0)
        self.welcome.refresh()
        if proj:
            QTimer.singleShot(50, self.canvas.fit_to_window)
            QTimer.singleShot(80, self.run_validation)

    def close_project(self) -> None:
        if self._confirm_discard():
            self._clear_recovery()
            self._set_project(None)

    def save(self) -> bool:
        """Save. Folder projects are written directly; archives are repacked in the background.

        Returns True when the save completed (folders) or was started (archives).
        """
        proj = self.ctl.project
        if not proj or self.tasks.busy:
            return False
        if proj.source_kind == "archive" and not self.prefs.get("archive_save_ok", False):
            r = QMessageBox.question(self, "Save archive",
                                     f"Save will rebuild '{proj.source_path.name}'. A one-time backup "
                                     f"'{proj.source_path.name}.bak' is kept next to it.\n\nContinue? "
                                     "(Use Save As to write a new file instead.)")
            if r != QMessageBox.Yes:
                return False
            self.prefs.set("archive_save_ok", True)
        try:
            self.raw_apply_pending()
            needs_pack = proj.save_begin()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Save", f"Saving failed; nothing was lost from the editor.\n\n{exc}")
            return False

        def finish():
            proj.save_end()
            proj.save_editor_state()
            self.ctl.mark_saved()
            self._clear_recovery()
            self.statusBar().showMessage(f"Saved {proj.source_path}", 4000)

        if not needs_pack:
            finish()
            return True
        self.tasks.run("Save", lambda ctx: proj.save_pack(ctx.callback, ctx.cancelled), on_done=lambda _r: finish(),
                       cancellable=True, message=f"Saving {proj.source_path.name}…",
                       on_cancel=lambda: self.statusBar().showMessage(
                           f"Save cancelled; {proj.source_path.name} was not changed.", 6000),
                       on_error=lambda m, _tb: QMessageBox.critical(
                           self, "Save", f"Saving failed; the archive was not changed and nothing was lost from "
                                         f"the editor.\n\n{m}"))
        return True

    def raw_apply_pending(self) -> None:
        for i in range(self.raw.tabs.count()):
            tab = self.raw.tabs.widget(i)
            if tab._timer.isActive():
                tab._timer.stop()
                tab.apply()

    def save_as(self) -> bool:
        proj = self.ctl.project
        if not proj:
            return False
        f, filt = QFileDialog.getSaveFileName(self, "Save theme as", str(Path.home() / f"{proj.display_name}.muxthm"),
                                              "MustardOS theme (*.muxthm);;ZIP archive (*.zip);;Folder (*)")
        if not f:
            return False
        try:
            self.raw_apply_pending()
            if filt.startswith("Folder"):
                proj.save_as(Path(f))
            else:
                if not f.lower().endswith((".muxthm", ".zip")):
                    f += ".muxthm"
                proj.save_as(Path(f))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Save As", str(exc))
            return False
        self.ctl.mark_saved()
        self.prefs.add_recent(f)
        self.ctl.invalidate()
        return True

    def save_copy(self) -> None:
        proj = self.ctl.project
        if not proj:
            return
        f, _ = QFileDialog.getSaveFileName(self, "Save a copy", str(Path.home() / f"{proj.display_name} copy.muxthm"),
                                           "MustardOS theme (*.muxthm);;ZIP archive (*.zip)")
        if f:
            self.raw_apply_pending()
            res = export_theme(proj, Path(f), ExportOptions(fmt="zip" if f.lower().endswith(".zip") else "muxthm"))
            self.statusBar().showMessage(f"Copy written to {res.path}", 5000)

    def export(self) -> None:
        proj = self.ctl.project
        if not proj:
            return
        self.raw_apply_pending()
        rep = validate(proj)
        default = str(Path.home() / f"{proj.display_name}.muxthm")
        dlg = ExportDialog(proj, rep.summary(), self, default)
        if not dlg.exec():
            return
        if rep.errors and QMessageBox.question(
                self, "Export", f"The theme has {len(rep.errors)} validation error(s). Export anyway?") \
                != QMessageBox.Yes:
            self.run_validation()
            self.d_valid.raise_()
            return
        opts = ExportOptions(fmt=dlg.fmt.currentData(), exclude_resolutions=dlg.excluded())
        target = Path(dlg.path.text())

        def done(res):
            icon_ = QMessageBox.Information if res.verified else QMessageBox.Warning
            QMessageBox(icon_, "Export", f"Exported {len(res.files)} files to:\n{res.path}\n\n" +
                        "\n".join(res.verify_messages), parent=self).exec()

        self.tasks.run("Export", lambda ctx: export_theme(proj, target, opts, ctx.callback, ctx.cancelled),
                       on_done=done, cancellable=True, message="Exporting…",
                       on_cancel=lambda: self.statusBar().showMessage("Export cancelled; no file was written.", 6000),
                       on_error=lambda m, _tb: QMessageBox.critical(self, "Export failed", m))

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.tasks.busy:
            fg = self.tasks.foreground()
            if QMessageBox.question(self, "Operation running", f"'{fg.name}' is still running. Cancel it and "
                                                               "wait for it to stop safely?") != QMessageBox.Yes:
                e.ignore()
                return
            self.tasks.cancel_foreground()
            self.tasks.wait_all(60000)
            QApplication.processEvents()
        if not self._confirm_discard():
            e.ignore()
            return
        self.prefs.s.setValue("geometry", self.saveGeometry())
        self.prefs.s.setValue(self._state_key(self.workspace), self.saveState())
        self.prefs.set("scheme_layout", self.scheme.save_layout())
        self.prefs.set("layout_version", LAYOUT_VERSION)
        self._clear_recovery()
        if self.ctl.project:
            self.ctl.set_project(None)
        e.accept()

    # ============================================================== recovery
    def _recovery_dir(self) -> Path:
        return app_cache_dir() / "recovery"

    def _write_recovery(self) -> None:
        proj = self.ctl.project
        if proj and proj.is_modified():
            try:
                proj.write_recovery(self._recovery_dir())
            except Exception:  # noqa: BLE001
                pass

    def _clear_recovery(self) -> None:
        shutil.rmtree(self._recovery_dir(), ignore_errors=True)

    def _offer_recovery(self) -> None:
        d = self._recovery_dir()
        if not (d / "recovery.json").exists():
            return
        r = QMessageBox.question(self, "Recover unsaved work",
                                 "MustardOS Theme Studio was not closed normally. Restore the unsaved changes?")
        if r == QMessageBox.Yes:
            try:
                proj = ThemeProject.from_recovery(d)
                self._set_project(proj)
                self.statusBar().showMessage("Recovered unsaved changes - remember to save", 8000)
                return
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Recovery", f"Could not recover:\n{exc}")
        self._clear_recovery()

    def _autosave(self) -> None:
        if self.ctl.project and self.ctl.is_dirty() and self.ctl.project.source_kind == "directory":
            self.save()

    # =============================================================== signals
    def _project_changed(self) -> None:
        proj = self.ctl.project
        self._remember_disk()
        self.setWindowTitle(f"{proj.display_name} - MustardOS Theme Studio" if proj else "MustardOS Theme Studio")
        self._syncing = True
        self._fill_preview_combos()
        self._syncing = False
        self._fill_languages()
        self._update_enabled()

    def _fill_preview_combos(self) -> None:
        self._syncing = True
        r = self.ctl.resolver
        self._fill_res_combo()
        self.alt_combo.clear()
        self.alt_combo.addItem("Default (active.txt)", None)
        self.alt_combo.addItem("None", "")
        if r is not None:
            for name, kind in r.list_alternatives():
                self.alt_combo.addItem(f"{name} ({kind})", name)
            i = self.alt_combo.findData(self.ctl.alternative)
            self.alt_combo.setCurrentIndex(max(0, i))
        i = self.screen_combo.findData(self.ctl.nav.stack[-1][0].split(":")[0])
        if i >= 0:
            self.screen_combo.setCurrentIndex(i)
        self._syncing = False

    MANAGE_ITEM = "__manage__"

    def _fill_res_combo(self) -> None:
        """Resolutions only (no device names): theme folders first, then MustardOS fallbacks."""
        from PySide6.QtGui import QStandardItemModel
        cb = self.res_combo
        was = cb.blockSignals(True)
        cb.clear()
        proj = self.ctl.project
        self._res_infos = detect_resolutions(proj) if proj else []
        last_status = None
        for info in self._res_infos:
            group = "folder" if info.status in ("explicit", "created") else info.status
            if last_status is not None and group != last_status:
                cb.insertSeparator(cb.count())
            last_status = group
            cb.addItem(info.label, info.name)
            cb.setItemData(cb.count() - 1, info.describe, Qt.ToolTipRole)
            if group == "fallback":
                model = cb.model()
                if isinstance(model, QStandardItemModel):
                    it = model.item(cb.count() - 1)
                    it.setForeground(self.palette().color(self.palette().ColorGroup.Disabled,
                                                          self.palette().ColorRole.WindowText))
        if proj:
            cb.insertSeparator(cb.count())
            cb.addItem("Manage Resolutions…", self.MANAGE_ITEM)
        i = cb.findData(self.ctl.resolution)
        cb.setCurrentIndex(max(0, i))
        cb.blockSignals(was)
        self._update_res_chip()

    def _update_res_chip(self) -> None:
        r = self.ctl.resolver
        info = next((i for i in getattr(self, "_res_infos", []) if i.name == self.ctl.resolution), None)
        if r is None or info is None:
            self.res_chip.set_full_text("")
            return
        ch = r.choice
        if info.status in ("explicit", "created"):
            txt = f"{pretty(info.name)} • " + ("new folder (unsaved)" if info.unsaved else
                                                "created in editor" if info.status == "created" else "theme folder")
        elif info.status == "shared":
            txt = f"{pretty(info.name)} • shared root files"
        else:
            txt = f"{pretty(info.name)} • scaled from {pretty(ch.dim)} ×{min(ch.scale_x, ch.scale_y):.2f}"
            if ch.distorted:
                txt += " (stretched)"
        self.res_chip.set_full_text(txt)
        self.res_chip.setToolTip(info.describe + "\n\n" + ch.reason)

    def _res_changed(self, _i) -> None:
        if self._syncing:
            return
        data = self.res_combo.currentData()
        if data == self.MANAGE_ITEM:
            i = self.res_combo.findData(self.ctl.resolution)
            self.res_combo.setCurrentIndex(max(0, i))
            QTimer.singleShot(0, self.manage_resolutions)
            return
        if data:
            self.ctl.set_resolution(data)

    def _alt_changed(self, _i) -> None:
        if not self._syncing:
            self.ctl.set_alternative(self.alt_combo.currentData())

    def _scenario_changed(self, _i) -> None:
        self.ctl.nav.set_scenario(self.scenario_combo.currentData())
        self.ctl.previewChanged.emit()

    def _dirty_changed(self, dirty: bool) -> None:
        self.s_mod.setText("● Modified" if dirty else "Saved")
        set_tone(self.s_mod, "warning" if dirty else "success")
        proj = self.ctl.project
        if proj:
            self.setWindowTitle(f"{'*' if dirty else ''}{proj.display_name} - MustardOS Theme Studio")

    def _sel_changed(self, el) -> None:
        if el is None:
            self.s_sel.setText("No selection")
        else:
            r = el.rect
            self.s_sel.setText(f"{el.name}: {r.left():.0f},{r.top():.0f}  {r.width():.0f}×{r.height():.0f}")

    def _preview_changed(self) -> None:
        r = self.ctl.resolver
        if r is None:
            self.s_device.setText("")
            self.s_screen.setText("")
            return
        self._update_preview_actions()
        ch = r.choice
        scaled = "" if ch.scale_x == 1 and ch.scale_y == 1 else f" (scaled ×{min(ch.scale_x, ch.scale_y):.2f})"
        self.s_device.setText(f"{r.device_w}×{r.device_h} → theme {ch.dim}{scaled}")
        self.s_device.setToolTip(r.choice.reason)
        nav = self.ctl.nav
        alt = f" • alt: {r.alternative}" if r.alternative else ""
        self.s_screen.setText(f"{nav.screen.module}{alt}")
        if self.ctl.selected:
            self._sel_changed(self.ctl.selected)
        folders = [i.name for i in getattr(self, "_res_infos", []) if i.status in ("explicit", "created")]
        if folders != r.theme_resolution_folders() or self.alt_combo.count() - 2 != len(r.list_alternatives()):
            self._fill_preview_combos()
        else:
            self._update_res_chip()
        sid = nav.stack[-1][0].split(":")[0]
        if self.screen_combo.currentData() != sid:
            self._syncing = True
            i = self.screen_combo.findData(sid)
            if i >= 0:
                self.screen_combo.setCurrentIndex(i)
            self._syncing = False

    def _mode_changed(self, mode: str) -> None:
        self.a_mode.blockSignals(True)
        self.a_mode.setChecked(mode == "preview")
        self.a_mode.blockSignals(False)
        (self.btn_preview if mode == "preview" else self.btn_edit).setChecked(True)
        self.canvas.setFocus()
        if mode == "preview":
            self.statusBar().showMessage("Preview: arrows move, Enter opens, Esc or right-click goes back, "
                                         "Space shows help", 6000)
        else:
            self.statusBar().clearMessage()

    def _cursor_moved(self, pt) -> None:
        self.s_pos.setText("" if pt is None else f"x {pt.x():.0f}  y {pt.y():.0f}")

    # Actions that stay usable while an exclusive background task holds the project.
    def _safe_while_busy(self) -> set:
        return {self.a_exit, self.a_prefs, self.a_docs, self.a_online, self.a_keys, self.a_about,
                self.a_reset_layout, self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_actual, self.a_grid,
                self.a_guides, self.a_rulers, self.a_bounds, self.a_snap, self.a_assetmgr, self.a_schemeed}

    def _update_enabled(self) -> None:
        has = self.ctl.project is not None
        busy = self.tasks.busy
        self.preview_bar.setEnabled(has and not busy)
        self.preview_bar2.setEnabled(has and not busy)
        self.canvas_header.setEnabled(has)
        for w in (self.explorer, self.assets, self.inspector, self.scheme, self.raw):
            w.setEnabled(not busy)
        self.canvas.setEnabled(not busy)
        always = {self.a_exit, self.a_prefs, self.a_docs, self.a_online, self.a_keys, self.a_about,
                  self.a_reset_layout, self.a_sounds, self.a_compact}
        no_project = {self.a_new, self.a_open, self.a_open_archive, self.a_open_folder}
        safe = self._safe_while_busy()
        for a in self.all_actions:
            if a in always:
                continue
            if busy and a not in safe:
                a.setEnabled(False)
            elif a in no_project:
                a.setEnabled(True)
            else:
                a.setEnabled(has)
        self._update_undo_actions()
        self._update_preview_actions()

    def _update_preview_actions(self) -> None:
        """Actions that depend on what the preview shows."""
        r = self.ctl.resolver
        ready = r is not None and not self.tasks.busy
        self.a_random.setEnabled(ready and r.value(self.ctl.module, "misc", "RANDOM_BACKGROUND", 0) == 1)
        overlay = self.ctl.nav.overlay
        self.a_keyboard.setChecked(bool(overlay and overlay.kind == "keyboard"))

    # While their menu is open, commands that would do nothing are greyed out. They are enabled again when it
    # closes, because a disabled action would also ignore its shortcut after the selection has changed.
    def _edit_menu_state(self) -> None:
        self.a_copy.setEnabled(self.a_copy.isEnabled() and self._can_copy(self.ctl.selected))
        self.a_paste.setEnabled(self.a_paste.isEnabled() and self._can_paste(self.ctl.selected))
        files = bool(self._selected_files())
        for a in (self.a_cut, self.a_dup, self.a_rename):
            a.setEnabled(a.isEnabled() and files)
        self.a_delete.setEnabled(self.a_delete.isEnabled() and files and not self.canvas.hasFocus())

    def _view_menu_state(self) -> None:
        info = self.ctl.project.info if self.ctl.project else None
        self.a_clear_guides.setEnabled(self.a_clear_guides.isEnabled()
                                       and bool(info and (info.guides_h or info.guides_v)))

    def _can_copy(self, el) -> bool:
        return bool(el and el.all_keys())

    def _can_paste(self, el) -> bool:
        data = getattr(self, "_clipboard_props", None)
        return bool(el and data and data["kind"] == el.kind)

    def _show_dock(self, d: QDockWidget) -> None:
        d.show()
        d.raise_()

    def _toggle_view(self) -> None:
        c = self.canvas
        c.show_grid = self.a_grid.isChecked()
        c.show_guides = self.a_guides.isChecked()
        c.show_rulers = self.a_rulers.isChecked()
        c.show_bounds = self.a_bounds.isChecked()
        c.snap_enabled = self.a_snap.isChecked()
        if c.fit:
            c.fit_to_window()
        c.update()

    def toggle_mode(self) -> None:
        self.ctl.set_mode("preview" if self.ctl.mode == "edit" else "edit")

    def clear_guides(self) -> None:
        if self.ctl.project:
            self.ctl.project.info.guides_h.clear()
            self.ctl.project.info.guides_v.clear()
            self.canvas.update()

    def reset_layout(self) -> None:
        if self.workspace == "simple":
            self._simple_default_layout()
            return
        self.restoreState(self._default_state)
        for d in self._docks():
            d.setVisible(d.objectName() not in ("dock_simple_left", "dock_simple_right"))
        self.scheme.restore_layout(None)
        self.scheme.split.setSizes([self.scheme.sections.sizeHint().width(), 10_000])

    def _set_ui_theme(self, mode: str) -> None:
        self.prefs.set("ui_theme", mode)
        apply_ui_theme(QApplication.instance(), mode)
        from .icons import clear_cache
        clear_cache()
        self._apply_icons()

    # ================================================================ files
    def _open_file(self, rel: str) -> None:
        ext = rel.rsplit(".", 1)[-1].lower()
        if ext in ("ini", "txt", "json", "sh", "html"):
            self._open_in_raw(rel)
        elif ext == "wav":
            self._play(rel)
        else:
            self.image_tools(rel)

    def _open_issue(self, rel: str, section: str = "", key: str = "", line: int = 0) -> None:
        """Validation double-click: images open in Image Tools, text files in the INI editor."""
        if rel.lower().endswith((".png", ".bmp", ".jpg", ".jpeg", ".webp", ".gif")) and self.ctl.project.exists(rel):
            self.explorer.select_path(rel)
            self.image_tools(rel)
            return
        self._open_in_raw(rel, section, key, line)

    def _shadowed_write(self, rows) -> None:
        """An edit went to a file the device does not use for that value: offer to write it where it counts."""
        from ..core.json_document import split_target
        first = rows[0]
        where = split_target(first.hidden_by)[0] + (" (this screen's section)" if "#modules/" in first.hidden_by else "")
        names = ", ".join(sorted({w.key for w in rows}))
        msg = (f"Your change to {names} was saved in {split_target(first.written_to)[0]}, but MustardOS takes "
               f"this value from {where}, so the device will not show it.\n\nChange it in {where} instead?")
        fixable = [w for w in rows if not w.hidden_by.startswith("<")]
        if not fixable:
            self.statusBar().showMessage(msg.split("\n")[0] + " That file is part of a packaged alternative "
                                         "and cannot be edited.", 10000)
            return
        if QMessageBox.question(self, "Change not visible on the device", msg) == QMessageBox.Yes:
            self.ctl.fix_shadowed(fixable)

    def _open_in_raw(self, rel: str, section: str = "", key: str = "", line: int = 0) -> None:
        self.d_raw.show()
        self.d_raw.raise_()
        self.raw.open_file(rel, section or None, key or None)
        if line and not key:
            self.raw.tabs.currentWidget().editor.goto_line(line)

    def _locate(self, rel: str) -> None:
        self.d_explorer.show()
        self.d_explorer.raise_()
        self.explorer.select_path(rel)

    def reveal(self, rel: str) -> None:
        p = self.ctl.project.disk_path(rel)
        if p is None:
            QMessageBox.information(self, "Reveal", "This file has unsaved changes or exists only in memory; save "
                                                    "first to reveal it on disk.")
            return
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def import_assets(self, folder: str = "", role: str = "") -> None:
        if not self.ctl.project:
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Import assets", "",
                                                "Theme resources (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.svg *.ttf "
                                                "*.otf *.bin *.wav *.mp4);;All files (*)")
        for f in files:
            self._import_one(Path(f), role=role, folder=folder)

    def _import_one(self, src: Path, role: str = "", folder: str = "", module: str = "", element: str = "",
                    resolution: str = "", target: str = "") -> bool:
        info = classify(folder + "/x.png") if folder else None
        dlg = AssetImportDialog(self.ctl.project, src, self, role=role or (info.role if info and info.role != "other"
                                                                          else ""),
                                module=module or (info.module if info else "") or self.ctl.module,
                                element=element, resolution=resolution or (info.resolution if info else ""),
                                target=target)
        if not dlg.exec():
            return False
        try:
            rel, data = dlg.result_data()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import", f"Could not convert {src.name}:\n{exc}")
            return False
        existing = self.ctl.project.find_nocase(rel)
        if existing and existing != rel:
            rel = existing
        self.ctl.write_file(rel, data, f"Import {rel}")
        self.statusBar().showMessage(f"Imported {rel}", 4000)
        return True

    def replace_element_asset(self, el) -> None:
        f, _ = QFileDialog.getOpenFileName(self, f"Replace {el.name}", "",
                                           "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.svg);;All files (*)")
        if f:
            self._replace_for_element(el, [f])

    def _asset_dropped(self, el, paths) -> None:
        self._replace_for_element(el, paths)

    @staticmethod
    def _element_target(el, ext: str) -> str:
        """The theme file a new picture for el goes to; ext is the format of that picture."""
        target = el.asset_ref if el.asset_ref and not el.asset_ref.startswith("<") else el.asset_target
        tgt = el.asset_target or ""
        if tgt.startswith("catalogue/"):
            # a catalogue cell showing default.* gets its own file; keep the dropped format when MustardOS reads it
            own = tgt.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
            if not el.asset_ref or el.asset_ref.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() != own:
                target = tgt.rsplit(".", 1)[0] + "." + (ext if ext in CATALOGUE_FORMATS else "png")
        return target or ""

    def _replace_for_element(self, el, paths) -> None:
        target = self._element_target(el, Path(paths[0]).suffix.lower().lstrip("."))
        if not target:
            QMessageBox.information(self, "Replace", "This element has no replaceable resource.")
            return
        self._import_one(Path(paths[0]), target=target)

    def replace_asset_path(self, rel: str, role: str = "", module: str = "", element: str = "",
                           resolution: str = "") -> None:
        f, _ = QFileDialog.getOpenFileName(self, f"Replace {rel}", "", "All files (*)")
        if f:
            self._import_one(Path(f), role=role, module=module, element=element, resolution=resolution, target=rel)

    def image_tools(self, rel: str, source: str = "", parent=None) -> None:
        """Open an image in Image Tools. source: the file shown now, when rel would be a new file in the theme."""
        ext = rel.rsplit(".", 1)[-1].lower()
        if ext == "wav":
            self._play(rel)
            return
        if ext not in IMAGE_EXTS:
            self.statusBar().showMessage(f"No editor for {rel} (the file is preserved as-is)", 4000)
            return
        proj = self.ctl.project
        if source:
            src_ext = source.rsplit(".", 1)[-1].lower()
            if src_ext != ext:                    # start with the format of the picture that is being copied
                rel = f"{rel.rsplit('.', 1)[0]}.{src_ext}"
            data = self.ctl.resolver.read_ref(source)
        else:
            data = proj.read_bytes(rel)
        dlg = ImageToolsDialog(rel, data, parent or self, source, taken=lambda f: bool(proj.find_nocase(f)))
        if dlg.exec() and dlg.changed():
            self.ctl.apply_files(dlg.changes(), f"Edit image {rel}")

    def edit_element_image(self, el) -> None:
        """Image Tools for a preview element; one without a picture gets the file chooser instead."""
        ref = el.asset_ref
        target = self._element_target(el, ref.rsplit(".", 1)[-1].lower()) if ref else ""
        if not target:
            self.replace_element_asset(el)
        else:
            self.image_tools(target, "" if target == ref else ref)

    def _usage_warning(self, rels: list[str]) -> str:
        lines = []
        for r in rels:
            info = classify(r)
            lines.append(f"• {r}\n   used as: {info.describe()}")
            if r.lower() == "active.txt":
                lines.append("   (selects the default alternative)")
            if r.lower().endswith(".muxalt") or (r.lower().startswith("alternate/") and r.lower().endswith(".ini")):
                name = r.split("/")[-1].rsplit(".", 1)[0]
                if (self.ctl.project.get_text("active.txt") or "").strip() == name:
                    lines.append("   ⚠ active.txt refers to this alternative")
        return "\n".join(lines)

    def delete_files(self, rels: list[str]) -> None:
        if not rels:
            return
        msg = (f"Delete {len(rels)} file(s)? This can be undone until you save.\n\n" + self._usage_warning(rels[:15]))
        if QMessageBox.question(self, "Delete", msg) == QMessageBox.Yes:
            self.ctl.delete_files(rels, f"Delete {len(rels)} file(s)")

    def rename_file(self, rel: str) -> None:
        new, ok = QInputDialog.getText(self, "Rename", "New path (relative to the theme root):", text=rel)
        if not ok or not new.strip() or new.strip() == rel:
            return
        new = new.strip().replace("\\", "/")
        if self.ctl.project.find_nocase(new):
            QMessageBox.warning(self, "Rename", f"{new} already exists.")
            return
        old_info, new_info = classify(rel), classify(new)
        if old_info.describe() != new_info.describe():
            if QMessageBox.question(self, "Rename", f"MustardOS identifies files by name and folder.\n\nBefore: "
                                                    f"{old_info.describe()}\nAfter: {new_info.describe()}\n\nContinue?"
                                    ) != QMessageBox.Yes:
                return
        changes = {}
        if rel.lower().startswith("alternate/") and "/" not in rel[10:]:
            old_name = rel.split("/")[-1].rsplit(".", 1)[0]
            new_name = new.split("/")[-1].rsplit(".", 1)[0]
            if (self.ctl.project.get_text("active.txt") or "").strip() == old_name:
                if QMessageBox.question(self, "Rename", "active.txt refers to this alternative. Update it too?") \
                        == QMessageBox.Yes:
                    changes["active.txt"] = new_name.encode("utf-8")
        changes[new] = self.ctl.project.read_bytes(rel)
        changes[rel] = None
        self.ctl.apply_files(changes, f"Rename {rel} to {new}")

    def duplicate_file(self, rel: str) -> None:
        base, dot, ext = rel.rpartition(".")
        new = f"{base} copy.{ext}" if dot else rel + " copy"
        i = 2
        while self.ctl.project.exists(new):
            new = f"{base} copy {i}.{ext}"
            i += 1
        self.ctl.write_file(new, self.ctl.project.read_bytes(rel), f"Duplicate {rel}")

    def _selected_files(self) -> list[str]:
        if self.assets.list.hasFocus():
            return [it.data(Qt.UserRole) for it in self.assets.list.selectedItems()]
        return self.explorer.selected_paths()

    def delete_selected(self) -> None:
        if self.canvas.hasFocus():
            return
        self.delete_files(self._selected_files())

    def rename_selected(self) -> None:
        sel = self._selected_files()
        if sel:
            self.rename_file(sel[0])

    def duplicate_selected(self) -> None:
        for rel in self._selected_files():
            self.duplicate_file(rel)

    def cut_file(self) -> None:
        sel = self._selected_files()
        if sel:
            folder, ok = QInputDialog.getText(self, "Move file(s)", "Move to folder:",
                                              text=sel[0].rsplit("/", 1)[0] if "/" in sel[0] else "")
            if ok:
                changes = {}
                for rel in sel:
                    new = f"{folder.strip('/')}/{rel.split('/')[-1]}" if folder.strip("/") else rel.split("/")[-1]
                    if new != rel:
                        changes[new] = self.ctl.project.read_bytes(rel)
                        changes[rel] = None
                if changes:
                    self.ctl.apply_files(changes, f"Move {len(sel)} file(s)")

    def export_single_file(self, rel: str) -> None:
        f, _ = QFileDialog.getSaveFileName(self, "Export file", rel.split("/")[-1])
        if f:
            Path(f).write_bytes(self.ctl.project.read_bytes(rel))

    def batch_rename(self) -> None:
        sel = self._selected_files() or [f for f in self.ctl.project.list_files()]
        dlg = BatchRenameDialog(sel, self, existing=self.ctl.project.list_files())
        if dlg.exec():
            m = dlg.mapping()
            changes = {}
            for old, new in m.items():
                changes[new] = self.ctl.project.read_bytes(old)
                changes[old] = None
            if changes:
                self.ctl.apply_files(changes, f"Batch rename {len(m)} file(s)")

    def _play(self, rel: str) -> None:
        # a file named by its content: a shared temporary name made QtMultimedia replay the previous sound
        from .media import local_file
        p = local_file(self.ctl.project, rel)
        if not self.sound.play(str(p)):
            QMessageBox.information(self, "Sound", "Audio playback is unavailable (QtMultimedia missing).")

    def play_sound(self) -> None:
        sounds = [f for f in self.ctl.project.list_files() if classify(f).role == "sound"]
        if not sounds:
            QMessageBox.information(self, "Sounds", "This theme has no interface sounds.")
            return
        s, ok = QInputDialog.getItem(self, "Play sound", "Sound:", sounds, 0, False)
        if ok:
            self._play(s)

    # =========================================================== properties
    def copy_properties(self) -> None:
        el = self.ctl.selected
        if not el or not self.ctl.resolver:
            return
        eff = self.ctl.resolver.effective(self.ctl.module)
        self._clipboard_props = {"kind": el.kind, "values": {k: eff[k].raw for k in el.all_keys() if k in eff}}
        QApplication.clipboard().setText("\n".join(f"[{s}] {k} = {v}" for (s, k), v in
                                                   self._clipboard_props["values"].items()))
        self.statusBar().showMessage(f"Copied {len(self._clipboard_props['values'])} properties of {el.name}", 3000)

    def paste_properties(self) -> None:
        el = self.ctl.selected
        data = getattr(self, "_clipboard_props", None)
        if not el or not data:
            return
        if data["kind"] != el.kind:
            QMessageBox.information(self, "Paste", f"Properties were copied from a '{data['kind']}' element; "
                                                   f"the selection is a '{el.kind}'.")
            return
        rows = []
        eff = self.ctl.resolver.effective(self.ctl.module)
        for (sec, key), val in data["values"].items():
            if (sec, key) in el.all_keys() and eff.get((sec, key)) and eff[(sec, key)].raw != val:
                rows.append((self.ctl.target_for(sec, key), sec, key, val))
        if rows:
            self.ctl.set_values(rows, f"Paste properties to {el.name}")

    def _canvas_context(self, el, where) -> None:
        if where == "edit":
            self.edit_element_image(el)
            return
        m = QMenu(self)
        if el:
            if el.asset_role:
                m.addAction(icon(icons.REPLACE), "Replace resource…", lambda: self.replace_element_asset(el))
                if el.asset_ref:
                    m.addAction(icon(icons.IMAGE_TOOLS), "Image Tools…", lambda: self.edit_element_image(el))
                if el.asset_ref and not el.asset_ref.startswith("<"):
                    m.addAction("Locate file", lambda: self._locate(el.asset_ref))
            hidden = el.id in self.ctl.render_options.hidden
            m.addAction("Show in editor" if hidden else "Hide in editor",
                        lambda: self._toggle_hide(el))
            m.addAction(self.a_copy.icon(), "Copy properties",
                        self.copy_properties).setEnabled(self._can_copy(el))
            m.addAction(self.a_paste.icon(), "Paste properties",
                        self.paste_properties).setEnabled(self._can_paste(el))
            keys = el.all_keys()
            if keys:
                m.addAction(self.a_schemeed.icon(), "Edit in Scheme Editor", lambda: self._show_dock(self.d_scheme))
            m.addSeparator()
        m.addAction("Show all hidden elements",
                    self._unhide_all).setEnabled(bool(self.ctl.render_options.hidden))
        m.addAction(self.a_mode.icon(), "Switch to Preview Mode", self.toggle_mode)
        m.exec(where)

    def _toggle_hide(self, el) -> None:
        h = self.ctl.render_options.hidden
        (h.discard if el.id in h else h.add)(el.id)
        self.ctl.project.info.hidden_elements = sorted(h)
        self.ctl.previewChanged.emit()

    def _unhide_all(self) -> None:
        self.ctl.render_options.hidden.clear()
        if self.ctl.project:
            self.ctl.project.info.hidden_elements = []
        self.ctl.previewChanged.emit()

    # ============================================================== project
    def project_settings(self) -> None:
        proj = self.ctl.project
        info = proj.info
        msg = (f"<b>Source:</b> {proj.source_path}<br><b>Type:</b> {proj.source_kind}<br>"
               f"<b>Working folder:</b> {proj.root}<br><b>Project file:</b> {proj.project_file or '(none)'}<br>"
               f"<b>Target MustardOS:</b> {info.target_version or 'not set'}<br>"
               f"<b>Preview resolution:</b> {pretty(self.ctl.resolution)}<br><b>Guides:</b> {len(info.guides_h)} horizontal, "
               f"{len(info.guides_v)} vertical")
        box = QMessageBox(QMessageBox.Information, "Project Settings", msg, parent=self)
        btn = box.addButton("Create .mtsproj for this theme…", QMessageBox.ActionRole) \
            if not proj.project_file and proj.source_kind == "directory" else None
        box.addButton(QMessageBox.Close)
        box.exec()
        if btn is not None and box.clickedButton() is btn:
            f, _ = QFileDialog.getSaveFileName(self, "Project file", str(proj.root.parent / f"{proj.display_name}"
                                                                                           ".mtsproj"),
                                               "Theme Studio project (*.mtsproj)")
            if f:
                proj.project_file = Path(f)
                proj.save_editor_state()
                self.prefs.add_recent(f)

    def edit_metadata(self) -> None:
        dlg = MetadataDialog(self.ctl.project, self)
        if dlg.exec():
            self.ctl.project.info.notes = dlg.notes.toPlainText()
            ch = dlg.changes()
            if ch:
                self.ctl.apply_files(ch, "Edit theme metadata")
            self._project_changed()

    def manage_resolutions(self, add: bool = False) -> None:
        if not self.ctl.project:
            return
        if add:
            self.create_resolution()
            return
        from .dialogs.resolutions import ManageResolutionsDialog
        self._res_dialog = ManageResolutionsDialog(self)
        self._res_dialog.exec()
        self._res_dialog = None
        self._fill_preview_combos()

    def create_resolution(self, source: str = "", target: str = "", parent=None, request=None,
                          summary: bool = True) -> None:
        """New Resolution: choose target/source/mode, plan in the background, review, commit as one undo step."""
        from ..core.resolutions import resolution_folders
        from .dialogs.resolutions import NewResolutionDialog, build_plan
        proj = self.ctl.project
        if not proj:
            return
        if request is None:
            dlg = NewResolutionDialog(proj, parent or self, source=source or self._current_folder(), target=target)
            if not dlg.exec():
                return
            request = dlg.request()
        if request.target in resolution_folders(proj) and QMessageBox.question(
                parent or self, "Resolution exists",
                f"{request.target}/ already exists. Files with the same name will be replaced (you can review "
                "them first); other files in it are kept. Continue?") != QMessageBox.Yes:
            return
        self.raw_apply_pending()
        self.tasks.run(f"Create {request.target}", lambda ctx: build_plan(proj, request, ctx),
                       on_done=lambda result: self._commit_resolution(result, parent, summary),
                       cancellable=True, message="Copying assets…",
                       on_cancel=lambda: self.statusBar().showMessage("Resolution creation cancelled; nothing "
                                                                      "was changed.", 6000),
                       on_error=lambda m, _tb: QMessageBox.critical(parent or self, "New resolution", m))

    def _current_folder(self) -> str:
        r = self.ctl.resolver
        return r.choice.folder if r is not None and r.choice.folder else ""

    def _commit_resolution(self, result, parent=None, summary: bool = True) -> bool:
        from .dialogs.resolutions import CreationSummaryDialog, changes_for
        proj = self.ctl.project
        overwrite = True
        if summary:
            dlg = CreationSummaryDialog(result, parent or self)
            if not dlg.exec():
                self.statusBar().showMessage("Resolution creation cancelled; nothing was changed.", 5000)
                return False
            dlg.apply_selection()
            overwrite = dlg.overwrite.isChecked()
        req = result.request
        files = changes_for(proj, result, overwrite)
        mode = "adapted" if req.adapt else "copied"
        if not self.ctl.apply_files(files, f"Create resolution {req.target} ({mode} from {req.source})"):
            return False
        info = proj.info
        if req.target not in info.created_resolutions:
            info.created_resolutions.append(req.target)
        if result.copy.stale_previews and req.target not in info.stale_previews:
            info.stale_previews.append(req.target)
        self.ctl.set_resolution(req.target)
        self._fill_preview_combos()
        if getattr(self, "_res_dialog", None) is not None:
            self._res_dialog.refresh()
        n_img = len(result.images)
        self.statusBar().showMessage(f"Created {req.target} with {len(files)} file(s)"
                                     + (f"; {n_img} image(s) need revising" if n_img else ""), 8000)
        self.run_validation()
        return True

    def compare_resolutions(self) -> None:
        from .dialogs.compare import ResolutionCompareDialog
        if self.ctl.project:
            ResolutionCompareDialog(self.ctl, self).exec()

    def manage_alternatives(self) -> None:
        AlternativesDialog(self.ctl, self).exec()
        self._fill_preview_combos()

    def run_validation(self) -> None:
        """Validate in the background; results are applied to the panel on the GUI thread."""
        proj = self.ctl.project
        if not proj:
            return
        if self.tasks.busy:
            QTimer.singleShot(300, self.run_validation)     # retry once the current operation ends
            return
        self.raw_apply_pending()
        snap = proj.read_only_snapshot()     # editing continues while the worker reads the snapshot

        def done(rep):
            if self.ctl.project is proj:
                self.validation.set_report(rep)
                stale = " (the theme changed meanwhile; validate again for the latest state)" \
                    if proj.revision != snap.revision else ""
                self.statusBar().showMessage(f"Validation: {rep.summary()}{stale}", 5000)
        self.tasks.run("Validate", lambda ctx: validate(snap), on_done=done, exclusive=False,
                       message="Validating theme…")

    def generate_preview(self, res: str | None) -> None:
        """Render the current screen without editor overlays into <res>/preview.png."""
        if not self.ctl.project:
            return
        old_res = self.ctl.resolution
        if res and res != old_res:
            self.ctl.resolution = res
            self.ctl._resolver = None
        target_res = res or self.ctl.resolution
        img = self.canvas.render_clean_image()
        if res and res != old_res:
            self.ctl.resolution = old_res
            self.ctl._resolver = None
        if img is None:
            return
        rel = f"{target_res}/preview.png"
        if res is None:
            choice, ok = QInputDialog.getItem(
                self, "Generate preview", f"Write the current screen to {rel}.\nSize:",
                ["Full resolution", "45% (as suggested by the MustardOS docs)"], 0, False)
            if not ok:
                return
            if choice.startswith("45"):
                img = img.scaled(int(img.width() * 0.45), int(img.height() * 0.45), Qt.KeepAspectRatio,
                                 Qt.SmoothTransformation)
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        self.ctl.write_file(rel, bytes(ba), f"Generate {rel}")
        info = self.ctl.project.info
        if target_res in info.stale_previews:
            info.stale_previews.remove(target_res)
        self.ctl.invalidate()
        self.statusBar().showMessage(f"Wrote {rel}", 4000)

    def generate_all_previews(self) -> None:
        for res in self.ctl.resolver.theme_resolution_folders():
            self.generate_preview(res)

    def save_screenshot(self) -> None:
        img = self.canvas.render_clean_image()
        if img is None:
            return
        f, _ = QFileDialog.getSaveFileName(self, "Save screenshot", "preview.png", "PNG (*.png)")
        if f:
            img.save(f, "PNG")

    def compare_screenshot(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Reference screenshot from a device", "",
                                           "Images (*.png *.jpg *.bmp)")
        if not f:
            return
        from .dialogs.compare import CompareDialog
        CompareDialog(self.canvas.render_clean_image(), QImage(f), self).exec()

    def edit_muxzip(self) -> None:
        dlg = MuxzipDialog(self.ctl, self)
        if dlg.exec():
            data = dlg.result_bytes()
            if data is not None:
                self.ctl.write_file(dlg.rel, data, "Edit assets.muxzip")

    def preferences(self) -> None:
        dlg = PreferencesDialog(self.prefs, self)
        if dlg.exec():
            for k, v in dlg.values().items():
                self.prefs.set(k, v)
            self._apply_prefs()
            self._restart_timers()
            self.ctl.use_bundled = bool(self.prefs.get("bundled_fallback", True))
            self.ctl.invalidate()

    def edit_shortcuts(self) -> None:
        acts = [a for a in self.all_actions if a.text()]
        dlg = ShortcutsDialog(acts, self)
        if dlg.exec():
            self.prefs.set("shortcuts", dlg.apply())

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        for p in self.prefs.get("recent", []):
            self.recent_menu.addAction(p, lambda _c=False, path=p: self.open_path(path))
        if not self.prefs.get("recent", []):
            self.recent_menu.addAction("(empty)").setEnabled(False)

    def show_docs(self) -> None:
        docs = Path(__file__).resolve().parents[2] / "docs" / "USER_GUIDE.md"
        if docs.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(docs)))
        else:
            QDesktopServices.openUrl(QUrl(DOCS_ONLINE))

    def about(self) -> None:
        QMessageBox.about(self, "About MustardOS Theme Studio",
                          f"<h3>MustardOS Theme Studio {__version__}</h3>"
                          "<p>Visual editor for MustardOS (muOS) themes.</p>"
                          "<p>Layout rules are ported from the MustardOS frontend; fallback glyphs and the "
                          "default font come from the MustardOS internal repository (GPL-3.0).</p>"
                          "<p>The preview is a desktop re-implementation, not an emulator. See "
                          "docs/PREVIEW_FIDELITY.md for known differences.</p>")
