"""The start screen: create or open a theme, and the recent projects. Shown in place of the workspace panels."""
from __future__ import annotations

import os
import re
import time

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import __version__
from . import ask, icons
from . import theme_colours as tc
from .icons import icon
from .tasks import TaskStatusWidget
from .widgets import ElidedLabel

# The start screen is mustard in every interface theme; Dark MuOS takes its colours from here.
BRAND = {"dark": {"brand": "#e0a53a", "brand_hover": "#ecb550", "brand_pressed": "#c98f28", "on_brand": "#1e1f22",
                  "tint": "#3a3226", "tint_text": "#e0a53a", "page": "#1e1f22", "card": "#26282c", "row": "#2b2d31",
                  "footer": "#26282c"},
         "light": {"brand": "#d99a26", "brand_hover": "#e4a838", "brand_pressed": "#c2871b", "on_brand": "#1f2328",
                   "tint": "#f6ead2", "tint_text": "#7d5607", "page": "#e3e6ea", "card": "#f5f6f8", "row": "#ffffff",
                   "footer": "#e3e6ea"}}
KINDS = {".muxthm": ("MUXTHM", "file"), ".zip": ("ZIP", "file-zip"), ".mtsproj": ("PROJECT", "file-description")}
CARD_MAX = QSize(1240, 780)
MINIMUM = QSize(900, 500)
LOGO = 92


def describe(path: str) -> tuple[str, str, str]:
    """(name, badge, icon) of a recent project. Goes by the path alone, so it also works for missing files."""
    last = re.split(r"[\\/]", path.rstrip("\\/"))[-1]
    stem, ext = os.path.splitext(last)
    if ext.lower() in KINDS:
        return (stem, *KINDS[ext.lower()])
    return last or path, "FOLDER", "folder"


