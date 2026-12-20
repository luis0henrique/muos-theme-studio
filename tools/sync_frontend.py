#!/usr/bin/env python3
"""Regenerate the editor's MustardOS facts from the MustardOS frontend sources.

    python tools/sync_frontend.py                  # download github.com/MustardOS/frontend (main), update the data
    python tools/sync_frontend.py --ref <commit>   # the same, for a given branch, tag or commit
    python tools/sync_frontend.py --check          # change nothing; exit 1 if the data is out of date
    python tools/sync_frontend.py <checkout>       # use a local frontend checkout instead of downloading

Without a local checkout the sources are downloaded as a GitHub archive into a temporary folder that is deleted
afterwards, so nothing is kept outside the project.  Reads only the C sources; nothing is compiled or executed.
Writes:

* ``mustard_studio/core/data/frontend_facts.json``: screens (with titles), interface sound names, menu style
  keys, theme style-tweak keys and ``layout/<screen>.json`` keys, plus the frontend commit it came from;
* ``mustard_studio/core/data/scheme_fields.json``: the scheme key table (same extractor as
  ``tools/extract_schema.py``);
* ``mustard_studio/core/data/catalogue_systems.json`` (download mode only): the MustardOS system names
  (``catalogue`` in MustardOS/internal ``share/info/manifest/core.json``, at ``--systems-ref``), which the editor
  uses to check catalogue picture names;
* ``mustard_studio/core/data/theme_json_paths.json`` (download mode only): where the official MustardOS theme
  (MustardOS/internal, share/theme/MustardOS/theme.json) puts each key, used when the editor adds a key to a
  theme.json.

Run it before every release (``--check`` is meant for CI) so the editor follows firmware changes.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "mustard_studio" / "core" / "data"
FACTS_FILE = DATA / "frontend_facts.json"
SCHEMA_FILE = DATA / "scheme_fields.json"
PATHS_FILE = DATA / "theme_json_paths.json"
OFFICIAL_THEME_JSON = "https://raw.githubusercontent.com/MustardOS/internal/{ref}/share/theme/MustardOS/theme.json"
SYSTEMS_FILE = DATA / "catalogue_systems.json"
CORE_MANIFEST = "https://raw.githubusercontent.com/MustardOS/internal/{ref}/share/info/manifest/core.json"
# newest public release; the development branch keeps its system list elsewhere
SYSTEMS_REF = "2606.0_Andromeda"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_schema import extract as extract_schema  # noqa: E402


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def c_string_array(src: str, name: str) -> list[str]:
    """Strings of a C array initialiser such as ``const char *const name[N] = {"a", "b"};``."""
    m = re.search(r"\b" + re.escape(name) + r"\s*\[[^\]]*\]\s*=\s*\{(.*?)\};", strip_comments(src), re.S)
    if not m:
        raise ValueError(f"array {name!r} not found")
    return re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1))


# ----------------------------------------------------------------------------------------------- screens

def parse_screens(module_dir: Path) -> list[str]:
    """Screen ids: the name each ``module/mux*.c`` passes to ``init_module`` (theme.c then loads
    ``scheme/<id>.ini``).  ``init_module(__func__)`` inside ``mux<name>_main`` means ``mux<name>``."""
    out = set()
    for p in sorted(module_dir.glob("mux*.c")):
        src = strip_comments(read(p))
        out.update(re.findall(r'init_module\(\s*"(\w+)"\s*\)', src))
        if re.search(r"init_module\(\s*__func__\s*\)", src) and \
                re.search(r"\b" + re.escape(p.stem) + r"_main\s*\(", src):
            out.add(p.stem)
    return sorted(out)


def parse_titles(language_c: str) -> dict[str, str]:
    """``{"muxapp", LANG_OFF(muxapp.title), lang_specific, "Applications"}`` → {"muxapp": "Applications"}."""
    return {m.group(1): m.group(2) for m in re.finditer(
        r'\{\s*"(\w+)"\s*,\s*LANG_OFF\(\s*\1\.title\s*\)\s*,\s*\w+\s*,\s*"((?:[^"\\]|\\.)*)"\s*\}', language_c)}


# ------------------------------------------------------------------------------------------------ sounds

def parse_sounds(audio_c: str) -> list[str]:
    return c_string_array(audio_c, "snd_names")


# ----------------------------------------------------------------------------------------- menu styles

def parse_menu_styles(menu_style_c: str) -> list[str]:
    keys = c_string_array(menu_style_c, "style_keys")
    return [k for k in keys if k != "theme"]  # index 0 means "use the theme's choice", not a style


def parse_tweaks(tweak_c: str) -> dict:
    """Keys of theme.json ``modules.muxlaunch.styles.<style>`` (style/tweak.c)."""
    src = strip_comments(tweak_c)
    arrays = {name: c_string_array(src, name) for name in re.findall(
        r"\bconst\s+char\s*\*\s*const\s+(\w+)\s*\[", src)}
    numbers = arrays.get("style_number_keys", [])
    offsets = arrays.get("style_tweak_keys", [])
    cascade = arrays.get("style_cascade_keys", [])
    items = arrays.get("item_keys", [])
    motions = arrays.get("motions", [])
    root = sorted(set(re.findall(r'json_object_get\(\s*root\s*,\s*"(\w+)"\s*\)', src)) - {"modules"})
    return {"numbers": numbers, "objects": root, "cascade": cascade, "offsets": offsets,
            "items": items, "motions": motions}


# --------------------------------------------------------------------------------------- layout JSON

_GET = r'(?:layout_value|json_object_get|orbit_value)\(\s*(\w+)\s*,\s*"(\w+)"'


def parse_layout(sources: dict[str, str]) -> dict:
    """Keys read from ``layout/<screen>.json`` (grid_layout.c, grid_motion.c, mascot.c, cell_art.c).

    ``entry`` keys may be set per item (or per slot); ``root`` keys only at the top level.  String keys
    get the values the frontend compares against."""
    entry, root, enums = set(), set(), {}
    for src in sources.values():
        src = strip_comments(src)
        var_key: dict[str, str] = {}
        for m in re.finditer(r'(?:struct\s+json\s+)?(\w+)\s*=\s*(?:\w+\s*\?\s*)?json_object_get\(\s*[^,]+,\s*"(\w+)"\s*\)',
                             src):
            var_key.setdefault(m.group(1), m.group(2))
        for m in re.finditer(_GET, src):
            var, key = m.groups()
            if var == "entry":
                entry.add(key)
            elif var in ("root", "launch", "modules"):
                root.add(key)
        for m in re.finditer(r'layout_flag\(\s*entry\s*,\s*root\s*,\s*"(\w+)"', src):
            entry.add(m.group(1)); root.add(m.group(1))
        for m in re.finditer(r'layout_number\(\s*"(\w+)"', src):
            root.add(m.group(1))
        for m in re.finditer(r'json_object_get\(\s*json_parse\(\s*\w+\s*\)\s*,\s*"(\w+)"\s*\)', src):
            root.add(m.group(1))
        for m in re.finditer(r'json_string_compare\(\s*(\w+)\s*,\s*"(\w+)"\s*\)', src):
            key = var_key.get(m.group(1), m.group(1))
            enums.setdefault(key, set()).add(m.group(2))
    root -= {"items", "slots"}
    enums = {k: sorted(v) for k, v in sorted(enums.items()) if k in entry | root}
    return {"modes": sorted(enums.pop("mode", ["items", "slots"])), "root": sorted(root - entry),
            "entry": sorted(entry), "values": enums}


# ------------------------------------------------------------------------------------------------- main

def git_commit(repo: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%h %cs"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


REPO = "MustardOS/frontend"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "mustard-theme-studio-sync"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


@contextmanager
def downloaded_frontend(ref: str):
    """Yield ``(folder, "<short sha> <date>")`` for ``ref`` of MustardOS/frontend, unpacked in a temp folder."""
    info = json.loads(_get(f"https://api.github.com/repos/{REPO}/commits/{ref}"))
    sha, date = info["sha"], info["commit"]["committer"]["date"][:10]
    print(f"downloading {REPO} {sha[:7]} ({date}) ...")
    with tempfile.TemporaryDirectory(prefix="mts-frontend-") as tmp:
        archive = Path(tmp) / "frontend.tar.gz"
        archive.write_bytes(_get(f"https://codeload.github.com/{REPO}/tar.gz/{sha}"))
        out = Path(tmp) / "src"
        with tarfile.open(archive) as tar:
            # only the C sources are needed; "data" filter refuses links and paths outside ``out``
            members = [m for m in tar.getmembers() if m.isdir() or m.name.endswith((".c", ".h"))]
            tar.extractall(out, members=members, filter="data")
        (top,) = out.iterdir()
        yield top, f"{sha[:7]} {date}"


def build_facts(fe: Path, commit: str | None = None) -> dict:
    nav = fe / "common" / "ui" / "nav"
    screens = parse_screens(fe / "module")
    titles = parse_titles(read(fe / "common" / "display" / "language.c"))
    layout_sources = {p.name: read(p) for p in (nav / "grid_layout.c", nav / "grid_motion.c", nav / "mascot.c",
                                                 nav / "cell_art.c") if p.exists()}
    return {
        "frontend_commit": commit or git_commit(fe),
        "screens": {s: titles.get(s, "") for s in screens},
        "sounds": parse_sounds(read(fe / "common" / "platform" / "audio.c")),
        "menu_styles": parse_menu_styles(read(nav / "menu_style.c")),
        "style_tweaks": parse_tweaks(read(nav / "style" / "tweak.c")),
        "layout_json": parse_layout(layout_sources),
    }


def diff_facts(old: dict, new: dict) -> list[str]:
    lines = []
    for key in sorted(set(old) | set(new)):
        a, b = old.get(key), new.get(key)
        if a == b or key == "frontend_commit":
            continue
        if isinstance(a, (list, dict)) and isinstance(b, (list, dict)):
            sa, sb = set(a), set(b)
            if sb - sa:
                lines.append(f"  {key}: + {', '.join(sorted(map(str, sb - sa)))}")
            if sa - sb:
                lines.append(f"  {key}: - {', '.join(sorted(map(str, sa - sb)))}")
            if sa == sb:
                lines.append(f"  {key}: contents changed")
        else:
            lines.append(f"  {key}: {a!r} -> {b!r}")
    return lines


def diff_schema(old: list[dict], new: list[dict]) -> list[str]:
    ok = {(f["section"], f["key"]): f for f in old}
    nk = {(f["section"], f["key"]): f for f in new}
    lines = [f"  + [{s}] {k}" for s, k in sorted(nk.keys() - ok.keys())]
    lines += [f"  - [{s}] {k}" for s, k in sorted(ok.keys() - nk.keys())]
    lines += [f"  ~ [{s}] {k}" for s, k in sorted(nk.keys() & ok.keys()) if nk[(s, k)] != ok[(s, k)]]
    return lines


def dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("frontend", type=Path, nargs="?",
                    help="a local MustardOS/frontend checkout (default: download it from GitHub)")
    ap.add_argument("--ref", default="main", help="branch, tag or commit to download (default: main)")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when the data files are stale")
    ap.add_argument("--systems-ref", default=SYSTEMS_REF,
                    help=f"MustardOS/internal tag or branch for the system names (default: {SYSTEMS_REF})")
    args = ap.parse_args(argv)
    if args.frontend is None:
        try:
            with downloaded_frontend(args.ref) as (fe, commit):
                rc = sync(fe, commit, args.check)
            return max(rc, sync_paths(args.check), sync_systems(args.check, args.systems_ref))
        except OSError as e:
            print(f"could not download {REPO} {args.ref}: {e}", file=sys.stderr)
            return 2
    if not (args.frontend / "common" / "display" / "theme.c").exists():
        ap.error(f"{args.frontend} does not look like a MustardOS frontend checkout")
    return sync(args.frontend, None, args.check)


def sync_paths(check: bool, ref: str = "main") -> int:
    """Regenerate theme_json_paths.json from the official theme's theme.json."""
    sys.path.insert(0, str(ROOT))
    from mustard_studio.core.json_document import build_conventions
    from mustard_studio.core.scheme_schema import load_schema
    paths = build_conventions(json.loads(_get(OFFICIAL_THEME_JSON.format(ref=ref))), load_schema())
    old = json.loads(PATHS_FILE.read_text(encoding="utf-8")) if PATHS_FILE.exists() else {}
    print("theme_json_paths.json: " + ("up to date" if old == paths else "changed"))
    if old == paths:
        return 0
    if check:
        return 1
    PATHS_FILE.write_text(json.dumps(paths, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


def parse_systems(core_json: dict, ref: str) -> dict:
    """MustardOS system names from core.json: every entry's ``catalogue`` value, sorted case-insensitively, and
    the folder names MustardOS recognises for each (``friendly``: lower case, letters and digits only)."""
    sys.path.insert(0, str(ROOT))
    from mustard_studio.core.catalogue import parse_core_json
    systems = parse_core_json(core_json)
    return {"source": f"MustardOS/internal {ref} share/info/manifest/core.json",
            "systems": sorted(systems, key=str.lower),
            "friendly": {n: systems[n] for n in sorted(systems, key=str.lower) if systems[n]}}


def sync_systems(check: bool, ref: str = SYSTEMS_REF) -> int:
    """Regenerate catalogue_systems.json from MustardOS/internal's core manifest."""
    try:
        new = parse_systems(json.loads(_get(CORE_MANIFEST.format(ref=ref))), ref)
    except (OSError, ValueError) as e:
        print(f"catalogue_systems.json: could not read core.json at {ref} ({e}); kept as it is")
        return 0
    old = json.loads(SYSTEMS_FILE.read_text(encoding="utf-8")) if SYSTEMS_FILE.exists() else {}
    added = sorted(set(new["systems"]) - set(old.get("systems", [])))
    removed = sorted(set(old.get("systems", [])) - set(new["systems"]))
    print(f"catalogue_systems.json: {len(new['systems'])} systems at {ref}, "
          + ("up to date" if old == new else f"+{len(added)} -{len(removed)}"))
    if old == new:
        return 0
    if check:
        return 1
    SYSTEMS_FILE.write_text(dump(new), encoding="utf-8", newline="\n")
    return 0


def sync(fe: Path, commit: str | None, check: bool) -> int:
    facts = build_facts(fe, commit)
    schema = extract_schema(read(fe / "common" / "display" / "theme.c"))
    old_facts = json.loads(FACTS_FILE.read_text(encoding="utf-8")) if FACTS_FILE.exists() else {}
    old_schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) if SCHEMA_FILE.exists() else []

    print(f"frontend {facts['frontend_commit']}: {len(facts['screens'])} screens, {len(facts['sounds'])} sounds, "
          f"{len(facts['menu_styles'])} menu styles, {len(schema)} scheme keys")
    fd, sd = diff_facts(old_facts, facts), diff_schema(old_schema, schema)
    for title, lines in (("frontend_facts.json", fd), ("scheme_fields.json", sd)):
        print(f"{title}: " + ("up to date" if not lines else f"{len(lines)} change(s)"))
        for line in lines:
            print(line)
    stale = bool(fd or sd)
    if check:
        return 1 if stale else 0
    DATA.mkdir(parents=True, exist_ok=True)
    FACTS_FILE.write_text(dump(facts), encoding="utf-8", newline="\n")
    if sd:
        SCHEMA_FILE.write_text(json.dumps(schema, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
