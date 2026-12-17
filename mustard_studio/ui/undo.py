"""Undo/redo commands. Every change to a theme goes through these so that the
canvas, inspector, scheme editor and raw editor stay consistent."""
from __future__ import annotations

from PySide6.QtGui import QUndoCommand

from ..core.project import ThemeProject


class FileStateCommand(QUndoCommand):
    """Generic snapshot command: records before/after bytes of a set of files."""

    def __init__(self, project: ThemeProject, text: str, before: dict[str, bytes | None],
                 after: dict[str, bytes | None], merge_id: int = -1, merge_key: str = ""):
        super().__init__(text)
        self.project = project
        self.before = before
        self.after = after
        self._merge_id = merge_id
        self.merge_key = merge_key
        self._first = True

    def id(self) -> int:  # noqa: A003 - Qt API
        return self._merge_id

    def mergeWith(self, other: QUndoCommand) -> bool:  # noqa: N802
        if not isinstance(other, FileStateCommand) or other.merge_key != self.merge_key or not self.merge_key:
            return False
        for rel, data in other.after.items():
            self.after[rel] = data
            self.before.setdefault(rel, other.before.get(rel))
        return True

    def _apply(self, state: dict[str, bytes | None]) -> None:
        for rel, data in state.items():
            current = self.project.snapshot(rel)
            if current == data:
                continue
            if rel.lower().endswith(".ini") and data is not None:
                self.project.set_ini_text(rel, data.decode("utf-8", errors="surrogateescape"))
            else:
                self.project.restore_state(rel, data)

    def redo(self) -> None:
        if self._first:
            # the change was already applied by the caller when pushing
            self._first = False
            return
        self._apply(self.after)

    def undo(self) -> None:
        self._apply(self.before)


def run_and_record(stack, project: ThemeProject, text: str, paths: list[str], action,
                   merge_key: str = "") -> bool:
    """Snapshot paths, run action(), push a command if anything changed."""
    before = {p: project.snapshot(p) for p in paths}
    try:
        action()
    except Exception:
        for p, data in before.items():          # leave no half-applied edit behind
            if project.snapshot(p) != data:
                project.restore_state(p, data)
        raise
    after_paths = set(paths)
    after = {p: project.snapshot(p) for p in after_paths}
    if all(before.get(p) == after.get(p) for p in after_paths):
        return False
    cmd = FileStateCommand(project, text, before, after, merge_id=1 if merge_key else -1, merge_key=merge_key)
    stack.push(cmd)
    return True
