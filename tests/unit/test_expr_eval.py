"""Expression evaluation through the store (ADR-0003)."""

from __future__ import annotations

import math

import pytest

from cosmovars import ErrorCode, ModelError, ParamType, Ref, Store
from cosmovars._names import ALLOWED_FUNCTIONS, FUNCTIONS
from cosmovars.expr import evaluator
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-EXP-001")
def test_arithmetic(store: Store) -> None:
    store.set("t.p", "(2 + 3) * -4 // 3 % 5 + 2 ** 3 / 4")
    assert store.value("t.p") == pytest.approx((2 + 3) * -4 // 3 % 5 + 2**3 / 4)
    # Floor division and remainder are for plain numbers only.
    for expression in ("10[mm] // 3[mm]", "10[mm] % 3[mm]", "10[mm] // 3"):
        store.set("t.q", expression)
        assert error_code(store.snapshot()["t.q"]) is ErrorCode.EVALUATION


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


@pytest.mark.req("REQ-EXP-005", "REQ-DEP-006")
@pytest.mark.parametrize("expression", ["True or bad", "bad or True", "False and bad"])
def test_logic_does_not_hide_an_operand_in_error(store: Store, expression: str) -> None:
    """No short-circuit: the order of the operands does not decide whether an error shows."""
    store.strict = False
    store.set("t.bad", "1[m] + 1")
    store.set("t.p", expression, type=ParamType.BOOL)
    resolved = store.snapshot()["t.p"]
    assert error_code(resolved) is ErrorCode.UPSTREAM
    assert Ref(None, "t", "bad") in resolved.depends_on


@pytest.mark.req("REQ-EXP-005")
def test_logic_evaluates_every_operand(store: Store) -> None:
    store.set("t.y", "0")
    store.set("t.p", "y == 0 or 1 / y > 1", type=ParamType.BOOL)
    assert error_code(store.snapshot()["t.p"]) is ErrorCode.EVALUATION  # division by zero
    store.set("t.y", "4")
    assert store.value("t.p") is False
    for expression, expected in [("True and False", False), ("False or True", True)]:
        store.set("t.q", expression, type=ParamType.BOOL)
        assert store.value("t.q") is expected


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


@pytest.mark.req("REQ-EXP-002", "REQ-EXP-011")
def test_every_listed_function_is_implemented_and_checks_its_arguments(store: Store) -> None:
    """One list of functions: the evaluator implements exactly the names of the table."""
    assert set(evaluator._HANDLERS) == set(FUNCTIONS) == ALLOWED_FUNCTIONS
    implemented = {name[2:] for name in vars(evaluator._Functions) if name.startswith("f_")}
    assert implemented == ALLOWED_FUNCTIONS
    for name, (fewest, most) in FUNCTIONS.items():
        store.set("t.ok", f"{name}({', '.join(['0.5'] * fewest)})")
        assert store.snapshot()["t.ok"].error is None, name
        wrong = [fewest - 1] if most is None else [fewest - 1, most + 1]
        for count in wrong:
            store.set("t.bad", f"{name}({', '.join(['0.5'] * count)})")
            error = store.snapshot()["t.bad"].error
            assert error is not None, (name, count)
            assert error.code is ErrorCode.EVALUATION, (name, count)
            assert f"{name}() takes" in str(error), (name, count)
    store.set("t.bad", "round(1.234, 2, 3)")
    assert str(store.snapshot()["t.bad"].error) == "round() takes 1 or 2 arguments, got 3"
