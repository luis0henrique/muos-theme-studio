"""Switching a screen between list, grid and carousel (the Layout switcher).

MustardOS has no "view type" key; the layout follows from [grid] COLUMN_COUNT and ROW_COUNT in the
screen's effective scheme (frontend grid.c):

* list      a count is 0
* grid      both counts > 0
* carousel  a grid with one row or one column whose longer side is odd and > 2 (is_carousel_grid_mode)
* free      a grid whose cells a free layout places one by one (layout/<screen>.json, MustardOS 2612;
            core.layout_json). Only the main menu has named items to place.
* style     a built-in main menu style ([misc] MENU_STYLE_NAME, MustardOS 2612; core.menu_style), which replaces
            all of the above while it is named

plan_layout() returns the scheme writes for one switch; the caller applies them as one undo step.
Writes go to the file chosen by "Changes apply to" (a scope); when a later layer would hide that file's
value on the device, the write moves to that layer so the switch always shows.
"""
from __future__ import annotations

from dataclasses import dataclass, field

LIST, GRID, CAROUSEL, FREE, STYLE = "list", "grid", "carousel", "free", "style"
MODES = [LIST, GRID, CAROUSEL, FREE, STYLE]
MODE_TITLES = {LIST: "List", GRID: "Grid", CAROUSEL: "Carousel", FREE: "Free", STYLE: "Style"}
MODE_HELP = {
    LIST: "One item per row, the classic MustardOS look.",
    GRID: "Items in columns and rows, usually with pictures.",
    CAROUSEL: "One row that scrolls around the highlighted item, which stays in the middle.",
    FREE: "Each item placed and sized by hand: drag the items in the preview.",
    STYLE: "A ready-made arrangement built into MustardOS, such as Dock or Cover Flow.",
}
DEFAULT_GRID = (4, 2)
STYLE_SCREEN = "muxlaunch"
DEFAULT_STYLE = "carousel"
FREE_SCREENS = {"muxlaunch"}          # items are keyed by name; other grid screens have no named items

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
    new_files: dict[str, str] = field(default_factory=dict)              # rel -> text (a new free layout)
    delete_files: list[str] = field(default_factory=list)                # free layout files to remove
    remove_json: list[tuple[str, list[str]]] = field(default_factory=list)   # (theme.json, path) to remove
    remove_scheme: list[tuple[str, str, str]] = field(default_factory=list)  # (target, section, key) to remove

    @property
    def files(self) -> list[str]:
        from .json_document import split_target
        out = {split_target(t)[0] if not t.startswith("*") else "every theme.json" for t, *_ in self.changes}
        out |= set(self.new_files) | set(self.delete_files) | {rel for rel, _p in self.remove_json}
        out |= {split_target(t)[0] for t, _s, _k in self.remove_scheme}
        return sorted(out)

    @property
    def empty(self) -> bool:
        return not (self.changes or self.new_files or self.delete_files or self.remove_json
                    or self.remove_scheme)

    def apply(self, project) -> None:
        for rel, text in self.new_files.items():
            project.write_bytes(rel, text.encode("utf-8"))
        for rel in self.delete_files:
            if project.exists(rel):
                project.delete(rel)
        for rel, path in self.remove_json:
            doc = project._json_doc(rel)
            if doc.remove(path):
                project.write_bytes(rel, doc.to_bytes())
        for target, sec, key in self.remove_scheme:
            project.scheme_remove(target, sec, key)
        for target, sec, key, val in self.changes:
            project.scheme_set(target, sec, key, val)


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


def menu_style(resolver, module: str) -> str:
    """The menu style in use on this screen ("" = none)."""
    from .menu_style import named_style
    return named_style(resolver) if module == STYLE_SCREEN else ""


def free_layout(resolver, module: str):
    """The free layout in use (core.layout_json.LayoutSource), or None. Used only while the screen is a grid and no
    menu style replaces it."""
    return None if menu_style(resolver, module) else _own_free_layout(resolver, module)


def _own_free_layout(resolver, module: str):
    from .layout_json import find_layout
    cols, rows = counts(resolver, module)
    base = mode_of(cols, rows)
    if base == LIST:
        return None
    src = find_layout(resolver, module)
    if src is None or src.mode not in ("items", "slots") or (src.mode == "slots" and base != CAROUSEL):
        return None
    return src


def free_layout_file(resolver, module: str) -> str | None:
    from .layout_json import find_layout
    src = find_layout(resolver, module)
    return src.ref if src else None


def current_layout(resolver, module: str) -> str:
    if menu_style(resolver, module):
        return STYLE
    if free_layout(resolver, module) is not None:
        return FREE
    return mode_of(*counts(resolver, module))


