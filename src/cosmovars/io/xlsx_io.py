"""Excel import/export (extra ``xlsx``) with the same layout as ODS (ADR-0009).

Values plus the expression as text, never native formulas. Layout and round-trip logic
live in :mod:`cosmovars.io.sheets`; this module only reads and writes cells.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from cosmovars._features import require
from cosmovars._planned import planned
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import Workbook

if TYPE_CHECKING:
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store


def write_workbook(workbook: Workbook, path: Path) -> None:
    """Write sheets as plain text/number cells (never formulas)."""
    require("openpyxl", extra="xlsx", feature="Excel export")
    planned("M2", "XLSX writer")


def read_workbook(path: Path) -> Workbook:
    """Read every sheet as plain cell values."""
    require("openpyxl", extra="xlsx", feature="Excel import")
    planned("M2", "XLSX reader")


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` to ``path``."""
    require("openpyxl", extra="xlsx", feature="Excel export")
    planned("M2", "xlsx export")


def import_(
    store: Store,
    path: Path,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Read ``path`` into ``store`` (three-way session if it has a manifest)."""
    require("openpyxl", extra="xlsx", feature="Excel import")
    planned("M2", "xlsx import")
