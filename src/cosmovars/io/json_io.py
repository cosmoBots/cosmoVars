"""JSON import/export: canonical, diff-friendly (ADR-0009)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from cosmovars._planned import planned
from cosmovars.io.registry import Mode

if TYPE_CHECKING:
    from cosmovars.store import Store


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` to ``path``."""
    planned("M2", "json export")


def import_(store: Store, path: Path, *, message: str = "") -> None:
    """Read definitions from ``path`` into ``store``."""
    planned("M2", "json import")
