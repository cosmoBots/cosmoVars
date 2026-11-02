"""Golden values per evaluation semantics (ADR-0016, REQ-SEM-008).

Each ``cases/semantics-<n>.json`` holds definitions and expected values. Any change in
an evaluated value fails here; intentional changes require a new semantics version.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cosmovars import Store
from cosmovars.semantics import ENGINE_SEMANTICS

pytestmark = [pytest.mark.milestone("M1"), pytest.mark.req("REQ-SEM-008")]

CASES = Path(__file__).parent / "cases"


def load(semantics: int) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (CASES / f"semantics-{semantics}.json").read_text(encoding="utf-8")
    )
    return data


@pytest.mark.milestone("M0")
def test_current_semantics_has_a_golden_file() -> None:
    assert load(ENGINE_SEMANTICS)["semantics"] == ENGINE_SEMANTICS


@pytest.mark.parametrize("case", load(ENGINE_SEMANTICS)["cases"], ids=lambda c: c["name"])
def test_golden_case(case: dict[str, Any]) -> None:
    store = Store()
    for table in case["tables"]:
        store.create_table(table)
    for ref, spec in case["parameters"].items():
        store.set(ref, spec["expression"], unit=spec.get("unit"))
    for ref, expected in case["expected"].items():
        assert store.value(ref) == pytest.approx(expected, rel=1e-12), ref
