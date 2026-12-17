import os
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    # Qt's offscreen platform on Windows finds no fonts unless told where they are; its fallback glyphs
    # measure about twice as wide as Segoe UI, which breaks the narrow-panel tests.
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

TEMPLATE = ROOT / "resources" / "templates" / "MustardOS-Grid.muxthm"
EXAMPLES = os.environ.get("MTS_EXAMPLE_THEMES", "")


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.setenv("MTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("MTS_SETTINGS_FILE", str(tmp_path / "settings.ini"))


@pytest.fixture
def grid_dir(tmp_path):
    d = tmp_path / "grid"
    with zipfile.ZipFile(TEMPLATE) as zf:
        zf.extractall(d)
    return d


def make_theme(base: Path, files: dict[str, str | bytes]) -> Path:
    for rel, data in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)
    return base


def example_themes():
    if not EXAMPLES or not Path(EXAMPLES).is_dir():
        return []
    return sorted(p for p in Path(EXAMPLES).iterdir() if p.suffix.lower() in (".zip", ".muxthm") or p.is_dir())
