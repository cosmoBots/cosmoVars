"""Sphinx configuration of the documentation site (ADR-0021).

Build: ``uv run --group docs sphinx-build -E -W --keep-going -b html website site``.
``-E`` reads every page again: an incremental build rewrites only the changed pages, and
the others keep an outdated top menu.

Before reading the sources, this file writes the pages built from the repository, which
git ignores: ``examples/`` (the notebooks with their stored outputs, and their README as
the index) and ``cli.md`` (the help of every command, from its argument parser). It also
prepares JupyterLite, which runs the example notebooks in the browser, in ``_lite/``: its
configuration, the cosmovars wheel and the notebooks it serves.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from sphinx.util import logging
from sphinx.util.docstrings import prepare_docstring

import cosmovars

logger = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

project = "cosmovars"
copyright = "2026, the cosmovars authors"
release = version = cosmovars.__version__

extensions = ["sphinx.ext.autodoc", "sphinx.ext.intersphinx", "myst_nb", "jupyterlite_sphinx"]

# Every reference must resolve (with -W, a broken one fails the build). Types of the
# standard library link to the Python documentation, whose inventory the build downloads.
nitpicky = True
intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}
# Internal types that public signatures still name; they are not exported (ADR-0021).
nitpick_ignore = [
    ("py:class", "cosmovars.overlay.ParameterSpace"),  # TableView(space=…), RevisionView
    ("py:class", "cosmovars.backends.base.Backend"),  # Store(backend=…)
]
exclude_patterns = ["_build", "**/.ipynb_checkpoints", "_lite", "_contents"]
myst_enable_extensions = ["colon_fence"]
myst_heading_anchors = 3
nb_execution_mode = "off"  # the notebooks keep their outputs; tests/examples refreshes them
# A page that sets ``mystnb: execution_mode: force`` (the tutorials) runs at every build,
# in a temporary directory; a failing cell fails the build, unless tagged raises-exception.
nb_execution_in_temp = True
nb_execution_raise_on_error = True
nb_execution_timeout = 120

autodoc_default_options = {"members": True, "member-order": "bysource", "show-inheritance": True}
autoclass_content = "both"
autodoc_typehints = "signature"
autodoc_preserve_defaults = True

# JupyterLite (jupyterlite-sphinx) builds into site/lite/ from _lite/ and serves the
# notebooks of _lite/examples/, which it copies to _contents/ (a folder it empties at
# every build). Pyodide, the Python of the browser, loads from a CDN when a page opens.
jupyterlite_dir = str(HERE / "_lite")
jupyterlite_contents = ["_lite/examples"]
jupyterlite_bind_ipynb_suffix = False  # myst-nb renders the notebooks

html_theme = "pydata_sphinx_theme"
html_title = f"cosmovars {release}"
html_theme_options = {
    "github_url": "https://github.com/cosmoBots/cosmoVars",
    "show_toc_level": 2,
    "navigation_with_keys": False,
    "secondary_sidebar_items": ["page-toc"],
}
html_sidebars: dict[str, list[str]] = {"index": [], "CHANGELOG": [], "cli": []}
html_static_path = ["_static"]
html_css_files = ["custom.css"]


# --- pages built from the repository ---------------------------------------------------


def _write(path: Path, text: str) -> None:
    """Write only when the text changes, so Sphinx does not rebuild the page."""
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def _notebook(path: Path) -> dict[str, Any]:
    notebook: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return notebook


def _write_notebook(path: Path, notebook: dict[str, Any]) -> None:
    _write(path, json.dumps(notebook, indent=1, ensure_ascii=False) + "\n")


def _run_link(name: str) -> str:
    """The button that opens the notebook ``name`` in JupyterLite, in a new tab."""
    url = f"../lite/notebooks/index.html?path=examples/{name}"
    return f'<a class="cv-run" href="{url}" target="_blank" rel="noopener">Run in the browser</a>'


def _examples() -> None:
    target = HERE / "examples"
    target.mkdir(exist_ok=True)
    notebooks = sorted((ROOT / "examples").glob("*.ipynb"))
    for notebook in notebooks:
        page = _notebook(notebook)
        # Under the title, the button that runs the notebook in the browser.
        first = page["cells"][0]
        title, _, rest = "".join(first["source"]).partition("\n")
        first["source"] = f"{title}\n\n{_run_link(notebook.name)}\n{rest}"
        _write_notebook(target / notebook.name, page)
    index = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    # What follows the mark (keeping the notebooks' outputs) is for contributors.
    index = index.partition("<!-- docs:examples:end -->")[0]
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


# The first cell of each notebook in JupyterLite. Without a service worker (a private
# window, some browsers), the kernel does not see the notebook's folder: show.py is then
# downloaded from the site, whose root is the start of the kernel's URL.
_INSTALL = """%pip install cosmovars

from pathlib import Path

