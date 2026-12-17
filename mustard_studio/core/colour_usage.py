"""Which colours a theme uses, where, and how to change them in bulk (Qt-free).

Only keys whose schema type is a colour (``hex``) are considered, so numbers
that merely look alike (0, 255, 18...) are never grouped. Values are read
through the resolver, i.e. with the theme's real inheritance (global ->
default -> screen -> alternative) for the selected resolution and alternative.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .display_names import friendly_name


@dataclass
class ColourUse:
    section: str
    key: str
    hexv: str                         # RRGGBB, upper case
    path: str | None                  # defining file; None = built-in default
    editable: bool
    modules: set[str] = field(default_factory=set)

    @property
    def ident(self) -> tuple[str, str]:
        return self.section, self.key

    @property
    def name(self) -> str:
        return friendly_name(self.key)

    @property
    def inherited(self) -> bool:
        return self.path is None


def _hex(value) -> str:
    return f"{int(value) & 0xFFFFFF:06X}"


def collect(resolver, modules: list[str], include_defaults: bool = False) -> dict[str, list[ColourUse]]:
    """{RRGGBB: [ColourUse]} for the given screens. One entry per (key, defining file)."""
    found: dict[tuple[str, str, str | None, str], ColourUse] = {}
    for module in modules:
        for (sec, key), e in resolver.effective(module).items():
            if not e.field.is_colour or e.value is None:
                continue
            if e.layer is None and not include_defaults:
                continue
            path = e.layer.path if e.layer else None
            hv = _hex(e.value)
            use = found.setdefault((sec, key, path, hv),
                                   ColourUse(sec, key, hv, path, bool(e.layer and e.layer.editable)))
            use.modules.add(module)
    groups: dict[str, list[ColourUse]] = {}
    for use in found.values():
        groups.setdefault(use.hexv, []).append(use)
    for uses in groups.values():
        uses.sort(key=lambda u: (u.section, u.key, u.path or ""))
    return groups


def hue_key(hexv: str) -> tuple:
    import colorsys
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return (0 if s < 0.12 else 1, round(h, 3) if s >= 0.12 else 0, l)


@dataclass
class ReplaceRow:
    use: ColourUse
    path: str | None                  # file that will be written; None = cannot be written
    note: str = ""


def plan_replace(resolver, uses: list[ColourUse], mode: str, target_for, alt_file: str | None = None,
                 all_modules: list[str] | None = None) -> list[ReplaceRow]:
    """Decide which file each change goes to.

    mode "source": write where the value is defined (the file shown in "Defined in");
                   built-in defaults get an override where the editor's write policy puts it.
    mode "alternative": write overrides into ``alt_file`` (the previewed INI alternative) so
                   other alternatives are not affected.
    """
    rows: list[ReplaceRow] = []
    for u in uses:
        if mode == "alternative" and alt_file:
            note = ""
            if all_modules:
                other = {m for m in all_modules
                         if (e := resolver.effective(m).get(u.ident)) is not None and e.value is not None
                         and _hex(e.value) != u.hexv}
                if other:
                    note = f"also overrides {len(other)} screen(s) that use another colour for this key"
            rows.append(ReplaceRow(u, alt_file, note))
        elif u.path is None:
            rows.append(ReplaceRow(u, target_for(u.section, u.key), "built-in default: an override is created"))
        elif not u.editable:
            rows.append(ReplaceRow(u, None, "read-only source (packaged alternative or theme.json)"))
        else:
            rows.append(ReplaceRow(u, u.path))
    return rows
