"""Manage Resolutions, New Resolution and the creation summary dialogs.

The heavy work (reading every file of a resolution folder, rebuilding .muxalt
packages, planning layout changes) runs in a TaskManager worker; the result is
committed on the GUI thread through ProjectController.apply_files() so creating
a resolution is a single undoable step.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMessageBox,
                               QPushButton, QRadioButton, QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser,
                               QVBoxLayout)

from ...core.constants import ALL_RESOLUTION_NAMES, RESOLUTION_NAMES
from ...core.layout_adapt import AdaptOptions, AdaptPlan, apply_plan, plan_adaptation
from ...core.resolutions import (CopyPlan, DesignProfile, ImageMismatch, commit_files, design_profile,
                                 detect_resolutions, find_mismatched_images, plan_copy, plan_remove, plan_rename,
                                 pretty, resolution_folders)
from ..tasks import TaskContext

STATUS_TEXT = {"explicit": "Theme folder", "created": "New (editor-created)", "fallback": "Scaled by MustardOS",
               "shared": "Shared root files"}


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


# ------------------------------------------------------------------ request
@dataclass
class CreateRequest:
    source: str
    target: str
    adapt: bool
    include_alternatives: bool = True
    extend_muxalt: bool = True
    options: AdaptOptions = field(default_factory=AdaptOptions)


@dataclass
class CreateResult:
    request: CreateRequest
    copy: CopyPlan
    adapt: AdaptPlan | None
    images: list[ImageMismatch]
    profile: DesignProfile


def build_plan(project, req: CreateRequest, ctx: TaskContext | None = None) -> CreateResult:
    """Worker-thread function: read and plan, never write."""
    def cb(done, total, msg):
        if ctx:
            ctx.progress(done, total, msg)
    cancel = ctx.cancelled if ctx else None
    plan = plan_copy(project, req.source, req.target, req.include_alternatives, req.extend_muxalt, cb, cancel)
    if ctx:
        ctx.check()
        ctx.progress(message="Analysing layout…", total=0)
    adapt = plan_adaptation(project, req.source, req.target, plan.files, req.options) if req.adapt else None
    if ctx:
        ctx.check()
        ctx.progress(message="Checking images…")
    images = find_mismatched_images(project, req.target, {k: v for k, v in plan.files.items()
                                                           if k.startswith(req.target + "/")})
    profile = design_profile(project, req.source)
    return CreateResult(req, plan, adapt, images, profile)


def changes_for(project, result: CreateResult, overwrite: bool) -> dict[str, bytes | None]:
    files = commit_files(result.copy, overwrite=overwrite)
    if result.adapt is not None:
        files = apply_plan(files, project, result.adapt)
    return files


# ------------------------------------------------------------- new dialog
class NewResolutionDialog(QDialog):
    def __init__(self, project, parent=None, source: str = "", target: str = ""):
        super().__init__(parent)
        self.setWindowTitle("New Resolution")
        self.project = project
        folders = resolution_folders(project)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.target = QComboBox()
        for r in RESOLUTION_NAMES + [r for r in ALL_RESOLUTION_NAMES if r not in RESOLUTION_NAMES]:
            label = pretty(r) + ("  (folder exists - will ask before replacing)" if r in folders else "")
            if r not in RESOLUTION_NAMES:
                label += "  (not in the MustardOS documentation)"
            self.target.addItem(label, r)
        self.source = QComboBox()
        for r in folders:
            self.source.addItem(pretty(r), r)
        form.addRow("Target resolution", self.target)
        form.addRow("Copy files from", self.source)
        lay.addLayout(form)
        modes = QGroupBox("Creation mode")
        ml = QVBoxLayout(modes)
        self.copy_only = QRadioButton("Copy Only")
        self.copy_adapt = QRadioButton("Copy and Adapt Layout")
        grp = QButtonGroup(self)
        grp.addButton(self.copy_only)
        grp.addButton(self.copy_adapt)
        ml.addWidget(self.copy_only)
        ml.addWidget(self._note("Duplicates every file of the source folder (schemes, images, glyphs, fonts, "
                                "sounds and unknown files) unchanged. Use this when you will adjust the layout "
                                "yourself."))
        ml.addWidget(self.copy_adapt)
        ml.addWidget(self._note("Duplicates the folder, then proposes property-specific layout changes for the new "
                                "screen size: sizes scale uniformly, centred content stays centred, bottom-anchored "
                                "elements move with the bottom edge, and extra space can show more rows. You review "
                                "every change before anything is written. Images are never resized."))
        self.copy_adapt.setChecked(True)
        lay.addWidget(modes)
        opts = QGroupBox("Options")
        ol = QVBoxLayout(opts)
        self.alts = QCheckBox("Copy resolution files of alternatives (alternate/<name>/<resolution>/)")
        self.alts.setChecked(True)
        self.muxalt = QCheckBox("Add the new resolution inside packaged alternatives (.muxalt)")
        self.muxalt.setChecked(True)
        self.fill = QCheckBox("Use extra vertical space to show more rows or items (optional changes)")
        self.fill.setChecked(True)
        self.fonts = QCheckBox("Also scale TrueType font sizes (bitmap .bin fonts cannot be scaled)")
        for w in (self.alts, self.muxalt, self.fill, self.fonts):
            ol.addWidget(w)
        lay.addWidget(opts)
        self.profile_label = QLabel()
        self.profile_label.setWordWrap(True)
        lay.addWidget(self.profile_label)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Prepare…")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        self.ok = bb.button(QDialogButtonBox.Ok)
        lay.addWidget(bb)
        for w in (self.target, self.source):
            w.currentIndexChanged.connect(self._update)
        self.copy_adapt.toggled.connect(self._update)
        self.source.currentIndexChanged.connect(self._suggest_mode)
        if source and self.source.findData(source) >= 0:
            self.source.setCurrentIndex(self.source.findData(source))
        if target and self.target.findData(target) >= 0:
            self.target.setCurrentIndex(self.target.findData(target))
        else:
            for i in range(self.target.count()):
                if self.target.itemData(i) not in folders:
                    self.target.setCurrentIndex(i)
                    break
        self._suggest_mode()
        self._update()

    def _suggest_mode(self) -> None:
        """Composited themes (menu drawn into the artwork) default to Copy Only."""
        src = self.source.currentData()
        if src:
            prof = design_profile(self.project, src)
            (self.copy_only if prof.composited and not prof.independent else self.copy_adapt).setChecked(True)
            self.profile_label.setText(f"Detected design: {prof.summary()}.")

    @staticmethod
    def _note(text: str) -> QLabel:
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setContentsMargins(22, 0, 0, 6)
        lb.setProperty("tone", "muted")
        return lb

    def _update(self) -> None:
        src, tgt = self.source.currentData(), self.target.currentData()
        adapt = self.copy_adapt.isChecked()
        self.fill.setEnabled(adapt)
        self.fonts.setEnabled(adapt)
        if not src:
            self.info.setText("This theme has no resolution folders: its root files are shared by every "
                              "resolution, and MustardOS already uses them at all screen sizes. Add a resolution "
                              "folder only when you need resolution-specific files - create one folder by hand "
                              "(Import Assets) and come back here to duplicate it.")
            self.ok.setEnabled(False)
            return
        if src == tgt:
            self.info.setText("Source and target are the same resolution.")
            self.ok.setEnabled(False)
            return
        n = sum(1 for f in self.project.list_files() if f.startswith(src + "/"))
        sw, sh = map(int, src.split("x"))
        tw, th = map(int, tgt.split("x"))
        aspect = "same aspect ratio" if sw * th == sh * tw else (
            "taller screen: extra vertical space" if tw * sh < th * sw else "wider screen: extra horizontal space")
        self.info.setText(f"{n} file(s) in {src}/ will be copied to {tgt}/ ({aspect}). Root metadata "
                          f"(name.txt, credits.txt, version.txt) is not copied. The source folder is not changed.")
        self.ok.setEnabled(n > 0)

    def _accept(self) -> None:
        self.accept()

    def request(self) -> CreateRequest:
        return CreateRequest(self.source.currentData(), self.target.currentData(), self.copy_adapt.isChecked(),
                             self.alts.isChecked(), self.muxalt.isChecked(),
                             AdaptOptions(fill_extra_space=self.fill.isChecked(),
                                          adapt_font_sizes=self.fonts.isChecked()))


# ------------------------------------------------------------ summary
class CreationSummaryDialog(QDialog):
    """Show everything that will happen; nothing is written until Create is pressed."""

    def __init__(self, result: CreateResult, parent=None):
        super().__init__(parent)
        self.result = result
        req = result.request
        self.setWindowTitle(f"Create {pretty(req.target)} from {pretty(req.source)}")
        self.resize(860, 600)
        lay = QVBoxLayout(self)
        cp = result.copy
        head = QLabel(f"<b>{len(cp.files)}</b> file(s), {_size(cp.total_bytes)}, will be copied to "
                      f"<b>{req.target}/</b> in <b>{'Copy and Adapt Layout' if req.adapt else 'Copy Only'}</b> mode."
                      f"<br>Design approach detected: {result.profile.summary()}.")
        head.setWordWrap(True)
        lay.addWidget(head)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)
        # files
        fw = QListWidget()
        for f in sorted(cp.files):
            label = f + ("   ⚠ replaces an existing file" if f in cp.conflicts else "")
            fw.addItem(label)
        for f in cp.muxalt_updates:
            fw.addItem(f"{f}   (package rebuilt with {req.target}/ entries)")
        tabs.addTab(fw, f"Files ({len(cp.files)})")
        # layout changes
        self.table = None
        if result.adapt is not None:
            ap = result.adapt
            t = QTableWidget(len(ap.changes), 6)
            t.setHorizontalHeaderLabels(["Apply", "File", "Section", "Key", "Old → New", "Rule"])
            t.verticalHeader().setVisible(False)
            t.setSelectionBehavior(QAbstractItemView.SelectRows)
            t.setEditTriggers(QAbstractItemView.NoEditTriggers)
            for i, ch in enumerate(ap.changes):
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                chk.setCheckState(Qt.Checked if ch.enabled else Qt.Unchecked)
                t.setItem(i, 0, chk)
                for c, v in enumerate((ch.file, ch.section, ch.key, f"{ch.old} → {ch.new}",
                                       ch.rule + ("  (optional)" if ch.optional else "")), 1):
                    t.setItem(i, c, QTableWidgetItem(v))
            t.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
            t.resizeColumnsToContents()
            self.table = t
            tabs.addTab(t, f"Layout changes ({len(ap.changes)})")
            rv = QTableWidget(len(ap.reviews), 4)
            rv.setHorizontalHeaderLabels(["File", "Key", "Value", "Why it needs manual review"])
            rv.verticalHeader().setVisible(False)
            rv.setEditTriggers(QAbstractItemView.NoEditTriggers)
            for i, r in enumerate(ap.reviews):
                for c, v in enumerate((r.file, f"[{r.section}] {r.key}" if r.key else "", r.value, r.reason)):
                    rv.setItem(i, c, QTableWidgetItem(v))
            rv.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
            rv.resizeColumnsToContents()
            tabs.addTab(rv, f"Needs review ({len(ap.reviews)})")
        # images
        iw = QTableWidget(len(result.images), 3)
        iw.setHorizontalHeaderLabels(["Image", "Size", "Note"])
        iw.verticalHeader().setVisible(False)
        iw.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for i, m in enumerate(result.images):
            for c, v in enumerate((m.path, f"{m.size[0]}×{m.size[1]}", m.reason)):
                iw.setItem(i, c, QTableWidgetItem(v))
        iw.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        iw.resizeColumnsToContents()
        tabs.addTab(iw, f"Images to revise ({len(result.images)})")
        # notes
        notes = QTextBrowser()
        lines = []
        if cp.conflicts:
            lines.append(f"<p><b>⚠ {len(cp.conflicts)} existing file(s) in {req.target}/ will be replaced.</b> "
                         "Uncheck “Replace existing files” below to keep them.</p>")
        lines.append("<p><b>Images are copied unchanged.</b> MustardOS centres full-screen artwork and zooms "
                     "wallpapers to cover the screen while keeping their aspect ratio; the editor preview does "
                     "the same and marks them with an orange “!”. Replace or edit the listed images (e.g. in "
                     "Photoshop) for a pixel-exact result: after creation they are listed in the Validation panel, "
                     "where a double-click offers Replace.</p>")
        if req.adapt and result.profile.composited:
            lines.append("<p><b>⚠ This theme draws parts of its menu into full-screen artwork.</b> Adapted "
                         "positions and sizes will no longer line up with the copied artwork until that artwork "
                         "is redrawn for the new resolution. Uncheck the changes that belong to the artwork, or "
                         "go back and use Copy Only.</p>")
        if cp.stale_previews:
            lines.append("<p>The copied preview.png shows the old resolution and is marked as needing "
                         "regeneration (Project → Generate Preview Image).</p>")
        for n in cp.muxalt_notes:
            lines.append(f"<p>{n}</p>")
        if result.adapt is not None:
            for n in result.adapt.notes:
                lines.append(f"<p>{n}</p>")
        for n in result.profile.notes:
            lines.append(f"<p>• {n}</p>")
        notes.setHtml("".join(lines))
        tabs.insertTab(0, notes, "Summary")
        tabs.setCurrentIndex(0)
        self.overwrite = QCheckBox("Replace existing files in the target folder")
        self.overwrite.setChecked(True)
        self.overwrite.setVisible(bool(cp.conflicts))
        lay.addWidget(self.overwrite)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(f"Create {pretty(req.target)}")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def apply_selection(self) -> None:
        if self.table is None or self.result.adapt is None:
            return
        for i, ch in enumerate(self.result.adapt.changes):
            ch.enabled = self.table.item(i, 0).checkState() == Qt.Checked


# --------------------------------------------------------------- manager
class ManageResolutionsDialog(QDialog):
    def __init__(self, win, parent=None):
        super().__init__(parent or win)
        self.win = win
        self.ctl = win.ctl
        self.setWindowTitle("Manage Resolutions")
        self.resize(820, 440)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Resolution folders of this theme. Resolutions without a folder are drawn by MustardOS "
                             "by scaling an existing folder (aspect ratio kept by default)."))
        row = QHBoxLayout()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Resolution", "Status", "Files", "Size", "Scheme", "Preview"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._sel)
        self.table.itemDoubleClicked.connect(lambda _i: self.switch())
        row.addWidget(self.table, 1)
        col = QVBoxLayout()
        self.b_add = QPushButton("Add…")
        self.b_dup = QPushButton("Duplicate From Existing…")
        self.b_ren = QPushButton("Rename…")
        self.b_rem = QPushButton("Remove")
        self.b_switch = QPushButton("Switch Active")
        self.b_inspect = QPushButton("Inspect Files")
        from .. import icons
        from ..icons import icon
        for b, fn, ic in ((self.b_add, self.add, icons.ADD), (self.b_dup, self.duplicate, icons.DUPLICATE),
                          (self.b_ren, self.rename, icons.RENAME), (self.b_rem, self.remove, icons.DELETE),
                          (self.b_switch, self.switch, icons.SWITCH), (self.b_inspect, self.inspect, icons.INSPECT)):
            b.setIcon(icon(ic))
            b.clicked.connect(fn)
            col.addWidget(b)
        col.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        col.addWidget(close)
        row.addLayout(col)
        lay.addLayout(row, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)
        self.refresh()

    def refresh(self) -> None:
        infos = detect_resolutions(self.ctl.project)
        self.infos = infos
        self.table.setRowCount(len(infos))
        for i, inf in enumerate(infos):
            folder = inf.status in ("explicit", "created")
            name = pretty(inf.name) + ("   ◀ active" if inf.name == self.ctl.resolution else "")
            status = STATUS_TEXT[inf.status]
            if inf.status == "fallback" and inf.fallback_from:
                status += f" (from {pretty(inf.fallback_from)})"
            if inf.stale_preview:
                status += " • preview needs regenerating"
            vals = (name, status, str(inf.file_count) if folder else "", _size(inf.total_bytes) if folder else "",
                    "yes" if inf.has_scheme else ("" if not folder else "no"),
                    "yes" if inf.has_preview else ("" if not folder else "missing"))
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, inf.name)
                if not folder:
                    it.setForeground(self.palette().color(self.palette().ColorGroup.Disabled,
                                                          self.palette().ColorRole.WindowText))
                self.table.setItem(i, c, it)
        self.table.resizeColumnsToContents()
        cur = next((i for i, inf in enumerate(infos) if inf.name == self.ctl.resolution), 0)
        self.table.selectRow(cur)
        self._sel()

    def current(self):
        r = self.table.currentRow()
        return self.infos[r] if 0 <= r < len(self.infos) else None

    def _sel(self) -> None:
        inf = self.current()
        folder = inf is not None and inf.status in ("explicit", "created")
        self.b_ren.setEnabled(folder)
        self.b_rem.setEnabled(folder)
        self.b_inspect.setEnabled(folder)
        self.b_switch.setEnabled(inf is not None and inf.name != self.ctl.resolution)
        self.b_dup.setEnabled(bool(resolution_folders(self.ctl.project)))
        self.detail.setText(inf.describe if inf else "")

    def add(self) -> None:
        inf = self.current()
        tgt = inf.name if inf and inf.status not in ("explicit", "created") else ""
        self.win.create_resolution(target=tgt, parent=self)

    def duplicate(self) -> None:
        inf = self.current()
        src = inf.name if inf and inf.status in ("explicit", "created") else ""
        self.win.create_resolution(source=src, parent=self)

    def rename(self) -> None:
        inf = self.current()
        if not inf:
            return
        folders = resolution_folders(self.ctl.project)
        choices = [r for r in ALL_RESOLUTION_NAMES if r not in folders]
        from PySide6.QtWidgets import QInputDialog
        new, ok = QInputDialog.getItem(self, "Rename resolution",
                                       f"Rename {inf.name}/ to (only MustardOS resolution names are valid):",
                                       choices, 0, False)
        if not ok or not new:
            return
        try:
            changes = plan_rename(self.ctl.project, inf.name, new)
        except (ValueError, FileExistsError) as exc:
            QMessageBox.warning(self, "Rename", str(exc))
            return
        self.ctl.apply_files(changes, f"Rename resolution {inf.name} to {new}")
        info = self.ctl.project.info
        if inf.name in info.created_resolutions:
            info.created_resolutions = [new if r == inf.name else r for r in info.created_resolutions]
        info.stale_previews = [new if r == inf.name else r for r in info.stale_previews]
        if self.ctl.resolution == inf.name:
            self.ctl.set_resolution(new)
        self.refresh()

    def remove(self) -> None:
        inf = self.current()
        if not inf:
            return
        files = plan_remove(self.ctl.project, inf.name)
        if QMessageBox.question(self, "Remove resolution",
                                f"Remove {inf.name}/ and its {len(files)} file(s)? MustardOS will then scale "
                                "another folder for this screen size. This can be undone until you save.") \
                != QMessageBox.Yes:
            return
        self.ctl.delete_files(files, f"Remove resolution {inf.name}")
        info = self.ctl.project.info
        info.created_resolutions = [r for r in info.created_resolutions if r != inf.name]
        info.stale_previews = [r for r in info.stale_previews if r != inf.name]
        self.ctl.invalidate()
        self.win._fill_preview_combos()
        self.refresh()

    def switch(self) -> None:
        inf = self.current()
        if inf:
            self.ctl.set_resolution(inf.name)
            self.refresh()

    def inspect(self) -> None:
        inf = self.current()
        if not inf:
            return
        files = plan_remove(self.ctl.project, inf.name)
        d = QDialog(self)
        d.setWindowTitle(f"Files in {inf.name}/")
        d.resize(620, 480)
        lay = QVBoxLayout(d)
        lw = QListWidget()
        for f in files:
            try:
                sz = _size(self.ctl.project.file_size(f))
            except OSError:
                sz = "?"
            lw.addItem(f"{f}    ({sz})")
        lw.itemDoubleClicked.connect(lambda it: (self.win._locate(it.text().split("    ")[0]), d.accept()))
        lay.addWidget(QLabel(f"{len(files)} file(s). Double-click to locate one in the Project Explorer."))
        lay.addWidget(lw)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        d.exec()
