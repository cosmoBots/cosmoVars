"""Dependency graph of a store (ADR-0005)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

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

    def __init__(self) -> None:
        self._deps: dict[Node, frozenset[Ref]] = {}
        self._rdeps: dict[Ref, set[Node]] = {}

    def copy(self) -> DependencyGraph:
        """An independent copy: changing one never changes the other."""
        other = DependencyGraph()
        other._deps = dict(self._deps)  # the edge sets are frozen: shared
        other._rdeps = {ref: set(nodes) for ref, nodes in self._rdeps.items()}
        return other

    def set_dependencies(self, node: Node, dependencies: Iterable[Ref]) -> None:
        """Replace the outgoing edges of ``node``."""
        new = frozenset(dependencies)
        old = self._deps.get(node, frozenset())
        for ref in old - new:
            self._forget(ref, node)
        for ref in new - old:
            self._rdeps.setdefault(ref, set()).add(node)
        self._deps[node] = new

    def _forget(self, ref: Ref, node: Node) -> None:
        dependents = self._rdeps.get(ref)
        if dependents is not None:
            dependents.discard(node)
            if not dependents:
                del self._rdeps[ref]

    def remove(self, node: Node) -> None:
        """Remove ``node`` and its outgoing edges (incoming ones become pending)."""
        for ref in self._deps.pop(node, frozenset()):
            self._forget(ref, node)

    def __contains__(self, node: Node) -> bool:
        return node in self._deps

    def dependencies(self, node: Node) -> frozenset[Ref]:
        """Parameters directly referenced by ``node`` (REQ-DEP-008)."""
        return self._deps.get(node, frozenset())

    def dependents(self, ref: Ref, *, transitive: bool = False) -> frozenset[Node]:
        """Nodes that reference ``ref``, optionally transitively (REQ-DEP-004)."""
        found: set[Node] = set()
        pending = [ref]
        while pending:
            current = pending.pop()
            for node in self._rdeps.get(current, ()):
                if node in found:
                    continue
                found.add(node)
                if transitive and isinstance(node, Ref):
                    pending.append(node)
        return frozenset(found)

    def cycles(self, nodes: Iterable[Node] | None = None) -> list[Sequence[Node]]:
        """Every dependency cycle, as ordered paths (REQ-DEP-001).

        One path per strongly connected component that loops; ``nodes`` restricts the
        search to a subset (a cycle only contains transitive dependents of its members).
        """
        return self.plan(nodes)[1]

    def topological_order(self, nodes: Iterable[Node] | None = None) -> list[Node]:
        """Evaluation order of ``nodes`` (default: all), excluding nodes in cycles."""
        return self.plan(nodes)[0]

    def plan(self, nodes: Iterable[Node] | None = None) -> tuple[list[Node], list[Sequence[Node]]]:
        """:meth:`topological_order` and :meth:`cycles` of ``nodes`` in one pass.

        Edges point from a node to its dependencies, and Tarjan's algorithm closes a
        component only after every component it reaches: the components come out in
        evaluation order, so no second sort is needed.
        """
        order: list[Node] = []
        cycles: list[Sequence[Node]] = []
        for component in self._components(self._scope(nodes)):
            if self._loops(component):
                cycles.append(self._walk(component))
            else:
                order.append(component[0])
        return order, cycles

    # --- internals -------------------------------------------------------------------
    def _scope(self, nodes: Iterable[Node] | None) -> dict[Node, None]:
        """The nodes with outgoing edges recorded (ordered, deduplicated)."""
        source = self._deps if nodes is None else nodes
        return {n: None for n in source if n in self._deps}

    def _loops(self, component: Sequence[Node]) -> bool:
        return len(component) > 1 or component[0] in self.dependencies(component[0])

    def _components(self, scope: dict[Node, None]) -> list[list[Node]]:
        """Strongly connected components of the subgraph on ``scope`` (iterative Tarjan)."""
        index: dict[Node, int] = {}
        low: dict[Node, int] = {}
        on_stack: set[Node] = set()
        stack: list[Node] = []
        components: list[list[Node]] = []
        counter = 0
        for root in scope:
            if root in index:
                continue
            work: list[tuple[Node, Iterator[Ref]]] = [(root, self._edges(root, scope))]
            index[root] = low[root] = counter
            counter += 1
            stack.append(root)
            on_stack.add(root)
            while work:
                node, edges = work[-1]
                advanced = False
                for dep in edges:
                    if dep not in index:
                        index[dep] = low[dep] = counter
                        counter += 1
                        stack.append(dep)
                        on_stack.add(dep)
                        work.append((dep, self._edges(dep, scope)))
                        advanced = True
                        break
                    if dep in on_stack:
                        low[node] = min(low[node], index[dep])
                if advanced:
                    continue
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    component: list[Node] = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    components.append(component)
        return components

    def _edges(self, node: Node, scope: dict[Node, None]) -> Iterator[Ref]:
        return iter([d for d in self._deps[node] if d in scope])

    def _walk(self, component: Sequence[Node]) -> list[Node]:
        """The members of a cyclic component in dependency order, from its smallest ref."""
        members = set(component)
        start = min((n for n in component if isinstance(n, Ref)), default=component[0])
        path: list[Node] = []
        seen: set[Node] = set()
        pending: list[Node] = [start]
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            path.append(node)
            nxt = sorted((d for d in self._deps[node] if d in members), reverse=True)
            pending.extend(nxt)
        return path
