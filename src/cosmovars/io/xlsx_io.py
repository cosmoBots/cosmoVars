"""Excel import/export: values plus the expression as text, never native formulas (ADR-0009).

Import reads the expression column; evaluated values are informative only.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from cosmovars._features import require
from cosmovars._planned import planned
from cosmovars.io.registry import Mode

if TYPE_CHECKING:
    from cosmovars.store import Store


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` to ``path``."""
    require("openpyxl", extra="xlsx", feature="Excel export")
    planned("M2", "xlsx export")


def import_(store: Store, path: Path) -> None:
    """Read definitions (expression column) from ``path`` into ``store``."""
    require("openpyxl", extra="xlsx", feature="Excel import")
    planned("M2", "xlsx import")
