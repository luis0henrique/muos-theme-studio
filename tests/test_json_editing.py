"""Phase 1: lossless theme.json editing, JSON write targets and shadowed-write detection."""
import difflib
import json
import shutil
from pathlib import Path

import pytest
from conftest import make_theme

from mustard_studio.core.json_document import JsonDocument, json_value, new_scheme_path, parse, split_target
from mustard_studio.core.project import ThemeProject
from mustard_studio.core.resolver import ALL_THEME_JSON, ThemeResolver
from mustard_studio.core.theme_json import json_scheme_values
from mustard_studio.core.scheme_schema import load_schema

OFFICIAL = Path(__file__).resolve().parent / "fixtures" / "mustardos_official"
OFFICIAL_JSON = sorted(OFFICIAL.rglob("*.json"))


def official_project(tmp_path) -> ThemeProject:
    dest = tmp_path / "MustardOS"
    shutil.copytree(OFFICIAL, dest)
    return ThemeProject.open(dest)


def changed_lines(before: bytes, after: bytes) -> list[str]:
    diff = difflib.unified_diff(before.decode().splitlines(), after.decode().splitlines(), n=0, lineterm="")
    return [line for line in diff if line[:1] in "+-" and not line.startswith(("+++", "---"))]


# ------------------------------------------------------------------ document
@pytest.mark.parametrize("path", OFFICIAL_JSON, ids=lambda p: p.relative_to(OFFICIAL).as_posix())
def test_official_json_round_trips_byte_identical(path):
    data = path.read_bytes()
    doc = JsonDocument.from_bytes(data)
    assert doc.to_bytes() == data
    assert doc.data() == json.loads(data)


def test_round_trip_keeps_crlf_bom_and_odd_spacing():
    data = b'\xef\xbb\xbf{\r\n\t"scheme" : {"header":{ "text" :"#ffffff" } },\r\n\t"x": [1, 2.50, true, null]\r\n}'
    doc = JsonDocument.from_bytes(data)
    assert doc.to_bytes() == data
    doc.set_scheme("header", "HEADER_TEXT", "00ff00", "hex")
    assert doc.to_bytes() == data.replace(b'"#ffffff"', b'"#00FF00"')


def test_invalid_json_is_rejected():
    with pytest.raises(ValueError):
        JsonDocument('{"a": 1,}')
    with pytest.raises(ValueError):
        JsonDocument('[1, 2]')


def test_set_and_remove_restore_the_original_text():
    text = (OFFICIAL / "alternate" / "Blue.json").read_text(encoding="utf-8")
    doc = JsonDocument(text)
    doc.set_scheme("header", "HEADER_TEXT", "FF0000", "hex")                 # new key in an existing group
    doc.set_scheme("grid", "CELL_ANIMATION_TIME", "200", "int")              # reuses the "cell" group
    doc.set_scheme("misc", "MENU_STYLE", "3", "int", module="muxlaunch")      # new screen section
    data = json.loads(doc.text)
    assert data["scheme"]["header"]["text"] == "#FF0000"
    assert data["scheme"]["grid"]["cell"]["animation_time"] == 200
    assert data["modules"]["muxlaunch"]["scheme"]["misc"]["menu_style"] == 3
    # the frontend's reader finds every new value where it was written
    vals = json_scheme_values(data, "muxlaunch", load_schema())
    assert vals[("header", "HEADER_TEXT")] == "FF0000"
    assert vals[("grid", "CELL_ANIMATION_TIME")] == "200"
    assert vals[("misc", "MENU_STYLE")] == "3"
    doc.remove_scheme("misc", "MENU_STYLE", module="muxlaunch")
    doc.remove_scheme("grid", "CELL_ANIMATION_TIME")
    doc.remove_scheme("header", "HEADER_TEXT")
    assert doc.text == text


def test_writes_go_where_the_frontend_reads():
    doc = JsonDocument('{\n  "scheme": {\n    "list": {\n      "LIST_DEFAULT_RADIUS": 3,\n'
                       '      "default": {\n        "radius": 9\n      }\n    }\n  }\n}\n')
    # an exact top-level key wins over the nested spelling (theme_json_index_lookup)
    assert doc.scheme_path("list", "LIST_DEFAULT_RADIUS") == ["scheme", "list", "LIST_DEFAULT_RADIUS"]
    doc.set_scheme("list", "LIST_DEFAULT_RADIUS", "5", "int")
    assert json.loads(doc.text)["scheme"]["list"]["default"]["radius"] == 9
    assert json.loads(doc.text)["scheme"]["list"]["LIST_DEFAULT_RADIUS"] == 5


