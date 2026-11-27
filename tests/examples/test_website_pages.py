"""The examples of the pages of the site (``website/*.md``) run as they are shown.

The examples are ``pycon`` code blocks, run as doctests in the order of the page, sharing
its names. The page of the expression language also lists every function.
"""

from __future__ import annotations

import doctest
import re
from pathlib import Path

import pytest

from cosmovars.expr import ALLOWED_FUNCTIONS

pytestmark = pytest.mark.milestone("M4")

WEBSITE = Path(__file__).resolve().parents[2] / "website"
_PYCON = re.compile(r"^```pycon\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def pages() -> list[Path]:
    """The pages with examples."""
    return sorted(p for p in WEBSITE.glob("*.md") if "```pycon" in p.read_text("utf-8"))


def test_there_are_pages() -> None:
    assert WEBSITE / "expressions.md" in pages()


@pytest.mark.parametrize("path", pages(), ids=lambda p: p.stem)
def test_examples_run(path: Path) -> None:
    # A blank line between blocks ends the expected output of the last example.
    text = "\n".join(_PYCON.findall(path.read_text(encoding="utf-8")))
    test = doctest.DocTestParser().get_doctest(text, {}, path.stem, str(path), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    runner.run(test)
    assert runner.failures == 0, f"{runner.failures} example(s) of {path.name} fail; see above"


def test_the_functions_table_lists_every_function() -> None:
    page = (WEBSITE / "expressions.md").read_text(encoding="utf-8")
    section = page.split("## Functions", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    listed = {name for row in rows for name in re.findall(r"`(\w+)\(", row.split(" | ")[0])}
    assert listed == ALLOWED_FUNCTIONS
