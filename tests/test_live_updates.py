"""Dragging on the canvas must stay light, and the Asset Library must not reload on unrelated edits."""
import io
import json

import pytest
from conftest import make_theme
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

GRID_INI = "[grid]\nCOLUMN_COUNT = 4\nROW_COUNT = 2\nLOCATION_X = 10\nLOCATION_Y = 50\nCELL_WIDTH = 100\nCELL_HEIGHT = 90\n"
LAYOUT = json.dumps({"mode": "items", "items": {"explore": {"x": 20, "y": 20, "w": 100, "h": 90}}}, indent=2)


def png(colour):
    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), colour).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    from mustard_studio.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_confirm_discard", lambda self: True)
    root = make_theme(tmp_path / "t", {
        "720x720/scheme/muxlaunch.ini": GRID_INI, "720x720/layout/muxlaunch.json": LAYOUT,
        "720x720/image/wall/default.png": png("red"), "720x720/image/wall/muxlaunch.png": png("blue")})
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1200, 800)
    w.show()
    w.open_path(str(root))
    qtbot.waitUntil(lambda: w.ctl.project is not None and any(e.id == "grid.cell.explore" for e in w.ctl.elements))
    qtbot.wait(400)
    return w


def cell(w):
    return next(e for e in w.ctl.elements if e.id == "grid.cell.explore")


def mouse(w, kind, pos, button, buttons):
    QApplication.sendEvent(w.canvas, QMouseEvent(kind, pos, w.canvas.mapToGlobal(pos), button, buttons,
                                                 Qt.NoModifier))


def test_drag_updates_the_canvas_live_and_the_panels_once(win, qtbot):
    w = win
    w.canvas.snap_enabled = False
    content, preview = [], []
    w.ctl.contentChanged.connect(content.append)
    w.ctl.previewChanged.connect(lambda: preview.append(1))
    before = w.ctl.project.read_bytes("720x720/layout/muxlaunch.json")
    rect = cell(w).rect
    start = w.canvas.rect_to_widget(rect).center()
    mouse(w, QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton)
    seen = set()
    for i in range(1, 11):
        mouse(w, QEvent.MouseMove, start + QPointF(i * 8, i * 5), Qt.NoButton, Qt.LeftButton)
        qtbot.wait(30)
        seen.add(cell(w).rect.left())
        assert w.inspector.spins["X"].value() == round(cell(w).rect.left())
    assert len(seen) == 10                      # every step was drawn
    assert not content and not preview          # no other panel was disturbed
    end = start + QPointF(80, 50)
    undo = w.ctl.undo.count()
    mouse(w, QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton)
    qtbot.waitUntil(lambda: bool(preview))
    qtbot.wait(50)
    assert len(content) == len(preview) == 1
    assert w.ctl.undo.count() == undo + 1
    assert cell(w).rect.left() > rect.left()
    w.ctl.undo.undo()
    qtbot.waitUntil(lambda: cell(w).rect == rect)
    assert w.ctl.project.read_bytes("720x720/layout/muxlaunch.json") == before


def test_drag_of_a_scheme_value_is_drawn_live(win, qtbot):
    w = win
    w.ctl.begin_live()
    w.ctl.update_live([("720x720/scheme/muxlaunch.ini", "grid", "LOCATION_X", "60")])
    qtbot.waitUntil(lambda: next(e for e in w.ctl.elements if e.id == "grid").rect.left() == 60)
    w.ctl.cancel_live()
    qtbot.waitUntil(lambda: next(e for e in w.ctl.elements if e.id == "grid").rect.left() == 10)
    assert not w.ctl.live


def test_asset_library_keeps_its_items_on_unrelated_edits(win, qtbot):
    w = win
    lib = w.assets
    qtbot.waitUntil(lambda: not lib._pending)
    items = [lib.list.item(i) for i in range(lib.list.count())]
    names = [it.data(Qt.UserRole) for it in items]
    assert "720x720/image/wall/default.png" in names
    lib.list.setCurrentItem(items[0])
    rebuilt = []
    lib.list.model().modelReset.connect(lambda: rebuilt.append(1))
    lib.list.model().rowsRemoved.connect(lambda *_a: rebuilt.append(1))
    w.ctl.project.scheme_set("720x720/layout/muxlaunch.json", "layout/items/explore", "x", "44")
    w.ctl.project.set_text("720x720/theme.json", "{}\n")           # a new file the list does not show
    qtbot.wait(100)
    assert not rebuilt and not lib._pending
    assert lib.list.currentItem() is items[0]


def test_asset_library_refreshes_only_the_changed_thumbnail(win, qtbot):
    w = win
    lib = w.assets
    qtbot.waitUntil(lambda: not lib._pending)
    wall, other = "720x720/image/wall/default.png", "720x720/image/wall/muxlaunch.png"
    keep = lib._thumb_cache[other]

    def colour():
        it = next(lib.list.item(i) for i in range(lib.list.count()) if lib.list.item(i).data(Qt.UserRole) == wall)
        return it.icon().pixmap(32, 32).toImage().pixelColor(16, 16).name()
    assert colour() == "#ff0000"
    w.ctl.project.write_bytes(wall, png("lime"))
    qtbot.waitUntil(lambda: colour() == "#00ff00")
    assert lib._thumb_cache[other] is keep
    w.ctl.project.write_bytes("720x720/image/wall/new.png", png("white"))
    qtbot.waitUntil(lambda: any(lib.list.item(i).data(Qt.UserRole).endswith("new.png")
                                for i in range(lib.list.count())))