def ago(then: float | None, now: float | None = None) -> str:
    """'2 hours ago'; empty when the time is not known (opened before times were recorded)."""
    if not then:
        return ""
    now = time.time() if now is None else now
    minutes = int(max(0, now - then) // 60)
    if minutes < 1:
        return "Just now"
    days = (time.localtime(now).tm_yday - time.localtime(then).tm_yday
            if time.localtime(now).tm_year == time.localtime(then).tm_year else int((now - then) // 86400))
    if days < 1 or minutes < 60:
        n, unit = (minutes, "minute") if minutes < 60 else (minutes // 60, "hour")
    elif days == 1:
        return "Yesterday"
    elif days < 7:
        n, unit = days, "day"
    elif days < 30:
        n, unit = days // 7, "week"
    elif days < 365:
        n, unit = days // 30, "month"
    else:
        n, unit = days // 365, "year"
    return f"{n} {unit}{'' if n == 1 else 's'} ago"


class _PathLabel(ElidedLabel):
    """Cut at the front: the end of a path says the most."""

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        r = self.contentsRect()
        p.drawText(r, int(Qt.AlignLeft | Qt.AlignVCenter),
                   self.fontMetrics().elidedText(self.full_text(), Qt.ElideLeft, r.width()))


class RecentRow(QFrame):
    """One recent project: icon, name and type, path. Hovering swaps the time for the two row buttons."""

    opened = Signal(str)
    revealed = Signal(str)
    removed = Signal(str)

    def __init__(self, path: str, when: float | None):
        super().__init__()
        self.path = path
        self.missing = not os.path.exists(path)
        self.name, kind, icon_name = describe(path)
        self.setObjectName("recent_row")
        self.setProperty("missing", self.missing)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(60)
        self.setToolTip(path + ("\nThis file or folder no longer exists." if self.missing else ""))
        self.setAccessibleName(f"{self.name}, {kind.lower()}" + (", missing" if self.missing else ""))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 10, 8)
        lay.setSpacing(12)
        square = QLabel()
        square.setObjectName("recent_icon")
        square.setFixedSize(38, 38)
        square.setAlignment(Qt.AlignCenter)
        square.setPixmap((icon(icon_name, "muted") if self.missing else brand_icon(icon_name)).pixmap(20, 20))
        lay.addWidget(square)
        text = QVBoxLayout()
        text.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = ElidedLabel(self.name)
        name.setObjectName("recent_name")
        name.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        top.addWidget(name)
        self.badges = [kind] + (["MISSING"] if self.missing else [])
        for label in self.badges:
            b = QLabel(label)
            b.setObjectName("pill")
            b.setProperty("kind", "missing" if label == "MISSING" else "type")
            top.addWidget(b)
        top.addStretch(1)
        text.addLayout(top)
        where = _PathLabel(path)
        where.setObjectName("recent_path")
        text.addWidget(where)
        lay.addLayout(text, 1)
        self.time = QLabel(ago(when))
        self.time.setObjectName("recent_time")
        lay.addWidget(self.time)
        self.buttons = QWidget()
        bl = QHBoxLayout(self.buttons)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(2)
        for ic, tip, signal in (("folder-search", "Show in File Explorer", self.revealed),
                                ("x", "Remove from this list", self.removed)):
            if signal is self.revealed and self.missing:
                continue
            b = QToolButton()
            b.setIcon(icon(ic))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(30, 30)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setCursor(Qt.ArrowCursor)
            b.setFocusPolicy(Qt.NoFocus)         # Tab goes from row to row; Delete and the menu key do the same
            b.clicked.connect(lambda _c=False, s=signal: s.emit(self.path))
            bl.addWidget(b)
        lay.addWidget(self.buttons)
        self._show_buttons()

    def _show_buttons(self) -> None:
        on = self.underMouse() or self.hasFocus()
        self.buttons.setVisible(on)
        self.time.setVisible(not on)

    def event(self, e) -> bool:
        done = super().event(e)
        if e.type() in (QEvent.Enter, QEvent.Leave, QEvent.FocusIn, QEvent.FocusOut):
            self._show_buttons()
        return done

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit(self.path)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        e.accept()                               # so that the release comes here too

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.opened.emit(self.path)
        elif e.key() == Qt.Key_Delete:
            self.removed.emit(self.path)
        elif e.key() == Qt.Key_Down:
            self.focusNextChild()
        elif e.key() == Qt.Key_Up:
            self.focusPreviousChild()
        else:
            super().keyPressEvent(e)


def brand_icon(name: str):
    colour = BRAND[tc.mode()]["tint_text"]
    return icons._icon(name, colour, colour)


class StartPage(QWidget):
    """``win`` provides the commands (new_project, open_archive, ...) and the preferences."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.rows: list[RecentRow] = []
        self.setObjectName("start_page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumSize(1, 1)                # see set_active
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        middle = QHBoxLayout()
        middle.setContentsMargins(32, 28, 32, 28)
        self.card = QFrame()
        self.card.setObjectName("start_card")
        self.card.setMaximumSize(CARD_MAX)
        middle.addWidget(self.card)
        outer.addLayout(middle, 1)
        lay = QHBoxLayout(self.card)
        lay.setContentsMargins(32, 28, 24, 24)
        lay.setSpacing(40)
        lay.addWidget(self._build_actions())
        lay.addWidget(self._build_recent(), 1)
        outer.addWidget(self._build_footer())
        self.retheme()

    # ----------------------------------------------------------------- build
    def _build_actions(self) -> QWidget:
        side = QWidget()
        side.setFixedWidth(300)
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        col.addStretch(2)
        self.logo = QLabel()
        self.logo.setAlignment(Qt.AlignCenter)
        col.addWidget(self.logo)
        title = QLabel("MustardOS Theme Studio")
        title.setObjectName("start_title")
        title.setAlignment(Qt.AlignCenter)
        col.addWidget(title)
        sub = QLabel("Visual theme editor for muOS handhelds")
        sub.setObjectName("start_sub")
        sub.setAlignment(Qt.AlignCenter)
        col.addWidget(sub)
        col.addSpacing(14)
        self._buttons = []
        for text, slot, ic, tip in (
                ("Create New Theme…", "new_project", "file-plus", "Start from the official MustardOS-Grid theme"),
                ("Open Theme… (.muxthm, .zip)", "open_archive", "folder-open", "Open a packed theme"),
                ("Open Theme Folder…", "open_folder", "folder", "Open a theme that is already extracted"),
                ("Open Project File… (.mtsproj)", "open_project_file", "file-description",
                 "Open a project made with this program")):
            b = QPushButton(f" {text}")          # the space sets the icon a little apart
            b.setObjectName("start_primary" if not self._buttons else "start_secondary")
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, s=slot: getattr(self.win, s)())
            self._buttons.append((b, ic))
            col.addWidget(b)
        col.addStretch(3)
        return side

    def _build_recent(self) -> QWidget:
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("Recent Projects")
        title.setObjectName("recent_title")
        head.addWidget(title)
        head.addStretch(1)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter recent projects…")
        self.filter.setClearButtonEnabled(True)
        self.filter.setFixedWidth(220)
        self.filter.setMinimumHeight(28)
        self._search = self.filter.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.filter.textChanged.connect(self._apply_filter)
        head.addWidget(self.filter)
        self.clear_button = QPushButton("Clear List")
        self.clear_button.setObjectName("start_quiet")
        self.clear_button.setMinimumHeight(28)
        self.clear_button.setToolTip("Empty this list. Your themes are not deleted.")
        self.clear_button.clicked.connect(self.clear_recent)
        head.addWidget(self.clear_button)
        col.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("recent_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.NoFocus)
        body = QWidget()
        body.setObjectName("recent_body")
        self._list = QVBoxLayout(body)
        self._list.setContentsMargins(0, 0, 8, 0)
        self._list.setSpacing(8)
        self.empty = QLabel()
        self.empty.setObjectName("recent_empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self._list.addWidget(self.empty, 1)
        self._list.addStretch()
        self.scroll.setWidget(body)
        col.addWidget(self.scroll, 1)
        return box

    def _build_footer(self) -> QWidget:
        foot = QWidget()
        foot.setObjectName("start_footer")
        foot.setAttribute(Qt.WA_StyledBackground, True)
        foot.setFixedHeight(34)
        row = QHBoxLayout(foot)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(8)
        version = QLabel(f"Version {__version__}")
        version.setObjectName("start_version")
        row.addWidget(version)
        self.docs = QPushButton("Documentation")
        self.docs.setObjectName("start_link")
        self.docs.setCursor(Qt.PointingHandCursor)
        self.docs.clicked.connect(lambda: self.win.show_docs())
        row.addWidget(self.docs)
        # The status bar is hidden here, so its messages and the progress of "Opening…" show in this footer.
        self.message = ElidedLabel("")
        self.message.setObjectName("start_version")
        self.message.setAlignment(Qt.AlignRight)
        row.addWidget(self.message, 1)
        self.task_status = TaskStatusWidget(self.win.tasks)
        row.addWidget(self.task_status)
        return foot

    # ------------------------------------------------------------ appearance
    def set_active(self, on: bool) -> None:
        """While hidden, this page must not set the minimum size of the central area: that would limit how far
        the side panels can be widened."""
        self.setMinimumSize(MINIMUM if on else QSize(1, 1))
        if on:
            self.filter.clear()
            self.refresh()
            self.setFocus()                      # no button starts out marked

    def retheme(self) -> None:
        """Colours and icons for the current interface theme."""
        self.setStyleSheet(_stylesheet({k: v[:7] for k, v in tc.table().items()} | BRAND[tc.mode()]))
        ratio = self.devicePixelRatioF()
        logo = QPixmap(icons._pixmap("theme-studio", BRAND[tc.mode()]["tint_text"], round(LOGO * ratio)))
        logo.setDevicePixelRatio(ratio)
        self.logo.setPixmap(logo)
        for b, ic in self._buttons:
            if b.objectName() == "start_primary":
                colour = BRAND[tc.mode()]["on_brand"]
                b.setIcon(icons._icon(ic, colour, colour))
            else:
                b.setIcon(icon(ic))
        self._search.setIcon(icon("search", "muted"))
        self.refresh()

    # ---------------------------------------------------------------- recent
    def refresh(self) -> None:
        for r in self.rows:
            self._list.removeWidget(r)
            r.hide()
            r.deleteLater()                      # it may be the sender of the signal being handled
        self.rows = []
        prefs = self.win.prefs
        for i, path in enumerate(prefs.recent()):
            r = RecentRow(path, prefs.recent_time(path))
            r.opened.connect(self._open)
            r.revealed.connect(self.win.show_in_folder)
            r.removed.connect(self._remove)
            r.setContextMenuPolicy(Qt.CustomContextMenu)
            r.customContextMenuRequested.connect(lambda pos, row=r: self.row_menu(row).popup(row.mapToGlobal(pos)))
            self._list.insertWidget(i, r)
            self.rows.append(r)
        self.filter.setVisible(bool(self.rows))
        self.clear_button.setVisible(bool(self.rows))
        self._apply_filter()

    def _apply_filter(self, *_a) -> None:
        words = self.filter.text().lower().split()
        shown = 0
        for r in self.rows:
            ok = all(w in r.path.lower() for w in words)
            r.setVisible(ok)
            shown += ok
        self.empty.setVisible(not shown)
        self.empty.setText("No recent project matches the filter." if self.rows else
                           "No recent projects yet.\nThemes you create or open will be listed here.")

    def row_menu(self, row: RecentRow) -> QMenu:
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.addAction("Open", lambda: self._open(row.path)).setEnabled(not row.missing)
        m.addAction("Show in File Explorer", lambda: self.win.show_in_folder(row.path)).setEnabled(not row.missing)
        m.addSeparator()
        m.addAction("Remove from List", lambda: self._remove(row.path))
        m.addAction("Remove Missing Items", self.remove_missing).setEnabled(any(r.missing for r in self.rows))
        m.addAction("Clear List…", self.clear_recent)
        return m

    def _open(self, path: str) -> None:
        if os.path.exists(path):
            self.win.open_path(path)
        elif ask.confirm(self, "Not found", f"This file or folder no longer exists:\n{path}\n\n"
                                            "Remove it from the recent projects?", "Remove from List"):
            self._remove(path)

    def _remove(self, path: str) -> None:
        self.win.prefs.remove_recent([path])
        self.refresh()

    def remove_missing(self) -> None:
        self.win.prefs.remove_recent([p for p in self.win.prefs.recent() if not os.path.exists(p)])
        self.refresh()

    def clear_recent(self) -> None:
        if ask.confirm(self, "Clear recent projects", "Remove every item from this list?\n"
                                                      "Your themes are not deleted.", "Clear List"):
            self.win.prefs.clear_recent()
            self.refresh()


def _stylesheet(c: dict[str, str]) -> str:
    return f"""
#start_page {{ background:{c['page']}; }}
#start_card {{ background:{c['card']}; border:1px solid {c['border']}; border-radius:12px; }}
#start_title {{ font-size:22px; font-weight:bold; }}
#start_sub, #recent_path, #recent_time, #start_version, #recent_empty {{ color:{c['text_dim']}; }}
#recent_title {{ font-size:18px; font-weight:bold; }}
#recent_name {{ font-size:14px; font-weight:bold; }}
#recent_scroll, #recent_body {{ background:transparent; }}
#start_primary, #start_secondary {{ border-radius:7px; padding:3px 12px; min-height:32px;
              font-size:13px; }}
#start_primary {{ background:{c['brand']}; border:1px solid {c['brand']}; color:{c['on_brand']}; font-weight:bold; }}
#start_primary:hover {{ background:{c['brand_hover']}; }}
#start_primary:pressed {{ background:{c['brand_pressed']}; }}
#start_primary:focus {{ border-color:{c['text']}; }}
#start_secondary {{ background:{c['row']}; border:1px solid {c['border']}; }}
#start_secondary:hover {{ background:{c['hover']}; border-color:{c['border_strong']}; }}
#start_secondary:focus {{ border-color:{c['brand']}; }}
#start_quiet, #start_link {{ background:transparent; border:1px solid transparent; color:{c['text_dim']};
              padding:3px 8px; }}
