"""Run the example notebooks (``examples/*.ipynb``) with the stdlib only.

Each code cell runs in one shared namespace, as in a Jupyter kernel started in
``examples/``: printed text becomes a ``stream`` output, a final expression an
``execute_result`` and each value given to ``display()`` a ``display_data``, with
``text/plain`` (``_repr_pretty_`` if the value has it, else ``repr``) plus ``text/html``
when the value has ``_repr_html_``. Jupyter is not a dependency: this is enough for the
examples, which only print and show values.

Refresh the outputs stored in the notebooks after editing them::

    uv run python -m tests.examples.notebooks
"""

from __future__ import annotations

import ast
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def notebooks() -> list[Path]:
    """The example notebooks, in reading order."""
    return sorted(EXAMPLES.glob("*.ipynb"))


def _source(cell: dict[str, Any]) -> str:
    source = cell["source"]
    return source if isinstance(source, str) else "".join(source)


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


class _Printer:
    """The part of IPython's pretty printer that ``_repr_pretty_`` uses."""

    def __init__(self) -> None:
        self.text_parts: list[str] = []

    def text(self, text: str) -> None:
        self.text_parts.append(text)


def _data(value: Any) -> dict[str, list[str]]:
    """The MIME bundle Jupyter makes of ``value``."""
    if hasattr(value, "_repr_pretty_"):
        printer = _Printer()
        value._repr_pretty_(printer, False)
        plain = "".join(printer.text_parts)
    else:
        plain = repr(value)
    data = {"text/plain": _lines(plain)}
    if hasattr(value, "_repr_html_"):
        data["text/html"] = _lines(value._repr_html_())
    return data


def _run_cell(code: str, namespace: dict[str, Any], count: int) -> list[dict[str, Any]]:
    tree = ast.parse(code)
    last = tree.body[-1] if tree.body else None
    if isinstance(last, ast.Expr):
        tree.body.pop()
    else:
        last = None
    outputs: list[dict[str, Any]] = []
    out = io.StringIO()

    def flush() -> None:
        if out.getvalue():
            text = _lines(out.getvalue())
            outputs.append({"name": "stdout", "output_type": "stream", "text": text})
            out.seek(0)
            out.truncate()

    def display(*values: Any) -> None:
        flush()
        for value in values:
            output = {"data": _data(value), "metadata": {}, "output_type": "display_data"}
            outputs.append(output)

    namespace["display"] = display  # a builtin of the IPython kernel
    with redirect_stdout(out):
        exec(compile(tree, "<cell>", "exec"), namespace)
        value = None
        if last is not None:
            value = eval(compile(ast.Expression(last.value), "<cell>", "eval"), namespace)
    flush()
    if value is not None:
        outputs.append(
            {
                "data": _data(value),
                "execution_count": count,
                "metadata": {},
                "output_type": "execute_result",
            }
        )
    return outputs


def execute(path: Path) -> dict[str, Any]:
    """Run every code cell of ``path`` and return the notebook with fresh outputs."""
    notebook: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    namespace: dict[str, Any] = {"__name__": "__main__"}
    cwd = Path.cwd()
    sys.path.insert(0, str(path.parent))
    os.chdir(path.parent)
    try:
        count = 0
        for cell in notebook["cells"]:
            if cell["cell_type"] != "code":
                continue
            count += 1
            try:
                cell["outputs"] = _run_cell(_source(cell), namespace, count)
            except Exception as exc:
                raise RuntimeError(f"{path.name}, code cell {count} failed: {exc!r}") from exc
            cell["execution_count"] = count
    finally:
        os.chdir(cwd)
        sys.path.remove(str(path.parent))
    return notebook


def write(path: Path, notebook: dict[str, Any]) -> None:
    """Save ``notebook`` as Jupyter does (one-space indent, LF, trailing newline)."""
    text = json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    for path in notebooks():
        write(path, execute(path))
        print(f"updated {path.relative_to(EXAMPLES.parent)}")


if __name__ == "__main__":
    main()
