"""Dependency graph of a store (ADR-0005)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from cosmovars._planned import planned
from cosmovars.model import Ref

#: Fields of a parameter that are expressions with their own node (ADR-0017).
Field = Literal["tolerance", "uncertainty", "min", "max"]


@dataclass(frozen=True, slots=True)
class FieldRef:
    """Graph node of a field of a parameter (``ancho#max``); internal to graph and engine.

    Expressions only read nominals, so fields never appear in the public API: their
    resolved values live in the parameter's ``ResolvedValue`` (ADR-0005).
    """

    ref: Ref
    field: Field

    def __str__(self) -> str:
        return f"{self.ref}#{self.field}"


#: A node of the graph: the nominal of a parameter or one of its fields.
Node = Ref | FieldRef


class DependencyGraph:
    """Directed graph ``node -> parameters it references``, store-wide.

    Nodes are nominals (:class:`Ref`) and fields (:class:`FieldRef`); edges always point
    to nominals, and a nominal never depends on its fields, so neither a field's
    self-reference nor bounds that cross between parameters form a cycle.

    Maintains forward and reverse indexes incrementally, keeps "pending" edges to
    parameters that do not exist yet, and tracks relative references so that creating
    or deleting a table re-targets only the affected ones (ADR-0010).
    """

    def set_dependencies(self, node: Node, dependencies: Iterable[Ref]) -> None:
        """Replace the outgoing edges of ``node``."""
        planned("M1", "DependencyGraph.set_dependencies")

    def remove(self, node: Node) -> None:
        """Remove ``node`` and its outgoing edges (incoming ones become pending)."""
        planned("M1", "DependencyGraph.remove")

    def dependencies(self, node: Node) -> frozenset[Ref]:
        """Parameters directly referenced by ``node`` (REQ-DEP-008)."""
        planned("M1", "DependencyGraph.dependencies")

    def dependents(self, ref: Ref, *, transitive: bool = False) -> frozenset[Node]:
        """Nodes that reference ``ref``, optionally transitively (REQ-DEP-004)."""
        planned("M1", "DependencyGraph.dependents")

    def cycles(self) -> list[Sequence[Node]]:
        """Every dependency cycle, as ordered paths (REQ-DEP-001)."""
        planned("M1", "DependencyGraph.cycles")

    def topological_order(self, nodes: Iterable[Node] | None = None) -> list[Node]:
        """Evaluation order of ``nodes`` (default: all), excluding nodes in cycles."""
        planned("M1", "DependencyGraph.topological_order")
