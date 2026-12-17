"""Switching a screen between list, grid and carousel (the Layout switcher).

MustardOS has no "view type" key; the layout follows from [grid] COLUMN_COUNT and ROW_COUNT in the
screen's effective scheme (frontend grid.c):

* list      a count is 0
* grid      both counts > 0
* carousel  a grid with one row or one column whose longer side is odd and > 2 (is_carousel_grid_mode)
* free      a layout/<screen>.json places cells individually (MustardOS 2612; see core.features)

plan_layout() returns the scheme writes for one switch; the caller applies them as one undo step.
Writes go to the file chosen by "Changes apply to" (a scope); when a later layer would hide that file's
value on the device, the write moves to that layer so the switch always shows.
"""
from __future__ import annotations

from dataclasses import dataclass, field

LIST, GRID, CAROUSEL, FREE = "list", "grid", "carousel", "free"
MODES = [LIST, GRID, CAROUSEL, FREE]
MODE_TITLES = {LIST: "List", GRID: "Grid", CAROUSEL: "Carousel", FREE: "Free"}
MODE_HELP = {
    LIST: "One item per row, the classic MustardOS look.",
    GRID: "Items in columns and rows, usually with pictures.",
    CAROUSEL: "One row that scrolls around the highlighted item, which stays in the middle.",
    FREE: "Each item placed and sized by hand (layout/<screen>.json). Coming in a later update.",
}
DEFAULT_GRID = (4, 2)

# "Changes apply to" choices: (scope id, plain-language label)
SCOPES = [
    ("source", "Where it is set now"),
    ("screen", "This screen"),
    ("all", "All screens"),
    ("theme", "Whole theme"),
    ("alternative", "This alternative"),
]


@dataclass
class LayoutPlan:
    mode: str
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)   # (target, section, key, value)
    notes: list[str] = field(default_factory=list)

    @property
    def files(self) -> list[str]:
        from .json_document import split_target
        return sorted({split_target(t)[0] if not t.startswith("*") else "every theme.json" for t, *_ in self.changes})


def scope_policy(resolver, scope: str) -> str:
    """Write policy (ThemeResolver.edit_target) for a "Changes apply to" scope."""
    json_theme = resolver.uses_json()
    if scope == "screen":
        return "json-screen" if json_theme else "module"
    if scope == "all":
        return "json" if json_theme else "default"
    if scope == "theme":
        return "json-all" if json_theme else "global"
    if scope == "alternative":
        return "alternative"
    return "source"


def counts(resolver, module: str) -> tuple[int, int]:
    return (int(resolver.value(module, "grid", "COLUMN_COUNT", 0) or 0),
            int(resolver.value(module, "grid", "ROW_COUNT", 0) or 0))


def mode_of(cols: int, rows: int) -> str:
    if cols <= 0 or rows <= 0:
        return LIST
    n = max(cols, rows)
    return CAROUSEL if (rows == 1 or cols == 1) and n > 2 and n % 2 == 1 else GRID


def free_layout_file(resolver, module: str) -> str | None:
    base = f"alternate/{resolver.alternative}/" if resolver.alternative else None
    for prefix in ([base + resolver.dim_prefix, base] if base else []) + [resolver.dim_prefix, ""]:
        hit = resolver.view.find(f"{prefix}layout/{module}.json")
        if hit:
            return hit
    return None


def current_layout(resolver, module: str) -> str:
    if free_layout_file(resolver, module):
        return FREE
    return mode_of(*counts(resolver, module))


def layout_target(resolver, module: str, key: str, scope: str) -> tuple[str, str]:
    """(target, note): the scope's file, moved to a later layer when that layer would hide the value."""
    target = resolver.edit_target(module, "grid", key, scope_policy(resolver, scope))
    hidden = [layer for layer in resolver.shadowing_layers(module, "grid", key, target)
              if layer.editable] if not target.startswith("*") else []
    if hidden:
        return hidden[-1].path, f"{key} is written to {hidden[-1].path.split('#')[0]}, which overrides the " \
                                f"chosen file on the device."
    return target, ""


def plan_layout(resolver, module: str, mode: str, cols: int | None = None, rows: int | None = None,
                scope: str = "screen") -> LayoutPlan:
    """The writes that make `module` show as `mode`. A layout is a per-screen choice, so "where it is set
    now" means this screen here (otherwise a shared default.ini would switch every screen)."""
    scope = "screen" if scope in ("", "source") else scope
    if mode == FREE:
        raise ValueError("free layouts are edited in a later version")
    cur_cols, cur_rows = counts(resolver, module)
    if mode == LIST:
        want = {"COLUMN_COUNT": 0}
    elif mode == GRID:
        if cols is None or rows is None:
            cols, rows = (cur_cols, cur_rows) if mode_of(cur_cols, cur_rows) == GRID else DEFAULT_GRID
        cols, rows = max(1, cols), max(1, rows)
        if mode_of(cols, rows) != GRID:
            rows = 2 if rows == 1 else rows
            cols = 2 if cols == 1 else cols
        want = {"COLUMN_COUNT": cols, "ROW_COUNT": rows}
    elif mode == CAROUSEL:
        n = cols or (max(cur_cols, cur_rows) if mode_of(cur_cols, cur_rows) == CAROUSEL else 5)
        n = max(3, n + (1 - n % 2))                      # odd and at least 3
        want = {"COLUMN_COUNT": n, "ROW_COUNT": 1}
    else:
        raise ValueError(f"unknown layout {mode!r}")
    plan = LayoutPlan(mode)
    for key, value in want.items():
        if (cur_cols, cur_rows)[key == "ROW_COUNT"] == value and mode_of(cur_cols, cur_rows) == mode:
            continue
        target, note = layout_target(resolver, module, key, scope)
        plan.changes.append((target, "grid", key, str(value)))
        if note:
            plan.notes.append(note)
    if free_layout_file(resolver, module):
        plan.notes.append(f"{free_layout_file(resolver, module)} places the items itself; remove it to see this "
                          "layout on the device.")
    return plan
