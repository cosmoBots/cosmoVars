"""The example notebooks run without errors (refresh their outputs with
``python -m tests.examples.notebooks``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.examples.notebooks import execute, notebooks

pytestmark = pytest.mark.milestone("M1")


def test_there_are_examples() -> None:
    assert notebooks()


@pytest.mark.parametrize("path", notebooks(), ids=lambda p: p.stem)
def test_notebook_runs(path: Path) -> None:
    notebook = execute(path)
    code = [c for c in notebook["cells"] if c["cell_type"] == "code"]
    assert all(c["execution_count"] for c in code)
