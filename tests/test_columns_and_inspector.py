"""Freely resizable columns in every column view, and the Scheme Editor's row behaviour in the Properties Inspector."""
import pytest
from conftest import TEMPLATE
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QHeaderView, QTableView, QTreeView

from test_ui_scenarios import _no_modal_dialogs, _open, _render, _window  # noqa: F401 - shared fixture and helpers


@pytest.fixture
def win(qtbot, tmp_path):
    src = tmp_path / "Grid.muxthm"
    src.write_bytes(TEMPLATE.read_bytes())
    w = _window(qtbot)
    _open(qtbot, w, src)
    _render(qtbot, w)
    return w


def _header(view):
    return view.header() if isinstance(view, QTreeView) else view.horizontalHeader()


def _column_views(widget):
    views = widget.findChildren(QTreeView) + widget.findChildren(QTableView)
    return [v for v in views if v.model() is not None and _header(v).count() > 1]


def _assert_free(views):
    for v in views:
        h = _header(v)
        assert not h.isHidden(), v
        assert all(h.sectionResizeMode(c) == QHeaderView.Interactive for c in range(h.count())), v
        h.resizeSection(0, 77)
        assert h.sectionSize(0) == 77, v


def _dialogs(w):
    from mustard_studio.ui.dialogs.resolutions import (CreateRequest, CreationSummaryDialog, ManageResolutionsDialog,
                                                       build_plan)
    from mustard_studio.ui.dialogs.tools import FontManagerDialog, ResourceInspectorDialog
    result = build_plan(w.ctl.project, CreateRequest("720x720", "640x480", True))
    return [FontManagerDialog(w.ctl, w), ResourceInspectorDialog(w.ctl, w), ManageResolutionsDialog(w),
            CreationSummaryDialog(result, w)]


def test_every_column_in_the_main_window_is_resizable(win):
    views = _column_views(win)
    assert win.features.tree in views and win.inspector.props in views and win.scheme.panel in views
    _assert_free(views)


def test_every_column_in_the_dialogs_is_resizable(win):
    for dlg in _dialogs(win):
        views = _column_views(dlg)
        assert views, dlg
        _assert_free(views)


def test_refreshing_a_table_keeps_the_users_widths(win):
    from mustard_studio.ui.dialogs.resolutions import ManageResolutionsDialog
    dlg = ManageResolutionsDialog(win)
    h = dlg.table.horizontalHeader()
    before = h.sectionSize(1)
    h.resizeSection(1, before + 60)
    dlg.refresh()
    assert h.sectionSize(1) == before + 60


@pytest.mark.parametrize("workspace", ["advanced", "simple"])
def test_inspector_rows_get_an_editor_on_hover_and_click(qtbot, win, workspace):
    win.set_workspace(workspace)
    win.ctl.select(next(e for e in win.ctl.elements if e.id == "grid"))
    p = win.inspector.props
    qtbot.waitUntil(lambda: p.isVisible() and bool(p._rows))
    p.verticalScrollBar().setValue(0)
    qtbot.wait(300)                                                      # the dock settles its height
    first, second = list(p._rows)[:2]
    assert p._hover is None and p._active is None
    assert p._rows[first].text(1)                                        # plain text at rest

    def at(ident, col=0):
        return QPoint(p.header().sectionViewportPosition(col) + 12, p.visualItemRect(p._rows[ident]).center().y())
    QTest.mouseMove(p.viewport(), at(first))
    qtbot.waitUntil(lambda: p._hover is not None and p._hover.ident == first, timeout=1000)
    assert p._hover.isVisible() and p._hover.btn.isVisible()
    ed = p.open_editor(second)
    assert ed is not None and p._active.ident == second
    raw = win.ctl.resolver.effective(win.ctl.module)[second].raw
    p._save_edit(p._active, "7" if raw != "7" else "8")
    assert win.ctl.resolver.effective(win.ctl.module)[second].raw != raw
    p.cancel_edit()                                                      # Esc takes the whole edit back
    assert win.ctl.resolver.effective(win.ctl.module)[second].raw == raw and p._active is None


def test_rebuilding_the_list_keeps_the_scroll_position(qtbot, win):
    win.scheme.reveal(("grid", "LOCATION_X"))
    p = win.scheme.panel
    bar = p.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum() // 2)
    pos = bar.value()
    p.rebuild()
    qtbot.wait(50)
    assert bar.value() == pos


def test_dragging_a_divider_sets_the_width_for_good(qtbot, win):
    win.d_inspector.raise_()
    win.ctl.select(next(e for e in win.ctl.elements if e.id == "grid"))
    p = win.inspector.props
    qtbot.waitUntil(p.isVisible)
    qtbot.wait(300)
    h, width = p.header(), p.columnWidth(1)
    x = h.sectionViewportPosition(2) - 1
    y = h.height() // 2
    QTest.mouseMove(h.viewport(), QPoint(x, y))
    QTest.mousePress(h.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
    QTest.mouseMove(h.viewport(), QPoint(x + 25, y))
    QTest.mouseRelease(h.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x + 25, y))
    assert p.columnWidth(1) == width + 25
    assert p._user_cols                                                  # resizing the panel leaves it alone
