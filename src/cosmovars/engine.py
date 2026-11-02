"""Evaluation engine and immutable snapshots (ADR-0005, ADR-0006)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from types import MappingProxyType

from cosmovars._planned import planned
from cosmovars.graph import DependencyGraph
from cosmovars.model import Parameter, Ref, ResolvedValue
from cosmovars.units.base import UnitSystem


class Snapshot(Mapping[str, ResolvedValue]):
    """Immutable set of resolved values of a store at a revision.

    Readers take a reference to the published snapshot and read without locks
    (REQ-NFR-008, REQ-CON-001). Keys are textual references (``"chasis.largo"``).
    """

    __slots__ = ("_values", "revision")

    def __init__(self, values: Mapping[Ref, ResolvedValue], revision: int | None = None) -> None:
        self._values = MappingProxyType(dict(values))
        self.revision = revision

    def __getitem__(self, key: str) -> ResolvedValue:
        return self._values[Ref.parse(key)]

    def __iter__(self) -> Iterator[str]:
        return (str(ref) for ref in self._values)

    def __len__(self) -> int:
        return len(self._values)


def evaluate_all(
    parameters: Mapping[Ref, Parameter], graph: DependencyGraph, units: UnitSystem
) -> Snapshot:
    """Full evaluation in topological order; reference implementation for tests."""
    planned("M1", "Full evaluation")


def evaluate_incremental(
    previous: Snapshot,
    parameters: Mapping[Ref, Parameter],
    graph: DependencyGraph,
    changed: Iterable[Ref],
    units: UnitSystem,
) -> Snapshot:
    """Re-evaluate only the transitive dependents of ``changed`` (REQ-DEP-004/005)."""
    planned("M1", "Incremental evaluation")
