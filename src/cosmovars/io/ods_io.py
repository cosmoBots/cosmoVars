"""ODS (LibreOffice) import/export with the standard library only (ADR-0009).

An ``.ods`` file is a zip with ``mimetype`` stored first and uncompressed, and the cells
in ``content.xml``. The reader expands ``table:number-*-repeated``, interprets
``text:s``/``text:line-break``/multiple ``text:p`` and treats formula cells as row errors.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from cosmovars._planned import planned
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import Workbook

if TYPE_CHECKING:
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store

MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"


def write_workbook(workbook: Workbook, path: Path) -> None:
    """Write sheets as plain text/number cells (never formulas)."""
    planned("M2", "ODS writer")


def read_workbook(path: Path) -> Workbook:
    """Read every sheet as plain cell values."""
    planned("M2", "ODS reader")


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` to ``path``."""
    planned("M2", "ods export")


def import_(
    store: Store,
    path: Path,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Read ``path`` into ``store`` (three-way session if it has a manifest)."""
    planned("M2", "ods import")
