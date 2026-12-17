from conftest import TEMPLATE
import zipfile

from mustard_studio.core.ini_document import IniDocument
from mustard_studio.core.scheme_schema import load_schema, parse_device_value


def test_lossless_roundtrip_template():
    with zipfile.ZipFile(TEMPLATE) as zf:
        for name in zf.namelist():
            if name.endswith(".ini"):
                data = zf.read(name)
                assert IniDocument.from_bytes(data).to_bytes() == data, name


def test_set_preserves_formatting_and_unknown_lines():
    text = "[grid]\nLOCATION_X = 16\nCUSTOM_THING=abc\n; note\n\n[list]\nLIST_DEFAULT_RADIUS=4\n"
    doc = IniDocument.parse(text)
    doc.set("grid", "LOCATION_X", "40")
    doc.set("list", "LIST_DEFAULT_RADIUS", "8")
    doc.set("grid", "LOCATION_Y", "99")
    doc.set("header", "HEADER_HEIGHT", "50")
    out = doc.to_text()
    assert "LOCATION_X = 40" in out
    assert "LIST_DEFAULT_RADIUS=8" in out          # keeps the file's KEY=VALUE style for that line
    assert "CUSTOM_THING=abc" in out and "; note" in out
    assert out.index("LOCATION_Y") < out.index("[list]")
    assert out.rstrip().endswith("[header]\nHEADER_HEIGHT = 50")


def test_crlf_preserved():
    doc = IniDocument.parse("[a]\r\nK = 1\r\n")
    doc.set("a", "K", "2")
    assert doc.to_text() == "[a]\r\nK = 2\r\n"


def test_first_duplicate_wins_like_mini():
    doc = IniDocument.parse("[grid]\nROW_COUNT = 2\nROW_COUNT = 5\n")
    assert doc.get("grid", "ROW_COUNT") == "2"
    assert any("Duplicate" in i.message for i in doc.issues())


def test_value_parsing_matches_frontend():
    s = load_schema()
    f_int = s.get("grid", "ROW_COUNT")
    f_hex = s.get("background", "BACKGROUND")
    assert parse_device_value(f_int, " 12")[0] == 12              # leading space accepted (strtol)
    assert parse_device_value(f_int, " 12 ")[0] is None           # trailing space rejected
    assert parse_device_value(f_hex, " 003087")[0] == 0x003087
    assert parse_device_value(f_hex, " #003087")[0] is None
    assert "trailing" in parse_device_value(f_hex, " FFFFFF ")[1]
    alpha = s.get("background", "BACKGROUND_ALPHA")
    assert alpha.min == 0 and alpha.max == 255


def test_lookalike_key_detected():
    doc = IniDocument.parse("[misc]\nОNAVIGATION_TYPE = 1\n")
    assert any(i.severity == "error" and "non-ASCII" in i.message for i in doc.issues())


def test_schema_covers_frontend_table():
    s = load_schema()
    assert len(s.fields) > 400
    for sec, key in [("grid", "CELL_WIDTH"), ("misc", "CONTENT_WIDTH"), ("dialogue", "DIALOGUE_RADIUS_MAIN"),
                     ("navigation", "NAV_A_GLYPH"), ("sdl", "SOLID_R")]:
        assert s.get(sec, key) is not None
