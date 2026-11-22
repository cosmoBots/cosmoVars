"""Incremental evaluation equals a full evaluation of the same definitions (REQ-DEP-005).

A random sequence of writes runs on a store. After each one, its snapshot must equal the
one of a store that loads the resulting definitions at once, which builds the graph from
nothing and evaluates every parameter. The writes cover what can leave the incremental
path behind: references across tables and namespaces, relative references that change
target when a table appears or goes, cycles, deletions, renames, units, fields and
failed transactions.

Each revision is also checked as a difference of state (ADR-0008): applied to the
definitions before the write it gives those after, and its inverse gives them back.

The comparison covers everything a reader sees: value, unit, status, error (code,
message and data), dependencies, resolved fields and notices.
"""

from __future__ import annotations

import contextlib
import warnings
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cosmovars import CosmovarsError, Parameter, ResolvedValue, Store, Table
from cosmovars.backends.base import StoreState
from cosmovars.backends.memory import MemoryBackend
from tests.support import (
    Definitions,
    RecordingBackend,
    apply_changes,
    definitions,
    examples,
    inverse,
)

pytestmark = [pytest.mark.milestone("M1"), pytest.mark.req("REQ-DEP-005")]

#: Tables the store starts with. ``c`` and ``ns.b`` can be created; ``ns.b`` retargets
#: ``b.x`` written in ``ns.a`` (ADR-0010). ``rename_table`` takes a bare name.
TABLES = ("a", "b", "ns.a")
ALL_TABLES = (*TABLES, "c", "ns.b")
NEW_NAMES = ("a", "b", "c")
#: Tables named in references. ``sampled_from`` weighs repeated items: ``a.x`` and ``b.x``
#: are the ambiguous ones, which from ``ns.a`` resolve inside the namespace when the table
#: exists there.
QUALIFIERS = ("a", "a", "b", "b", "b", "ns.a", "ns.b", "c")
#: Tables created and deleted; ``ns.b`` most often, since it retargets references.
CHANGING = (*ALL_TABLES, "ns.b", "ns.b")
NAMES = ("x", "y", "z")
UNITS = (None, "mm", "m")


class _Loaded(MemoryBackend):
    """A backend that hands the store some tables to start from, without history."""

    def __init__(self, tables: dict[tuple[str | None, str], Table]) -> None:
        super().__init__()
        self._tables = tables

    def load(self) -> StoreState:
        state = super().load()
        return StoreState(header=state.header, head=None, tables=self._tables)


def reloaded(store: Store) -> Store:
    """A new store with the definitions of ``store``, evaluated from scratch."""
    params: dict[tuple[str | None, str], dict[str, Parameter]] = {
        _key(table): {} for table in store.tables()
    }
    for ref in store.snapshot():
        table, _, name = ref.rpartition(".")
        params[_key(table)][name] = store.parameter(ref)
    tables = {key: Table(key[1], key[0], parameters=members) for key, members in params.items()}
    return Store(_Loaded(tables), strict=False)


def _key(table: str) -> tuple[str | None, str]:
    namespace, _, name = table.rpartition(".")
    return (namespace or None, name)


def seen(value: ResolvedValue) -> tuple[Any, ...]:
    """What a reader can observe of a resolved value."""
    return (
        value.value,
        value.unit,
        value.status,
        value.error,
        value.depends_on,
        value.tolerance,
        value.uncertainty,
        value.min,
        value.max,
        value.notices,
    )


def assert_same_as_full(store: Store, step: str) -> None:
    incremental = {ref: seen(value) for ref, value in store.snapshot().items()}
    full = {ref: seen(value) for ref, value in reloaded(store).snapshot().items()}
    assert incremental.keys() == full.keys(), step
    for ref in sorted(full):
        assert incremental[ref] == full[ref], f"{ref} after {step}"


# --- operations -------------------------------------------------------------------------
#: Mostly lengths, so that most values resolve; a plain number now and then mixes units.
constant = st.sampled_from(["0[mm]", "1[mm]", "4[mm]", "2.5[mm]", "0.5[m]", "1[m]", "3"])


def reference(name: str) -> st.SearchStrategy[str]:
    """Another parameter: by bare name in the same table, or qualified.

    A bare reference never names the parameter itself; with three names, one in three
    would be a cycle of one. Longer cycles still come up, through tables too.
    """
    others = [n for n in NAMES if n != name]
    return st.one_of(
        st.sampled_from(others),
        st.builds(lambda t, n: f"{t}.{n}", st.sampled_from(QUALIFIERS), st.sampled_from(NAMES)),
    )


@st.composite
def expression(draw: st.DrawFn, name: str) -> str:
    # One reference in four operands, or almost every value ends in error.
    left, right = (
        draw(reference(name) if draw(st.integers(0, 3)) == 0 else constant) for _ in range(2)
    )
    shape = draw(st.sampled_from(["{a}", "{a} + {b}", "{a} * 2", "max({a}, {b})", "-{a}"]))
    return shape.format(a=left, b=right)


