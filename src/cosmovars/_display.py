"""Rich display of tables and parameter spaces in Jupyter and IPython.

One set of rows, built once, rendered as HTML (``_repr_html_``) and as aligned text
(``_repr_pretty_``). Not API: the content and the format may change in any release.
"""
# Design: ADR-0022.

from __future__ import annotations

import html
import re
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from cosmovars.errors import CosmovarsError
from cosmovars.expr import MATH_CONSTANTS, parse
from cosmovars.model import Parameter, Ref, ResolvedValue, is_constant, resolve_reference
from cosmovars.units import _typeset

#: Parameters drawn at most; the rest is summarised in a note.
MAX_ROWS = 60

COLUMNS = (
    "parameter", "expression", "value", "unit", "tolerance", "uncertainty", "bounds",
    "notices",
)  # fmt: skip
#: Columns shown even when every row leaves them empty.
_ALWAYS = 3
#: Columns aligned to the right (value, tolerance, uncertainty, bounds).
_RIGHT = frozenset({2, 4, 5, 6})

_CELL = "padding:0.2em 0.6em;text-align:{align};vertical-align:top"
# The row of each table is a band, with a line above it from the second table on, and
# the parameters are indented under it. Translucent grey works in light and dark themes.
_GROUP = "background:rgba(127,127,127,0.12);padding-top:0.35em;padding-bottom:0.35em"
_GROUP_LINE = ";border-top:1px solid rgba(127,127,127,0.6)"
_INDENT = ";padding-left:1.4em"
# Lighter than the name, relative to the text colour of the theme, light or dark.
_DESCRIPTION = "font-weight:normal;opacity:0.75"


class _Space(Protocol):
    """What the display reads of a parameter space."""

    def tables(self) -> list[str]: ...
    def table_description(self, name: str) -> str: ...
    def parameter(self, ref: str) -> Parameter: ...
    def snapshot(self) -> Any: ...


#: A piece of an expression: its text, and the qualified reference if it is a shortened
#: reference (``None`` otherwise).
type _Piece = tuple[str, str | None]


@dataclass(frozen=True, slots=True)
class _Row:
    cells: tuple[str, ...]
    description: str
    #: The unit as written (``kg/m**3``); ``cells`` holds it typeset.
    unit: str
    #: The expression in pieces: text, or a shortened reference and its qualified form.
    expression: tuple[_Piece, ...]


@dataclass(frozen=True, slots=True)
class _Group:
    table: str
    description: str
    rows: tuple[_Row, ...]


@dataclass(frozen=True, slots=True)
class _Display:
    groups: tuple[_Group, ...]
    #: Parameters left out by the truncation.
    hidden: int

    def visible(self) -> list[int]:
        rows = [row for group in self.groups for row in group.rows]
        return [i for i in range(len(COLUMNS)) if i < _ALWAYS or any(row.cells[i] for row in rows)]


def build(space: _Space, tables: Iterable[str]) -> _Display:
    """The rows of ``tables`` of ``space``, with relative parameter names."""
    snapshot = space.snapshot()
    names = list(tables)
    wanted = set(names)
    refs: dict[str, list[str]] = {name: [] for name in names}
    for ref in snapshot:
        table, _, _ = ref.rpartition(".")
        if table in wanted:
            refs[table].append(ref)
    groups = []
    drawn = hidden = 0
    for name in names:
        rows = []
        for ref in refs[name]:
            if drawn == MAX_ROWS:
                hidden += 1
                continue
            rows.append(_row(ref, name, space.parameter(ref), snapshot[ref]))
            drawn += 1
        if rows or not hidden:
            groups.append(_Group(name, space.table_description(name), tuple(rows)))
    return _Display(tuple(groups), hidden)


def _row(ref: str, table: str, parameter: Parameter, resolved: ResolvedValue) -> _Row:
    error = resolved.error
    # A field in error (tolerance, bounds…) keeps the nominal value usable.
    value = "—" if error is not None and error.field is None else _number(resolved.value)
    notes = [f"error: {error.message}"] if error is not None else []
    notes.extend(notice.message for notice in resolved.notices)
    unit = resolved.unit or ""
    cells = (
        ref.removeprefix(table + "."),
        parameter.expression,
        value,
        _typeset.to_text(unit),
        _tolerance(resolved.tolerance),
        "" if resolved.uncertainty is None else _number(resolved.uncertainty),
        _bounds(resolved.min, resolved.max),
        "; ".join(notes),
    )
    mounts = () if resolved.origin is None else (resolved.origin.mount,)
    pieces = _short_references(parameter.expression, Ref.parse(ref), mounts)
    return _Row(cells, parameter.description, unit, pieces)


