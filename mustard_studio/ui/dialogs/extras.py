"""Small editors opened from Theme Features and the Tools menu: splash screens, LEDs, music, in-game overlays.

Each one collects its changes and writes them as a single undo step.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QSlider, QVBoxLayout, QWidget)

from ...core import extras
from ...core.assets import MUSIC_FORMATS, convert_image
from ...preview.assets import decode_image
from ..media import MusicPlayer, local_file
from ..theme_colours import set_tone
from ..widgets import remember_colour

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp)"


class ColourButton(QPushButton):
    """A swatch with its hex value; click to pick."""

    picked = Signal(str)

    def __init__(self, colour: str = "000000", parent=None):
        super().__init__(parent)
        self.setIconSize(QSize(28, 16))
        self.setAutoDefault(False)
        self.clicked.connect(self._pick)
        self.set_colour(colour)

    def set_colour(self, colour: str) -> None:
        self.colour = colour.upper()
        pm = QPixmap(28, 16)
        pm.fill(QColor("#" + self.colour))
        self.setIcon(QIcon(pm))
        self.setText(self.colour)

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor("#" + self.colour), self)
        if c.isValid():
            self.set_colour(f"{c.red():02X}{c.green():02X}{c.blue():02X}")
            remember_colour(self.colour)
            self.picked.emit(self.colour)


class Segments(QWidget):
    """A row of mutually exclusive buttons."""

    changed = Signal(str)

    def __init__(self, options: dict[str, str], parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, label in options.items():
            b = QPushButton(label)
            b.setProperty("role", "seg")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, k=key: self.changed.emit(k))
            group.addButton(b)
            lay.addWidget(b)
            self.buttons[key] = b
        lay.addStretch(1)
        self.select(next(iter(options)))

    def select(self, key: str) -> None:
        self.buttons[key].setChecked(True)

    @property
    def value(self) -> str:
        return next(k for k, b in self.buttons.items() if b.isChecked())


def _buttons(dlg: QDialog) -> QDialogButtonBox:
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


def _scope_combo(ctl, tip: str) -> QComboBox:
    """Whole theme, or the alternative being previewed."""
    c = QComboBox()
    c.addItem("Whole theme", "")
    alt = ctl.resolver.alternative
    if alt:
        c.addItem(f"Alternative: {alt}", alt)
        c.setCurrentIndex(1)
    c.setToolTip(tip)
    return c


def _pick_png(parent, title: str) -> bytes | None:
    """A chosen picture as PNG bytes; a PNG file is taken exactly as it is."""
    f, _ = QFileDialog.getOpenFileName(parent, title, "", IMAGE_FILTER)
    if not f:
        return None
    data = Path(f).read_bytes()
    return data if data.startswith(b"\x89PNG") else convert_image(data, "png")


class SplashDialog(QDialog):
    """Boot, reboot and shutdown screens: picture, background colours and tint, with the composed result."""

    BMP_TIP = "A BMP picture is shown as it is. Choose a PNG to use colours."

    def __init__(self, ctl, role: str = "bootlogo", parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Boot and power screens")
        self.saved: dict[tuple[str, str], extras.Splash] = {}
        self.edited: dict[tuple[str, str], extras.Splash] = {}
        self.pictures: dict[str, bytes] = {}
        outer = QVBoxLayout(self)
        self.roles = Segments(extras.SPLASH_ROLES)
        self.roles.select(role)
        self.roles.changed.connect(lambda _r: self._load())
        outer.addWidget(self.roles)
        row = QHBoxLayout()
        row.setSpacing(16)
        outer.addLayout(row, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(380, 380)
        row.addWidget(self.preview)
        form = QFormLayout()
        row.addLayout(form)
        self.picture = QPushButton()
        self.picture.setAutoDefault(False)
        self.picture.clicked.connect(self._choose)
        form.addRow("Picture", self.picture)
        self.background = ColourButton()
        self.background.picked.connect(lambda c: self._set(background=c))
        form.addRow("Background", self.background)
        self.gradient_on = QCheckBox("Gradient")
        self.gradient_on.toggled.connect(self._gradient_toggled)
        self.gradient = ColourButton()
        self.gradient.setToolTip("Colour at the bottom of the screen")
        self.gradient.picked.connect(lambda c: self._set(gradient=c))
        form.addRow(self.gradient_on, self.gradient)
        self.tint = ColourButton("FFFFFF")
        self.tint.picked.connect(lambda c: self._set(tint=c))
        form.addRow("Tint", self.tint)
        self.strength = QSlider(Qt.Horizontal)
        self.strength.setRange(0, 255)
        self.strength.valueChanged.connect(lambda v: self._set(tint_alpha=v))
        form.addRow("Tint strength", self.strength)
        self.scope = _scope_combo(ctl, "Where the colours are saved. The picture is shared by every alternative.")
        self.scope.currentIndexChanged.connect(lambda _i: self._load())
        form.addRow("Colours for", self.scope)
        outer.addWidget(_buttons(self))
        self._load()

    @property
    def key(self) -> tuple[str, str]:
        return self.roles.value, self.scope.currentData()

    @property
    def splash(self) -> extras.Splash:
        return self.edited.get(self.key) or self.saved[self.key]

    def _load(self) -> None:
        role, alt = self.key
        if self.key not in self.saved:
            self.saved[self.key] = extras.load_splash(self.ctl.resolver, role, alt)
        s = self.splash
        for w in (self.gradient_on, self.strength):
            w.blockSignals(True)
        self.background.set_colour(s.background)
        self.gradient_on.setChecked(bool(s.gradient))
        self.gradient.set_colour(s.gradient or s.background)
        self.tint.set_colour(s.tint)
        self.strength.setValue(s.tint_alpha)
        for w in (self.gradient_on, self.strength):
            w.blockSignals(False)
        self._draw()

    def _set(self, **values) -> None:
        self.edited[self.key] = replace(self.splash, **values)
        if not self.splash.gradient:
            self.gradient.set_colour(self.splash.background)
        self._draw()

    def _gradient_toggled(self, on: bool) -> None:
        self._set(gradient=self.gradient.colour if on else "")

    def _choose(self) -> None:
        data = _pick_png(self, f"{extras.SPLASH_ROLES[self.roles.value]} picture")
        if data:
            self.pictures[self.roles.value] = data
            self._draw()

    def _draw(self) -> None:
        r, role = self.ctl.resolver, self.roles.value
        new = self.pictures.get(role)
        ref = None if new else extras.splash_image(r, role)
        data = new or (r.view.read(ref) if ref else None)
        bmp = bool(ref) and ref.lower().endswith(".bmp")
        self.picture.setText("New picture" if new else ref.rsplit("/", 1)[-1] if ref else "Choose…")
        self.picture.setToolTip("" if new else ref or "The theme has none, so MustardOS shows its own picture")
        for w in (self.background, self.gradient_on, self.tint, self.strength):
            w.setEnabled(not bmp)
            w.setToolTip(self.BMP_TIP if bmp else "")
        self.gradient.setEnabled(not bmp and self.gradient_on.isChecked())
        size = (r.device_w, r.device_h)
        try:
            img = extras.compose_splash(self.splash, size, data, bmp)
        except (OSError, ValueError):
            img = extras.compose_splash(self.splash, size, None)
            self.picture.setToolTip("This picture cannot be read")
        self.image = QImage(img.tobytes(), img.width, img.height, img.width * 3, QImage.Format_RGB888).copy()
        self.preview.setPixmap(QPixmap.fromImage(self.image).scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                                   Qt.SmoothTransformation))

    def changes(self) -> dict[str, bytes]:
        p, out = self.ctl.project, {}
        for (role, alt), s in self.edited.items():
            if s == self.saved[role, alt]:
                continue
            rel = extras.splash_json_path(role, alt)
            rel = p.find_nocase(rel) or rel
            out[rel] = extras.splash_bytes(s, p.read_bytes(rel) if p.exists(rel) else None)
        folder = self.ctl.resolver.choice.folder
        for role, data in self.pictures.items():
            rel = f"{folder + '/' if folder else ''}image/{role}.png"
            out[p.find_nocase(rel) or rel] = data
        return out

    def accept(self) -> None:
        files = self.changes()
        if not files or self.ctl.apply_files(files, "Edit boot and power screens"):
            super().accept()


class LedDialog(QDialog):
    """Left and right colours for devices with RGB lights."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("LED colours")
        form = QFormLayout(self)
        self.left, self.right = ColourButton(), ColourButton()
        for b in (self.left, self.right):
            b.setToolTip("Used when the LED mode on the device is set to Theme. Brightness is the user's own setting.")
        form.addRow("Left", self.left)
        form.addRow("Right", self.right)
        self.same = QCheckBox("Same on both sides")
        self.same.toggled.connect(self._sync)
        self.left.picked.connect(lambda _c: self._sync())
        form.addRow("", self.same)
        self.scope = _scope_combo(ctl, "Where the colours are saved. A theme with alternatives uses the active "
                                       "alternative's own LED colours.")
        self.scope.currentIndexChanged.connect(lambda _i: self._load())
        form.addRow("Colours for", self.scope)
        form.addRow(_buttons(self))
        self._load()

    def _load(self) -> None:
        self.saved = extras.load_leds(self.ctl.project, self.scope.currentData())
        self.left.set_colour(self.saved[0])
        self.right.set_colour(self.saved[1])
        self.same.setChecked(self.left.colour == self.right.colour)
        self._sync()

    def _sync(self, *_a) -> None:
        self.right.setEnabled(not self.same.isChecked())
        if self.same.isChecked():
            self.right.set_colour(self.left.colour)

    def accept(self) -> None:
        alt = self.scope.currentData()
        p, new = self.ctl.project, (self.left.colour, self.right.colour)
        unchanged = new == tuple(c.upper() for c in self.saved)
        if (unchanged and p.exists(f"{extras.led_folder(p, alt)}/colour_l")) or \
                self.ctl.apply_files(extras.led_files(p, *new, alt), "Edit LED colours"):
            super().accept()


