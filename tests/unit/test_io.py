"""Import/export formats (ADR-0009, ADR-0014)."""

from __future__ import annotations

import csv
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from cosmovars import FormatNotSupportedError, ParamType, Store
from cosmovars import io as cvio

pytestmark = pytest.mark.milestone("M2")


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


@pytest.mark.req("REQ-IO-003", "REQ-IO-001", "REQ-IO-014")
@pytest.mark.parametrize("suffix", [".json", ".csv"])
def test_definitions_round_trip(sample: Store, tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"geom{suffix}"
    cvio.export(sample, path, mode="definitions")
    loaded = Store()
    cvio.import_(loaded, path)
    assert definitions(loaded) == definitions(sample)


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-004")
def test_csv_values_export(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "geom.csv"
    cvio.export(sample, path, mode="values")
    rows = {r["name"]: r for r in csv.DictReader(path.open(encoding="utf-8"))}
    assert float(rows["alto"]["value"]) == pytest.approx(240)
    assert rows["alto"]["unit"] == "mm"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-014")
def test_csv_values_include_tolerances_bounds_and_warnings(sample: Store, tmp_path: Path) -> None:
    sample.set("geom.alto", "ancho * 2", unit="mm", max="200[mm]")  # 240 > 200: warning
    path = tmp_path / "geom.csv"
    cvio.export(sample, path, mode="values")
    rows = {r["name"]: r for r in csv.DictReader(path.open(encoding="utf-8"))}
    ancho = rows["ancho"]
    assert (float(ancho["tol_upper"]), float(ancho["tol_lower"])) == pytest.approx((0.2, -0.1))
    assert float(ancho["uncertainty"]) == pytest.approx(0.05)
    assert (float(ancho["min"]), float(ancho["max"])) == pytest.approx((0, 150))
    assert "out_of_bounds" in rows["alto"]["notices"]


@pytest.mark.req("REQ-IO-005")
def test_xlsx_has_values_and_expressions_but_no_formulas(sample: Store, tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    path = tmp_path / "geom.xlsx"
    cvio.export(sample, path, mode="values")
    sheet = openpyxl.load_workbook(path).active
    cells = [c for row in sheet.iter_rows() for c in row if c.value is not None]
    assert not [c for c in cells if c.data_type == "f"], "native formulas are forbidden"
    values = {c.value for c in cells}
    assert "ancho * 2" in values  # expression kept as reference text
    assert 240 in values  # evaluated value


@pytest.mark.req("REQ-IO-005")
def test_xlsx_import_reads_expressions(sample: Store, tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    path = tmp_path / "geom.xlsx"
    cvio.export(sample, path, mode="definitions")
    loaded = Store()
    cvio.import_(loaded, path)
    assert definitions(loaded) == definitions(sample)


@pytest.mark.req("REQ-IO-006")
def test_yaml_round_trip(sample: Store, tmp_path: Path) -> None:
    pytest.importorskip("yaml")
    path = tmp_path / "geom.yaml"
    cvio.export(sample, path)
    loaded = Store()
    cvio.import_(loaded, path)
    assert definitions(loaded) == definitions(sample)


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-IO-008")
def test_formats_are_pluggable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[Any, ...]] = []
    plugin = types.ModuleType("fake_format")
    plugin.export = lambda store, path, **kw: calls.append((store, path, kw))  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fake_format", plugin)
    monkeypatch.setitem(cvio.FORMATS, "fake", cvio.Format("fake", (".fake",), "fake_format"))
    store = Store()
    cvio.export(store, tmp_path / "x.fake")
    assert calls == [(store, tmp_path / "x.fake", {"mode": "definitions", "tables": None})]


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-IO-008")
def test_unknown_format_is_a_cosmovars_error(tmp_path: Path) -> None:
    with pytest.raises(FormatNotSupportedError):
        cvio.format_for(tmp_path / "x.unknown")
    with pytest.raises(FormatNotSupportedError):
        cvio.format_for(tmp_path / "x.json", "unknown")
    assert issubclass(FormatNotSupportedError, ValueError)
