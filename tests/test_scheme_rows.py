"""Scheme Editor rows: plain text at rest, an editor only for the row under the mouse and the row being edited."""
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from mustard_studio.core.project import ThemeProject
from mustard_studio.ui.controller import ProjectController
from mustard_studio.ui.scheme_editor import SchemeEditor

X = ("grid", "LOCATION_X")
Y = ("grid", "LOCATION_Y")
ALPHA = ("grid", "BACKGROUND_ALPHA")
COLOUR = ("grid", "BACKGROUND")
ALIGN = ("grid", "CELL_ROW_ALIGN")
DEFAULT_PAD = ("grid", "COLUMN_PADDING")


@pytest.fixture
def sch(qtbot, grid_dir):
    ctl = ProjectController()
    ctl.set_project(ThemeProject.open(grid_dir))
    w = SchemeEditor(ctl)
    qtbot.addWidget(w)
    w.resize(560, 720)
    w.show()
    qtbot.waitExposed(w)
    w.activateWindow()
    w.reveal(X)
    qtbot.wait(20)
    yield w
    ctl.undo.blockSignals(True)                                          # no signals while Qt tears down


def raw(sch, ident):
    return sch.ctl.resolver.effective(sch.ctl.module)[ident].raw


def texts(sch, ident):
    item = sch.panel._rows[ident]
    return item.text(1), item.text(2)


def centre(sch, ident, column=0):
    p = sch.panel
    rect = p.visualItemRect(p._rows[ident])
    return QPoint(p.header().sectionViewportPosition(column) + 20, rect.center().y())


def hover(qtbot, sch, ident, column=0):
    QTest.mouseMove(sch.panel.viewport(), centre(sch, ident, column))
    qtbot.waitUntil(lambda: sch.panel._hover is not None and sch.panel._hover.ident == ident, timeout=1000)
    return sch.panel._hover


def test_rows_are_plain_text_at_rest(sch):
    p = sch.panel
    assert p._active is None and p._hover is None
    assert texts(sch, X) == (raw(sch, X), "muxlaunch.ini")
    assert texts(sch, ALIGN)[0] == "Centre"                              # the label, not "1 - Centre"
    assert not p._rows[COLOUR].icon(1).isNull()                       # colour square beside the code
    assert texts(sch, DEFAULT_PAD)[1] == ""                              # defaults stay blank
    assert not [w for w in p.viewport().findChildren(QWidget)]           # no editor per row


def test_hover_shows_one_editor_with_its_menu_button(qtbot, sch):
    ed = hover(qtbot, sch, X)
    assert ed.isVisible() and ed.btn.isVisible() and ed.src.full_text() == "muxlaunch.ini"
    assert texts(sch, X) == ("", "")                                     # nothing drawn under the editor
    assert not ed.active and sch.panel._active is None
    hover(qtbot, sch, Y)
    assert texts(sch, X)[0] == raw(sch, X)
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert len([w for w in sch.panel.viewport().children() if isinstance(w, QWidget)]) == 1
    QApplication.sendEvent(sch.panel.viewport(), QEvent(QEvent.Leave))
    qtbot.waitUntil(lambda: sch.panel._hover is None, timeout=1000)
    assert sch.ctl.undo.count() == 0                                     # looking never edits


