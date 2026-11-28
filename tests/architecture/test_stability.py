"""What is experimental says so, and nothing else does ("Stability" in the README).

The experimental API is marked by a paragraph that starts with ``Experimental:`` in its
docstring, and the experimental commands by ``experimental`` in their help. This list is
the one place that says what is experimental: the README repeats it for users.
"""

from __future__ import annotations

import inspect
from importlib import import_module

import pytest

from cosmovars.cli import COMMANDS

pytestmark = pytest.mark.milestone("M4")

PUBLIC_MODULES = ("cosmovars", "cosmovars.expr", "cosmovars.units", "cosmovars.io")
MARK = "Experimental:"

#: Experimental objects, as ``module:qualified.name`` (the module alone for a module).
EXPERIMENTAL = (
    "cosmovars:Variant",
    "cosmovars:Session.save_as_variant",
    "cosmovars:Store.create_variant",
    "cosmovars:Store.variant",
    "cosmovars:Store.variants",
    "cosmovars:Mount",
    "cosmovars:Origin",
    "cosmovars:Store.mount",
    "cosmovars:Store.update_mount",
    "cosmovars:Store.mounts",
    "cosmovars:Store.reset",
    "cosmovars:Store.adopt_semantics",
    "cosmovars:SemanticsReport",
    "cosmovars.service",
)
EXPERIMENTAL_COMMANDS = {"variant", "mount", "adopt-semantics", "serve"}


def resolve(path: str) -> object:
    module_name, _, qualname = path.partition(":")
    obj: object = import_module(module_name)
    for part in qualname.split(".") if qualname else ():
        obj = getattr(obj, part)
    return obj


def is_marked(obj: object) -> bool:
    doc = inspect.getdoc(obj) or ""
    return any(paragraph.startswith(MARK) for paragraph in doc.split("\n\n"))


@pytest.mark.parametrize("path", EXPERIMENTAL)
def test_experimental_api_says_so(path: str) -> None:
    if path == "cosmovars.service":
        pytest.importorskip("starlette")  # the extra 'service'
    assert is_marked(resolve(path)), f"{path}: no {MARK!r} paragraph in its docstring"


def test_nothing_else_says_it_is_experimental() -> None:
    listed = {id(resolve(path)) for path in EXPERIMENTAL if path != "cosmovars.service"}
    marked = []
    for module_name in PUBLIC_MODULES:
        module = import_module(module_name)
        for name in module.__all__:
            obj = getattr(module, name)
            members = [(name, obj)]
            if inspect.isclass(obj) and obj.__module__.startswith("cosmovars"):
                members += [(f"{name}.{attr}", m) for attr, m in vars(obj).items()]
            for where, member in members:
                if id(member) not in listed and is_marked(member):
                    marked.append(f"{module_name}:{where}")
    assert not marked, f"marked {MARK!r} but not listed in EXPERIMENTAL: {marked}"


def test_experimental_commands_say_so() -> None:
    marked = {name for name, help in COMMANDS.items() if "experimental" in help}
    assert marked == EXPERIMENTAL_COMMANDS
