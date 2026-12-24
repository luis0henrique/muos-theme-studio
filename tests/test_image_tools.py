"""Image Tools: operations, history, replacement, and opening it by double-click."""
import io

import pytest
from PIL import Image
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from mustard_studio.core.assets import edit_image, encode_image, resize_canvas
from mustard_studio.ui.dialogs import image_tools
from mustard_studio.ui.dialogs.image_tools import ImageToolsDialog

from conftest import make_theme

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect width="40" height="20" fill="red"/></svg>'


def png(w=56, h=30, colour=(255, 255, 255, 128)) -> bytes:
    b = io.BytesIO()
    Image.new("RGBA", (w, h), colour).save(b, "PNG")
    return b.getvalue()


def opened(data: bytes):
    return Image.open(io.BytesIO(data))


@pytest.fixture
def dlg(qtbot):
    d = ImageToolsDialog("glyph/header/capacity_100.png", png())
    qtbot.addWidget(d)
    d.show()
    return d


def result(d):
    (data,) = [v for v in d.changes().values() if v is not None]
    return opened(data)


def test_opens_at_actual_size_and_changes_nothing(dlg):
    assert dlg.view.zoom == 1.0 and dlg.zoom_label.text() == "100%"
    assert not dlg.changed() and dlg.changes() == {}
    assert not dlg.btn_undo.isEnabled() and not dlg.btn_revert.isEnabled()


def test_zoom_wheel_keys_and_fit(dlg, qtbot):
    dlg.view.step_zoom(1, QPointF(10, 10))
    assert dlg.zoom_label.text() == "150%"
    QTest.keyClick(dlg, Qt.Key_Minus, Qt.ControlModifier)
    assert dlg.zoom_label.text() == "100%"
    QTest.keyClick(dlg, Qt.Key_0, Qt.ControlModifier)
    assert dlg.zoom_label.text().startswith("Fit (")
    dlg._add_step("scale", width=560, height=300)
    assert dlg.zoom_label.text().startswith("Fit (")        # still fitted after an edit
    QTest.keyClick(dlg, Qt.Key_1, Qt.ControlModifier)
    assert dlg.zoom_label.text() == "100%"


def test_ratio_lock(dlg):
    dlg.w.setValue(112)
    assert dlg.h.value() == 60
    dlg.lock.setChecked(False)
    dlg.h.setValue(10)
    assert dlg.w.value() == 112
    dlg.apply_size()
    assert result(dlg).size == (112, 10)
    assert dlg.w.value() == 112 and dlg.h.value() == 10 and not dlg.btn_apply.isEnabled()


def test_canvas_keeps_pixels(dlg):
    dlg.mode.buttons["canvas"].click()
    assert not dlg.lock.isChecked()                          # padding is usually not proportional
    dlg.w.setValue(60)
    dlg.h.setValue(40)
    dlg.anchors["top-left"].setChecked(True)
    dlg.dx.setValue(2)
    dlg.apply_size()
    img = result(dlg)
    assert img.size == (60, 40)
    assert img.getpixel((1, 0))[3] == 0 and img.getpixel((2, 0)) == (255, 255, 255, 128)
    assert img.getpixel((57, 29)) == (255, 255, 255, 128) and img.getpixel((58, 0))[3] == 0


@pytest.mark.parametrize("anchor,corner", [("top-left", (0, 0)), ("center", (2, 2)), ("bottom-right", (4, 4)),
                                           ("right", (4, 2)), ("bottom", (2, 4))])
def test_canvas_anchor_pads_and_crops(anchor, corner):
    img = Image.new("RGBA", (2, 2), (9, 8, 7, 100))
    out = resize_canvas(img, (6, 6), anchor)
    assert out.getbbox() == (*corner, corner[0] + 2, corner[1] + 2)
    assert resize_canvas(out, (2, 2), anchor).tobytes() == img.tobytes()


def test_opacity_is_a_percentage_and_one_undo_step(dlg):
    dlg.opacity.setValue(80)
    dlg.opacity.setValue(50)
    assert dlg.opacity.text() == "50%" and result(dlg).getpixel((0, 0))[3] == 64
    dlg._add_step("flip_h")
    assert dlg.opacity.value() == 50 and result(dlg).getpixel((0, 0))[3] == 64
    dlg.undo()
    dlg.undo()
    assert dlg.opacity.value() == 100 and not dlg.changed()


def test_undo_redo_revert(dlg):
    dlg._add_step("rotate", angle=90)
    dlg._add_step("scale", width=60, height=112)
    QTest.keyClick(dlg.w, Qt.Key_Z, Qt.ControlModifier)      # also from a focused number field
    assert dlg.w.value() == 30
    dlg.redo()
    assert dlg.w.value() == 60
    dlg.btn_revert.click()
    assert dlg.w.value() == 56 and not dlg.changed() and dlg.changes() == {}
    dlg.undo()
    assert dlg.w.value() == 60 and dlg.changed()


def test_enter_applies_instead_of_closing(dlg):
    dlg.w.setFocus()
    dlg.w.setValue(28)
    QTest.keyClick(dlg.w, Qt.Key_Return)
    assert dlg.isVisible() and result(dlg).size == (28, 15)


