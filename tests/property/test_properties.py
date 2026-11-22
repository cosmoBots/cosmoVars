"""Property-based tests (hypothesis)."""

from __future__ import annotations

import contextlib

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cosmovars import ExpressionError, Parameter, Ref, Store
from cosmovars.engine import evaluate_all
from cosmovars.expr import parse
from cosmovars.graph import DependencyGraph
from cosmovars.units import get_unit_system
from tests.support import examples

pytestmark = pytest.mark.milestone("M1")


@st.composite
def dag_store(draw: st.DrawFn) -> tuple[list[tuple[str, str]], int, str]:
    """Random acyclic definitions ``p0..pn`` (each references earlier ones) and a change."""
    n = draw(st.integers(2, 25))
    defs = []
    for i in range(n):
        refs = draw(st.lists(st.integers(0, i - 1), max_size=3)) if i else []
        const = draw(st.integers(-5, 5))
        defs.append((f"t.p{i}", " + ".join([str(const), *(f"p{r}" for r in refs)])))
    return defs, draw(st.integers(0, n - 1)), str(draw(st.integers(-5, 5)))


@pytest.mark.req("REQ-DEP-005")
@settings(max_examples=examples(50), deadline=None)
@given(dag_store())
def test_incremental_equals_full_evaluation(case: tuple[list[tuple[str, str]], int, str]) -> None:
    defs, changed, new_expr = case
    incremental = Store()
    incremental.create_table("t")
    for ref, expr in defs:
        incremental.set(ref, expr)
    incremental.snapshot()
    incremental.set(f"t.p{changed}", new_expr)

    # Reference: the full evaluation, called directly so the store cannot reuse anything.
    params: dict[Ref, Parameter] = {}
    graph = DependencyGraph()
    for ref, expr in defs:
        key = Ref.parse(ref)
        params[key] = Parameter(key.name, new_expr if ref == f"t.p{changed}" else expr)
        deps = {Ref(None, "t", span.text) for span in parse(params[key].expression).references}
        graph.set_dependencies(key, deps)
    full = evaluate_all(params, graph, get_unit_system())

    assert {k: v.value for k, v in incremental.snapshot().items()} == {
        k: v.value for k, v in full.items()
    }


@pytest.mark.req("REQ-EXP-006")
@settings(max_examples=examples(300), deadline=None)
@given(st.text(max_size=80))
def test_parser_only_raises_expression_errors(text: str) -> None:
    with contextlib.suppress(ExpressionError):
        parse(text)