#start_quiet:hover {{ background:{c['hover']}; color:{c['text']}; }}
#start_link:hover {{ color:{c['text']}; text-decoration:underline; }}
#start_quiet:focus, #start_link:focus {{ border-color:{c['border_strong']}; }}
#recent_row {{ background:{c['row']}; border:1px solid {c['border']}; border-radius:8px; }}
#recent_row:hover, #recent_row:focus {{ background:{c['hover']}; border-color:{c['border_strong']}; }}
#recent_row:focus {{ border-color:{c['brand']}; }}
#recent_row[missing="true"] #recent_name {{ color:{c['muted']}; }}
#recent_row[missing="true"] #recent_path {{ color:{c['muted']}; }}
#recent_icon {{ background:{c['tint']}; border-radius:7px; }}
#recent_row[missing="true"] #recent_icon {{ background:{c['button']}; }}
#pill {{ background:{c['tint']}; color:{c['tint_text']}; border-radius:8px; padding:1px 8px; font-size:10px;
              font-weight:bold; }}
#recent_row[missing="true"] #pill {{ background:{c['button']}; color:{c['muted']}; }}
#recent_row[missing="true"] #pill[kind="missing"] {{ color:{c['error']}; }}
#start_footer {{ background:{c['footer']}; border-top:1px solid {c['border']}; }}
"""
