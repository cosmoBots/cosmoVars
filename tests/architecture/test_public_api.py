"""The public API is exported, typed and documented (REQ-NFR-010)."""

from __future__ import annotations

import inspect
from importlib import import_module
from importlib.resources import files

import pytest

pytestmark = [pytest.mark.milestone("M0"), pytest.mark.req("REQ-NFR-010")]

PUBLIC_MODULES = ("cosmovars", "cosmovars.expr", "cosmovars.units", "cosmovars.io")


def public_names(module_name: str) -> list[tuple[str, object]]:
    module = import_module(module_name)
    return [(n, getattr(module, n)) for n in module.__all__ if not n.startswith("__")]


@pytest.mark.parametrize("module_name", PUBLIC_MODULES)
def test_all_names_exist(module_name: str) -> None:
    module = import_module(module_name)
    missing = [n for n in module.__all__ if not hasattr(module, n)]
    assert not missing


@pytest.mark.parametrize("module_name", PUBLIC_MODULES)
def test_public_objects_and_methods_are_documented(module_name: str) -> None:
    undocumented = []
    for name, obj in public_names(module_name):
        if not (inspect.isclass(obj) or inspect.isfunction(obj)):
            continue  # constants and type aliases
        if not inspect.getdoc(obj):
            undocumented.append(name)
        if inspect.isclass(obj) and obj.__module__.startswith("cosmovars"):
            for attr, member in vars(obj).items():
                if attr.startswith("_") or not (
                    inspect.isfunction(member) or isinstance(member, (property, classmethod))
                ):
                    continue
                if not inspect.getdoc(member):
                    undocumented.append(f"{name}.{attr}")
    assert not undocumented, undocumented


def test_package_is_typed() -> None:
    assert files("cosmovars").joinpath("py.typed").is_file()


def test_version_is_exposed() -> None:
    import cosmovars

    assert cosmovars.__version__
