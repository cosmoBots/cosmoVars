"""The core runs in pyodide (REQ-NFR-005).

This test only does its work inside pyodide, where the CI job ``pyodide`` runs the core
test suite (``tests/pyodide``); elsewhere it is skipped. The milestone is M1: the core
already worked there when the check was added at the start of M2.
"""

from __future__ import annotations

import sys

import pytest

from cosmovars import Store

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-NFR-005")
@pytest.mark.skipif(sys.platform != "emscripten", reason="only inside pyodide (tests/pyodide)")
def test_core_runs_in_pyodide() -> None:
    store = Store()
    table = store.create_table("t")
    table.set("a", "2[m]", unit="m")
    table.set("b", "a * 3", unit="mm")
    assert store.value("t.b") == pytest.approx(6000)
