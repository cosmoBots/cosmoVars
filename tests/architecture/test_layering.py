"""Layer rules of docs/architecture.md: a module imports only strictly lower layers
or modules of its own package."""

from __future__ import annotations

import ast

import pytest

from tests.architecture.conftest import Import

pytestmark = [pytest.mark.milestone("M0"), pytest.mark.req("REQ-NFR-009")]

#: Package/module -> layer. Keep in sync with docs/architecture.md.
LAYERS: dict[str, int] = {
    "cosmovars.errors": 0,
    "cosmovars._planned": 0,
    "cosmovars._version": 0,
    "cosmovars._names": 0,
    "cosmovars._layered": 0,
    "cosmovars._features": 1,
    "cosmovars.semantics": 1,
    "cosmovars.units": 2,
    "cosmovars.model": 2,
    "cosmovars.expr": 3,
    "cosmovars.backends": 3,
    "cosmovars.graph": 4,
    "cosmovars.engine": 5,
    "cosmovars.overlay": 6,
    "cosmovars.mounts": 6,
    "cosmovars.store": 7,
    "cosmovars.io": 8,
    "cosmovars.cli": 9,
    "cosmovars.service": 9,
    "cosmovars": 10,  # the facade
}

#: Front-ends and optional features the facade must not pull in.
NOT_IN_FACADE = ("cosmovars.io", "cosmovars.cli", "cosmovars.service")


def group_of(module: str) -> str:
    candidates = [g for g in LAYERS if module == g or module.startswith(g + ".")]
    assert candidates, f"{module} has no layer; add it to LAYERS and docs/architecture.md"
    return max(candidates, key=len) if module != "cosmovars" else "cosmovars"


def test_every_module_has_a_layer(modules: dict[str, ast.Module]) -> None:
    for name in modules:
        group_of(name)


def test_imports_point_downwards(imports: list[Import]) -> None:
    violations = []
    for imp in imports:
        if not imp.target.startswith("cosmovars"):
            continue
        src, dst = group_of(imp.module), group_of(imp.target)
        if src != dst and LAYERS[dst] >= LAYERS[src]:
            violations.append(f"{imp.module}:{imp.lineno} -> {imp.target}")
    assert not violations, "layer violations:\n" + "\n".join(violations)


def test_facade_does_not_import_front_ends(imports: list[Import]) -> None:
    bad = [
        i.target for i in imports if i.module == "cosmovars" and i.target.startswith(NOT_IN_FACADE)
    ]
    assert not bad


@pytest.mark.req("REQ-UNI-007")
def test_units_port_is_the_only_units_dependency(imports: list[Import]) -> None:
    """Outside ``cosmovars.units`` code depends on the port, never on a backend (REQ-UNI-007)."""
    bad = [
        f"{i.module} -> {i.target}"
        for i in imports
        if i.target.startswith("cosmovars.units.")
        and i.target != "cosmovars.units.base"
        and not i.module.startswith("cosmovars.units")
    ]
    assert not bad
