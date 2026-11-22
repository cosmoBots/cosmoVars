"""Spreadsheets: ODS as reference format, XLSX with the same layout (ADR-0009)."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from cosmovars import ConflictError, ParamType, SheetError, Store
from cosmovars import io as cvio
from cosmovars.io import ods_io
from cosmovars.io.sheets import (
    BASE_SHEET,
    DEFINITION_COLUMNS,
    MANIFEST_KEYS,
    MANIFEST_SHEET,
    SHEET_FORMAT,
    Workbook,
)
from tests.support import ROOT

pytestmark = pytest.mark.milestone("M2")

FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def sample() -> Store:
    s = Store()
    s.create_table("geom")
    s.set(
        "geom.ancho",
        "120[mm]",
        unit="mm",
        description="ancho",
        tags={"geom"},
        tolerance=("0.2[mm]", "-0.1[mm]"),
        uncertainty="0.05[mm]",
        min="0[mm]",
        max="150[mm]",
    )
    s.set("geom.alto", "ancho * 2", unit="mm")
    s.set("geom.nombre", '"panel"', type=ParamType.STR)
    return s


def definitions(store: Store) -> dict[str, Any]:
    return {n: store.parameter(f"geom.{n}") for n in ("ancho", "alto", "nombre")}


def manifest(workbook: Workbook) -> dict[str, Any]:
    return {row[0]: row[1] for row in workbook.sheets[MANIFEST_SHEET]}


def edit(workbook: Workbook, ref: str, expression: str) -> Workbook:
    """Copy of ``workbook`` with the expression of ``ref`` changed, as a user would."""
    table, name = ref.rsplit(".", 1)
    header, *rows = workbook.sheets[table]
    col = list(header).index("expression")
    rows = [
        [*row[:col], expression, *row[col + 1 :]] if row[0] == name else list(row) for row in rows
    ]
    return Workbook({**workbook.sheets, table: [header, *rows]}, workbook.hidden)


def xlsx() -> ModuleType:
    pytest.importorskip("openpyxl")
    from cosmovars.io import xlsx_io

    return xlsx_io


# --- format (M2) ------------------------------------------------------------------------
@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-011")
def test_ods_definitions_round_trip(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "geom.ods"
    cvio.export(sample, path)
    loaded = Store()
    cvio.import_(loaded, path)
    assert definitions(loaded) == definitions(sample)


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-011")
def test_ods_package_is_valid_and_has_no_formulas(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "geom.ods"
    cvio.export(sample, path)
    with zipfile.ZipFile(path) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype"
        assert first.compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype").decode() == ods_io.MIMETYPE
        assert "table:formula" not in z.read("content.xml").decode("utf-8")
    rows = ods_io.read_workbook(path).sheets["geom"]
    assert "ancho * 2" in [cell for row in rows for cell in row]
    assert 240 in [cell for row in rows for cell in row]  # informative value, a number


def needs_fixture(name: str) -> Path:
    path = FIXTURES / name
    if not path.exists():  # until the LibreOffice fixtures are added
        pytest.skip(f"missing fixture {name}; see tests/fixtures/README.md")
    return path


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-011")
def test_reads_files_saved_by_libreoffice() -> None:
    """See tests/fixtures/README.md for how the fixture was produced."""
    needs_fixture("libreoffice-basic.ods")
    workbook = ods_io.read_workbook(FIXTURES / "libreoffice-basic.ods")
    assert list(workbook.sheets["geom"][0][: len(DEFINITION_COLUMNS)]) == list(DEFINITION_COLUMNS)
    store = Store()
    cvio.import_(store, FIXTURES / "libreoffice-basic.ods")
    assert store.parameter("geom.alto").expression == "ancho * 2"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-011")
def test_libreoffice_quirks_and_formula_cells() -> None:
    needs_fixture("libreoffice-edited.ods")
    edited = ods_io.read_workbook(FIXTURES / "libreoffice-edited.ods")
    rows = {row[0]: row for row in edited.sheets["geom"][1:]}
    description = DEFINITION_COLUMNS.index("description")
    assert "  " in rows["alto"][description]  # text:s expanded
    assert "\n" in rows["alto"][description]  # text:line-break kept
    with pytest.raises(SheetError, match="nombre"):
        cvio.import_(Store(), FIXTURES / "libreoffice-edited.ods")


@pytest.mark.req("REQ-IO-005", "REQ-IO-011")
def test_xlsx_and_ods_share_the_layout(sample: Store, tmp_path: Path) -> None:
    xlsx_io = xlsx()
    cvio.export(sample, tmp_path / "a.ods")
    cvio.export(sample, tmp_path / "a.xlsx")
    ods_book = ods_io.read_workbook(tmp_path / "a.ods")
    xlsx_book = xlsx_io.read_workbook(tmp_path / "a.xlsx")
    assert ods_book.sheets["geom"] == xlsx_book.sheets["geom"]
    assert set(ods_book.sheets) == set(xlsx_book.sheets)


@pytest.mark.req("REQ-IO-012")
@pytest.mark.parametrize(
    "suffix", [pytest.param(".ods", marks=pytest.mark.milestone("M2", step=3)), ".xlsx"]
)
def test_manifest_and_base_sheet(sample: Store, tmp_path: Path, suffix: str) -> None:
    reader = ods_io if suffix == ".ods" else xlsx()
    path = tmp_path / f"geom{suffix}"
    cvio.export(sample, path)
    workbook = reader.read_workbook(path)
    meta = manifest(workbook)
    assert set(MANIFEST_KEYS) <= set(meta)
    assert meta["format"] == SHEET_FORMAT
    assert meta["store_id"] == sample.header.store_id
    assert BASE_SHEET in workbook.hidden
    assert MANIFEST_SHEET in workbook.sheets


# --- three-way import (M3) --------------------------------------------------------------
@pytest.fixture
def exported(sample: Store, tmp_path: Path) -> tuple[Store, Path]:
    path = tmp_path / "geom.ods"
    cvio.export(sample, path)
    return sample, path


def resave(path: Path, workbook: Workbook) -> None:
    ods_io.write_workbook(workbook, path)


@pytest.mark.milestone("M3")
@pytest.mark.req("REQ-IO-013")
def test_only_changed_rows_are_applied(exported: tuple[Store, Path]) -> None:
    store, path = exported
    resave(path, edit(ods_io.read_workbook(path), "geom.ancho", "150[mm]"))
    store.set("geom.alto", "ancho * 3", unit="mm")  # changed in the store, not in the sheet
    cvio.import_(store, path)
    assert store.parameter("geom.ancho").expression == "150[mm]"
    assert store.parameter("geom.alto").expression == "ancho * 3"  # not reverted


@pytest.mark.milestone("M3")
@pytest.mark.req("REQ-IO-013")
@pytest.mark.parametrize(
    ("policy", "expected"), [("fail", None), ("ours", "150[mm]"), ("theirs", "130[mm]")]
)
def test_three_way_conflicts(
    exported: tuple[Store, Path], policy: str, expected: str | None
) -> None:
    store, path = exported
    resave(path, edit(ods_io.read_workbook(path), "geom.ancho", "150[mm]"))
    store.set("geom.ancho", "130[mm]", unit="mm")
    if expected is None:
        with pytest.raises(ConflictError):
            cvio.import_(store, path, on_conflict=policy)  # type: ignore[arg-type]
        expected = "130[mm]"
    else:
        cvio.import_(store, path, on_conflict=policy)  # type: ignore[arg-type]
    assert store.parameter("geom.ancho").expression == expected


@pytest.mark.milestone("M3")
@pytest.mark.req("REQ-IO-013")
def test_sheet_from_another_store_is_rejected(exported: tuple[Store, Path]) -> None:
    _, path = exported
    other = Store()
    other.create_table("geom")
    with pytest.raises(SheetError, match="store"):
        cvio.import_(other, path)
    cvio.import_(other, path, force=True)
    assert other.parameter("geom.alto").expression == "ancho * 2"


@pytest.mark.milestone("M2", step=3)  # the onto-head import of M2 is already right
@pytest.mark.req("REQ-IO-013")
def test_sheet_without_manifest_imports_onto_head(exported: tuple[Store, Path]) -> None:
    store, path = exported
    book = ods_io.read_workbook(path)
    bare = Workbook({"geom": book.sheets["geom"]})
    resave(path, edit(bare, "geom.ancho", "200[mm]"))
    store.set("geom.ancho", "130[mm]", unit="mm")
    cvio.import_(store, path)  # no base: the sheet wins, no conflict detection
    assert store.parameter("geom.ancho").expression == "200[mm]"
