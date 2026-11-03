"""Dependency policy (ADR-0001, ADR-0014).

No module imports third-party code statically, except the explicit core allowlist in
``[tool.cosmovars] core-allowed-deps``. Optional dependencies are loaded only through
``cosmovars._features.require`` with a declared extra.
"""

from __future__ import annotations

import ast
import sys
from importlib import import_module

import pytest

from tests.architecture.conftest import Import
from tests.support import PYPROJECT

pytestmark = [pytest.mark.milestone("M0"), pytest.mark.req("REQ-NFR-001")]

CONFIG = PYPROJECT["tool"]["cosmovars"]
EXTRAS: dict[str, list[str]] = PYPROJECT["project"]["optional-dependencies"]


def require_calls(tree: ast.Module) -> list[tuple[str, str]]:
    """``(module, extra)`` of every ``require("module", extra="...")`` call."""
    calls = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "require"
        ):
            module = node.args[0]
            extra = next(k.value for k in node.keywords if k.arg == "extra")
            assert isinstance(module, ast.Constant)
            assert isinstance(module.value, str)
            assert isinstance(extra, ast.Constant)
            assert isinstance(extra.value, str)
            calls.append((module.value, extra.value))
    return calls


def test_only_stdlib_or_allowlisted_imports(imports: list[Import]) -> None:
    allowed = set(sys.stdlib_module_names) | {"cosmovars"} | set(CONFIG["core-allowed-deps"])
    bad = [
        f"{i.module}:{i.lineno} imports {i.target}"
        for i in imports
        if i.target.split(".")[0] not in allowed
    ]
    assert not bad, "third-party imports must go through require():\n" + "\n".join(bad)


def test_runtime_dependencies_match_allowlist() -> None:
    deps = PYPROJECT["project"]["dependencies"]
    declared = {d.split(">")[0].split("=")[0].split("[")[0] for d in deps}
    assert declared <= set(CONFIG["core-allowed-deps"])


def test_require_uses_declared_extras(modules: dict[str, ast.Module]) -> None:
    for name, tree in modules.items():
        for module, extra in require_calls(tree):
            assert extra in EXTRAS, f"{name}: require({module!r}) uses unknown extra {extra!r}"


@pytest.mark.req("REQ-NFR-003")
@pytest.mark.parametrize("module", CONFIG["optional-modules"])
def test_optional_modules_exist_and_gate_their_dependency(
    module: str, modules: dict[str, ast.Module]
) -> None:
    import_module(module)  # importing must never need the extra
    assert require_calls(modules[module]), f"{module} never calls require()"


def test_all_extra_covers_every_extra() -> None:
    (all_spec,) = EXTRAS["all"]
    listed = set(all_spec.split("[")[1].rstrip("]").split(","))
    assert listed == set(EXTRAS) - {"all"}
