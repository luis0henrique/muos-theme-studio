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
    # the UI tests written before 0.12 drive the Advanced workspace; Simple-workspace tests switch explicitly
    from PySide6.QtCore import QSettings
    QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat).setValue("workspace", '"advanced"')


@pytest.fixture(autouse=True)
def _answer_questions(monkeypatch):
    """A question box would wait for a click forever: answer with its main button."""
    from mustard_studio.ui import ask
    monkeypatch.setattr(ask, "confirm", lambda *a, **k: True)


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


# Real themes for the feature-status checks, at pinned commits: (repository, commit, folder of the theme)
REAL_THEMES = {
    "MustardOS": ("MustardOS/internal", "8c921b491b0ccb568a19611502e31bc93ecc0dbf", "share/theme/MustardOS"),
    "Aurora": ("MustardOS/theme", "dea80b6af3a5ee8eea4c7cc7ee99ab217126a272", "current/Aurora"),
    "GbOS": ("MustardOS/theme", "dea80b6af3a5ee8eea4c7cc7ee99ab217126a272", "current/GbOS"),
    "MuxRemix-Grid": ("MustardOS/theme", "dea80b6af3a5ee8eea4c7cc7ee99ab217126a272", "current/MuxRemix-Grid"),
}


@pytest.fixture(scope="session")
def real_theme(tmp_path_factory):
    """Path of a real theme: from MTS_EXAMPLE_THEMES (a folder holding it), or with MTS_EXAMPLE_THEMES=github
    downloaded at its pinned commit into a temporary folder (git sparse checkout; nothing is kept)."""
    import subprocess
    cache: dict[str, Path] = {}

    def get(name: str) -> Path:
        if EXAMPLES and EXAMPLES != "github" and (Path(EXAMPLES) / name).is_dir():
            return Path(EXAMPLES) / name
        if EXAMPLES != "github":
            pytest.skip("set MTS_EXAMPLE_THEMES to a folder of themes, or to 'github' to download them")
        repo, commit, folder = REAL_THEMES[name]
        if (repo, commit) not in cache:
            dest = tmp_path_factory.mktemp(repo.split("/")[1])
            git = ["git", "-C", str(dest), "-c", "core.longpaths=true", "-c", "core.autocrlf=false"]
            subprocess.run(["git", "init", "-q", str(dest)], check=True)
            subprocess.run(git + ["remote", "add", "origin", f"https://github.com/{repo}.git"], check=True)
            subprocess.run(git + ["sparse-checkout", "set", "--no-cone"]
                           + [f"/{f}/" for r, c, f in REAL_THEMES.values() if (r, c) == (repo, commit)], check=True)
            subprocess.run(git + ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit], check=True)
            subprocess.run(git + ["checkout", "-q", "FETCH_HEAD"], check=True)
            cache[(repo, commit)] = dest
        return cache[(repo, commit)] / folder

    return get