def test_new_key_paths_follow_the_official_theme_then_existing_groups():
    assert new_scheme_path(None, "background", "BACKGROUND_GRADIENT_COLOR") == ["gradient", "color"]
    group = parse('{"cell": {"focus": {}}}')
    assert new_scheme_path(group, "grid", "CELL_FOCUS_GLOW_WIDTH") == ["cell", "focus", "glow_width"]
    assert new_scheme_path(None, "grid", "CELL_FOCUS_GLOW_WIDTH") == ["cell_focus_glow_width"]


def test_json_value_keeps_the_existing_style():
    assert json_value("05a3e6", "hex") == "#05A3E6"
    assert json_value("05A3E6", "hex", 0x112233) == 0x05A3E6
    assert json_value("05A3E6", "hex", "0x112233") == "0x05A3E6"
    assert json_value("12", "int") == 12
    assert json_value("Mustard", "str") == "Mustard"


def test_split_target():
    assert split_target("640x480/theme.json#modules/muxlaunch") == ("640x480/theme.json", "muxlaunch")
    assert split_target("scheme/default.ini") == ("scheme/default.ini", None)


# ------------------------------------------------------------------ resolver
def test_json_layers_are_editable_and_split_by_screen(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "theme.json": json.dumps({"scheme": {"header": {"text": "#111111"}},
                                  "modules": {"muxlaunch": {"scheme": {"header": {"text": "#222222"}}}}}),
    }))
    r = ThemeResolver(p, 640, 480)
    kinds = [(layer.kind, layer.path, layer.editable) for layer in r.layers("muxlaunch")]
    assert kinds == [("theme.json", "theme.json", True),
                     ("theme.json (screen)", "theme.json#modules/muxlaunch", True)]
    assert r.effective("muxlaunch")[("header", "HEADER_TEXT")].raw == "222222"
    assert r.effective("muxplore")[("header", "HEADER_TEXT")].raw == "111111"
    # smart target: where the value is defined, including the screen section
    assert r.edit_target("muxlaunch", "header", "HEADER_TEXT") == "theme.json#modules/muxlaunch"
    # a JSON-only theme keeps new values in theme.json instead of creating INI files
    assert r.edit_target("muxlaunch", "footer", "FOOTER_TEXT") == "theme.json"
    assert r.edit_target("muxlaunch", "footer", "FOOTER_TEXT", "json-screen") == "theme.json#modules/muxlaunch"


def test_resolution_theme_json_is_the_target_and_all_expands(tmp_path):
    p = official_project(tmp_path)
    r = ThemeResolver(p, 720, 720)
    assert r.json_file() == "720x720/theme.json"
    assert r.edit_target("muxlaunch", "header", "HEADER_TEXT", "json") == "720x720/theme.json"
    assert r.edit_target("muxlaunch", "header", "HEADER_TEXT", "json-all") == ALL_THEME_JSON
    files = r.expand_target(ALL_THEME_JSON)
    assert "theme.json" in files and "720x720/theme.json" in files and len(files) == 10


def test_shadowed_ini_write_is_detected(tmp_path):
    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/default.ini": "[header]\nHEADER_TEXT = FFFFFF\n",
        "theme.json": json.dumps({"scheme": {"header": {"text": "#000000"}}}),
    }))
    r = ThemeResolver(p, 640, 480)
    hidden = r.shadowing_layers("muxlaunch", "header", "HEADER_TEXT", "scheme/default.ini")
    assert [layer.path for layer in hidden] == ["theme.json"]
    # a new screen INI file would be hidden too
    assert r.shadowing_layers("muxlaunch", "header", "HEADER_TEXT", "scheme/muxlaunch.ini")
    # writing to theme.json itself, or a key theme.json does not set, is fine
    assert not r.shadowing_layers("muxlaunch", "header", "HEADER_TEXT", "theme.json")
    assert not r.shadowing_layers("muxlaunch", "footer", "FOOTER_TEXT", "scheme/default.ini")


