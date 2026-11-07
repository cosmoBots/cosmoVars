"""The synthetic workloads are what the budgets claim: valid, acyclic and dense.

These run in the default suite (no ``perf`` marker) because they do not need the engine:
a broken generator would otherwise only show up as a confusing budget failure in M1.
"""

from __future__ import annotations

import re

import pytest

from cosmovars._names import ALLOWED_FUNCTIONS, RESERVED_NAMES
from tests.performance.workloads import WORKLOADS, Workload, chain, dense

pytestmark = pytest.mark.milestone("M0")

#: Dotted identifiers outside unit brackets.
IDENT = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)")
UNITS = re.compile(r"\[[^\]]*\]")


def resolve(text: str, here: str, tables: set[str]) -> str:
    """Qualified ref of ``text`` written in table ``here`` (ADR-0010, by table existence)."""
    parts = text.split(".")
    ns = here.split(".")[0] if "." in here else ""
    if len(parts) == 1:
        return f"{here}.{text}"
    if len(parts) == 2:
        local = f"{ns}.{parts[0]}" if ns else parts[0]
        return f"{local if local in tables else parts[0]}.{parts[1]}"
    return text


def references(w: Workload, ref: str, expression: str) -> set[str]:
    here = ref.rsplit(".", 1)[0]
    names = IDENT.findall(UNITS.sub("", expression))
    return {resolve(n, here, set(w.tables)) for n in names if n not in ALLOWED_FUNCTIONS}


@pytest.fixture(scope="module", params=list(WORKLOADS))
def workload(request: pytest.FixtureRequest) -> Workload:
    w: Workload = WORKLOADS[request.param]()
    return w


def test_dependencies_match_expression_text(workload: Workload) -> None:
    for p in workload.params:
        assert references(workload, p.ref, p.expression) == set(p.depends_on), p


def test_params_come_after_their_dependencies(workload: Workload) -> None:
    seen: set[str] = set()
    tables = set(workload.tables)
    for p in workload.params:
        assert p.ref.rsplit(".", 1)[0] in tables
        assert set(p.depends_on) <= seen, p
        assert p.ref not in seen
        seen.add(p.ref)


def test_names_are_not_reserved(workload: Workload) -> None:
    for p in workload.params:
        assert not set(p.ref.split(".")) & RESERVED_NAMES, p.ref


def test_generation_is_deterministic() -> None:
    assert dense(tables=5, params_per_table=30) == dense(tables=5, params_per_table=30)
    assert dense(tables=5, params_per_table=30) != dense(tables=5, params_per_table=30, seed=7)


def test_dense_design_is_dense() -> None:
    w = WORKLOADS["dense-design"]()
    s = w.stats()
    assert s["params"] == 20 * 150 + 20
    assert s["tables"] == 21
    assert s["cross_table_edges"] > 0.4 * s["edges"]
    assert s["hub_downstream"] > 0.5 * len(w.params)
    assert s["with_tolerance"]
    namespaces = {t.split(".")[0] for t in w.tables if "." in t}
    assert len(namespaces) == 3  # plus the root
    # References in every form: same table, table.param and ns.table.param.
    forms = {
        len(n.split(".")) for p in w.params for n in IDENT.findall(UNITS.sub("", p.expression))
    }
    assert forms == {1, 2, 3}


def test_chain_matches_the_nfr_shape() -> None:
    w = chain(200)
    assert w.depth() == 200
    assert w.hub.ref == "t.p0"
    assert len(w.downstream("t.p0")) == 199
    assert w.leaf.ref == "t.p199"