def grid_cells(resolver, module: str, names: list[str], cols: int, rows: int) -> dict[str, tuple[int, int, int, int]]:
    """Cell rectangles relative to the grid panel, the way the preview lays out a grid (first page)."""
    def v(key, default=0):
        return int(resolver.value(module, "grid", key, default) or 0)
    cw, rh, cpad, rpad = v("COLUMN_WIDTH"), v("ROW_HEIGHT"), v("COLUMN_PADDING"), v("ROW_PADDING")
    w, h = v("CELL_WIDTH"), v("CELL_HEIGHT")
    calign, ralign = v("CELL_COLUMN_ALIGN", 1), v("CELL_ROW_ALIGN", 1)
    out = {}
    for k, name in enumerate(names[:cols * rows]):
        col, row = k % cols, k // cols
        x = col * (cw + cpad) + {0: 0, 2: cw - w}.get(calign, (cw - w) // 2)
        y = row * (rh + rpad) + {0: 0, 2: rh - h}.get(ralign, (rh - h) // 2)
        out[name] = (x, y, w, h)
    return out


def candidates_in_use(resolver, module: str) -> list[str]:
    from .layout_json import candidates
    return [ref for rel in candidates(resolver, module) if (ref := resolver.view.find(rel))]


def _remove_free(resolver, module: str, plan: "LayoutPlan") -> None:
    """Take the free layout away so the chosen arrangement shows on the device."""
    from .layout_json import find_layout
    src = find_layout(resolver, module)
    if src is None:
        return
    if not src.editable:
        plan.notes.append(f"{src.ref} places the items itself and cannot be changed here.")
    elif src.module:
        plan.remove_json.append((src.ref, ["modules", module, "layout"]))
    else:
        plan.delete_files.append(src.ref)
    if len(candidates_in_use(resolver, module)) > 1:
        plan.notes.append("Another free layout file for this screen remains; it is used once this one is gone.")


def layout_target(resolver, module: str, key: str, scope: str, section: str = "grid") -> tuple[str, str]:
    """(target, note): the scope's file, moved to a later layer when that layer would hide the value."""
    target = resolver.edit_target(module, section, key, scope_policy(resolver, scope))
    hidden = [layer for layer in resolver.shadowing_layers(module, section, key, target)
              if layer.editable] if not target.startswith("*") else []
    if hidden:
        return hidden[-1].path, f"{key} is written to {hidden[-1].path.split('#')[0]}, which overrides the " \
                                f"chosen file on the device."
    return target, ""


def plan_style(resolver, style: str, scope: str = "screen") -> LayoutPlan:
    """Name a built-in menu style for the main menu. The theme's own layout stays in the files underneath."""
    from .menu_style import NAME_KEY, STYLES
    if style not in STYLES:
        raise ValueError(f"unknown menu style {style!r}")
    plan = LayoutPlan(STYLE)
    if menu_style(resolver, STYLE_SCREEN) == style:
        return plan
    target, note = layout_target(resolver, STYLE_SCREEN, NAME_KEY[1], "screen" if scope in ("", "source") else scope,
                                 NAME_KEY[0])
    plan.changes.append((target, *NAME_KEY, style))
    if note:
        plan.notes.append(note)
    return plan


def _leave_style(resolver, module: str, plan: LayoutPlan, scope: str) -> None:
    """Stop naming a menu style, so the theme's own layout shows again."""
    from .menu_style import NAME_KEY, canonical
    if not menu_style(resolver, module):
        return
    for layer in resolver.layers(module):
        if not canonical(layer.values.get(NAME_KEY, "")):
            continue
        if layer.editable:
            plan.remove_scheme.append((layer.path, *NAME_KEY))
        else:                                          # cannot be removed there: "theme" names no style
            target, _note = layout_target(resolver, module, NAME_KEY[1], scope, NAME_KEY[0])
            plan.remove_scheme = [r for r in plan.remove_scheme if r[0] != target]
            plan.changes.append((target, *NAME_KEY, "theme"))


def plan_layout(resolver, module: str, mode: str, cols: int | None = None, rows: int | None = None,
                scope: str = "screen", items: list[str] | None = None) -> LayoutPlan:
    """The writes that make `module` show as `mode`. A layout is a per-screen choice, so "where it is set
    now" means this screen here (otherwise a shared default.ini would switch every screen)."""
    scope = "screen" if scope in ("", "source") else scope
    cur_cols, cur_rows = counts(resolver, module)
    if mode == FREE:
        plan = _plan_free(resolver, module, items or [], scope)
        _leave_style(resolver, module, plan, scope)
        return plan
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
    _leave_style(resolver, module, plan, scope)
    for key, value in want.items():
        if (cur_cols, cur_rows)[key == "ROW_COUNT"] == value and mode_of(cur_cols, cur_rows) == mode:
            continue
        target, note = layout_target(resolver, module, key, scope)
        plan.changes.append((target, "grid", key, str(value)))
        if note:
            plan.notes.append(note)
    if mode != LIST and _own_free_layout(resolver, module) is not None:
        _remove_free(resolver, module, plan)
    return plan


def _plan_free(resolver, module: str, items: list[str], scope: str) -> LayoutPlan:
    """Free: keep (or make) a grid, then write layout/<screen>.json with every item where it is now."""
    from .layout_json import default_target, new_layout_text
    plan = LayoutPlan(FREE)
    if module not in FREE_SCREENS:
        raise ValueError("only the main menu has named items to place")
    if _own_free_layout(resolver, module) is not None:
        return plan
    cols, rows = counts(resolver, module)
    if mode_of(cols, rows) != GRID or cols * rows < len(items):
        cols, rows = (cols, rows) if mode_of(cols, rows) == GRID else DEFAULT_GRID
        while cols * rows < len(items):
            rows += 1
        sub = plan_layout(resolver, module, GRID, cols, rows, scope)
        plan.changes += sub.changes
        plan.notes += sub.notes
    from .layout_json import find_layout
    existing = find_layout(resolver, module)
    if existing is not None and existing.mode == "items":
        return plan                        # a layout file is already there; the grid switch above activates it
    plan.new_files[default_target(resolver, module)] = new_layout_text(grid_cells(resolver, module, items, cols, rows))
    return plan
