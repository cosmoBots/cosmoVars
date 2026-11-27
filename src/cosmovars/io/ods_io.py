"""ODS (LibreOffice) import/export with the standard library only.

An ``.ods`` file is a zip with ``mimetype`` stored first and uncompressed, and the cells
in ``content.xml``. The reader expands ``table:number-*-repeated``, interprets
``text:s``/``text:tab``/``text:line-break``/multiple ``text:p`` and returns formula cells
as :class:`~cosmovars.io.sheets.Formula`, which the import rejects.
"""
# Design: ADR-0009.

from __future__ import annotations

import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from cosmovars.errors import SheetError
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import Formula, Workbook, apply_workbook, cell_text, to_workbook

if TYPE_CHECKING:
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store

MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"

_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_NAMESPACES = f'xmlns:office="{_OFFICE}" xmlns:style="{_STYLE}" xmlns:text="{_TEXT}" ' + (
    f'xmlns:table="{_TABLE}" office:version="1.3"'
)

#: Limits of the reader: LibreOffice's own sheet size; beyond, the file is not ours.
MAX_ROWS = 1_048_576
MAX_COLUMNS = 16_384


# --- writer -----------------------------------------------------------------------------
def write_workbook(workbook: Workbook, path: Path) -> None:
    """Write sheets as plain text/number cells (never formulas).

    Strings are text cells, ints and floats number cells, ``None`` and ``""`` empty
    cells. Entries carry a fixed date, so equal workbooks give equal files.
    """
    files = {
        "META-INF/manifest.xml": _MANIFEST,
        "styles.xml": f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<office:document-styles {_NAMESPACES}/>\n",
        "content.xml": _content(workbook),
    }
    with zipfile.ZipFile(path, "w") as package:
        package.writestr(_entry("mimetype", zipfile.ZIP_STORED), MIMETYPE)
        for name, text in files.items():
            package.writestr(_entry(name, zipfile.ZIP_DEFLATED), text.encode("utf-8"))


_MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" \
manifest:version="1.3">
 <manifest:file-entry manifest:full-path="/" manifest:version="1.3" \
manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
"""


def _entry(name: str, compression: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = compression
    return info


def _content(workbook: Workbook) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        f"<office:document-content {_NAMESPACES}>",
        "<office:automatic-styles>",
        '<style:style style:name="ta1" style:family="table">'
        '<style:table-properties table:display="true"/></style:style>',
        '<style:style style:name="ta2" style:family="table">'
        '<style:table-properties table:display="false"/></style:style>',
        "</office:automatic-styles>",
        "<office:body><office:spreadsheet>",
    ]
    for name, rows in workbook.sheets.items():
        style = "ta2" if name in workbook.hidden else "ta1"
        parts.append(f"<table:table table:name={quoteattr(name)} table:style-name={style!r}>")
        width = max((len(row) for row in rows), default=0)
        if width:
            parts.append(f'<table:table-column table:number-columns-repeated="{width}"/>')
        for row in rows:
            parts.append("<table:table-row>")
            parts.extend(_cell(value) for value in row)
            parts.append("</table:table-row>")
        parts.append("</table:table>")
    parts.append("</office:spreadsheet></office:body></office:document-content>\n")
    return "".join(parts)


def _cell(value: Any) -> str:
    if value is None or value == "":
        return "<table:table-cell/>"
    if isinstance(value, int | float) and not isinstance(value, bool):
        return (
            f'<table:table-cell office:value-type="float" office:value="{value!r}">'
            f"<text:p>{escape(cell_text(value))}</text:p></table:table-cell>"
        )
    if not isinstance(value, str):
        raise TypeError(f"cannot write a cell of type {type(value).__name__}")
    paragraphs = "".join(f"<text:p>{_paragraph(line)}</text:p>" for line in value.split("\n"))
    return f'<table:table-cell office:value-type="string">{paragraphs}</table:table-cell>'


def _paragraph(line: str) -> str:
    """ODF collapses runs of spaces: every space after the first, or leading, is ``text:s``."""
    parts = []
    after_space = True  # a leading space would be dropped as well
    for char in line:
        if char == "\t":
            parts.append("<text:tab/>")
            after_space = False
        elif char == " ":
            parts.append("<text:s/>" if after_space else " ")
            after_space = True
        else:
            parts.append(escape(char))
            after_space = False
    return "".join(parts)


# --- reader -----------------------------------------------------------------------------
def read_workbook(path: Path) -> Workbook:
    """Read every sheet as plain cell values (str, float, bool, ``None`` or Formula).

    Empty rows and cells at the end are dropped; empty cells between values are ``None``.
    """
    try:
        with zipfile.ZipFile(path) as package:
            content = package.read("content.xml")
    except (zipfile.BadZipFile, KeyError):
        raise SheetError(f"{path.name}: not an ODS file") from None
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise SheetError(f"{path.name}: content.xml: {exc}") from None
    hidden_styles = {
        style.get(_q(_STYLE, "name"))
        for style in root.iter(_q(_STYLE, "style"))
        if any(
            props.get(_q(_TABLE, "display")) == "false"
            for props in style.iter(_q(_STYLE, "table-properties"))
        )
    }
    sheets: dict[str, list[list[Any]]] = {}
    hidden: set[str] = set()
    for table in root.iter(_q(_TABLE, "table")):
        name = table.get(_q(_TABLE, "name"), "")
        where = f"{path.name}: sheet {name!r}"
        sheets[name] = _rows(table, where)
        if table.get(_q(_TABLE, "style-name")) in hidden_styles:
            hidden.add(name)
    return Workbook(sheets, frozenset(hidden))


def _q(namespace: str, tag: str) -> str:
    return f"{{{namespace}}}{tag}"


_ROW = _q(_TABLE, "table-row")
_ROW_GROUPS = {_q(_TABLE, tag) for tag in ("table-header-rows", "table-rows", "table-row-group")}
_CELLS = {_q(_TABLE, "table-cell"), _q(_TABLE, "covered-table-cell")}


def _row_elements(element: ET.Element) -> Iterator[ET.Element]:
    """Rows in document order, also those inside header-row and row groups."""
    for child in element:
        if child.tag == _ROW:
            yield child
        elif child.tag in _ROW_GROUPS:
            yield from _row_elements(child)


def _rows(table: ET.Element, where: str) -> list[list[Any]]:
    rows: list[list[Any]] = []
    empty = 0  # empty rows not yet added: only kept if a row with values follows
    for element in _row_elements(table):
        repeat = _repeat(element, "number-rows-repeated")
        cells = _cells(element, where)
        if not cells:
            empty += repeat
            continue
        if len(rows) + empty + repeat > MAX_ROWS:
            raise SheetError(f"{where}: more than {MAX_ROWS} rows")
        rows.extend([] for _ in range(empty))
        rows.extend(list(cells) for _ in range(repeat))
        empty = 0
    return rows


def _cells(row: ET.Element, where: str) -> list[Any]:
    cells: list[Any] = []
    empty = 0
    for element in row:
        if element.tag not in _CELLS:
            continue
        repeat = _repeat(element, "number-columns-repeated")
        value = _value(element)
        if value is None:
            empty += repeat
            continue
        if len(cells) + empty + repeat > MAX_COLUMNS:
            raise SheetError(f"{where}: more than {MAX_COLUMNS} columns")
        cells.extend([None] * empty)
        cells.extend([value] * repeat)
        empty = 0
    return cells


def _repeat(element: ET.Element, attribute: str) -> int:
    try:
        return max(1, int(element.get(_q(_TABLE, attribute), "1")))
    except ValueError:
        return 1


def _value(cell: ET.Element) -> Any:
    formula = cell.get(_q(_TABLE, "formula"))
    if formula is not None:
        return Formula(formula)
    kind = cell.get(_q(_OFFICE, "value-type"))
    if kind in ("float", "percentage", "currency"):
        try:
            return float(cell.get(_q(_OFFICE, "value"), ""))
        except ValueError:
            pass  # fall back to the text shown
    elif kind == "boolean":
        return cell.get(_q(_OFFICE, "boolean-value")) == "true"
    # Only the cell's own paragraphs: a comment (office:annotation) has its own text:p.
    text = "\n".join(_text(p) for p in cell if p.tag == _q(_TEXT, "p"))
    return text or None


def _text(element: ET.Element) -> str:
    """Text of a paragraph or span, with ``text:s``, ``text:tab`` and line breaks."""
    parts = [element.text or ""]
    for child in element:
        if child.tag == _q(_TEXT, "s"):
            parts.append(" " * _count(child))
        elif child.tag == _q(_TEXT, "tab"):
            parts.append("\t")
        elif child.tag == _q(_TEXT, "line-break"):
            parts.append("\n")
        elif child.tag != _q(_OFFICE, "annotation"):
            parts.append(_text(child))  # text:span, text:a, ...
        parts.append(child.tail or "")
    return "".join(parts)


def _count(space: ET.Element) -> int:
    try:
        return max(1, int(space.get(_q(_TEXT, "c"), "1")))
    except ValueError:
        return 1


# --- format entry points ----------------------------------------------------------------
def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` (or some tables) to ``path``: definitions and informative values."""
    write_workbook(to_workbook(store, tables=tables), path)


def import_(
    store: Store,
    path: Path,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Read ``path`` into ``store`` (see :func:`~cosmovars.io.sheets.apply_workbook`)."""
    workbook = read_workbook(path)
    return apply_workbook(store, workbook, message=message, on_conflict=on_conflict, force=force)
