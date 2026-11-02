"""Static view of the source tree for architecture tests."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
PACKAGE = SRC / "cosmovars"


@dataclass(frozen=True)
class Import:
    module: str  # importing module, e.g. "cosmovars.store"
    target: str  # imported module, e.g. "cosmovars.backends.base"
    lineno: int


def module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def iter_modules() -> dict[str, ast.Module]:
    return {
        module_name(p): ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for p in sorted(PACKAGE.rglob("*.py"))
    }


def collect_imports(modules: dict[str, ast.Module]) -> list[Import]:
    """Every import statement, including those inside functions or ``TYPE_CHECKING``."""
    found = []
    for name, tree in modules.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found += [Import(name, alias.name, node.lineno) for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, f"{name}:{node.lineno}: use absolute imports"
                assert node.module is not None
                found.append(Import(name, node.module, node.lineno))
    return found


@pytest.fixture(scope="session")
def modules() -> dict[str, ast.Module]:
    return iter_modules()


@pytest.fixture(scope="session")
def imports(modules: dict[str, ast.Module]) -> list[Import]:
    return collect_imports(modules)
