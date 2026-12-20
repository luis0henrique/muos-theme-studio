"""Adjust the main menu style: the values MustardOS reads from theme.json modules.muxlaunch.styles.<style>.

Only what the style uses is offered. Values at their default are not written. Everything is one undo step.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from ...core import menu_style as ms
from ...core.layout_switch import LayoutPlan, layout_target
from ...preview.renderer import RenderOptions, render_to_image
from ...preview.screens import Navigator
from ..simple import Section
from ..widgets import compact
from .extras import Segments

PREVIEW = 460
NAME_ROWS = ("name_x", "name_y", "name_angle", "name_bg", "name_w")
TEXT_ROWS = ("text_x", "text_y", "text_angle", "text_bg")
USER_STYLES = {"-1": "Auto", "1": "Allow", "0": "Block"}


class _Form(QWidget):
    """Rows of: name, control, back-to-default button (shown only when the value was changed)."""

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(6, 2, 6, 6)
        self.grid.setColumnStretch(1, 1)

    def row(self, title: str, widgets: list[QWidget], reset, tip: str = "") -> list[QWidget]:
        n = self.grid.rowCount()
        label = QLabel(title)
        label.setToolTip(tip)
        back = QToolButton()
        back.setText("\u21ba")
        back.setAutoRaise(True)
        back.setToolTip("Back to default")
        back.clicked.connect(reset)
        keep = back.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        back.setSizePolicy(keep)
        self.grid.addWidget(label, n, 0)
        if len(widgets) == 1:
            self.grid.addWidget(widgets[0], n, 1, 1, 2)
        else:
            for i, w in enumerate(widgets):
                self.grid.addWidget(w, n, 1 + i)
        self.grid.addWidget(back, n, 3)
        return [label, *widgets, back]


class StyleDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        r = ctl.resolver
        self.style_key = ms.named_style(r)
        found = ms.find_tweaks(r, self.style_key)
        self.data: dict = copy.deepcopy(found[1]) if found else {}
        self.setWindowTitle(f"Adjust {ms.TITLES[self.style_key]}")
        self.rows: dict[str, tuple[list[QWidget], object]] = {}      # key -> (widgets, function that shows the value)
        self.nav = Navigator()
        self.nav.index = ctl.nav.index if ctl.module == ms.MODULE else 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._draw)

        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        outer.addLayout(top, 1)
        left = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(PREVIEW, PREVIEW)
        left.addWidget(self.preview)
        steps = QHBoxLayout()
        steps.addStretch(1)
        for text, d in (("\u25c0", -1), ("\u25b6", 1)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setToolTip("Highlight another item")
            b.clicked.connect(lambda _c=False, d=d: (self.nav.move(d), self._draw()))
            steps.addWidget(b)
        steps.addStretch(1)
        left.addLayout(steps)
        top.addLayout(left)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(400)
        inner = QWidget()
        scroll.setWidget(inner)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 8, 0)
        top.addWidget(scroll, 1)
        self._build()
        self.body.addStretch(1)

        row = QHBoxLayout()
        label = QLabel("Users may pick their own style")
        tip = ("[misc] MENU_STYLE. Auto: yes, unless the theme hides the list text.\n"
               "The style named by the theme shows either way.")
        label.setToolTip(tip)
        self.users = Segments(USER_STYLES)
        self.users.setToolTip(tip)
        current = int(r.value(ms.MODULE, "misc", "MENU_STYLE", -1))
        self._users_before = "-1" if current < 0 else "1" if current else "0"
        self.users.select(self._users_before)
        row.addWidget(label)
        row.addWidget(self.users)
        row.addStretch(1)
        outer.addLayout(row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.reset = bb.addButton("Reset all", QDialogButtonBox.ResetRole)
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(self._reset_all)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Ok).setToolTip(f"Saved in {found[0] if found else 'theme.json'}")
        outer.addWidget(bb)
        self.resize(940, 640)
        self._show()

    # ---------------------------------------------------------------- build
    def _section(self, title: str) -> _Form:
        form = _Form()
        sec = Section(title, f"style/{title}")
        sec.body_lay.addWidget(form)
        self.body.addWidget(sec)
        return form

    def _build(self) -> None:
        key, offered = self.style_key, ms.OFFERED[self.style_key]
        slots = self._built().slots
        main = _Form()
        self.body.addWidget(main)
        numbers = [n for n in ms.NUMBERS if n.option in offered]
        for n in numbers:
            if n.key not in NAME_ROWS + TEXT_ROWS:
                self._number_row(main, n)
        for o in offered:
            if o in ms.CHOICES:
                self._choice_row(main, o)
        if any(n.key in TEXT_ROWS for n in numbers):
            form = self._section("Text")
            for n in numbers:
                if n.key in TEXT_ROWS:
                    self._number_row(form, n)
        if any(n.key in NAME_ROWS for n in numbers):
            form = self._section("Item name")
            for n in numbers:
                if n.key in NAME_ROWS:
                    self._number_row(form, n)
        if key == "mascot":
            form = self._section("Mascot")
            self._value_row(form, "bounce_height", "Bounce height", 0, 100, ms.BOUNCE[0], "%", "Shown on the device.")
            self._value_row(form, "bounce_speed", "Bounce speed", 60, 2000, ms.BOUNCE[1], "ms", "Shown on the device.")
            self._value_row(form, "mascot_x", "X", -960, 960, 0, "px")
            self._value_row(form, "mascot_y", "Y", -960, 960, 0, "px")
        if key == "list":
            return
        if slots:
            form = self._section("Outer items")
            for field, title in ms.CASCADE.items():
                self._cascade_row(form, field, title)
        form = self._section("Movement")
        if slots:
            combo = QComboBox()
            for k, title in ms.MOTIONS.items():
                combo.addItem(title, k)
            combo.activated.connect(lambda _i: self._set("motion", combo.currentData(), "default"))
            self._add(form, "motion", "Movement", [combo], lambda: self._set("motion", "default", "default"),
                      lambda: combo.setCurrentIndex(max(0, combo.findData(self.data.get("motion", "default")))),
                      "Shown on the device.")
        else:
            self._value_row(form, "swell", "Focus zoom", -1, 300, -1, "%", special="Default")
        self._value_row(form, "time", "Speed", 0, 2000, 0, "ms", "Shown on the device.", special="Default")

    def _add(self, form: _Form, key: str, title: str, widgets, reset, show, tip: str = "") -> None:
        self.rows[key] = (form.row(title, widgets, reset, tip), show)

    def _slider_row(self, form, key, title, low, high, unit, get, put, reset, tip="", special="") -> None:
        slider = QSlider(Qt.Horizontal)
        spin = compact(QSpinBox())
        for w in (slider, spin):
            w.setRange(low, high)
        spin.setSuffix(unit if unit == "\u00b0" else f" {unit}")
        if special:
            spin.setSpecialValueText(special)
        spin.setFixedWidth(92)

        def show():
            for w in (slider, spin):
                w.blockSignals(True)
                w.setValue(get())
                w.blockSignals(False)
        slider.valueChanged.connect(put)
        spin.valueChanged.connect(put)
        self._add(form, key, title, [slider, spin], reset, show, tip)

    def _number_row(self, form: _Form, n: ms.Number) -> None:
        special = "Default" if n.key == "radius_pct" else ""
        self._slider_row(form, n.key, n.title, -1 if special else n.low, n.high, n.unit,
                         lambda: self.data.get(n.key, self.defaults.numbers[n.key]),
                         lambda v: self._set(n.key, v, self.defaults.numbers[n.key]),
                         lambda: self._set(n.key, None, None), special=special)

    def _value_row(self, form, key, title, low, high, default, unit, tip="", special="") -> None:
        self._slider_row(form, key, title, low, high, unit, lambda: ms._int(self.data.get(key, default)),
                         lambda v: self._set(key, v, default), lambda: self._set(key, None, None), tip, special)

    def _cascade_row(self, form: _Form, field: str, title: str) -> None:
        def get() -> int:
            c = self.data.get("cascade")
            return ms._int(c.get(field, 0)) if isinstance(c, dict) else 0

        def put(v: int) -> None:
            c = dict(self.data["cascade"]) if isinstance(self.data.get("cascade"), dict) else {}
            c[field] = v
            c = {k: x for k, x in c.items() if x}
            self._set("cascade", c, {})
        self._slider_row(form, f"cascade/{field}", title, -100, 100, "\u00b0" if field in ("angle", "tilt") else "%",
                         get, put, lambda: put(0), "Change per step away from the highlighted item")

    def _choice_row(self, form: _Form, option: str) -> None:
        combo = QComboBox()
        for v, title in ms.choices_for(self.style_key, option).items():
            combo.addItem(title, v)

        def put(v) -> None:
            text = ms.options_text(ms.Tweaks(self.data).options, {option: v})
            plain = ms.options_text(text, {option: None})
            if v is not None and self._built({"options": plain}).options[option] == v:
                text = plain
            self._set("options", text, "")
        combo.activated.connect(lambda _i: put(combo.currentData()))
        title = ms.CHOICE_TITLES[option]
        self._add(form, f"option/{option}", title, [combo], lambda: put(None), lambda: combo.setCurrentIndex(
            max(0, combo.findData(self._built(self.data).options[option]))))

    # ---------------------------------------------------------------- state
    def _built(self, tweaks: dict | None = None) -> ms.Style:
        return ms.active(self.ctl.resolver, ms.MODULE, self.ctl.device_settings.menu_label, tweaks or {})

    @property
    def defaults(self) -> ms.Style:
        """What the style does without numeric adjustments (a saved options string changes some defaults)."""
        return self._built({"options": ms.Tweaks(self.data).options})

    def _set(self, key: str, value, default) -> None:
        if value is None or value == default:
            self.data.pop(key, None)
        else:
            self.data[key] = value
        self._show()

    def _reset_all(self) -> None:
        self.data = {k: v for k, v in self.data.items() if k in ("slots", "items")}
        self._show()

    def _changed(self, key: str) -> bool:
        group, _, name = key.partition("/")
        if group == "option":
            i = ms.OPTIONS.index(name)
            return ms.Tweaks(self.data).options[i:i + 1].strip("-") != ""
        if group == "cascade":
            return bool(ms.Tweaks(self.data).cascade[name])
        return key in self.data

    def _show(self) -> None:
        self.reset.setEnabled(any(k not in ("slots", "items") for k in self.data))
        options = self._built(self.data).options
        for key, (widgets, show) in self.rows.items():
            show()
            widgets[-1].setVisible(self._changed(key))
            off = key in NAME_ROWS and "names" in ms.OFFERED[self.style_key] and options["names"] != 0 \
                or key in TEXT_ROWS and not options["slicetext"]
            for w in widgets:
                w.setEnabled(not off)
        self._timer.start()

    def _draw(self) -> None:
        c = self.ctl
        if c.resolver is None:              # the project was closed while the redraw timer was pending
            return
        opts = RenderOptions(preview=True, device=c.device_settings, video_frame=c.render_options.video_frame,
                             style_tweaks=self.data)
        img, _res = render_to_image(c.resolver, self.nav, opts, scale_to_device=False)
        ratio = self.devicePixelRatioF()
        pm = QPixmap.fromImage(img).scaled(self.preview.size() * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(ratio)
        self.preview.setPixmap(pm)

    # ----------------------------------------------------------------- save
    def plan(self) -> LayoutPlan:
        r = self.ctl.resolver
        plan = LayoutPlan("style")
        saved = ms.save_tweaks(r, self.style_key, self.data)
        if saved:
            rel, text = saved
            if text is None:
                plan.delete_files.append(rel)
            else:
                plan.new_files[rel] = text
        if self.users.value != self._users_before:
            target, _n = layout_target(r, ms.MODULE, "MENU_STYLE", self.ctl.policy.scope or "screen", "misc")
            plan.changes.append((target, "misc", "MENU_STYLE", self.users.value))
        return plan

    def accept(self) -> None:
        try:
            plan = self.plan()
        except ValueError as exc:
            self.ctl.message.emit(f"The adjustments were not saved: {exc}")
            return
        if not plan.empty:
            self.ctl.apply_layout_plan(plan, self.windowTitle())
        super().accept()
