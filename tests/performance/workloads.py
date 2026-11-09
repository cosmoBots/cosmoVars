"""Deterministic synthetic workloads for performance budgets and profiling.

A workload is a plain description of a store (tables and parameter definitions), built
without touching cosmovars so it can be generated, checked and reused before the engine
exists. ``Workload.build`` applies it to any ``ParameterSpace``.

Two shapes:

- :func:`chain`: the 200-parameter chain of REQ-NFR-006/007 (one table, depth 200).
- :func:`dense`: many tables in a few namespaces, with heavy cross-table references, a hub
  table referenced from everywhere (worst case for incremental changes), deep chains,
  units with conversion and tolerance fields. Dependencies always point to parameters
  created earlier in a random global order, so the graph is acyclic but tables reference
  each other in both directions.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Protocol


class _Settable(Protocol):
    def create_table(self, name: str, *, description: str = "") -> object: ...

    def set(
        self,
        ref: str,
        expression: str,
        *,
        unit: str | None = None,
        tolerance: str | tuple[str, str] | None = None,
    ) -> None: ...


@dataclass(frozen=True)
class ParamDef:
    """One parameter: qualified ref, expression text and its qualified dependencies."""

    ref: str
    expression: str
    unit: str
    depends_on: tuple[str, ...] = ()
    tolerance: str | None = None


@dataclass(frozen=True)
class Workload:
    """A store to build: tables in creation order and parameters in insertion order.

    Parameters are listed in a topological order (dependencies first), as a user would
    type them, so building never goes through unresolved references.
    """

    name: str
    tables: tuple[str, ...]
    params: tuple[ParamDef, ...]
    #: Generator settings, recorded in reports so results can be compared.
    spec: dict[str, object] = field(default_factory=dict, compare=False)

    def build(self, space: _Settable) -> None:
        """Create every table and set every parameter on ``space``."""
        for table in self.tables:
            space.create_table(table)
        for p in self.params:
            space.set(p.ref, p.expression, unit=p.unit, tolerance=p.tolerance)

    @cached_property
    def dependents(self) -> dict[str, tuple[str, ...]]:
        """Direct dependents of each parameter."""
        out: dict[str, list[str]] = {p.ref: [] for p in self.params}
        for p in self.params:
            for d in p.depends_on:
                out[d].append(p.ref)
        return {k: tuple(v) for k, v in out.items()}

    def downstream(self, ref: str) -> set[str]:
        """Every parameter that (transitively) depends on ``ref``."""
        seen: set[str] = set()
        stack = list(self.dependents[ref])
        while stack:
            r = stack.pop()
            if r not in seen:
                seen.add(r)
                stack.extend(self.dependents[r])
        return seen

    @cached_property
    def sources(self) -> tuple[ParamDef, ...]:
        """Parameters without dependencies (literals): safe to rewrite with a literal."""
        return tuple(p for p in self.params if not p.depends_on)

    @cached_property
    def hub(self) -> ParamDef:
        """The literal with the largest downstream set: worst case for an incremental change."""
        return max(self.sources, key=lambda p: (len(self.downstream(p.ref)), p.ref))

    @cached_property
    def leaf(self) -> ParamDef:
        """A parameter nobody depends on (best case for an incremental change)."""
        return next(p for p in reversed(self.params) if not self.dependents[p.ref])

    def depth(self) -> int:
        """Length of the longest dependency chain."""
        level: dict[str, int] = {}
        for p in self.params:  # topological order
            level[p.ref] = 1 + max((level[d] for d in p.depends_on), default=0)
        return max(level.values(), default=0)

    def stats(self) -> dict[str, Any]:
        """Shape figures for reports (size, edges, cross-table share, depth, hub fan-out)."""
        edges = [(p.ref, d) for p in self.params for d in p.depends_on]
        cross = sum(1 for a, b in edges if _table_of(a) != _table_of(b))
        return {
            "tables": len(self.tables),
            "params": len(self.params),
            "edges": len(edges),
            "cross_table_edges": cross,
            "depth": self.depth(),
            "hub": self.hub.ref,
            "hub_downstream": len(self.downstream(self.hub.ref)),
            "with_tolerance": sum(1 for p in self.params if p.tolerance),
        }


def _table_of(ref: str) -> str:
    return ref.rsplit(".", 1)[0]


def chain(n: int = 200) -> Workload:
    """``t.p_i = p_{i-1} * 1.001 + sqrt(i) * 1[mm]``: the shape of REQ-NFR-006/007."""
    params = [ParamDef("t.p0", "1[mm]", "mm")]
    for i in range(1, n):
        params.append(
            ParamDef(f"t.p{i}", f"p{i - 1} * 1.001 + sqrt({i}) * 1[mm]", "mm", (f"t.p{i - 1}",))
        )
    return Workload(f"chain-{n}", ("t",), tuple(params), {"shape": "chain", "n": n})


@dataclass(frozen=True)
class _Slot:
    namespace: str  # "" for the root
    table: str  # unqualified, unique across the store
    name: str

    @property
    def ref(self) -> str:
        prefix = f"{self.namespace}." if self.namespace else ""
        return f"{prefix}{self.table}.{self.name}"

    def text_from(self, here: _Slot) -> str:
        """How an expression in ``here`` writes a reference to this slot (ADR-0010)."""
        if (self.namespace, self.table) == (here.namespace, here.table):
            return self.name
        if self.namespace in ("", here.namespace):
            # Table names are unique, so `table.name` cannot be shadowed inside a namespace.
            return f"{self.table}.{self.name}"
        return self.ref


def dense(
    *,
    tables: int = 20,
    params_per_table: int = 150,
    namespaces: int = 4,
    hub_params: int = 20,
    fan_in: int = 4,
    cross_ratio: float = 0.4,
    hub_ratio: float = 0.15,
    source_ratio: float = 0.08,
    tolerance_ratio: float = 0.1,
    seed: int = 1234,
) -> Workload:
    """Many tables with many cross references.

    - ``tables`` tables of ``params_per_table`` parameters spread over ``namespaces``
      namespaces (the first group stays at the root), plus a root table ``hub`` with
      ``hub_params`` literals.
    - Each non-literal parameter has 1..``fan_in`` dependencies: a share ``hub_ratio`` go
      to the hub, ``cross_ratio`` to another table and the rest to recent parameters of
      its own table (which builds deep chains).
    - Expressions mix means, ``max``, ``hypot``, geometric means and literals with units;
      some parameters are declared in ``m`` or ``cm`` so results are converted.
    """
    rng = random.Random(seed)
    groups = [""] + [f"ns{i}" for i in range(1, namespaces)]
    table_slots: list[tuple[str, str]] = [
        (groups[i * len(groups) // tables], f"t{i:02d}") for i in range(tables)
    ]
    hub = [_Slot("", "hub", f"h{i}") for i in range(hub_params)]

    # Random global order across tables: any table may reference any other one.
    pending = [_Slot(ns, t, f"p{j}") for ns, t in table_slots for j in range(params_per_table)]
    rng.shuffle(pending)

    done_by_table: dict[str, list[_Slot]] = {t: [] for _, t in table_slots}
    params: list[ParamDef] = [
        ParamDef(h.ref, f"{rng.randint(5, 500)}[mm]", "mm", tolerance=None) for h in hub
    ]
    for slot in pending:
        own = done_by_table[slot.table]
        others = [t for t, done in done_by_table.items() if done and t != slot.table]
        deps: list[_Slot] = []
        if (own or others) and rng.random() >= source_ratio:
            for _ in range(rng.randint(1, fan_in)):
                roll = rng.random()
                if roll < hub_ratio:
                    deps.append(rng.choice(hub))
                elif (roll < hub_ratio + cross_ratio or not own) and others:
                    deps.append(rng.choice(done_by_table[rng.choice(others)]))
                elif own:
                    deps.append(rng.choice(own[-30:]))  # recent: deep chains
                else:
                    deps.append(rng.choice(hub))
        unique = list(dict.fromkeys(deps))
        expression = _expression(rng, [d.text_from(slot) for d in unique])
        unit = rng.choices(["mm", "m", "cm"], weights=[8, 1, 1])[0]
        tol = _tolerance(rng) if rng.random() < tolerance_ratio else None
        params.append(ParamDef(slot.ref, expression, unit, tuple(d.ref for d in unique), tol))
        own.append(slot)

    qualified = ["hub"] + [f"{ns}.{t}" if ns else t for ns, t in table_slots]
    spec: dict[str, object] = {
        "shape": "dense",
        "tables": tables,
        "params_per_table": params_per_table,
        "namespaces": namespaces,
        "hub_params": hub_params,
        "fan_in": fan_in,
        "cross_ratio": cross_ratio,
        "hub_ratio": hub_ratio,
        "source_ratio": source_ratio,
        "tolerance_ratio": tolerance_ratio,
        "seed": seed,
    }
    name = f"dense-{tables}x{params_per_table}"
    return Workload(name, tuple(qualified), tuple(params), spec)


def _expression(rng: random.Random, refs: list[str]) -> str:
    """A length-valued expression over ``refs`` whose values stay bounded with depth."""
    if not refs:
        return f"{rng.randint(1, 1000)}[mm]"
    offset = rng.choice(["0.5[mm]", "1[cm]", "0.002[m]", "3[mm]"])
    if len(refs) == 1:
        (a,) = refs
        return rng.choice([f"{a} * 0.98 + {offset}", f"abs({a}) + {offset}", f"{a} / 2 + {offset}"])
    form = rng.randrange(4 if len(refs) == 2 else 2)  # binary forms only for two refs
    a, b = refs[0], refs[1]
    if form == 0:
        return f"({' + '.join(refs)}) / {len(refs)} + {offset}"
    if form == 1:
        return f"max({', '.join(refs)}) * 0.9 + {offset}"
    if form == 2:
        return f"hypot({a}, {b}) / 1.5 + {offset}"
    return f"sqrt(abs({a} * {b})) + {offset}"


def _tolerance(rng: random.Random) -> str:
    return rng.choice(["0.1[mm]", "0.05[mm]", "0.2[mm]"])


#: Named workloads used by budgets and by the profiling report.
WORKLOADS = {
    "chain-200": lambda: chain(200),
    "dense-small": lambda: dense(tables=6, params_per_table=50, namespaces=2, hub_params=10),
    "dense-design": lambda: dense(),
    "dense-stress": lambda: dense(tables=50, params_per_table=200, namespaces=5, hub_params=40),
}


def iter_workloads(names: list[str] | None = None) -> Iterator[Workload]:
    for name in names or list(WORKLOADS):
        yield WORKLOADS[name]()
