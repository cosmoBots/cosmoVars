"""Expression evaluation through the store (ADR-0003)."""

from __future__ import annotations

import math

import pytest

from cosmovars import EvaluationError, ModelError, ParamType, Store

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-EXP-001")
def test_arithmetic(store: Store) -> None:
    store.set("t.p", "(2 + 3) * -4 // 3 % 5 + 2 ** 3 / 4")
    assert store.value("t.p") == pytest.approx((2 + 3) * -4 // 3 % 5 + 2**3 / 4)
    # Floor division and remainder are for plain numbers only.
    for expression in ("10[mm] // 3[mm]", "10[mm] % 3[mm]", "10[mm] // 3"):
        store.set("t.q", expression)
        assert isinstance(store.snapshot()["t.q"].error, EvaluationError)


@pytest.mark.req("REQ-EXP-002")
def test_math_functions(store: Store) -> None:
    store.set("t.p", "sqrt(16) + max(1, 2) + floor(2.7) + abs(-1) + log(e)")
    assert store.value("t.p") == pytest.approx(4 + 2 + 2 + 1 + 1)


@pytest.mark.req("REQ-EXP-003")
def test_references_same_and_other_table(store: Store) -> None:
    store.create_table("mat")
    store.set("mat.rho", "2")
    store.set("t.v", "3")
    store.set("t.m", "v * mat.rho")
    assert store.value("t.m") == 6


@pytest.mark.req("REQ-EXP-004", "REQ-UNI-001")
def test_unit_literals_convert_implicitly(store: Store) -> None:
    store.set("t.l", "1[m] + 1[mm]", unit="m")
    assert store.value("t.l") == pytest.approx(1.001)


@pytest.mark.req("REQ-EXP-005")
def test_comparisons_and_logic(store: Store) -> None:
    store.set("t.a", "5")
    store.set("t.ok", "a > 2 and a < 10 and not a == 7", type=ParamType.BOOL)
    assert store.value("t.ok") is True


@pytest.mark.req("REQ-EXP-005", "REQ-UNI-001")
def test_comparison_with_units(store: Store) -> None:
    store.set("t.ok", "1[m] > 999[mm]", type=ParamType.BOOL)
    assert store.value("t.ok") is True


@pytest.mark.req("REQ-EXP-010")
def test_string_concatenation_and_comparison(store: Store) -> None:
    store.set("t.s", '"ab" + "cd"', type=ParamType.STR)
    store.set("t.eq", 's == "abcd"', type=ParamType.BOOL)
    assert store.value("t.s") == "abcd"
    assert store.value("t.eq") is True


@pytest.mark.req("REQ-EXP-013")
def test_constants_namespace(store: Store) -> None:
    store.set("t.g", "const.g0 / 1[m/s**2]")
    assert store.value("t.g") == pytest.approx(9.80665)


@pytest.mark.req("REQ-EXP-013")
def test_const_is_a_reserved_table_name(store: Store) -> None:
    with pytest.raises(ModelError):
        store.create_table("const")


@pytest.mark.req("REQ-UNI-005")
@pytest.mark.parametrize("text", ["sin(90[deg])", "sin(pi / 2)", f"sin({math.pi / 2}[rad])"])
def test_trigonometry_accepts_angles(store: Store, text: str) -> None:
    store.set("t.p", text)
    assert store.value("t.p") == pytest.approx(1)
