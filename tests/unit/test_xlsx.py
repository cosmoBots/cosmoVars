"""XLSX reader/writer (extra ``xlsx``): the cell rules of ODS with openpyxl (ADR-0009)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

from cosmovars import SheetError, Store
from cosmovars import io as cvio
from cosmovars.io.sheets import BASE_SHEET, Formula, Workbook

pytestmark = pytest.mark.milestone("M2", step=3)


@pytest.fixture
def openpyxl() -> ModuleType:
    module: ModuleType = pytest.importorskip("openpyxl")
    return module


@pytest.fixture
def xlsx_io(openpyxl: ModuleType) -> ModuleType:
    from cosmovars.io import xlsx_io

    return xlsx_io


@pytest.fixture
def store() -> Store:
    s = Store()
    s.create_table("geom")
    s.set("geom.ancho", "120[mm]", unit="mm", description="= ancho total")
    s.set("geom.alto", "ancho * 2", unit="mm")
    return s


def test_text_starting_with_equals_is_not_a_formula(
    store: Store, tmp_path: Path, openpyxl: ModuleType
) -> None:
    path = tmp_path / "geom.xlsx"
    cvio.export(store, path)
    cells = [c for row in openpyxl.load_workbook(path)["geom"].iter_rows() for c in row]
    description = next(c for c in cells if c.value == "= ancho total")
    assert description.data_type == "s"
    loaded = Store()
    cvio.import_(loaded, path)
    assert loaded.parameter("geom.ancho").description == "= ancho total"


def test_base_sheet_is_hidden_not_very_hidden(
    store: Store, tmp_path: Path, openpyxl: ModuleType
) -> None:
    path = tmp_path / "geom.xlsx"
    cvio.export(store, path)
    assert openpyxl.load_workbook(path)[BASE_SHEET].sheet_state == "hidden"


def test_reader_cell_types(tmp_path: Path, openpyxl: ModuleType, xlsx_io: ModuleType) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "geom"
    sheet.append(["name", "expression", None, "notes"])
    sheet.append(["ancho", 150, True, date(2026, 11, 22)])
    sheet.append(["alto", "=B2*2"])
    sheet.append([None])  # trailing empty rows are dropped
    path = tmp_path / "typed.sheet"  # any suffix: the reader does not check it
    book.save(path)
    rows = xlsx_io.read_workbook(path).sheets["geom"]
    assert rows[0] == ["name", "expression", None, "notes"]
    assert rows[1] == ["ancho", 150.0, True, "2026-11-22T00:00:00"]
    assert isinstance(rows[1][1], float)
    assert rows[2] == ["alto", Formula("=B2*2")]
    assert len(rows) == 3


def test_formula_in_an_editable_column_is_rejected(tmp_path: Path, openpyxl: ModuleType) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "geom"
    sheet.append(["name", "expression"])
    sheet.append(["alto", "=1+1"])
    path = tmp_path / "geom.xlsx"
    book.save(path)
    with pytest.raises(SheetError, match="row 2: alto: formula in expression"):
        cvio.import_(Store(), path)


def test_not_an_xlsx_file(tmp_path: Path, xlsx_io: ModuleType) -> None:
    path = tmp_path / "geom.xlsx"
    path.write_text("name,expression\n", encoding="utf-8", newline="\n")
    with pytest.raises(SheetError, match="not an XLSX file"):
        xlsx_io.read_workbook(path)


def test_sheet_names_excel_cannot_hold(tmp_path: Path, xlsx_io: ModuleType) -> None:
    long_name = "ns." + "t" * 30
    with pytest.raises(SheetError, match="at most 31"):
        xlsx_io.write_workbook(Workbook({long_name: [["name"]]}), tmp_path / "a.xlsx")
    with pytest.raises(SheetError, match="ignores case"):
        xlsx_io.write_workbook(Workbook({"geom": [], "Geom": []}), tmp_path / "a.xlsx")


def test_control_characters_are_a_sheet_error(tmp_path: Path, xlsx_io: ModuleType) -> None:
    with pytest.raises(SheetError, match="control characters"):
        xlsx_io.write_workbook(Workbook({"geom": [["a\x01b"]]}), tmp_path / "a.xlsx")