class MusicDialog(QDialog):
    """The theme's background music: listen, add, remove."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Background music")
        self.resize(420, 320)
        self.player = MusicPlayer(self)
        self.player.changed.connect(self._update)
        self.player.failed.connect(self._failed)
        self.added: dict[str, bytes] = {}
        self.sources: dict[str, Path] = {}
        self.removed: set[str] = set()
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.setToolTip("Played in random order when the user chooses theme music")
        self.list.itemDoubleClicked.connect(lambda _it: self._play())
        self.list.itemSelectionChanged.connect(self._update)
        lay.addWidget(self.list, 1)
        self.status = QLabel("")
        set_tone(self.status, "warning")
        self.status.setWordWrap(True)
        self.status.hide()
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.b_play, self.b_add, self.b_remove = QPushButton("Play"), QPushButton("Add…"), QPushButton("Remove")
        self.b_play.clicked.connect(self._toggle)
        self.b_add.clicked.connect(self._add)
        self.b_remove.clicked.connect(self._remove)
        for b in (self.b_play, self.b_add, self.b_remove):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(_buttons(self))
        self._fill()

    def tracks(self) -> list[str]:
        return sorted((set(extras.music_files(self.ctl.project)) - self.removed) | set(self.added), key=str.lower)

    def _fill(self) -> None:
        self.list.clear()
        for rel in self.tracks():
            it = QListWidgetItem(rel.split("/", 1)[1])
            it.setData(Qt.UserRole, rel)
            size = len(self.added[rel]) if rel in self.added else self.ctl.project.file_size(rel)
            it.setToolTip(f"{rel}\n{size / 1048576:.1f} MiB")
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        self._update()

    def _update(self) -> None:
        some = bool(self.list.selectedItems())
        self.b_play.setText("Stop" if self.player.track else "Play")
        self.b_play.setEnabled(self.player.available and (some or bool(self.player.track)))
        self.b_remove.setEnabled(some)

    def _toggle(self) -> None:
        if self.player.track:
            self.player.stop()
        else:
            self._play()

    def _play(self) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        rel = it.data(Qt.UserRole)
        self.status.hide()
        self.player.play(rel, str(self.sources[rel]) if rel in self.added else local_file(self.ctl.project, rel))

    def _failed(self, text: str) -> None:
        self.status.setText(f"This computer cannot play the track ({text}).")
        self.status.show()

    def _add(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Add music", "", "Music (" + " ".join(
            f"*.{e}" for e in MUSIC_FORMATS) + ")")
        self.add_files(names)

    def add_files(self, names: list[str]) -> None:
        for name in names:
            src = Path(name)
            if src.suffix.lower().lstrip(".") not in MUSIC_FORMATS:
                continue
            rel = extras.free_name(self.ctl.project, f"music/{src.name.lstrip('.')}", self.added)
            self.added[rel] = src.read_bytes()
            self.sources[rel] = src
        self._fill()

    def _remove(self) -> None:
        self.player.stop()
        for it in self.list.selectedItems():
            rel = it.data(Qt.UserRole)
            if self.added.pop(rel, None) is None:
                self.removed.add(rel)
        self._fill()

    def accept(self) -> None:
        self.player.stop()
        files: dict[str, bytes | None] = {**{r: None for r in self.removed}, **self.added}
        if not files or self.ctl.apply_files(files, "Edit background music"):
            super().accept()

    def done(self, result: int) -> None:
        self.player.stop()
        super().done(result)


class OverlayPackDialog(QDialog):
    """Battery, brightness and volume pictures shown over games, one per step."""

    THUMB = 88

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("In-game overlays")
        self.resize(590, 460)
        self.changed_files: dict[str, bytes | None] = {}
        lay = QVBoxLayout(self)
        self.kinds = Segments(extras.PACK_KINDS)
        self.kinds.changed.connect(lambda _k: self._fill())
        lay.addWidget(self.kinds)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(self.THUMB, self.THUMB))
        self.list.setGridSize(QSize(self.THUMB + 14, self.THUMB + 30))
        self.list.setMovement(QListWidget.Static)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.list, 1)
        lay.addWidget(_buttons(self))
        self._fill()

    def _data(self, rel: str, existing: str | None) -> bytes | None:
        if rel in self.changed_files:
            return self.changed_files[rel]
        return self.ctl.project.read_bytes(existing) if existing else None

    def _fill(self) -> None:
        self.list.clear()
        for label, rel, existing in extras.pack_slots(self.ctl.project, self.kinds.value):
            rel = existing or rel
            data = self._data(rel, existing)
            it = QListWidgetItem(QIcon(self._thumb(data)), label)
            it.setData(Qt.UserRole, rel)
            it.setData(Qt.UserRole + 1, data is not None)
            it.setToolTip(f"{rel}\nDouble-click to {'edit or replace' if data else 'add'}" + (
                "\nShown when a step has no picture" if label == "Default" else ""))
            self.list.addItem(it)

    def _thumb(self, data: bytes | None) -> QPixmap:
        pm = QPixmap(self.THUMB, self.THUMB)
        pm.fill(Qt.transparent)
        img = decode_image(data, "x.png") if data else None
        p = QPainter(pm)
        if img is None or img.isNull():
            pen = p.pen()
            pen.setStyle(Qt.DashLine)
            pen.setColor(self.palette().mid().color())
            p.setPen(pen)
            p.drawRoundedRect(8, 8, self.THUMB - 16, self.THUMB - 16, 6, 6)
            p.drawText(pm.rect(), Qt.AlignCenter, "+")
        else:
            p.fillRect(pm.rect(), QColor(70, 74, 82))          # overlays are often white on transparent
            s = img.scaled(pm.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawImage((self.THUMB - s.width()) // 2, (self.THUMB - s.height()) // 2, s)
        p.end()
        return pm

    def _choose(self, it) -> None:
        data = _pick_png(self, f"{extras.PACK_KINDS[self.kinds.value]} {it.text()}")
        if data:
            self.set_picture(it.data(Qt.UserRole), data)

    def _open(self, it) -> None:
        """Image Tools for a step that has a picture, the file chooser for an empty one."""
        from .image_tools import ImageToolsDialog       # imports Segments from this module
        rel = it.data(Qt.UserRole)
        data = self._data(rel, self.ctl.project.find_nocase(rel))
        if data is None:
            self._choose(it)
            return
        dlg = ImageToolsDialog(rel, data, self)
        if dlg.exec() and dlg.changed():
            self.set_picture(rel, dlg.changes()[rel])

    def set_picture(self, rel: str, data: bytes | None) -> None:
        self.changed_files[rel] = data
        self._fill()

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if it is None:
            return
        rel, has = it.data(Qt.UserRole), it.data(Qt.UserRole + 1)
        m = QMenu(self)
        m.addAction("Replace…" if has else "Add…", lambda: self._choose(it))
        if has:
            m.addAction("Image Tools…", lambda: self._open(it))
            m.addAction("Remove", lambda: self.set_picture(rel, None))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def accept(self) -> None:
        p = self.ctl.project
        files = {r: d for r, d in self.changed_files.items() if d is not None or p.exists(r)}
        if not files or self.ctl.apply_files(files, "Edit in-game overlays"):
            super().accept()