@st.composite
def field_spec(draw: st.DrawFn, name: str) -> dict[str, Any]:
    """Optional fields; ``""`` clears one, a missing key keeps it."""
    other = draw(st.sampled_from([n for n in NAMES if n != name]))
    spec: dict[str, Any] = {}
    for field in ("min", "max"):
        choice = draw(st.sampled_from([None] * 6 + ["", "1[mm]", "2", other]))
        if choice is not None:
            spec[field] = choice
    # Uncertainty and tolerance often refer to another parameter: when that one changes,
    # the field changes without the nominal, and the notices of the dependents with it.
    choice = draw(st.sampled_from([None] * 3 + ["", "0.5[mm]", other, other]))
    if choice is not None:
        spec["uncertainty"] = choice
    if draw(st.integers(0, 2)) == 0:
        spec["tolerance"] = draw(
            st.sampled_from(["", "0.1[mm]", ("0.2[mm]", "-0.1[mm]"), other, (other, "0[mm]")])
        )
    return spec


Op = tuple[str, Callable[[Store], object]]


@st.composite
def set_op(draw: st.DrawFn) -> Op:
    table, name = draw(st.sampled_from(TABLES)), draw(st.sampled_from(NAMES))
    expr, unit, fields = (
        draw(expression(name)),
        draw(st.sampled_from(UNITS)),
        draw(field_spec(name)),
    )
    label = f"set {table}.{name} = {expr!r} [{unit}] {fields}"
    return label, lambda s: s.set(f"{table}.{name}", expr, unit=unit, **fields)


def _weighted(*choices: tuple[int, st.SearchStrategy[Op]]) -> st.SearchStrategy[Op]:
    """Pick a strategy with the given relative frequencies (``one_of`` is uniform)."""
    pool = [strategy for weight, strategy in choices for _ in range(weight)]
    return st.integers(0, len(pool) - 1).flatmap(lambda i: pool[i])


write = _weighted(
    (4, set_op()),
    (
        1,
        st.builds(
            lambda t, n: (f"delete {t}.{n}", lambda s: s.delete(f"{t}.{n}")),
            st.sampled_from(TABLES),
            st.sampled_from(NAMES),
        ),
    ),
    (
        1,
        st.builds(
            lambda t, n, m: (f"rename {t}.{n} -> {m}", lambda s: s.rename(f"{t}.{n}", m)),
            st.sampled_from(TABLES),
            st.sampled_from(NAMES),
            st.sampled_from(NAMES),
        ),
    ),
    (
        1,
        st.builds(
            lambda t: (f"create_table {t}", lambda s: s.create_table(t)),
            st.sampled_from(CHANGING),
        ),
    ),
    (
        1,
        st.builds(
            lambda t: (f"delete_table {t}", lambda s: s.delete_table(t)),
            st.sampled_from(CHANGING),
        ),
    ),
    (
        1,
        st.builds(
            lambda t, u: (f"rename_table {t} -> {u}", lambda s: s.rename_table(t, u)),
            st.sampled_from(ALL_TABLES),
            st.sampled_from(NEW_NAMES),
        ),
    ),
)


class _AbortError(Exception):
    """Raised inside a transaction to abandon it."""


def _transaction(ops: list[Op], fail: bool) -> Op:
    label = f"transaction{' (aborted)' if fail else ''}: " + "; ".join(name for name, _ in ops)

    def run(store: Store) -> None:
        try:
            with store.transaction():
                for _, action in ops:
                    _apply(store, action)
                if fail:
                    raise _AbortError
        except _AbortError:
            pass

    return label, run


operation = _weighted(
    (3, write),
    (1, st.builds(_transaction, st.lists(write, min_size=1, max_size=4), st.booleans())),
)


def _apply(store: Store, action: Callable[[Store], object]) -> None:
    """Run a write; one the store refuses (a name taken, a table missing) changes nothing."""
    with contextlib.suppress(CosmovarsError):
        action(store)


def assert_revision_is_the_difference(
    backend: RecordingBackend, before: Definitions, head: int | None, after: Definitions, step: str
) -> None:
    """The revision of a write turns the old definitions into the new ones, and its inverse
    turns them back (ADR-0008); a write that changes nothing makes no revision."""
    revision = backend.received[-1] if backend.received else None
    if revision is None or revision.id == head:
        assert after == before, f"{step} changed definitions without a revision"
        return
    assert revision.parent == head, step
    assert apply_changes(before, revision.changes) == after, step
    assert apply_changes(after, inverse(revision.changes)) == before, step


@settings(
    max_examples=examples(150),
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(st.lists(set_op(), min_size=4, max_size=12), st.lists(operation, min_size=1, max_size=20))
def test_any_sequence_of_writes_matches_a_full_evaluation(start: list[Op], ops: list[Op]) -> None:
    backend = RecordingBackend()
    store = Store(backend, strict=False)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # retargeting and value notices are expected
        for table in TABLES:
            store.create_table(table)
        for _, action in start:
            _apply(store, action)
        for step, action in ops:
            before, head = definitions(store), store.head
            try:
                action(store)
            except CosmovarsError:
                assert (definitions(store), store.head) == (before, head), f"refused {step}"
            assert_same_as_full(store, step)
            assert_revision_is_the_difference(backend, before, head, definitions(store), step)