_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def _short_references(text: str, origin: Ref, mounts: Container[str]) -> tuple[_Piece, ...]:
    """``text`` with each reference to another table shortened to its name, or to the
    shortest ending that no other name of the expression shares.

    Local names and constants (``const.g0``) stay as written.
    """
    try:
        spans = parse(text).references
    except CosmovarsError:  # stored expressions parse; a display never raises
        return ((text, None),)
    taken = set(MATH_CONSTANTS) | {span.text for span in spans if "." not in span.text}
    resolved = [resolve_reference(span.text, origin, mounts) for span in spans]
    targets: dict[str, list[list[str]]] = {}  # qualified -> the written forms, split
    for span, ref in zip(spans, resolved, strict=True):
        if "." in span.text and not is_constant(ref):
            targets.setdefault(str(ref), []).append(span.text.split("."))
    # Lengthen the endings that collide until none does (or they are written in full).
    size = dict.fromkeys(targets, 1)

    def shown(target: str) -> set[str]:
        return {".".join(parts[-size[target] :]) for parts in targets[target]}

    while True:
        owners: dict[str, set[str]] = {}
        for target in targets:
            for name in shown(target):
                owners.setdefault(name, set()).add(target)
        clashing = {
            target
            for name, group in owners.items()
            if len(group) > 1 or name in taken
            for target in group
            if size[target] < max(len(parts) for parts in targets[target])
        }
        if not clashing:
            break
        for target in clashing:
            size[target] += 1
    breaks = [0] + [m.end() for m in _LINE_BREAK.finditer(text)]
    pieces: list[_Piece] = []
    pos = 0
    for span, ref in zip(spans, resolved, strict=True):
        start = breaks[span.lineno - 1] + span.col
        end = breaks[span.lineno - 1] + span.end_col
        target = str(ref)
        if target not in targets:
            continue
        name = ".".join(span.text.split(".")[-size[target] :])
        pieces += [(text[pos:start], None), (name, target)]
        pos = end
    pieces.append((text[pos:], None))
    return tuple(piece for piece in pieces if piece[0])


def _number(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, bool | int):
        return str(value)
    return repr(value)


def _tolerance(pair: tuple[Any, Any] | None) -> str:
    if pair is None:
        return ""
    upper, lower = pair
    if upper == -lower and upper > 0:
        return f"± {_number(upper)}"
    return f"{_signed(upper)} / {_signed(lower)}"


def _signed(deviation: Any) -> str:
    """A deviation with its sign; zero has none (ISO 286: ``+0.021 / 0``)."""
    text = _number(deviation)
    return "+" + text if isinstance(deviation, int | float) and deviation > 0 else text


def _bounds(low: Any, high: Any) -> str:
    if low is None and high is None:
        return ""
    if high is None:
        return f"≥ {_number(low)}"
    if low is None:
        return f"≤ {_number(high)}"
    return f"[{_number(low)}, {_number(high)}]"


def _note(display: _Display) -> str:
    plural = "parameter" if display.hidden == 1 else "parameters"
    return f"… {display.hidden} more {plural}: display one table at a time with table(name)"


def to_html(display: _Display) -> str:
    """An HTML table: a header row per table, then its parameters."""
    visible = display.visible()
    esc = html.escape
    head = "".join(
        f'<th style="{_CELL.format(align="right" if i in _RIGHT else "left")}">{COLUMNS[i]}</th>'
        for i in visible
    )
    body = []
    for n, group in enumerate(display.groups):
        description = (
            f' <span class="cv-description" style="{_DESCRIPTION}">{esc(group.description)}</span>'
            if group.description
            else ""
        )
        style = _CELL.format(align="left") + ";" + _GROUP + (_GROUP_LINE if n else "")
        body.append(
            f'<tr class="cv-group"><th colspan="{len(visible)}" style="{style}">'
            f"{esc(group.table)}{description}</th></tr>"
        )
        for row in group.rows:
            body.append("<tr>" + "".join(_cell(row, i) for i in visible) + "</tr>")
    if display.hidden:
        body.append(
            f'<tr class="cv-more"><td colspan="{len(visible)}" '
            f'style="{_CELL.format(align="left")}">{esc(_note(display))}</td></tr>'
        )
    return (
        f'<table class="cv-table"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def _cell(row: _Row, i: int) -> str:
    text = html.escape(row.cells[i])
    style = _CELL.format(align="right" if i in _RIGHT else "left")
    if i in _RIGHT or i in (0, 3):
        style += ";white-space:nowrap"
    if i == 0:
        style += _INDENT
    if i == 0 and row.description:
        title = html.escape(row.description)
        return f'<td class="cv-name" style="{style}" title="{title}">{text}</td>'
    if i == 3 and row.unit:
        # The written form as a tooltip, to copy it into an expression.
        title = html.escape(row.unit)
        typeset = _typeset.to_html(row.unit)
        return f'<td class="cv-unit" style="{style}" title="{title}">{typeset}</td>'
    if i == 1:
        code = "".join(_piece(text, target) for text, target in row.expression)
        return f'<td class="cv-expression" style="{style}"><code>{code}</code></td>'
    return f'<td class="cv-{COLUMNS[i]}" style="{style}">{text}</td>'


def _piece(text: str, target: str | None) -> str:
    if target is None:
        return html.escape(text)
    return (
        f'<span class="cv-ref" title="{html.escape(target)}" '
        f'style="text-decoration:underline dotted">{html.escape(text)}</span>'
    )


def to_text(display: _Display) -> str:
    """Aligned text: the column header, then each table and its indented parameters."""
    visible = display.visible()
    rows = [row.cells for group in display.groups for row in group.rows]
    widths = {i: max([len(COLUMNS[i]), *(len(cells[i]) for cells in rows)]) for i in visible}

    def line(cells: Sequence[str]) -> str:
        return (
            "  "
            + "  ".join(
                cells[i].rjust(widths[i]) if i in _RIGHT else cells[i].ljust(widths[i])
                for i in visible
            ).rstrip()
        )

    lines = [line(COLUMNS)]
    for group in display.groups:
        lines.append(f"{group.table}  {group.description}".rstrip())
        lines.extend(line(row.cells) for row in group.rows)
    if display.hidden:
        lines.append(_note(display))
    return "\n".join(lines)
