"""The Advanced toolbar's "Write to" list: the one place that chooses which file receives edits."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox

SMART = ("policy", "source")


def _is_scheme_file(rel: str) -> bool:
    low = rel.lower()
    if low.endswith(".ini"):
        return "scheme/" in low or low.startswith("alternate/")
    if low.startswith("alternate/") and low.endswith(".json"):
        return not low.endswith(("_bootlogo.json", "_reboot.json", "_shutdown.json"))
    return low.endswith("theme.json")


def write_targets(ctl) -> list[tuple[str, tuple[str, str], str]]:
    """[(label, (kind, value), tooltip)]: the policies that fit the theme, then every single file."""
    out = [("Where defined (smart)", SMART, "The file that already sets each value"),
           ("This screen", ("policy", "module"), "This screen's own file, for this resolution"),
           ("default.ini", ("policy", "default"), "All screens, this resolution"),
           ("global.ini", ("policy", "global"), "The whole theme")]
    r = ctl.resolver
    if r is None:
        return out
    files = [f for f in ctl.project.list_files() if _is_scheme_file(f)]
    if r.uses_json() or any(f.lower().endswith("theme.json") for f in files):
        out.append(("theme.json (this screen)", ("policy", "json-screen"), "This screen's section of theme.json"))
        out.append(("theme.json", ("policy", "json"), "All screens, this resolution"))
        if len(r.all_theme_json()) > 1:
            out.append(("Every theme.json", ("policy", "json-all"), "All screens, all resolutions"))
    if r.alternative and r.view.find(f"alternate/{r.alternative}.json"):
        out.append((f"Alternative {r.alternative}", ("policy", "alt-json"), f"alternate/{r.alternative}.json"))
    out += [(f, ("file", f), f"Only {f}") for f in files]
    return out


class WriteTargetCombo(QComboBox):
    """Follows the theme's files. Its choice is ``ctl.policy``, which every editor uses."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._shown: list = []
        self.setToolTip("Which file receives your edits, from the canvas and from every panel")
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(20)
        self.activated.connect(self._chosen)
        ctl.projectChanged.connect(self.refresh)
        ctl.previewChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        targets = write_targets(self.ctl)
        p = self.ctl.policy
        want = ("file", p.file) if p.file else ("policy", p.target)
        if want not in [t[1] for t in targets]:          # the file or theme.json is gone: back to smart
            want = SMART
            p.target, p.file = "source", ""
        if targets != self._shown:
            self._shown = targets
            self.clear()
            for label, data, tip in targets:
                if data[0] == "file" and self.itemData(self.count() - 1)[0] == "policy":
                    self.insertSeparator(self.count())
                self.addItem(label, data)
                self.setItemData(self.count() - 1, tip, Qt.ToolTipRole)
            widest = max(self.fontMetrics().horizontalAdvance(t[0]) for t in targets)
            self.view().setMinimumWidth(min(widest + 40, 520))
        self.setCurrentIndex([self.itemData(i) for i in range(self.count())].index(want))

    def _chosen(self, i: int) -> None:
        data = self.itemData(i)
        if data is None:
            return
        kind, value = data
        p = self.ctl.policy
        p.scope = ""                      # an Advanced choice replaces the Simple "Changes apply to"
        p.target, p.file = (value, "") if kind == "policy" else ("source", value)
        self.ctl.message.emit(f"Edits will be written to: {self.itemText(i)}")
