"""Compare the preview with a real device screenshot (overlay, difference, side-by-side)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QSlider, QVBoxLayout


def diff_score(a: QImage, b: QImage) -> float:
    """Mean absolute per-channel difference (0 identical .. 1 opposite) on a 160px-wide sample."""
    w = 160
    a = a.scaled(w, int(w * a.height() / a.width()), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    b = b.scaled(a.width(), a.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    total = 0
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = QColor(a.pixel(x, y)), QColor(b.pixel(x, y))
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
    return total / (a.width() * a.height() * 3 * 255)


class CompareDialog(QDialog):
    def __init__(self, preview: QImage, reference: QImage, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare preview with device screenshot")
        self.preview = preview.convertToFormat(QImage.Format_ARGB32)
        self.ref = reference.convertToFormat(QImage.Format_ARGB32).scaled(
            self.preview.width(), self.preview.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Overlay (slider = opacity)", "Difference", "Side by side"])
        self.mode.currentIndexChanged.connect(self._update)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(50)
        self.slider.valueChanged.connect(self._update)
        row.addWidget(self.mode)
        row.addWidget(self.slider, 1)
        lay.addLayout(row)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.view, 1)
        score = diff_score(self.preview, self.ref)
        lay.addWidget(QLabel(f"Mean colour difference: {score * 100:.1f}% (lower is closer). Screenshots taken on "
                             "older MustardOS releases can differ for version reasons."))
        self._update()

    def _update(self) -> None:
        m = self.mode.currentIndex()
        w, h = self.preview.width(), self.preview.height()
        if m == 2:
            out = QImage(w * 2 + 8, h, QImage.Format_ARGB32)
            out.fill(QColor(30, 30, 30))
            p = QPainter(out)
            p.drawImage(0, 0, self.preview)
            p.drawImage(w + 8, 0, self.ref)
            p.end()
        else:
            out = QImage(self.preview)
            p = QPainter(out)
            if m == 1:
                p.setCompositionMode(QPainter.CompositionMode_Difference)
                p.drawImage(0, 0, self.ref)
            else:
                p.setOpacity(self.slider.value() / 100)
                p.drawImage(0, 0, self.ref)
            p.end()
        pm = QPixmap.fromImage(out)
        if pm.width() > 1100:
            pm = pm.scaledToWidth(1100, Qt.SmoothTransformation)
        self.view.setPixmap(pm)


# ---------------------------------------------------------------- resolutions
def render_screen(ctl, resolution: str, cache=None) -> QImage:
    """Render the current screen as MustardOS would show it on a `resolution` display.

    The theme is rendered at its folder's native size, then placed on a black
    screen using the same scaling rules as the device (Display → Theme scaling).
    Zoom of the editor canvas plays no part here.
    """
    from PySide6.QtCore import QRectF
    from ...core.resolver import BUNDLED_THEME, ThemeResolver
    from ...core.resolutions import parse_res
    from ...preview.renderer import Renderer
    w, h = parse_res(resolution)
    r = ThemeResolver(ctl.project, w, h, None, ctl.alternative,
                      bundled_theme=BUNDLED_THEME if ctl.use_bundled else None,
                      theme_scaling=ctl.device_settings.theme_scaling)
    theme = QImage(r.width, r.height, QImage.Format_ARGB32_Premultiplied)
    theme.fill(Qt.black)
    p = QPainter(theme)
    opts = ctl.render_options
    hidden, opts.hidden = opts.hidden, set()
    try:
        Renderer(cache).render(p, r, ctl.nav, opts)
    finally:
        opts.hidden = hidden
        p.end()
    screen = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    screen.fill(Qt.black)
    p = QPainter(screen)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    tw, th = r.width * r.choice.scale_x, r.height * r.choice.scale_y
    p.drawImage(QRectF((w - tw) / 2, (h - th) / 2, tw, th), theme)
    p.end()
    return screen


class ResolutionCompareDialog(QDialog):
    """Two resolutions side by side, driven by one shared navigation state."""

    def __init__(self, ctl, parent=None):
        from PySide6.QtWidgets import QPushButton
        from ...core.resolutions import detect_resolutions
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Compare resolutions")
        self.resize(1200, 640)
        lay = QVBoxLayout(self)
        infos = detect_resolutions(ctl.project)
        row = QHBoxLayout()
        self.left = QComboBox()
        self.right = QComboBox()
        for cb in (self.left, self.right):
            for inf in infos:
                cb.addItem(inf.label, inf.name)
        folders = [i.name for i in infos if i.status in ("explicit", "created")]
        li = self.left.findData(folders[0] if folders else ctl.resolution)
        self.left.setCurrentIndex(max(0, li))
        other = next((f for f in folders if f != self.left.currentData()), ctl.resolution)
        self.right.setCurrentIndex(max(0, self.right.findData(other)))
        row.addWidget(QLabel("Left"))
        row.addWidget(self.left, 1)
        row.addSpacing(20)
        row.addWidget(QLabel("Right"))
        row.addWidget(self.right, 1)
        lay.addLayout(row)
        views = QHBoxLayout()
        self.lview, self.rview = QLabel(), QLabel()
        for v in (self.lview, self.rview):
            v.setAlignment(Qt.AlignCenter)
            v.setMinimumSize(300, 240)
            views.addWidget(v, 1)
        lay.addLayout(views, 1)
        nav = QHBoxLayout()
        for text, fn in (("◀", lambda: ctl.move_focus(-1, 0)), ("▲", lambda: ctl.move_focus(0, -1)),
                         ("▼", lambda: ctl.move_focus(0, 1)), ("▶", lambda: ctl.move_focus(1, 0)),
                         ("A  open", ctl.nav.activate), ("B  back", ctl.nav.back)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, f=fn: (f(), ctl.previewChanged.emit(), self._update()))
            nav.addWidget(b)
        nav.addStretch(1)
        self.note = QLabel()
        nav.addWidget(self.note)
        lay.addLayout(nav)
        lay.addWidget(QLabel("Both sides share the same screen and selection. Each side is the whole device screen "
                             "at its resolution, including MustardOS scaling and letterboxing; images are not "
                             "modified."))
        for cb in (self.left, self.right):         # connected last: filling the lists must not draw yet
            cb.currentIndexChanged.connect(self._update)
        self._update()

    def _update(self) -> None:
        if not self.ctl.project:
            return
        for cb, view in ((self.left, self.lview), (self.right, self.rview)):
            res = cb.currentData()
            if not res:
                continue
            img = render_screen(self.ctl, res)
            avail = view.size()
            pm = QPixmap.fromImage(img).scaled(max(50, avail.width()), max(50, avail.height()), Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation)
            view.setPixmap(pm)
            view.setToolTip(f"{img.width()}×{img.height()}")
        self.note.setText(f"Screen: {self.ctl.nav.screen.module}")

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._update()
