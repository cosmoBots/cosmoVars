"""ODS reader/writer and the M2 rules for importing a sheet (ADR-0009)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from cosmovars import FormatNotSupportedError, SheetError, Store
from cosmovars import io as cvio
from cosmovars.cli import main
from cosmovars.io import ods_io
from cosmovars.io.sheets import BASE_SHEET, MANIFEST_SHEET, Formula, Workbook, apply_workbook

pytestmark = pytest.mark.milestone("M2", step=3)

OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store.open(tmp_path / "p.cvstore")
    s.create_table("geom")
    s.set("geom.ancho", "120[mm]", unit="mm", description="ancho")
    s.set("geom.alto", "ancho * 2", unit="mm")
    return s


def write_content(path: Path, body: str) -> Path:
    """An .ods whose content.xml has ``body`` inside office:spreadsheet, as LibreOffice
    would write it (styles, repeated cells and rows)."""
    content = (
        f'<office:document-content xmlns:office="{OFFICE}" xmlns:table="{TABLE}" '
        f'xmlns:text="{TEXT}" xmlns:style="{STYLE}"><office:automatic-styles>'
        '<style:style style:name="ta9" style:family="table">'
        '<style:table-properties table:display="false"/></style:style>'
        "</office:automatic-styles><office:body><office:spreadsheet>"
        f"{body}</office:spreadsheet></office:body></office:document-content>"
    )
    with zipfile.ZipFile(path, "w") as package:
        package.writestr("mimetype", ods_io.MIMETYPE)
        package.writestr("content.xml", content)
    return path


# --- writer and reader ------------------------------------------------------------------
def test_text_survives_a_round_trip(tmp_path: Path) -> None:
    texts = ["two  spaces", " leading", "tab\there", "line\nbreak", "<a & b>", "año ∅", "x  "]
    book = Workbook({"t": [texts, [1, 2.5, None, "", "z"]]})
    ods_io.write_workbook(book, tmp_path / "a.ods")
    read = ods_io.read_workbook(tmp_path / "a.ods")
    assert read.sheets["t"][0][:-1] == texts[:-1]
    assert read.sheets["t"][0][-1].rstrip() == "x"  # trailing spaces are not guaranteed
    assert read.sheets["t"][1] == [1.0, 2.5, None, None, "z"]


def test_equal_workbooks_give_equal_files(tmp_path: Path) -> None:
    book = Workbook({"t": [["a", 1]], "h": [["b"]]}, frozenset({"h"}))
    ods_io.write_workbook(book, tmp_path / "a.ods")
    ods_io.write_workbook(book, tmp_path / "b.ods")
    assert (tmp_path / "a.ods").read_bytes() == (tmp_path / "b.ods").read_bytes()
    assert ods_io.read_workbook(tmp_path / "a.ods") == book


def test_reader_expands_repeats_and_drops_the_empty_tail(tmp_path: Path) -> None:
    path = write_content(
        tmp_path / "lo.ods",
        '<table:table table:name="geom" table:style-name="ta9">'
        "<table:table-header-rows><table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>name</text:p></table:table-cell>'
        "</table:table-row></table:table-header-rows>"
        "<table:table-row>"
        '<table:table-cell table:number-columns-repeated="2" office:value-type="float" '
        'office:value="7"><text:p>7</text:p></table:table-cell>'
        "<table:table-cell/>"
        '<table:table-cell office:value-type="string"><text:p>a<text:s text:c="3"/>'
        "<text:span>b</text:span><text:line-break/>c</text:p><text:p>d</text:p>"
        "<office:annotation><text:p>a comment</text:p></office:annotation>"
        "</table:table-cell>"
        '<table:table-cell office:value-type="boolean" office:boolean-value="true">'
        "<text:p>TRUE</text:p></table:table-cell>"
        '<table:table-cell table:formula="of:=1+1" office:value-type="float" office:value="2">'
        "<text:p>2</text:p></table:table-cell>"
        '<table:table-cell table:number-columns-repeated="1016"/>'
        "</table:table-row>"
        '<table:table-row table:number-rows-repeated="2"><table:table-cell/></table:table-row>'
        '<table:table-row><table:table-cell office:value-type="string">'
        "<text:p>last</text:p></table:table-cell></table:table-row>"
        '<table:table-row table:number-rows-repeated="1048570">'
        '<table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
        "</table:table>",
    )
    book = ods_io.read_workbook(path)
    assert book.sheets["geom"] == [
        ["name"],
        [7.0, 7.0, None, "a   b\nc\nd", True, Formula("of:=1+1")],
        [],
        [],
        ["last"],
    ]
    assert book.hidden == {"geom"}


def test_not_an_ods_file(tmp_path: Path) -> None:
    path = tmp_path / "x.ods"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(SheetError, match="not an ODS file"):
        ods_io.read_workbook(path)


# --- export -----------------------------------------------------------------------------
def test_export_layout(store: Store, tmp_path: Path) -> None:
    store.create_table("ns.empty")
    cvio.export(store, tmp_path / "p.ods")
    book = ods_io.read_workbook(tmp_path / "p.ods")
    assert list(book.sheets) == ["geom", "ns.empty", MANIFEST_SHEET, BASE_SHEET]
    assert book.hidden == {BASE_SHEET}
    header, alto, _ = book.sheets["geom"]
    assert dict(zip(header, alto, strict=False))["value"] == 240
    assert book.sheets["ns.empty"] == [header]
    assert book.sheets[BASE_SHEET][1][:3] == ["geom", "alto", "ancho * 2"]


def test_value_unit_shows_the_unit_of_the_value(store: Store, tmp_path: Path) -> None:
    store.set("geom.doble", "ancho * 2")  # no declared unit
    store.set("geom.roto", "falta * 2", unit="mm")
    cvio.export(store, tmp_path / "p.ods")
    header, *rows = ods_io.read_workbook(tmp_path / "p.ods").sheets["geom"]
    cells = {row[0]: dict(zip(header, row, strict=False)) for row in rows}
    assert (cells["doble"]["unit"], cells["doble"]["value"]) == (None, 240)
    assert cells["doble"]["value_unit"] == "mm"
    assert cells["ancho"]["value_unit"] == "mm"  # always filled, also when declared
    assert cells["roto"].get("value_unit") is None  # in error: no value, no unit


def test_sheets_have_no_values_mode(store: Store, tmp_path: Path) -> None:
    with pytest.raises(FormatNotSupportedError, match="'ods' has no 'values' mode"):
        cvio.export(store, tmp_path / "p.ods", mode="values")


def test_a_table_cannot_take_the_name_of_a_control_sheet(tmp_path: Path) -> None:
    s = Store()
    s.create_table("cosmovars")
    with pytest.raises(SheetError, match="control sheet"):
        cvio.export(s, tmp_path / "p.ods")


# --- import (M2 rules) ------------------------------------------------------------------
def edited(path: Path, name: str, column: str, value: object) -> None:
    """Change one cell of ``geom``, as a user would in LibreOffice."""
    book = ods_io.read_workbook(path)
    header, *rows = book.sheets["geom"]
    col = list(header).index(column)
    rows = [[*r[:col], value, *r[col + 1 :]] if r[0] == name else list(r) for r in rows]
    sheets = {**book.sheets, "geom": [header, *rows]}
    ods_io.write_workbook(Workbook(sheets, book.hidden), path)


def test_import_into_the_same_unchanged_store(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "p.ods"
    cvio.export(store, path)
    edited(path, "ancho", "expression", 150)  # typed as a number in the sheet
    edited(path, "alto", "value", 999)  # informative: ignored
    head = store.head
    assert head is not None
    cvio.import_(store, path, message="from the sheet")
    assert store.head == head + 1
    assert store.parameter("geom.ancho").expression == "150[mm]"
    assert store.value("geom.alto") == pytest.approx(300)


@pytest.mark.milestone("M3", step=6)
def test_import_after_the_store_moved_keeps_its_changes(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "p.ods"
    cvio.export(store, path)
    store.set("geom.alto", "ancho * 3", unit="mm")
    cvio.import_(store, path)  # three-way: the sheet did not change alto
    assert store.parameter("geom.alto").expression == "ancho * 3"  # not reverted


@pytest.mark.milestone("M3", step=6)
def test_import_into_another_store(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "p.ods"
    cvio.export(store, path)
    empty = Store()
    cvio.import_(empty, path)  # nothing to overwrite
    assert empty.parameter("geom.alto").expression == "ancho * 2"
    other = Store()
    other.create_table("t")
    with pytest.raises(SheetError, match="another store"):
        cvio.import_(other, path)


def test_import_rejects_formulas_and_foreign_manifests(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "p.ods"
    cvio.export(store, path)
    book = ods_io.read_workbook(path)
    manifest = [[k, "cosmovars-sheet-v9" if k == "format" else v] for k, v in book.sheets[
        MANIFEST_SHEET
    ]]  # fmt: skip
    ods_io.write_workbook(Workbook({**book.sheets, MANIFEST_SHEET: manifest}), path)
    with pytest.raises(SheetError, match="unknown sheet format"):
        cvio.import_(store, path)
    header = book.sheets["geom"][0]  # the writer never writes formulas: apply directly
    with pytest.raises(SheetError, match="row 2: alto: formula in expression"):
        apply_workbook(store, Workbook({"geom": [header, ["alto", Formula("of:=1+1")]]}))


@pytest.mark.milestone("M3", step=6)
def test_cli_import_of_an_older_sheet_keeps_later_changes(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "p.ods"
    store_path = str(tmp_path / "p.cvstore")
    assert main(["export", store_path, str(path)]) == 0
    assert main(["import", store_path, str(path)]) == 0  # unchanged: nothing to write
    assert main(["set", store_path, "geom.ancho", "130[mm]"]) == 0
    assert main(["import", store_path, str(path)]) == 0  # three-way: nothing to apply
    assert Store.open(store_path).parameter("geom.ancho").expression == "130[mm]"
