#!/usr/bin/env python3
"""Refresh bundled data from MustardOS repository checkouts.

    git clone --depth 1 https://github.com/MustardOS/frontend
    git clone --depth 1 https://github.com/MustardOS/internal
    python tools/update_bundled.py ../frontend ../internal

Updates the scheme key table, the fallback glyphs, the default font and the English UI strings.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(frontend: str, internal: str) -> None:
    fe, it = Path(frontend), Path(internal)
    subprocess.check_call([sys.executable, str(ROOT / "tools" / "extract_schema.py"),
                           str(fe / "common/display/theme.c"), str(ROOT / "mustard_studio/core/data/scheme_fields.json")])
    dst = ROOT / "resources/bundled/MustardOS"
    shutil.rmtree(dst / "glyph", ignore_errors=True)
    shutil.copytree(it / "share/theme/MustardOS/glyph", dst / "glyph")
    for f in ("name.txt", "version.txt", "credits.txt"):
        shutil.copy2(it / "share/theme/MustardOS" / f, dst / f)
    shutil.copy2(it / "share/font/internal/Noto Sans.ttf", ROOT / "resources/bundled/font/Noto Sans.ttf")
    lang = json.loads((it / "share/language/English.json").read_text(encoding="utf-8"))
    keep = {k: lang[k] for k in ("generic", "muxlaunch", "muxplore", "muxconfig", "muxinfo", "muxapp",
                                 "muxcollect", "muxhistory") if k in lang}
    (ROOT / "mustard_studio/core/data/lang_en.json").write_text(json.dumps(keep, indent=1, ensure_ascii=False),
                                                                encoding="utf-8")
    rev = []
    for name, repo in (("internal", it), ("frontend", fe)):
        out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H %cd"], capture_output=True,
                             text=True).stdout.strip()
        rev.append(f"{name} {out}")
    (ROOT / "resources/bundled/SOURCE.txt").write_text("\n".join(rev) + "\n", encoding="utf-8")
    print("Bundled data updated.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
