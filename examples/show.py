"""Table rendering for the example notebooks (stdlib only).

``show(store)`` returns an object that Jupyter renders as an HTML table and that reads
as aligned text elsewhere: one row per parameter with its expression, value, unit,
tolerance, uncertainty, bounds, and notices or error. Empty columns are left out.
"""

from __future__ import annotations

import html
from typing import Any

COLUMNS = (
    "parameter", "expression", "value", "unit", "tolerance", "uncertainty", "bounds",
    "notices",
)  # fmt: skip


def _number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return repr(value)
    return f"{value:.6g}"


def _tolerance(pair: tuple[Any, Any] | None) -> str:
    if pair is None:
        return ""
    upper, lower = pair
    if upper == -lower:
        return f"± {_number(upper)}"
    return f"+{_number(upper)} / {_number(lower)}"


def _bounds(low: Any, high: Any) -> str:
    if low is None and high is None:
        return ""
    return f"[{'' if low is None else _number(low)}, {'' if high is None else _number(high)}]"


class Table:
    """Formatted rows, rendered as aligned text or as HTML."""

    def __init__(self, rows: list[tuple[str, ...]]) -> None:
        self.rows = rows

    def _visible(self) -> list[int]:
        return [i for i in range(len(COLUMNS)) if i < 3 or any(r[i] for r in self.rows)]

    def __repr__(self) -> str:
        visible = self._visible()
        widths = {i: max(len(COLUMNS[i]), *(len(r[i]) for r in self.rows)) for i in visible}
        lines = ["  ".join(COLUMNS[i].ljust(widths[i]) for i in visible).rstrip()]
        lines.append("  ".join("-" * widths[i] for i in visible))
        for row in self.rows:
            lines.append("  ".join(row[i].ljust(widths[i]) for i in visible).rstrip())
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        visible = self._visible()
        head = "".join(f"<th>{html.escape(COLUMNS[i])}</th>" for i in visible)
        body = "".join(
            "<tr>" + "".join(f"<td>{html.escape(row[i])}</td>" for i in visible) + "</tr>"
            for row in self.rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def show(space: Any, *tables: str) -> Table:
    """Parameters of ``tables`` (all of them if none is given) with their resolved value."""
    snapshot = space.snapshot()
    rows = []
    for name in tables or space.tables():
        view = space.table(name)
        for parameter in view.names():
            ref = view.ref(parameter)
            resolved = snapshot[ref]
            if resolved.error is not None:
                value, notices = "—", f"error: {resolved.error}"
            else:
                value = _number(resolved.value)
                notices = "; ".join(notice.message for notice in resolved.notices)
            rows.append(
                (
                    ref,
                    space.parameter(ref).expression,
                    value,
                    resolved.unit or "",
                    _tolerance(resolved.tolerance),
                    "" if resolved.uncertainty is None else _number(resolved.uncertainty),
                    _bounds(resolved.min, resolved.max),
                    notices,
                )
            )
    return Table(rows)
