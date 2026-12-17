import io
import zipfile
from pathlib import Path

import pytest
from conftest import TEMPLATE, make_theme

from mustard_studio.core import archive
from mustard_studio.core.project import ThemeProject


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for k, v in entries.items():
            zf.writestr(k, v)
    return path


def test_path_traversal_is_skipped(tmp_path):
    z = _zip(tmp_path / "evil.muxthm", {"../evil.txt": b"x", "/abs.txt": b"y", "scheme/global.ini": b"[a]\n"})
    out = tmp_path / "out"
    rep = archive.extract_archive(z, out)
    assert (out / "scheme/global.ini").exists()
    assert not (tmp_path / "evil.txt").exists()
    assert len(rep.skipped) == 2


def test_wrapper_folder_detected_and_stripped(tmp_path):
    z = _zip(tmp_path / "w.zip", {"MyTheme/scheme/global.ini": b"[a]\n", "MyTheme/name.txt": b"My"})
    rep = archive.inspect_archive(z)
    assert rep.wrapper_folder == "MyTheme"
    out = tmp_path / "o"
    archive.extract_archive(z, out)
    assert (out / "name.txt").read_text() == "My"


def test_pack_has_no_wrapping_folder(tmp_path):
    src = make_theme(tmp_path / "t", {"name.txt": "T", "scheme/global.ini": "[a]\n"})
    out = tmp_path / "t.muxthm"
    archive.pack_directory(src, out)
    names = zipfile.ZipFile(out).namelist()
    assert sorted(names) == ["name.txt", "scheme/global.ini"]


def test_overlay_and_save_directory(tmp_path):
    d = make_theme(tmp_path / "t", {"scheme/global.ini": "[grid]\nLOCATION_X = 1\n", "weird/thing.dat": b"\x00\x01"})
    p = ThemeProject.open(d)
    p.ini_set("scheme/global.ini", "grid", "LOCATION_X", "5")
    assert (d / "scheme/global.ini").read_text() == "[grid]\nLOCATION_X = 1\n"   # nothing written yet
    assert p.is_modified()
    p.save()
    assert (d / "scheme/global.ini").read_text() == "[grid]\nLOCATION_X = 5\n"
    assert (d / "weird/thing.dat").read_bytes() == b"\x00\x01"
    assert not p.is_modified()


def test_archive_never_modified_on_open(tmp_path):
    copy = tmp_path / "g.muxthm"
    copy.write_bytes(TEMPLATE.read_bytes())
    before = copy.read_bytes()
    p = ThemeProject.open(copy)
    p.ini_set("scheme/global.ini", "grid", "LOCATION_X", "33")
    assert copy.read_bytes() == before
    p.close()


def test_case_insensitive_lookup(tmp_path):
    d = make_theme(tmp_path / "t", {"640x480/image/Overlay.PNG": b"x"})
    p = ThemeProject.open(d)
    assert p.find_nocase("640x480/image/overlay.png") == "640x480/image/Overlay.PNG"


def test_recovery_roundtrip(tmp_path):
    d = make_theme(tmp_path / "t", {"scheme/global.ini": "[a]\nK = 1\n"})
    p = ThemeProject.open(d)
    p.ini_set("scheme/global.ini", "a", "K", "2")
    p.write_bytes("new.txt", b"hello")
    p.write_recovery(tmp_path / "rec")
    q = ThemeProject.from_recovery(tmp_path / "rec")
    assert q.read_bytes("new.txt") == b"hello"
    assert q.get_ini("scheme/global.ini").get("a", "K") == "2"


def test_create_from_template(tmp_path):
    p = ThemeProject.create_from_template(TEMPLATE, tmp_path / "proj", "Fresh", author="Me", version="2.0",
                                          resolutions=["720x720", "640x480"])
    assert p.project_file.exists()
    assert (p.root / "name.txt").read_text() == "Fresh"
    assert (p.root / "720x720").is_dir() and not (p.root / "1280x720").exists()
    # authentic template content kept
    assert (p.root / "scheme/global.ini").read_bytes() == zipfile.ZipFile(TEMPLATE).read("scheme/global.ini")
