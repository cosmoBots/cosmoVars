"""Dependency graph of a store (ADR-0005)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from cosmovars._planned import planned
from cosmovars.model import Ref


class DependencyGraph:
    """Directed graph ``parameter -> parameters it references``, store-wide.

    Maintains forward and reverse indexes incrementally, keeps "pending" edges to
    parameters that do not exist yet, and tracks relative references so that creating
    or deleting a table re-targets only the affected ones (ADR-0010).
    """

    def set_dependencies(self, ref: Ref, dependencies: Iterable[Ref]) -> None:
        """Replace the outgoing edges of ``ref``."""
        planned("M1", "DependencyGraph.set_dependencies")

    def remove(self, ref: Ref) -> None:
        """Remove ``ref`` and its outgoing edges (incoming ones become pending)."""
        planned("M1", "DependencyGraph.remove")

    def dependencies(self, ref: Ref) -> frozenset[Ref]:
        """Parameters directly referenced by ``ref`` (REQ-DEP-008)."""
        planned("M1", "DependencyGraph.dependencies")

    def dependents(self, ref: Ref, *, transitive: bool = False) -> frozenset[Ref]:
        """Parameters that reference ``ref``, optionally transitively (REQ-DEP-004)."""
        planned("M1", "DependencyGraph.dependents")

    def cycles(self) -> list[Sequence[Ref]]:
        """Every dependency cycle, as ordered paths (REQ-DEP-001)."""
        planned("M1", "DependencyGraph.cycles")

    def topological_order(self, refs: Iterable[Ref] | None = None) -> list[Ref]:
        """Evaluation order of ``refs`` (default: all), excluding nodes in cycles."""
        planned("M1", "DependencyGraph.topological_order")
