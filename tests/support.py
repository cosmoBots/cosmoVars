"""Constants shared by tests and conftest (importable as ``tests.support``)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from cosmovars import ErrorCode, ResolvedValue

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
MILESTONES = ("M0", "M1", "M2", "M3", "M4", "M5", "M6", "future")
CURRENT_MILESTONE: str = PYPROJECT["tool"]["cosmovars"]["current-milestone"]


def error_code(entry: ResolvedValue) -> ErrorCode | None:
    """The code of the error of a resolved value, ``None`` if it has none."""
    return None if entry.error is None else entry.error.code
