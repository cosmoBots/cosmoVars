"""YAML format (extra ``yaml``): the JSON document with YAML 1.2 core typing (ADR-0009)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cosmovars import ModelError, ParamType, Store
from cosmovars import io as cvio

pytestmark = [pytest.mark.milestone("M2", step=3), pytest.mark.req("REQ-IO-006")]


@pytest.fixture(autouse=True)
def _yaml() -> None:
    pytest.importorskip("yaml")


def imported(tmp_path: Path, text: str) -> Store:
    path = tmp_path / "hand.yaml"
    path.write_text(text, encoding="utf-8", newline="\n")
    store = Store()
    cvio.import_(store, path)
    return store


def test_hand_written_scalars_keep_their_meaning(tmp_path: Path) -> None:
    store = imported(
        tmp_path,
        """\
tables:
  geom:
    parameters:
      no: {expression: 150, unit: mm}
      octal: {expression: 010}
      ratio: {expression: 1.50}
      yes:  # block style: inside {...}, the brackets of 1[mm] are YAML syntax
        expression: no + 1[mm]
        description: 2026-11-22
      clock:
        expression: '"1:30"'
        type: str
        description: 1:30
        tags: [2026, on]
""",
    )
    assert store.parameter("geom.no").expression == "150[mm]"  # completed, as in CSV
    assert store.parameter("geom.octal").expression == "10"  # decimal, not octal 8
    assert store.parameter("geom.ratio").expression == "1.5"
    assert store.parameter("geom.yes").expression == "no + 1[mm]"
    assert store.parameter("geom.yes").description == "2026-11-22"
    clock = store.parameter("geom.clock")
    assert (clock.description, clock.tags) == ("1:30", frozenset({"2026", "on"}))


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("expression: true", "true is not text; write it in quotes"),
        ("expression:", "expression: an empty value is not text"),
        (
            "expression: 1\n        unit: mm\n        unit: m",
            r"hand.yaml:7:9: duplicate key 'unit'",
        ),
        ("expression: [1", "hand.yaml:"),
    ],
)
def test_mistakes_are_model_errors(tmp_path: Path, line: str, message: str) -> None:
    text = f"tables:\n  geom:\n    parameters:\n      a:\n        {line}\n"
    with pytest.raises(ModelError, match=message):
        imported(tmp_path, text)


def test_export_quotes_what_would_read_as_something_else(tmp_path: Path) -> None:
    store = Store()
    store.create_table("geom")
    store.set("geom.k", "1e3")  # a number in YAML 1.2, not in 1.1
    store.set("geom.n", "150")
    store.set("geom.nombre", '"panel"', type=ParamType.STR, description="one\ntwo")
    path = tmp_path / "geom.yaml"
    cvio.export(store, path)
    text = path.read_text(encoding="utf-8")
    assert "expression: '1e3'" in text
    assert "expression: '150'" in text
    assert "expression: '\"panel\"'" in text
    assert "description: |-\n" in text
    loaded = Store()
    cvio.import_(loaded, path)
    for name in ("k", "n", "nombre"):
        assert loaded.parameter(f"geom.{name}") == store.parameter(f"geom.{name}")


def test_values_export_cannot_be_imported(tmp_path: Path) -> None:
    store = Store()
    store.create_table("geom")
    store.set("geom.ancho", "120[mm]")
    path = tmp_path / "geom.yml"
    cvio.export(store, path, mode="values")
    assert "value: 120.0" in path.read_text(encoding="utf-8")
    with pytest.raises(ModelError, match="cannot be imported"):
        cvio.import_(Store(), path)


def test_not_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(ModelError, match="must be a mapping"):
        imported(tmp_path, "- a\n- b\n")
