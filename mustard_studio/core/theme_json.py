"""Read-only support for the newer ``theme.json`` scheme format.

Port of frontend/common/display/theme_json.c: every object group is flattened
into ``a_b_c`` names, then each scheme key is looked up either exactly or by
its lower-case name with the section prefix removed (e.g. ``[background]
BACKGROUND_GRADIENT_COLOR`` -> ``background.gradient.color``).

The editor reads theme.json so themes that use it preview correctly, but it
edits only INI files (documented limitation).
"""
from __future__ import annotations

from .scheme_schema import Schema

_PREFIXES = {"navigation": "nav_", "keyboard": "osk_", "notification": "msg_",
             "charging": "charger_", "date": "datetime_"}


def _flatten(node: dict, path: str = "", depth: int = 0, out: list | None = None) -> list:
    out = [] if out is None else out
    for k, v in node.items():
        name = f"{path}_{k}" if path else str(k)
        if isinstance(v, dict):
            _flatten(v, name, depth + 1, out)
        else:
            out.append((name, depth, v))
    return out


def _stripped(section: str, key: str) -> str:
    name = key.lower()
    prefix = _PREFIXES.get(section, f"{section}_")
    return name[len(prefix):] if name.startswith(prefix) and len(name) > len(prefix) else name


def _to_text(value, typ: str) -> str | None:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        if typ == "hex":
            return f"{int(value):06X}"
        return str(int(value)) if typ in ("int", "uint") else str(value)
    if isinstance(value, str):
        if typ == "hex":
            digits = value[1:] if value.startswith("#") else value
            if digits[:2].lower() == "0x":
                digits = digits[2:]
            return digits.upper()
        if typ in ("int", "uint"):
            digits = value[1:] if value.startswith("#") else value
            try:
                return str(int(digits))
            except ValueError:
                return None
        return value
    return None


def _scheme_group_values(scheme: dict, schema: Schema, out: dict) -> None:
    for section in schema.sections():
        group = scheme.get(section)
        if not isinstance(group, dict):
            continue
        entries = sorted(_flatten(group), key=lambda e: (e[0], e[1]))
        index: dict[str, tuple[int, object]] = {}
        for name, depth, value in entries:
            index.setdefault(name, (depth, value))
        for f in schema.in_section(section):
            hit = index.get(f.key)
            if not (hit and hit[0] == 0):
                hit = index.get(_stripped(section, f.key))
            if hit is None:
                continue
            text = _to_text(hit[1], f.type)
            if text is not None:
                out[(section, f.key)] = text


def json_scheme_values(root: dict, module: str, schema: Schema) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    if not isinstance(root, dict):
        return out
    scheme = root.get("scheme")
    if isinstance(scheme, dict):
        _scheme_group_values(scheme, schema, out)
    mod = root.get("modules", {}).get(module, {}) if isinstance(root.get("modules"), dict) else {}
    if isinstance(mod, dict) and isinstance(mod.get("scheme"), dict):
        _scheme_group_values(mod["scheme"], schema, out)
    return out