# --------------------------------------------------------- editing scenario
def test_official_theme_edit_scenario(qapp, tmp_path):
    """Phase 1 acceptance: header colour, help border, the Blue alternative's background; undo/redo; save;
    only the intended JSON values change."""
    from mustard_studio.ui.controller import ProjectController

    p = official_project(tmp_path)
    before = {f.relative_to(p.root).as_posix(): f.read_bytes() for f in p.root.rglob("*.json")}
    ctl = ProjectController()
    ctl.set_project(p)
    ctl.set_resolution("720x720")
    ctl.set_alternative("muOS")
    shadowed = []
    ctl.shadowedWrite.connect(shadowed.extend)
    r = ctl.resolver
    assert r.effective("muxlaunch")[("header", "HEADER_TEXT")].layer.path == "720x720/theme.json"

    assert ctl.set_value("header", "HEADER_TEXT", "FF8800")
    # the active muOS alternative sets the help border, so writing it to theme.json would change nothing
    assert ctl.set_value("help", "HELP_BORDER", "00FF00", file="720x720/theme.json")
    assert [(w.written_to, w.hidden_by) for w in shadowed] == [("720x720/theme.json", "alternate/muOS.json")]
    ctl.undo.undo()
    shadowed.clear()
    assert ctl.set_value("help", "HELP_BORDER", "00FF00")       # smart target: where the device reads it
    ctl.set_alternative("Blue")
    eff = ctl.resolver.effective("muxlaunch")[("background", "BACKGROUND")]
    assert eff.layer.path == "alternate/Blue.json" and eff.layer.editable
    assert ctl.set_value("background", "BACKGROUND", "102030")
    assert ctl.resolver.effective("muxlaunch")[("background", "BACKGROUND")].raw == "102030"
    assert shadowed == []

    ctl.undo.undo()
    assert ctl.resolver.effective("muxlaunch")[("background", "BACKGROUND")].raw == "003087"
    ctl.undo.redo()
    assert ctl.resolver.effective("muxlaunch")[("background", "BACKGROUND")].raw == "102030"

    p.save()
    after = {f.relative_to(p.root).as_posix(): f.read_bytes() for f in p.root.rglob("*.json")}
    changed = {k: changed_lines(before[k], after[k]) for k in before if before[k] != after[k]}
    assert set(changed) == {"720x720/theme.json", "alternate/muOS.json", "alternate/Blue.json"}
    for rel, value in (("720x720/theme.json", "#FF8800"), ("alternate/muOS.json", "#00FF00"),
                       ("alternate/Blue.json", "#102030")):
        minus, plus = changed[rel]
        assert minus.startswith("-") and plus.startswith("+") and value in plus, (rel, changed[rel])
        assert minus[1:].split(":")[0] == plus[1:].split(":")[0]          # same key, only its value changed
    ctl.undo.blockSignals(True)
    ctl.set_project(None)


def test_shadowed_write_signal_and_one_click_fix(qapp, tmp_path):
    from mustard_studio.ui.controller import ProjectController

    p = ThemeProject.open(make_theme(tmp_path / "t", {
        "scheme/default.ini": "[header]\nHEADER_TEXT = FFFFFF\n",
        "theme.json": '{\n  "scheme": {\n    "header": {\n      "text": "#000000"\n    }\n  }\n}\n',
    }))
    ctl = ProjectController()
    ctl.set_project(p)
    seen = []
    ctl.shadowedWrite.connect(seen.extend)
    assert ctl.set_value("header", "HEADER_TEXT", "123456", file="scheme/default.ini")
    assert len(seen) == 1 and seen[0].hidden_by == "theme.json" and seen[0].written_to == "scheme/default.ini"
    assert ctl.resolver.effective("muxlaunch")[("header", "HEADER_TEXT")].raw == "000000"
    assert ctl.fix_shadowed(seen)
    assert ctl.resolver.effective("muxlaunch")[("header", "HEADER_TEXT")].raw == "123456"
    assert '"text": "#123456"' in p.get_text("theme.json")
    ctl.undo.blockSignals(True)
    ctl.set_project(None)


# ------------------------------------------------------------------ versions
def test_version_warnings_for_2612_features(tmp_path):
    from mustard_studio.core.validation import apply_fix, validate
    from mustard_studio.core.versions import newer_features

    p = official_project(tmp_path)
    assert [name for name, _ in newer_features(p)] == ["Colours and layout kept only in theme.json",
                                                       "Menu style (MENU_STYLE_NAME)"]
    assert not [i for i in validate(p).issues if i.category == "version"]       # it says 2612

    p.write_bytes("version.txt", b"2606\n")
    issues = [i for i in validate(p).issues if i.category == "version"]
    assert len(issues) == 2 and all("needs MustardOS 2612" in i.message for i in issues)
    assert apply_fix(p, issues[0]) == {"version.txt": b"2612\n"}

    p.write_bytes("version.txt", b"9999")
    issues = [i for i in validate(p).issues if i.category == "version"]
    assert len(issues) == 1 and "no MustardOS release accepts" in issues[0].message


def test_metadata_dialog_offers_known_versions(qapp, tmp_path):
    from mustard_studio.ui.dialogs.misc import MetadataDialog

    p = official_project(tmp_path)
    p.write_bytes("version.txt", b"2601\n")
    d = MetadataDialog(p)
    box = d.edits["version.txt"]
    assert [box.itemText(i) for i in range(box.count())] == ["2612", "2606", "2601", "2508"]
    assert "need 2612" in d.version_note.text()
    box.setCurrentText("2612")
    assert d.changes() == {"version.txt": b"2612\n"}