def test_replace_formats(qtbot, tmp_path):
    (tmp_path / "a.png").write_bytes(png(10, 10))
    (tmp_path / "a.svg").write_bytes(SVG)
    (tmp_path / "bad.png").write_bytes(b"nope")
    d = ImageToolsDialog("glyph/header/x.png", png())
    qtbot.addWidget(d)
    assert d.replace_with(str(tmp_path / "a.png"))
    assert d.changes() == {"glyph/header/x.png": png(10, 10)}            # taken exactly as it is
    assert d.replace_with(str(tmp_path / "a.svg"))                       # glyphs may be SVG
    assert d.changes() == {"glyph/header/x.png": None, "glyph/header/x.svg": SVG}
    assert d.tools.isHidden()
    d.undo()
    assert not d.tools.isHidden()
    d = ImageToolsDialog("640x480/image/bootlogo.bmp", encode_image(Image.new("RGBA", (64, 48)), "bmp"))
    qtbot.addWidget(d)
    assert d.replace_with(str(tmp_path / "a.svg"))
    out = result(d)
    assert out.format == "BMP" and out.size == (64, 32) and out.getpixel((5, 5)) == (255, 0, 0)


def test_replace_refuses_bad_files_and_taken_names(qtbot, tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(image_tools.QMessageBox, "warning", lambda *a: said.append(a[-1]))
    (tmp_path / "bad.png").write_bytes(b"nope")
    (tmp_path / "a.png").write_bytes(png())
    d = ImageToolsDialog("glyph/header/x.svg", SVG, taken=lambda f: f == "glyph/header/x.png")
    qtbot.addWidget(d)
    assert not d.replace_with(str(tmp_path / "bad.png"))
    assert not d.replace_with(str(tmp_path / "a.png"))
    assert len(said) == 2 and "already has glyph/header/x.png" in said[1] and not d.changed()


@pytest.mark.parametrize("ext,fmt", [("png", "PNG"), ("webp", "WEBP"), ("gif", "GIF"), ("bmp", "BMP"), ("jpg", "JPEG")])
def test_saved_format_matches_the_name(ext, fmt):
    img = edit_image(Image.new("RGBA", (8, 8), (200, 200, 200, 255)), "opacity", percent=50)
    out = opened(encode_image(img, ext))
    assert out.format == fmt
    if ext in ("bmp", "jpg"):
        assert abs(out.getpixel((4, 4))[0] - 100) <= 2                   # faded to black, as shown


# ------------------------------------------------------------------ double-click
@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    from mustard_studio.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self: True)       # no question on closing
    make_theme(tmp_path / "t", {"scheme/default.ini": "[grid]\n", "glyph/header/capacity_100.png": png(),
                                "music/a.ogg": b"x", "overlay/battery/battery_0.png": png()})
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    w.open_path(str(tmp_path / "t"))
    qtbot.waitUntil(lambda: w.ctl.project is not None and bool(w.ctl.elements), timeout=30000)
    return w


@pytest.fixture
def edits(monkeypatch):
    """Every Image Tools window edits its image and accepts; the names it was opened with are recorded."""
    seen = []

    def run(self):
        seen.append((self.rel, self.source))
        if self._pixels() is not None:
            self._add_step("flip_h")
        else:                                                # the bundled glyphs are SVG
            self._add_step("replace", picture=image_tools.Picture(SVG, "svg"))
        return 1
    monkeypatch.setattr(ImageToolsDialog, "exec", run)
    return seen


def test_glyph_browser_double_click(win, edits):
    from mustard_studio.ui.dialogs.tools import GlyphBrowserDialog
    g = GlyphBrowserDialog(win.ctl, win)
    g.folder.setCurrentText("header")
    items = {g.list.item(i).data(Qt.UserRole)[1]: g.list.item(i) for i in range(g.list.count())}
    bundled = next(n for n, it in items.items() if (it.data(Qt.UserRole)[2] or "").startswith("<bundled>"))
    g._open(items["capacity_100"])
    assert edits == [("glyph/header/capacity_100.png", "")]
    it = next(g.list.item(i) for i in range(g.list.count()) if g.list.item(i).data(Qt.UserRole)[1] == bundled)
    g._open(it)
    rel, source = edits[-1]
    assert source.startswith("<bundled>") and win.ctl.project.exists(rel)       # saved as a theme file
    win.ctl.undo.undo()
    assert not win.ctl.project.exists(rel)
    g.close()


def test_canvas_double_click_opens_image_tools(win, edits, qtbot):
    c = win.canvas
    el = next(e for e in win.ctl.elements if e.asset_role == "glyph" and e.asset_ref)
    c.requestContext.emit(el, "edit")
    assert len(edits) == 1 and edits[0][0].startswith("glyph/")


def test_other_files_do_not_open_it(win, edits):
    win.image_tools("music/a.ogg")
    assert edits == []


def test_overlay_double_click(win, edits):
    from mustard_studio.ui.dialogs.extras import OverlayPackDialog
    d = OverlayPackDialog(win.ctl, win)
    it = next(d.list.item(i) for i in range(d.list.count())
              if d.list.item(i).data(Qt.UserRole) == "overlay/battery/battery_0.png")
    d._open(it)
    assert edits and "overlay/battery/battery_0.png" in d.changed_files
    d.close()
