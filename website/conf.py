"""Sphinx configuration of the documentation site (ADR-0021).

Build: ``uv run --group docs sphinx-build -W --keep-going -b html website site``.
Before reading the sources, this file writes the pages built from the repository, which
git ignores: ``examples/`` (the notebooks with their stored outputs, and their README as
the index) and ``cli.md`` (the help of every command, from its argument parser).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
from pathlib import Path
from typing import Any

import cosmovars

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

project = "cosmovars"
copyright = "2026, the cosmovars authors"
release = version = cosmovars.__version__

extensions = ["sphinx.ext.autodoc", "myst_nb"]
exclude_patterns = ["_build", "**/.ipynb_checkpoints"]
myst_enable_extensions = ["colon_fence"]
myst_heading_anchors = 3
nb_execution_mode = "off"  # the notebooks keep their outputs; tests/examples refreshes them

autodoc_default_options = {"members": True, "member-order": "bysource", "show-inheritance": True}
autoclass_content = "both"
autodoc_typehints = "signature"
autodoc_preserve_defaults = True

html_theme = "pydata_sphinx_theme"
html_title = f"cosmovars {release}"
html_theme_options = {
    "github_url": "https://github.com/cosmoBots/cosmoVars",
    "show_toc_level": 2,
    "navigation_with_keys": False,
    "secondary_sidebar_items": ["page-toc"],
}
html_sidebars: dict[str, list[str]] = {"index": [], "CHANGELOG": [], "cli": []}


# --- pages built from the repository ---------------------------------------------------


def _write(path: Path, text: str) -> None:
    """Write only when the text changes, so Sphinx does not rebuild the page."""
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def _examples() -> None:
    target = HERE / "examples"
    target.mkdir(exist_ok=True)
    notebooks = sorted((ROOT / "examples").glob("*.ipynb"))
    for notebook in notebooks:
        copy = target / notebook.name
        if not copy.exists() or copy.read_bytes() != notebook.read_bytes():
            shutil.copyfile(notebook, copy)
    index = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    toctree = ["", "```{toctree}", ":hidden:", "", *(nb.stem for nb in notebooks), "```", ""]
    _write(target / "index.md", index + "\n".join(toctree))


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _help(parser: argparse.ArgumentParser, level: int, title: str) -> list[str]:
    lines = [f"{'#' * level} `{title}`", "", "```text", parser.format_help().rstrip(), "```", ""]
    for name, sub in _subcommands(parser).items():
        lines += _help(sub, level + 1, f"{title} {name}")
    return lines


def _cli() -> None:
    os.environ["COLUMNS"] = "88"  # argparse wraps to the terminal; the page wants one width
    from cosmovars.cli import COMMANDS, build_parser

    parser = build_parser()
    lines = [
        "# Command line",
        "",
        "The `cosmovars` command works on a store given by its path: a `.cvstore` directory",
        "or a `.sqlite3` file. Its exit codes:",
        "",
        "| Code | Meaning |",
        "|---|---|",
        "| 0 | everything resolves |",
        "| 1 | some parameter is in error |",
        "| 2 | the command cannot run (bad arguments, an unknown reference, a rejected write…) |",
        "| 3 | `import`, `revert`, `variant promote` or `mount update` found conflicts |",
        "",
        "| Command | What it does |",
        "|---|---|",
        *[f"| [`{name}`](#cosmovars-{name}) | {text} |" for name, text in COMMANDS.items()],
        "",
        "```text",
        parser.format_help().rstrip(),
        "```",
        "",
    ]
    for name, sub in _subcommands(parser).items():
        lines += _help(sub, 2, f"cosmovars {name}")
    _write(HERE / "cli.md", "\n".join(lines))


_examples()
_cli()


# --- the experimental mark -------------------------------------------------------------

_EXPERIMENTAL = re.compile(r"^(\s*)Experimental: (.*)$")


def _experimental_box(
    app: Any, what: str, name: str, obj: Any, options: Any, lines: list[str]
) -> None:
    """Show the ``Experimental:`` paragraph (``test_stability.py``) as a warning box."""
    for i, line in enumerate(lines):
        match = _EXPERIMENTAL.match(line)
        if match is None:
            continue
        end = i + 1
        while end < len(lines) and lines[end].strip():
            end += 1
        text = " ".join([match.group(2), *(ln.strip() for ln in lines[i + 1 : end])])
        indent = match.group(1)
        box = [f"{indent}.. admonition:: Experimental", f"{indent}   :class: warning", ""]
        lines[i:end] = [*box, f"{indent}   {text[:1].upper()}{text[1:]}"]
        return


def setup(app: Any) -> None:
    app.connect("autodoc-process-docstring", _experimental_box)
