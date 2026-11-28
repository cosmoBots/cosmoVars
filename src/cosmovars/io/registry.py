"""Pluggable registry of import/export formats.

Adding a format never touches the core: a module registers a :class:`Format` here.
Optional formats are registered by name and import their dependency only when used.
"""
# Design: ADR-0009, ADR-0014.

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Literal

from cosmovars.errors import FormatNotSupportedError

# Imported at run time, not only for type checking, so that the documentation can
# resolve the signatures of export() and import_(); importing cosmovars.io loads the
# package, and with it these modules, anyway.
from cosmovars.overlay import OnConflict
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
    #: Spreadsheet with manifest and base sheet: import is a three-way session (ADR-0009).
    round_trip: bool = False


_SHEET: tuple[Mode, ...] = ("definitions",)

FORMATS: dict[str, Format] = {
    "json": Format("json", (".json",), "cosmovars.io.json_io"),
    "csv": Format("csv", (".csv",), "cosmovars.io.csv_io"),
    "yaml": Format("yaml", (".yaml", ".yml"), "cosmovars.io.yaml_io", extra="yaml"),
    # Spreadsheets: values plus the expression as text, never native formulas.
    # A sheet always carries both, so they only have the "definitions" mode.
    "ods": Format("ods", (".ods",), "cosmovars.io.ods_io", modes=_SHEET, round_trip=True),
    "xlsx": Format(
        "xlsx", (".xlsx",), "cosmovars.io.xlsx_io", extra="xlsx", modes=_SHEET, round_trip=True
    ),
}


def format_for(path: str | Path, name: str | None = None) -> Format:
    """Resolve a format by explicit name or by file suffix."""
    if name is not None:
        if name not in FORMATS:
            raise FormatNotSupportedError(f"no format named {name!r}")
        return FORMATS[name]
    suffix = Path(path).suffix.lower()
    for fmt in FORMATS.values():
        if suffix in fmt.suffixes:
            return fmt
    raise FormatNotSupportedError(f"no format registered for {suffix!r}")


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
    if mode not in fmt.modes:
        raise FormatNotSupportedError(f"format {fmt.name!r} has no {mode!r} mode")
    writer: Callable[..., None] = import_module(fmt.module).export
    writer(store, Path(path), mode=mode, tables=tables)


def import_(
    store: Store,
    path: str | Path,
    *,
    format: str | None = None,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> Any:
    """Import definitions from ``path`` into ``store``; ``message`` names the revision.

    For round-trip spreadsheets (ODS/XLSX) the import is a session committed with
    ``on_conflict``; ``force`` accepts a sheet exported from another store. Returns the
    commit report when there is one.
    """
    fmt = format_for(path, format)
    if not fmt.can_import:
        raise FormatNotSupportedError(f"format {fmt.name!r} is export-only")
    reader: Callable[..., Any] = import_module(fmt.module).import_
    if fmt.round_trip:
        return reader(store, Path(path), message=message, on_conflict=on_conflict, force=force)
    return reader(store, Path(path), message=message)
