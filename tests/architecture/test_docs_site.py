"""The documentation site documents every public name ("API reference" in ``website/``).

Each name in the ``__all__`` of a public module appears in an autodoc directive of
``website/api/`` (``.. autoclass:: module.Name``), or in the ``:members:`` of an
``.. automodule:: module`` one; and every page of ``website/api/`` is in its index.
That a directive really renders its name is checked by the build itself
(``_check_published`` in ``website/conf.py``), over the same public modules.
"""

from __future__ import annotations

import ast
import re
from importlib import import_module
from pathlib import Path

import pytest

from tests.architecture.test_stability import PUBLIC_MODULES

pytestmark = pytest.mark.milestone("M4")

WEBSITE = Path(__file__).resolve().parents[2] / "website"
API = WEBSITE / "api"
_DIRECTIVE = re.compile(
    r"^\.\. auto(?:class|exception|function|data):: (\S+)$"
    r"|^\.\. automodule:: (\S+)\n(?:   :.*\n)*?   :members: (.+)$",
    re.MULTILINE,
)


def documented() -> set[str]:
    """Qualified names the API pages render."""
    names: set[str] = set()
    for page in API.glob("*.rst"):
        for single, module, members in _DIRECTIVE.findall(page.read_text(encoding="utf-8")):
            if single:
                names.add(single)
            else:
                names.update(f"{module}.{name.strip()}" for name in members.split(","))
    return names


@pytest.mark.parametrize("module", PUBLIC_MODULES)
def test_every_public_name_has_a_page(module: str) -> None:
    exported = set(import_module(module).__all__) - {"__version__"}
    missing = sorted(name for name in exported if f"{module}.{name}" not in documented())
    assert not missing, f"add them to a page of website/api/: {missing}"


def test_every_page_is_in_the_index() -> None:
    index = (API / "index.rst").read_text(encoding="utf-8")
    listed = set(re.findall(r"^   (\w+)$", index, re.MULTILINE))
    pages = {page.stem for page in API.glob("*.rst")} - {"index"}
    assert pages <= listed, sorted(pages - listed)


def test_the_build_checks_the_same_modules() -> None:
    # Read, not imported: importing conf.py writes the generated pages.
    tree = ast.parse((WEBSITE / "conf.py").read_text(encoding="utf-8"))
    values = [
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "PUBLIC_MODULES" for t in node.targets)
    ]
    assert values == [PUBLIC_MODULES]