def test_hover_editor_works_with_the_first_click(qtbot, sch):
    ed = hover(qtbot, sch, ALPHA)
    s = ed.editor.slider
    QTest.mousePress(s, Qt.LeftButton, Qt.NoModifier, QPoint(s.width() - 2, s.height() // 2))
    QTest.mouseRelease(s, Qt.LeftButton, Qt.NoModifier, QPoint(s.width() - 2, s.height() // 2))
    assert sch.panel._active is ed and raw(sch, ALPHA) != "0"


def test_click_types_over_the_value_and_enter_saves(qtbot, sch):
    QTest.mouseClick(sch.panel.viewport(), Qt.LeftButton, Qt.NoModifier, centre(sch, X))
    spin = sch.panel._active.editor.spin
    assert spin.lineEdit().selectedText() == raw(sch, X)
    QTest.keyClicks(spin, "44")
    QTest.keyClick(spin, Qt.Key_Return)
    assert raw(sch, X) == "44" and sch.panel._active is None
    assert texts(sch, X)[0] == "44" and sch.ctl.undo.count() == 1


def test_escape_restores_the_value(qtbot, sch):
    before = raw(sch, X)
    spin = sch.panel.open_editor(X).spin
    QTest.keyClicks(spin, "99")                                          # typed, not saved
    QTest.keyClick(spin, Qt.Key_Escape)
    assert raw(sch, X) == before and sch.panel._active is None and sch.ctl.undo.index() == 0
    sch.panel.open_editor(X).spin.setValue(50)                           # an earlier edit of the same key
    sch.panel.finish_edit()
    spin = sch.panel.open_editor(X).spin
    spin.setValue(60)
    spin.setValue(61)
    assert sch.ctl.undo.count() == 2                                     # one undo step per edit
    QTest.keyClick(spin, Qt.Key_Escape)
    assert raw(sch, X) == "50" and texts(sch, X)[0] == "50"              # only this edit is undone


def test_moving_to_another_row_saves(qtbot, sch):
    spin = sch.panel.open_editor(X).spin
    QTest.keyClicks(spin, "33")
    QTest.mouseClick(sch.panel.viewport(), Qt.LeftButton, Qt.NoModifier, centre(sch, Y))
    assert raw(sch, X) == "33" and sch.panel._active.ident == Y


def test_leaving_a_default_untouched_does_not_write_it(qtbot, sch):
    r = sch.ctl.resolver
    alpha = next(i for i in sch.panel._rows if r.schema.get(*i).is_alpha
                 and r.effective(sch.ctl.module)[i].is_default)
    sch.panel.open_editor(alpha)
    sch.search.setFocus()
    qtbot.waitUntil(lambda: sch.panel._active is None, timeout=1000)
    assert sch.ctl.undo.count() == 0


def test_list_opens_on_the_first_click(qtbot, sch):
    QTest.mouseClick(sch.panel.viewport(), Qt.LeftButton, Qt.NoModifier, centre(sch, ALIGN))
    combo = sch.panel._active.editor.combo
    qtbot.waitUntil(lambda: combo.view().isVisible(), timeout=1000)
    qtbot.wait(20)
    assert sch.panel._active is not None                                 # its own list does not end the edit
    combo.hidePopup()


def test_invalid_colour_stays_open(sch):
    line = sch.panel.open_editor(COLOUR).line
    before = raw(sch, COLOUR)
    line.setText("nope")
    QTest.keyClick(line, Qt.Key_Return)
    assert sch.panel._active is not None and raw(sch, COLOUR) == before
    line.setText("ff8000")
    QTest.keyClick(line, Qt.Key_Return)
    assert raw(sch, COLOUR) == "FF8000" and sch.panel._active is None


def test_keyboard_only(sch):
    p = sch.panel
    p.setFocus()
    p.setCurrentItem(p._rows[X])
    QTest.keyClick(p, Qt.Key_Down)
    assert p.currentItem() is p._rows[Y] and p._active is None        # arrows only move
    QTest.keyClick(p, Qt.Key_Return)
    assert p._active.ident == Y


def test_editor_follows_scrolling_and_columns(qtbot, sch):
    p = sch.panel
    p.verticalScrollBar().setValue(0)
    p.open_editor(X)
    p.verticalScrollBar().setValue(3)
    row = p.visualItemRect(p._rows[X])
    assert p._active.y() == row.y()
    p.setColumnWidth(1, 140)
    assert p._active.x() == p.header().sectionViewportPosition(1)
    sch.sections.setCurrentRow(0)                                        # another category closes it
    assert p._active is None and p._hover is None


@pytest.mark.parametrize("ident", [X, ALPHA, COLOUR, ALIGN])
def test_the_file_name_stays_readable_while_editing(qtbot, sch, ident):
    p = sch.panel
    ed = hover(qtbot, sch, ident)
    edge = p.header().sectionViewportPosition(2)
    fields = [w for w in ed.editor.findChildren(QWidget) if w.isVisible() and w.parent() is ed.editor]
    assert fields and all(w.mapTo(p.viewport(), w.rect().topRight()).x() < edge for w in fields)
    name = ed.src.full_text()
    if name:
        assert ed.src.isVisible() and ed.src.width() >= ed.src.fontMetrics().horizontalAdvance(name)


def test_tooltip_only_on_names_and_after_a_rest(qtbot, sch, monkeypatch):
    shown = []
    monkeypatch.setattr(QToolTip, "showText", staticmethod(lambda *a: shown.append(a[1])))
    p = sch.panel
    p._tip_timer.setInterval(120)
    for column in (1, 2):
        QTest.mouseMove(p.viewport(), centre(sch, X, column))
        qtbot.wait(200)
    ed = p._hover
    assert not shown and not any(w.toolTip() for w in (ed, *ed.findChildren(QWidget)))
    assert not p._rows[X].toolTip(1) and not p._rows[X].toolTip(2)
    QTest.mouseMove(p.viewport(), centre(sch, X))
    qtbot.wait(40)
    assert not shown                                                     # not while the mouse is passing
    qtbot.waitUntil(lambda: bool(shown), timeout=1000)
    assert "grid.LOCATION_X" in shown[0]


def test_columns_resize_freely_and_are_remembered(qtbot, sch, monkeypatch):
    p, hdr = sch.panel, sch.panel.header()
    assert sum(hdr.sectionSize(c) for c in range(3)) == p.viewport().width()    # fits the panel by default
    sch.resize(700, 720)
    assert sum(hdr.sectionSize(c) for c in range(3)) == p.viewport().width()
    monkeypatch.setattr(hdr, "underMouse", lambda: True)
    monkeypatch.setattr(QApplication, "mouseButtons", staticmethod(lambda: Qt.LeftButton))
    for column, width in ((0, 230), (1, 90)):
        hdr.resizeSection(column, width)
    monkeypatch.undo()
    sch.resize(560, 720)
    assert (hdr.sectionSize(0), hdr.sectionSize(1)) == (230, 90)         # the user's widths stay
    qtbot.wait(500)                                                      # saved a moment after the drag
    again = SchemeEditor(sch.ctl)
    qtbot.addWidget(again)
    again.show()
    assert (again.panel.header().sectionSize(0), again.panel.header().sectionSize(1)) == (230, 90)
    fit, reset = p._free_columns
    fit()
    assert hdr.sectionSize(1) >= 100                                     # room for the editors
    reset()
    assert sum(hdr.sectionSize(c) for c in range(3)) == p.viewport().width()
