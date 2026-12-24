"""ProjectController: the one coherent editor state shared by every panel."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QUndoStack

from ..core.constants import DEVICE_PROFILES, DeviceProfile
from ..core.project import ChangeEvent, ThemeProject
from ..core.resolver import ThemeResolver
from ..preview.elements import Element
from ..preview.renderer import DeviceSettings, RenderOptions
from ..preview.screens import Navigator
from .undo import run_and_record


@dataclass
class EditPolicy:
    """Where visual edits are written. See ThemeResolver.edit_target()."""
    target: str = "source"     # source | module | default | global | json | json-screen | json-all | alt-json
    file: str = ""             # write everything to this one file (Advanced); wins over target
    scope: str = ""            # Simple workspace "Changes apply to" (core.layout_switch.SCOPES); wins when set


@dataclass
class ShadowedWrite:
    """An edit written to a file whose value the device never sees, because a later layer sets the key."""
    section: str
    key: str
    value: str
    written_to: str
    hidden_by: str             # the layer that wins (fix: write there instead)


class ProjectController(QObject):
    projectChanged = Signal()            # a different project was opened/closed
    contentChanged = Signal(object)      # ChangeEvent - files changed
    previewChanged = Signal()            # resolver/preview settings changed (re-render)
    liveChanged = Signal()               # a drag step: only the canvas and the inspector's geometry follow
    selectionChanged = Signal(object)    # Element | None
    modeChanged = Signal(str)            # "edit" | "preview"
    dirtyChanged = Signal(bool)
    message = Signal(str)
    resolutionChanged = Signal(str)      # active preview resolution ("640x480")
    busyChanged = Signal(bool)           # an exclusive background task holds the project
    shadowedWrite = Signal(object)       # list[ShadowedWrite]: an edit is hidden by a later layer

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: ThemeProject | None = None
        self.undo = QUndoStack(self)
        self.undo.cleanChanged.connect(lambda clean: self.dirtyChanged.emit(self.is_dirty()))
        self.undo.indexChanged.connect(lambda _i: self.dirtyChanged.emit(self.is_dirty()))
        self.profile: DeviceProfile = DEVICE_PROFILES[0]      # kept for older project files only
        self.forced_resolution: str | None = None
        self.resolution: str = "640x480"           # target screen resolution being previewed/edited
        self.preferred_resolution: str = "720x720"
        self.busy = False
        self.alternative: str | None = None        # None = use active.txt
        self.nav = Navigator()
        self.render_options = RenderOptions()
        self.device_settings: DeviceSettings = self.render_options.device
        self.policy = EditPolicy()
        self.mode = "edit"
        self.selected: Element | None = None
        self.elements: list[Element] = []
        self.menu_style = None                 # core.menu_style.Style drawn on the main menu, if any
        self._resolver: ThemeResolver | None = None
        self.use_bundled = True
        self.language = "English"        # previewed language: picks image/<Language>/ and font/<Language>/ files
        self.random_pick = 0
        self._pending_events: list[ChangeEvent] = []
        self.live = False                # dragging: panels are told once, when the drag ends
        self._live_before: dict[str, bytes | None] = {}
        self._live_layout = False        # the drag writes free-layout values only
        self._emit_timer = QTimer(self)
        self._emit_timer.setSingleShot(True)
        self._emit_timer.setInterval(0)
        self._emit_timer.timeout.connect(self._flush_events)

    # ----------------------------------------------------------------- project
    def set_project(self, project: ThemeProject | None) -> None:
        if self.project:
            self.project.unsubscribe(self._on_project_event)
            try:
                self.project.save_editor_state()
            except OSError:
                pass
            self.project.close()
        self.project = project
        self.live = self._live_layout = False
        self._live_before, self._pending_events = {}, []
        self.undo.clear()
        self.selected = None
        self._resolver = None
        self.policy.file = ""
        self.alternative = None
        self.forced_resolution = None
        self.nav = Navigator(self.nav.scenario, self.nav.sample_folders)
        if project:
            project.subscribe(self._on_project_event)
            info = project.info
            from ..core.resolutions import default_resolution
            self.resolution = default_resolution(project, info.preview_resolution or None,
                                                 self.preferred_resolution)
            info.preview_resolution = self.resolution
            self.alternative = info.preview_alternative or None
            self.render_options.hidden = set(info.hidden_elements)
            if info.last_screen and info.last_screen in self.nav.screens:
                self.nav.jump(info.last_screen)
        self.projectChanged.emit()
        self.previewChanged.emit()
        self.selectionChanged.emit(None)
        self.dirtyChanged.emit(self.is_dirty())

    def is_dirty(self) -> bool:
        try:
            return bool(self.project and (self.project.is_modified() or not self.undo.isClean()))
        except RuntimeError:        # Qt objects already destroyed during shutdown
            return False

    def mark_saved(self) -> None:
        self.undo.setClean()
        self.dirtyChanged.emit(False)

    def _on_project_event(self, ev: ChangeEvent) -> None:
        if not (self.live and self._live_layout and ev.kind == "content"):
            self._resolver = None        # free-layout values are not cached by the resolver
        self._pending_events.append(ev)
        if self.live:
            self.liveChanged.emit()
        else:
            self._emit_timer.start()

    def _flush_events(self) -> None:
        if self.live:                    # queued before the drag started; sent when it ends
            return
        events, self._pending_events = self._pending_events, []
        paths: set[str] = set()
        kind = "content"
        for ev in events:
            paths |= ev.paths
            if ev.kind in ("structure", "reload"):
                kind = ev.kind
        merged = ChangeEvent(paths, kind)
        self.contentChanged.emit(merged)
        self.previewChanged.emit()
        self.dirtyChanged.emit(self.is_dirty())

    # ---------------------------------------------------------------- resolver
    @property
    def resolver(self) -> ThemeResolver | None:
        if self.project is None:
            return None
        if self._resolver is None:
            from ..core.resolver import BUNDLED_THEME
            from ..core.resolutions import parse_res
            w, h = parse_res(self.resolution)
            self._resolver = ThemeResolver(self.project, w, h, None, self.alternative,
                                           bundled_theme=BUNDLED_THEME if self.use_bundled else None,
                                           theme_scaling=self.device_settings.theme_scaling,
                                           language=self.language)
            self._resolver.random_pick = self.random_pick
        return self._resolver

    def invalidate(self) -> None:
        self._resolver = None
        self.previewChanged.emit()

    def set_language(self, language: str) -> None:
        if language and language != self.language:
            self.language = language
            self.invalidate()

    def next_random_wallpaper(self) -> None:
        self.random_pick += 1
        self.invalidate()

    def set_profile(self, profile: DeviceProfile) -> None:
        self.profile = profile
        if self.project:
            self.project.info.device_profile = profile.key
        self.invalidate()

    def set_resolution(self, res: str) -> None:
        """Switch the resolution being previewed and edited."""
        if not res or res == self.resolution:
            return
        self.resolution = res
        if self.project:
            self.project.info.preview_resolution = res
        self.select(None)
        self.invalidate()
        self.resolutionChanged.emit(res)

    def set_forced_resolution(self, res: str | None) -> None:
        """Backward-compatible alias used by older code and tests."""
        if res:
            self.set_resolution(res)
        elif self.project:
            from ..core.resolutions import default_resolution
            self.set_resolution(default_resolution(self.project, None, self.preferred_resolution))

    def _record(self, project, text, paths, action, merge_key: str = "") -> bool:
        """All edits go through here: refused while a background task holds the project."""
        if self.busy:
            self.message.emit(f"'{text}' was not applied: please wait for the running operation to finish.")
            return False
        return run_and_record(self.undo, project, text, paths, action, merge_key)

    def set_busy(self, busy: bool) -> None:
        if busy != self.busy:
            self.busy = busy
            self.busyChanged.emit(busy)

    def set_alternative(self, name: str | None) -> None:
        self.alternative = name
        if self.project:
            self.project.info.preview_alternative = name or ""
        self.invalidate()

    @property
    def module(self) -> str:
        return self.nav.screen.module

    # ------------------------------------------------------------------- modes
    def set_mode(self, mode: str) -> None:
        if mode != self.mode:
            self.mode = mode
            self.render_options.preview = mode == "preview"
            if mode == "preview":
                self.select(None)
            self.modeChanged.emit(mode)
            self.previewChanged.emit()

    def select(self, el: Element | None) -> None:
        self.selected = el
        self.selectionChanged.emit(el)

    def move_focus(self, dx: int, dy: int) -> None:
        """Move the highlight the way the D-pad does on the screen shown."""
        nav = self.nav
        r = self.resolver
        if r is None:
            return
        cells = [e for e in self.elements if e.kind == "cell"]
        if nav.overlay and nav.overlay.kind == "keyboard":
            from ..preview.screens import keyboard_move
            nav.overlay.selected = keyboard_move(nav.overlay.selected, dx, dy, nav.overlay.layout)
            return
        item = nav.focused_item()
        if dx and not nav.overlay and item is not None and item.kind == "section" and nav.page(dx):
            return
        if item is not None and not nav.overlay and item.kind == "roller":
            if dy:
                item.step(dy)
            else:
                nav.move(dx)
            return
        if dx and item is not None and not nav.overlay and item.value_row:
            item.step(dx)
            return
        if nav.overlay or not cells and self.menu_style is None:
            nav.move(dy or dx * (1 if nav.overlay else max(1, sum(1 for e in self.elements if e.kind == "item"))))
            return
        if self.menu_style is not None:
            from ..core.menu_style import navigate
            names = [it.glyph for it in nav.screen.items]
            rects = {names.index(n): (e.rect.left(), e.rect.top(), e.rect.right(), e.rect.bottom()) for e in cells
                     if (n := e.id.rsplit(".", 1)[1]) in names}
            nav.index = navigate(self.menu_style, nav.index, len(names), dx, dy, rects)
            return
        cols = r.value(self.module, "grid", "COLUMN_COUNT", 0)
        rows = r.value(self.module, "grid", "ROW_COUNT", 0)
        carousel = (rows == 1 or cols == 1) and max(cols, rows) > 2 and max(cols, rows) % 2 == 1
        nav.move(dx if dx else dy * (cols if not carousel else 0 if rows == 1 else 1))

    def set_elements(self, elements: list[Element]) -> None:
        self.elements = elements
        if self.selected:
            match = next((e for e in elements if e.id == self.selected.id), None)
            if match is None:
                match = next((e for e in elements if e.id.split(".")[0] == self.selected.id.split(".")[0]
                              and e.kind == self.selected.kind), None)
            if match is not self.selected:
                self.selected = match
                self.selectionChanged.emit(match)

    def screen_jump(self, screen_id: str) -> None:
        self.nav.jump(screen_id)
        if self.project:
            self.project.info.last_screen = screen_id
        self.select(None)
        self.previewChanged.emit()

    # ------------------------------------------------------------------- edits
    def target_for(self, section: str, key: str, policy: str | None = None) -> str:
        if policy is None and self.policy.scope:
            from ..core.layout_switch import scope_policy
            policy = scope_policy(self.resolver, self.policy.scope)
        elif policy is None and self.policy.file:
            return self.policy.file
        return self.resolver.edit_target(self.module, section, key, policy or self.policy.target)

    def set_scope(self, scope: str) -> None:
        """Simple workspace: where edits go, in plain terms (this screen / all screens / ...)."""
        from ..core.layout_switch import SCOPES
        self.policy.scope = scope or ""
        self.message.emit("Changes now apply to: " + dict(SCOPES).get(scope, scope).lower())

    def _expand(self, changes):
        r = self.resolver
        out = []
        for target, sec, key, val in changes:
            for t in (r.expand_target(target) if r else [target]):
                out.append((t, sec, key, val))
        return out

    def set_values(self, changes: list[tuple[str, str, str, str]], text: str, merge_key: str = "") -> bool:
        """changes: (target, section, key, value); a target is an INI file, a JSON file or
        ``<file>#modules/<screen>`` (see core.json_document). One undo step."""
        if not self.project or not changes:
            return False
        from ..core.json_document import split_target
        changes = self._expand(changes)
        shadowed = self.find_shadowed(changes)
        paths = sorted({split_target(c[0])[0] for c in changes})

        def act():
            for target, sec, key, val in changes:
                self.project.scheme_set(target, sec, key, val)
        try:
            done = self._record(self.project, text, paths, act, merge_key)
        except ValueError as exc:            # a JSON target that is not valid JSON
            self.message.emit(f"'{text}' was not applied: {exc}")
            return False
        if done and shadowed:
            self.shadowedWrite.emit(shadowed)
        return done

    def apply_layout_plan(self, plan, text: str) -> bool:
        """A Layout switcher change (core.layout_switch.LayoutPlan) as one undo step."""
        if not self.project or plan.empty:
            return False
        from ..core.json_document import split_target
        plan.changes = self._expand(plan.changes)
        paths = sorted({split_target(c[0])[0] for c in plan.changes} | set(plan.new_files) | set(plan.delete_files)
                       | {rel for rel, _p in plan.remove_json}
                       | {split_target(t)[0] for t, _s, _k in plan.remove_scheme})
        try:
            return self._record(self.project, text, paths, lambda: plan.apply(self.project))
        except ValueError as exc:
            self.message.emit(f"'{text}' was not applied: {exc}")
            return False

    def find_shadowed(self, changes) -> list[ShadowedWrite]:
        r = self.resolver
        if r is None:
            return []
        out = []
        for target, sec, key, val in changes:
            hidden = r.shadowing_layers(self.module, sec, key, target)
            if hidden:
                out.append(ShadowedWrite(sec, key, val, target, hidden[-1].path))
        return out

    def fix_shadowed(self, rows: list[ShadowedWrite]) -> bool:
        """One-click fix: write the values where the device reads them."""
        fixable = [w for w in rows if not w.hidden_by.startswith("<")]
        return self.set_values([(w.hidden_by, w.section, w.key, w.value) for w in fixable],
                               f"Write {len(fixable)} value(s) where they take effect") if fixable else False

    def set_value(self, section: str, key: str, value: str, file: str | None = None, merge: bool = True) -> bool:
        target = file or self.target_for(section, key)
        return self.set_values([(target, section, key, value)], f"Set {key} = {value}",
                               merge_key=f"{target}|{section}|{key}" if merge else "")

    def remove_value(self, file: str, section: str, key: str) -> bool:
        if not self.project:
            return False
        from ..core.json_document import split_target
        return self._record(self.project, f"Remove {key} from {split_target(file)[0]}", [split_target(file)[0]],
                            lambda: self.project.scheme_remove(file, section, key))

    # live edits (drag operations): applied immediately, recorded once on release
    def begin_live(self) -> None:
        self._live_before = {}
        self.live = True

    def _finish_live(self) -> dict[str, bytes | None]:
        before, self._live_before = self._live_before, {}
        self.live = self._live_layout = False
        if self._pending_events:
            self._emit_timer.start()     # now the other panels catch up, once
        return before

    def update_live(self, changes: list[tuple[str, str, str, str]]) -> None:
        if not self.project:
            return
        from ..core.json_document import split_target
        from ..core.layout_json import is_layout_section
        self._live_layout = all(is_layout_section(c[1]) for c in changes)
        for target, sec, key, val in self._expand(changes):
            rel = split_target(target)[0]
            if rel not in self._live_before:
                self._live_before[rel] = self.project.snapshot(rel)
            self.project.scheme_set(target, sec, key, val)

    def end_live(self, text: str) -> bool:
        from .undo import FileStateCommand
        before = self._finish_live()
        if not before or not self.project:
            return False
        after = {rel: self.project.snapshot(rel) for rel in before}
        if all(before[r] == after[r] for r in before):
            return False
        self.undo.push(FileStateCommand(self.project, text, before, after))
        return True

    def cancel_live(self) -> None:
        before = self._finish_live()
        for rel, data in before.items():
            if data is None:
                self.project.restore_state(rel, None)
            elif rel.lower().endswith(".json"):
                self.project.write_bytes(rel, data)
            else:
                self.project.set_ini_text(rel, data.decode("utf-8", errors="surrogateescape"))

    def write_file(self, rel: str, data: bytes, text: str) -> bool:
        return self._record( self.project, text, [rel], lambda: self.project.write_bytes(rel, data))

    def set_ini_text(self, rel: str, text_value: str, merge: bool = True) -> bool:
        return self._record( self.project, f"Edit {rel}", [rel],
                              lambda: self.project.set_ini_text(rel, text_value),
                              merge_key=f"raw|{rel}" if merge else "")

    def delete_files(self, rels: list[str], text: str) -> bool:
        return self._record( self.project, text, rels,
                              lambda: [self.project.delete(r) for r in rels if self.project.exists(r)])

    def rename_file(self, old: str, new: str) -> bool:
        return self._record( self.project, f"Rename {old} to {new}", [old, new],
                              lambda: self.project.rename(old, new))

    def apply_files(self, files: dict[str, bytes | None], text: str) -> bool:
        def act():
            for rel, data in files.items():
                if data is None:
                    if self.project.exists(rel):
                        self.project.delete(rel)
                else:
                    self.project.write_bytes(rel, data)
        return self._record( self.project, text, list(files), act)
