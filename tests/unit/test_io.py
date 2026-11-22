"""Import/export formats (ADR-0009, ADR-0014)."""

from __future__ import annotations

import csv
import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from cosmovars import FormatNotSupportedError, ModelError, ParamType, Store, UnknownFieldWarning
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
@pytest.mark.milestone("M2", step=3)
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


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-005")
def test_xlsx_has_values_and_expressions_but_no_formulas(sample: Store, tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    path = tmp_path / "geom.xlsx"
    cvio.export(sample, path)
    sheet = openpyxl.load_workbook(path).active
    cells = [c for row in sheet.iter_rows() for c in row if c.value is not None]
    assert not [c for c in cells if c.data_type == "f"], "native formulas are forbidden"
    values = {c.value for c in cells}
    assert "ancho * 2" in values  # expression kept as reference text
    assert 240 in values  # evaluated value


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-005")
def test_xlsx_import_reads_expressions(sample: Store, tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    path = tmp_path / "geom.xlsx"
    cvio.export(sample, path, mode="definitions")
    loaded = Store()
    cvio.import_(loaded, path)
    assert definitions(loaded) == definitions(sample)


@pytest.mark.milestone("M2", step=3)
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


# --- CSV import (M2 step 3) -----------------------------------------------------------
def write_csv(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-003")
def test_csv_import_is_one_revision_that_keeps_other_parameters(
    sample: Store, tmp_path: Path
) -> None:
    path = write_csv(
        tmp_path / "in.csv",
        "table,name,expression,unit\ngeom.ancho,,,\n".replace("geom.ancho,,,\n", "")
        + "geom,alto,ancho * 3,mm\nns.mat,rho,7850[kg/m**3],\n",
    )
    head = sample.head
    cvio.import_(sample, path, message="from csv")
    assert sample.head == (head or 0) + 1
    assert sample.value("geom.alto") == pytest.approx(360)
    assert sample.parameter("geom.ancho").expression == "120[mm]"  # not in the file: kept
    assert "ns.mat" in sample.tables()


@pytest.mark.milestone("M2", step=3)
def test_csv_import_missing_column_keeps_and_empty_cell_clears(
    sample: Store, tmp_path: Path
) -> None:
    path = tmp_path / "in.csv"
    # BOM as written by some spreadsheet programs; no description or tags columns.
    path.write_text("\ufefftable,name,expression,unit,min\ngeom,ancho,130[mm],mm,\n", "utf-8")
    cvio.import_(sample, path)
    param = sample.parameter("geom.ancho")
    assert (param.expression, param.min) == ("130[mm]", None)
    assert (param.description, param.tags) == ("ancho", frozenset({"geom"}))
    assert param.tolerance == ("0.2[mm]", "-0.1[mm]")


@pytest.mark.milestone("M2", step=3)
def test_csv_import_writes_nothing_on_a_bad_row(sample: Store, tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "in.csv", "table,name,expression\ngeom,alto,ancho * 5\ngeom,bad,1 +\n"
    )
    head = sample.head
    with pytest.raises(ModelError, match=r"in\.csv, line 3: geom\.bad"):
        cvio.import_(sample, path)
    assert sample.head == head
    assert sample.parameter("geom.alto").expression == "ancho * 2"
    assert "geom.bad" not in sample.snapshot()


@pytest.mark.milestone("M2", step=3)
@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "empty file"),
        ("table,name,value\ngeom,ancho,120\n", "values export cannot be imported"),
        ("table,name\ngeom,ancho\n", "missing column.*expression"),
        ("table,name,expression,name\n", "duplicate column.*name"),
        ("table,name,expression\ngeom,a,1\ngeom,a,2\n", "line 3: duplicate parameter geom.a"),
        ("table,name,expression\ngeom,a,1,2\n", "line 2: 4 cells but 3 columns"),
        ("table,name,expression\n,a,1\n", "line 2: table and name are required"),
        ("table,name,expression,type\ngeom,a,1,real\n", "type must be one of"),
        ("table,name,expression,locked\ngeom,a,1,yes\n", "locked must be true or false"),
        ("table,name,expression,tol_upper\ngeom,a,1,0.1\n", "tol_upper and tol_lower go"),
    ],
)
def test_csv_import_rejects_malformed_files(
    sample: Store, tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(ModelError, match=message):
        cvio.import_(sample, write_csv(tmp_path / "in.csv", text))


@pytest.mark.milestone("M2", step=3)
def test_csv_import_warns_on_unknown_columns(sample: Store, tmp_path: Path) -> None:
    path = write_csv(tmp_path / "in.csv", "table,name,expression,colour,value\ngeom,a,1,red,9\n")
    with pytest.warns(UnknownFieldWarning, match="colour") as caught:
        cvio.import_(sample, path)
    assert len(caught) == 1  # value is informative: ignored without a warning
    assert sample.value("geom.a") == 1


@pytest.mark.milestone("M2", step=3)
def test_csv_import_of_a_locked_parameter(sample: Store, tmp_path: Path) -> None:
    sample.lock("geom.ancho")
    path = tmp_path / "geom.csv"
    cvio.export(sample, path)
    cvio.import_(sample, path)  # unchanged rows are skipped: no LockedParameterError
    text = path.read_text(encoding="utf-8").replace("120[mm]", "125[mm]")
    with pytest.raises(ModelError, match="locked"):
        cvio.import_(sample, write_csv(path, text))
    assert sample.parameter("geom.ancho").expression == "120[mm]"


# --- JSON (M2 step 3) -----------------------------------------------------------------
@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-001", "REQ-IO-014")
def test_json_round_trip_keeps_tables_and_metadata(sample: Store, tmp_path: Path) -> None:
    sample.create_table("ns.empty", description="nothing yet")
    sample.set("geom.ancho", "120[mm]", meta={"source": "drawing 7"})
    path = tmp_path / "all.json"
    cvio.export(sample, path)
    loaded = Store()
    cvio.import_(loaded, path)
    assert loaded.tables() == ["geom", "ns.empty"]
    assert loaded.table_description("ns.empty") == "nothing yet"
    assert definitions(loaded) == definitions(sample)
    assert loaded.parameter("geom.ancho").meta == {"source": "drawing 7"}


@pytest.mark.milestone("M2", step=3)
def test_json_export_is_canonical(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "geom.json"
    cvio.export(sample, path, tables=["geom"])
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["mode"] == "definitions"
    assert data["tables"]["geom"]["parameters"]["alto"] == {"expression": "ancho * 2", "unit": "mm"}
    assert text.endswith("}\n")
    assert "\r" not in text
    assert text == json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-014")
def test_json_values_export(sample: Store, tmp_path: Path) -> None:
    sample.set("geom.roto", "falta * 2")
    path = tmp_path / "v.json"
    cvio.export(sample, path, mode="values")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["mode"] == "values"
    geom = data["tables"]["geom"]
    assert geom["alto"] == {"value": 240, "unit": "mm", "status": "ok"}
    assert geom["ancho"]["tolerance"] == {"upper": 0.2, "lower": -0.1}
    assert geom["roto"]["value"] is None
    assert geom["roto"]["error"]["code"] == "unresolved_reference"
    with pytest.raises(ModelError, match="values export cannot be imported"):
        cvio.import_(sample, path)


@pytest.mark.milestone("M2", step=3)
def test_json_import_replaces_a_parameter_as_a_whole(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "in.json"
    doc = {"tables": {"geom": {"parameters": {"ancho": {"expression": "130[mm]"}}}}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    cvio.import_(sample, path)
    param = sample.parameter("geom.ancho")
    assert (param.expression, param.unit, param.description, param.tolerance) == (
        "130[mm]", None, "", None
    )  # fmt: skip
    assert sample.parameter("geom.alto").expression == "ancho * 2"  # not in the file: kept


@pytest.mark.milestone("M2", step=3)
@pytest.mark.parametrize(
    ("doc", "message"),
    [
        ("[]", "must be a JSON object"),
        ('{"mode": "x"}', "mode must be 'definitions'"),
        ('{"tables": {"geom": {"parameters": {"a": {}}}}}', "parameter 'a': missing expression"),
        ('{"tables": {"geom": {"description": 3}}}', "description must be text"),
        ('{"tables": {"bad name": {}}}', "table 'bad name'"),
        ('{"tables": {"geom": {"parameters": {"a": {"expression": "1 +"}}}}}', "geom.a"),
        ('{"tables": {}, "tables": {}}', "duplicate key 'tables'"),
    ],
)
def test_json_import_rejects_malformed_files(
    sample: Store, tmp_path: Path, doc: str, message: str
) -> None:
    path = tmp_path / "in.json"
    path.write_text(doc, encoding="utf-8")
    head = sample.head
    with pytest.raises(ModelError, match=message):
        cvio.import_(sample, path)
    assert sample.head == head


@pytest.mark.milestone("M2", step=3)
def test_json_import_warns_on_unknown_fields(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "in.json"
    path.write_text('{"author": "x", "tables": {"geom": {"colour": 1}}}', encoding="utf-8")
    with pytest.warns(UnknownFieldWarning) as caught:
        cvio.import_(sample, path)
    assert [str(w.message).split(":")[0] for w in caught] == ["in.json", "in.json"]


@pytest.mark.milestone("M2", step=3)
def test_table_description(sample: Store) -> None:
    sample.create_table("ns.mat", description="materials")
    assert (sample.table_description("ns.mat"), sample.table_description("geom")) == (
        "materials", ""
    )  # fmt: skip
    with pytest.raises(ModelError, match="no table 'nope'"):
        sample.table_description("nope")


@pytest.mark.milestone("M2", step=3)
def test_set_table_description_is_a_revision(tmp_path: Path) -> None:
    store = Store.open(tmp_path / "s.cvstore")
    store.create_table("ns.mat")
    head = store.head
    store.set_table_description("ns.mat", "materials")
    assert store.head == (head or 0) + 1
    assert Store.open(tmp_path / "s.cvstore").table_description("ns.mat") == "materials"
    with store.transaction():
        store.set_table_description("ns.mat", "other")
        store.set_table_description("ns.mat", "materials")
    assert store.head == (head or 0) + 1  # no net change: no revision
    with pytest.raises(ModelError, match="no table 'nope'"):
        store.set_table_description("nope", "x")


@pytest.mark.milestone("M2", step=3)
def test_json_import_replaces_the_description_of_a_table(sample: Store, tmp_path: Path) -> None:
    path = tmp_path / "in.json"
    path.write_text('{"tables": {"geom": {"description": "geometry"}}}', encoding="utf-8")
    cvio.import_(sample, path)
    assert sample.table_description("geom") == "geometry"