if not Path("show.py").exists():  # the table helper of the examples
    from js import location
    from pyodide.http import pyfetch

    site = location.href.split("/extensions/")[0]
    response = await pyfetch(f"{site}/files/examples/show.py")
    Path("show.py").write_text(await response.string())"""


def _lite() -> None:
    """Prepare JupyterLite: the cosmovars wheel and the notebooks, without outputs."""
    lite = HERE / "_lite"
    shutil.rmtree(lite / "pypi", ignore_errors=True)
    # JupyterLite indexes the wheels of pypi/, and %pip install takes them from there.
    # uv run gives its own path in UV.
    uv = os.environ.get("UV", "uv")
    command = [uv, "build", "--wheel", "--out-dir", str(lite / "pypi"), str(ROOT)]
    built = subprocess.run(command, capture_output=True, text=True)
    if built.returncode:
        raise RuntimeError(f"cannot build the cosmovars wheel:\n{built.stderr}")
    config = {"LiteBuildConfig": {"no_sourcemaps": True}}
    _write(lite / "jupyter_lite_config.json", json.dumps(config, indent=2) + "\n")
    # Its task database would skip copying the notebooks into a new site/ (jupyter lite
    # runs in this folder).
    (HERE / ".jupyterlite.doit.db").unlink(missing_ok=True)

    target = lite / "examples"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "examples" / "show.py", target / "show.py")
    for path in sorted((ROOT / "examples").glob("*.ipynb")):
        notebook = _notebook(path)
        for cell in notebook["cells"]:
            if cell["cell_type"] == "code":
                cell["outputs"], cell["execution_count"] = [], None
        install = {"cell_type": "code", "id": "install", "metadata": {}, "source": _INSTALL}
        install |= {"execution_count": None, "outputs": []}
        notebook["cells"].insert(1, install)
        notebook["metadata"]["kernelspec"] = {
            "name": "python",
            "display_name": "Python (Pyodide)",
            "language": "python",
        }
        _write_notebook(target / path.name, notebook)


_examples()
_cli()
_lite()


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
        # The docstring points to the README, which help() readers have; here, the page.
        text = text.replace('"Stability" in the README', ":doc:`/stability`")
        indent = match.group(1)
        box = [f"{indent}.. admonition:: Experimental", f"{indent}   :class: warning", ""]
        lines[i:end] = [*box, f"{indent}   {text[:1].upper()}{text[1:]}"]
        return


def _no_builtin_docstring(
    app: Any, what: str, name: str, obj: Any, options: Any, lines: list[str]
) -> None:
    """Drop the docstring of a constant's type (``frozenset``, ``dict``), not its own.

    autodoc falls back to it for a constant without a ``#:`` comment; the API page
    describes the constant in the directive's content, which comes after.
    """
    doc = type(obj).__doc__
    if what != "data" or not doc or type(obj).__module__ != "builtins":
        return
    builtin = prepare_docstring(doc)
    if lines[: len(builtin)] == builtin:
        del lines[: len(builtin)]


# --- every public name is published ----------------------------------------------------

#: The modules whose ``__all__`` is the public API; the same tuple as in
#: ``tests/architecture/test_stability.py`` (``test_docs_site.py`` checks it).
PUBLIC_MODULES = ("cosmovars", "cosmovars.expr", "cosmovars.units", "cosmovars.io")


def _check_published(app: Any, env: Any) -> None:
    """Warn about each public name the site does not document.

    ``test_docs_site.py`` checks that every name is in a directive; this checks that
    autodoc really rendered it, which it does not for a re-exported constant without
    a description, silently. The build runs with ``-W``, so a warning fails it.
    """
    documented = env.get_domain("py").objects
    for module in PUBLIC_MODULES:
        for name in importlib.import_module(module).__all__:
            if name != "__version__" and f"{module}.{name}" not in documented:
                logger.warning(
                    "%s.%s is public but has no entry in the API reference", module, name
                )


_FACTORY = re.compile(r"\s*=\s*<factory>")


def _no_factory_default(
    app: Any,
    what: str,
    name: str,
    obj: Any,
    options: Any,
    signature: str | None,
    return_annotation: str | None,
) -> tuple[str | None, str | None] | None:
    """Write a dataclass field with ``default_factory`` as ``= ...``, not ``=<factory>``.

    ``<factory>`` is not Python, so Sphinx cannot parse the signature: it shows it as
    text, with its ``~module.Name`` references raw and its types unlinked.
    """
    if signature is None or "<factory>" not in signature:
        return None
    return _FACTORY.sub(" = ...", signature), return_annotation


def _public_bases(app: Any, name: str, obj: Any, options: Any, bases: list[Any]) -> None:
    """Show only public bases: ``Overlay`` or ``ParameterSpace`` tell a reader nothing.

    With none left, ``object``, as for any other class (an empty list prints "Bases:").
    """
    bases[:] = [
        base
        for base in bases
        if not base.__module__.startswith("cosmovars")
        or base in (getattr(cosmovars, n) for n in cosmovars.__all__)
    ] or [object]


def setup(app: Any) -> None:
    app.connect("autodoc-process-bases", _public_bases)
    app.connect("autodoc-process-docstring", _experimental_box)
    app.connect("autodoc-process-docstring", _no_builtin_docstring)
    app.connect("autodoc-process-signature", _no_factory_default)
    app.connect("env-check-consistency", _check_published)
