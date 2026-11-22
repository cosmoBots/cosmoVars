"""YAML import/export (optional extra ``yaml``, ADR-0014)."""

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
    require("yaml", extra="yaml", feature="YAML import/export")
    planned("M2", "yaml export")


def import_(store: Store, path: Path, *, message: str = "") -> None:
    """Read definitions from ``path`` into ``store``."""
    require("yaml", extra="yaml", feature="YAML import/export")
    planned("M2", "yaml import")
