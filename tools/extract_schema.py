"""Extract the scheme field table (section, key, type, min/max, default) from MustardOS frontend theme.c.

    python tools/extract_schema.py <frontend>/common/display/theme.c mustard_studio/core/data/scheme_fields.json

``tools/sync_frontend.py`` uses :func:`extract` too.
"""
import json
import re
import sys


def extract(src: str) -> list[dict]:
    init = src[src.index("void init_theme_config"):src.index("typedef enum { theme_int")]
    defaults = {}
    for m in re.finditer(r"theme->([\w\.\[\]]+)\s*=\s*([^;]+);", init):
        defaults[m.group(1)] = m.group(2).strip()
    for m in re.finditer(r'snprintf\(theme->([\w\.]+),\s*MAX_BUFFER_SIZE,\s*"%s",\s*"([^"]*)"\)', init):
        defaults[m.group(1)] = '"' + m.group(2) + '"'
    start = src.index("static const theme_field theme_fields[]")
    table = src[start:src.index("// clang-format on", start)]
    fields = []
    comment = ""
    for line in table.splitlines():
        c = re.match(r"\s*//\s*(.*)", line)
        if c:
            comment = c.group(1).strip()
            continue
        m = re.match(r'\s*\{"(\w+)",\s*"(\w+)",\s*THEME_OFF\(([\w\.\[\]]+)\),\s*theme_(\w+)'
                     r'(?:,\s*(\d+),\s*(-?\d+),\s*(\d+),\s*(-?\d+))?\}', line)
        if not m:
            continue
        sec, key, member, typ = m.group(1), m.group(2), m.group(3), m.group(4)
        raw = defaults.get(member)
        d = None
        if raw is not None:
            if raw.startswith('"'):
                d = raw.strip('"')
            elif re.fullmatch(r"0x[0-9A-Fa-f]+", raw):
                d = raw[2:].upper().rjust(6, "0")
            elif re.fullmatch(r"-?\d+(\.\d+)?f?", raw):
                d = raw.rstrip("f")
        f = {"section": sec, "key": key, "type": typ, "group": comment}
        if d is not None:
            f["default"] = d
        elif raw is not None:
            f["default_expr"] = raw
        if m.group(5) == "1":
            f["min"] = int(m.group(6))
        if m.group(7) == "1":
            f["max"] = int(m.group(8))
        fields.append(f)
    return fields


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8", errors="replace") as fh:
        fields = extract(fh.read())
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as fh:
        json.dump(fields, fh, indent=1)
    print(len(fields), "fields;", sum(1 for f in fields if "default" in f), "with literal defaults")
