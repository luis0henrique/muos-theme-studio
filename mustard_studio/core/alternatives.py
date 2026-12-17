"""Theme alternative file operations (Qt-free): copy, rename, delete plans.

An alternative named ``X`` can consist of:

* ``alternate/X.ini``            scheme overrides applied after the theme's schemes
* ``alternate/X.json``           theme.json overrides (read-only in the editor)
* ``alternate/X.muxalt``         a packaged alternative, extracted over the theme on the device
* ``alternate/X/...``            a folder alternative (scheme folders per resolution)
* ``alternate/X_<suffix>...``    companion files (boot logo, reboot/shutdown art...)
* ``alternate/rgb/X/...``        LED (RGB) settings for the alternative

Everything shared by all alternatives (root and resolution schemes, images,
fonts) is *not* copied: a new alternative layers on the same base, so it
renders exactly like its source while only its own files differ.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

INVALID_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def validate_name(project, name: str, existing: list[str], allow: str | None = None) -> str | None:
    """None when ``name`` is usable, otherwise a message."""
    n = name.strip()
    if not n:
        return "Enter a name."
    if INVALID_CHARS.search(n):
        return 'Names cannot contain \\ / : * ? " < > | or control characters.'
    if n.startswith(".") or n.endswith((".", " ")):
        return "Names cannot start with a dot or end with a dot or space."
    if n.lower() == "rgb":
        return "“rgb” is reserved for LED settings."
    if any(n.lower() == e.lower() for e in existing if e != allow):
        return f"An alternative named “{n}” already exists."
    return None


def alternative_files(project, name: str) -> list[str]:
    """Every file that belongs to alternative ``name`` (and nothing shared)."""
    pre_exact = (f"alternate/{name}.", f"alternate/{name}_", f"alternate/{name}/", f"alternate/rgb/{name}/")
    out = []
    for f in project.list_files():
        if f.startswith(pre_exact):
            rest = f[len("alternate/"):]
            # "Blue.ini" belongs to "Blue", but "Blue.Dark.ini" belongs to "Blue.Dark", not "Blue"
            if f.startswith(f"alternate/{name}.") and "/" not in rest and rest.count(".") > name.count(".") + 1:
                continue
            out.append(f)
    return sorted(out)


def _renamed(path: str, old: str, new: str) -> str:
    for pre in (f"alternate/rgb/{old}/", f"alternate/{old}/", f"alternate/{old}.", f"alternate/{old}_"):
        if path.startswith(pre):
            return pre.replace(old, new, 1) + path[len(pre):]
    return path


@dataclass
class NewAlternativePlan:
    name: str
    source: str                      # "" = theme defaults (no alternative)
    source_kind: str                 # ini | muxalt | folder | json | none
    files: dict[str, bytes] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def main_file(self) -> str:
        for f in self.files:
            if f.endswith((".ini", ".muxalt")) and f.count("/") == 1:
                return f
        return next(iter(self.files), "")


EMPTY_INI = (b"; Alternative created by MustardOS Theme Studio.\n"
             b"; Values set here override the theme's own scheme files.\n[background]\n")


def plan_new_alternative(project, name: str, source: str, kinds: dict[str, str]) -> NewAlternativePlan:
    """Start a new alternative from ``source`` (normally the one named in active.txt)."""
    name = name.strip()
    kind = kinds.get(source, "none") if source else "none"
    plan = NewAlternativePlan(name, source if kind != "none" else "", kind)
    if kind == "none":
        plan.files[f"alternate/{name}.ini"] = EMPTY_INI
        plan.notes.append("No alternative was active, so the new one starts from the theme's own settings "
                          "(an INI file with no overrides renders exactly like the theme).")
        return plan
    for f in alternative_files(project, source):
        plan.files[_renamed(f, source, name)] = project.read_bytes(f)
    if kind == "muxalt":
        plan.notes.append(f"“{source}” is a packaged alternative (.muxalt). It was copied as a package so it "
                          "renders identically on the device. Packages are read-only in the editor; to recolour, "
                          "create INI overrides on top of it or rebuild the package.")
    elif kind == "json":
        plan.notes.append(f"“{source}” is defined by theme.json values, which the editor shows read-only.")
    if f"alternate/{name}.ini" not in plan.files and kind in ("folder", "json"):
        plan.files[f"alternate/{name}.ini"] = EMPTY_INI
        plan.notes.append("An empty INI file was added so colours can be changed for this alternative only.")
    return plan


def plan_rename(project, old: str, new: str, active: str) -> dict[str, bytes | None]:
    files: dict[str, bytes | None] = {}
    for f in alternative_files(project, old):
        files[f] = None
        files[_renamed(f, old, new)] = project.read_bytes(f)
    if active == old:
        files["active.txt"] = new.encode("utf-8")
    return files
