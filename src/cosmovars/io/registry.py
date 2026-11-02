"""Pluggable registry of import/export formats (ADR-0009, ADR-0014).

Adding a format never touches the core: a module registers a :class:`Format` here.
Optional formats are registered by name and import their dependency only when used.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from cosmovars.store import Store

#: ``definitions`` round-trips expressions; ``values`` exports evaluated results only.
Mode = Literal["definitions", "values"]


@dataclass(frozen=True, slots=True)
class Format:
    """An import/export format."""

    name: str
    suffixes: tuple[str, ...]
    module: str
    extra: str | None = None  # optional dependency group, None if stdlib-only
    modes: tuple[Mode, ...] = ("definitions", "values")
    can_import: bool = True


FORMATS: dict[str, Format] = {
    "json": Format("json", (".json",), "cosmovars.io.json_io"),
    "csv": Format("csv", (".csv",), "cosmovars.io.csv_io"),
    "yaml": Format("yaml", (".yaml", ".yml"), "cosmovars.io.yaml_io", extra="yaml"),
    # Excel: values plus the expression as text, never native formulas.
    "xlsx": Format("xlsx", (".xlsx",), "cosmovars.io.xlsx_io", extra="xlsx"),
}


def format_for(path: str | Path, name: str | None = None) -> Format:
    """Resolve a format by explicit name or by file suffix."""
    if name is not None:
        return FORMATS[name]
    suffix = Path(path).suffix.lower()
    for fmt in FORMATS.values():
        if suffix in fmt.suffixes:
            return fmt
    raise ValueError(f"no format registered for {suffix!r}")


def export(
    store: Store,
    path: str | Path,
    *,
    mode: Mode = "definitions",
    format: str | None = None,
    tables: list[str] | None = None,
) -> None:
    """Export ``store`` (or some tables) to ``path``."""
    fmt = format_for(path, format)
    writer: Callable[..., None] = import_module(fmt.module).export
    writer(store, Path(path), mode=mode, tables=tables)


def import_(store: Store, path: str | Path, *, format: str | None = None) -> None:
    """Import definitions from ``path`` into ``store``."""
    fmt = format_for(path, format)
    if not fmt.can_import:
        raise ValueError(f"format {fmt.name!r} is export-only")
    reader: Callable[..., None] = import_module(fmt.module).import_
    reader(store, Path(path))
