"""Dependency rules of docs/architecture.md §2 (ADR-0019).

1. Four groups, bottom to top: base, core, formats, front-ends. A module imports its own
   group or a lower one.
2. No cycles between the packages of the core.
3. Leaves: ``units`` and ``model`` import only base; ``expr`` imports only base and the
   units port.
"""

from __future__ import annotations

import ast

import pytest

from tests.architecture.conftest import Import

pytestmark = [pytest.mark.milestone("M0"), pytest.mark.req("REQ-NFR-009")]

#: The groups, bottom to top.
ORDER = ("base", "core", "formats", "front-ends")

#: Package/module -> group. A ``cosmovars`` package not listed here is in the core.
GROUPS: dict[str, str] = {
    "cosmovars.errors": "base",
    "cosmovars._planned": "base",
    "cosmovars._version": "base",
    "cosmovars._names": "base",
    "cosmovars._layered": "base",
    "cosmovars._features": "base",
    "cosmovars.semantics": "base",
    "cosmovars.io": "formats",
    "cosmovars.cli": "front-ends",
    "cosmovars.service": "front-ends",
}

#: Core packages that import nothing of the core but what is listed.
LEAVES: dict[str, frozenset[str]] = {
    "cosmovars.units": frozenset(),
    "cosmovars.model": frozenset(),
    "cosmovars.expr": frozenset({"cosmovars.units.base"}),
}

#: Front-ends and optional features the facade must not pull in.
NOT_IN_FACADE = ("cosmovars.io", "cosmovars.cli", "cosmovars.service")


def package_of(module: str) -> str:
    """``cosmovars.units.native`` -> ``cosmovars.units``; the facade is ``cosmovars``."""
    return ".".join(module.split(".")[:2])


def group_of(module: str) -> str:
    return GROUPS.get(package_of(module), "core")


def internal(imports: list[Import]) -> list[Import]:
    """Imports between different top-level modules of cosmovars, the facade left out."""
    return [
        i
        for i in imports
        if i.target.startswith("cosmovars.")
        and i.module != "cosmovars"
        and package_of(i.module) != package_of(i.target)
    ]


def test_imports_point_downwards(imports: list[Import]) -> None:
    violations = [
        f"{i.module}:{i.lineno} -> {i.target}"
        for i in internal(imports)
        if ORDER.index(group_of(i.target)) > ORDER.index(group_of(i.module))
    ]
    violations += [
        f"{i.module}:{i.lineno} -> cosmovars"
        for i in imports
        if i.target == "cosmovars" and i.module != "cosmovars"
    ]
    assert not violations, "imports from a higher group:\n" + "\n".join(violations)


def test_the_core_has_no_cycles(imports: list[Import]) -> None:
    edges: dict[str, set[str]] = {}
    for i in internal(imports):
        if group_of(i.module) == group_of(i.target) == "core":
            edges.setdefault(package_of(i.module), set()).add(package_of(i.target))

    def cycle_from(node: str, path: list[str]) -> list[str] | None:
        if node in path:
            return [*path[path.index(node) :], node]
        for nxt in sorted(edges.get(node, ())):
            found = cycle_from(nxt, [*path, node])
            if found:
                return found
        return None

    for start in sorted(edges):
        cycle = cycle_from(start, [])
        assert cycle is None, "import cycle in the core: " + " -> ".join(cycle)


def test_leaves_import_only_base(imports: list[Import]) -> None:
    violations = [
        f"{i.module}:{i.lineno} -> {i.target}"
        for i in internal(imports)
        if package_of(i.module) in LEAVES
        and group_of(i.target) != "base"
        and i.target not in LEAVES[package_of(i.module)]
    ]
    assert not violations, "a leaf imports the rest of the core:\n" + "\n".join(violations)


def test_facade_does_not_import_front_ends(imports: list[Import]) -> None:
    bad = [
        i.target for i in imports if i.module == "cosmovars" and i.target.startswith(NOT_IN_FACADE)
    ]
    assert not bad


def test_every_listed_module_exists(modules: dict[str, ast.Module]) -> None:
    """A renamed or removed module must leave the tables too."""
    packages = {package_of(name) for name in modules}
    assert set(GROUPS) | set(LEAVES) <= packages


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
