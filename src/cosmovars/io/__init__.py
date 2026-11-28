"""Import/export of tables. Optional formats load their dependency lazily."""
# Design: ADR-0009.

from cosmovars.io.registry import FORMATS, Format, Mode, export, format_for, import_

__all__ = ["FORMATS", "Format", "Mode", "export", "format_for", "import_"]
