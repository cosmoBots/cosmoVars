"""Expression evaluation through the store (ADR-0003)."""

from __future__ import annotations

import math

import pytest

from cosmovars import ErrorCode, ExpressionNotAllowedError, ModelError, ParamType, Ref, Store
from cosmovars._names import ALLOWED_FUNCTIONS, FUNCTIONS
from cosmovars.expr import evaluator
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-EXP-001")
def test_arithmetic(store: Store) -> None:
    store.set("t.p", "(2 + 3) * -4 // 3 % 5 + 2 ** 3 / 4")
    assert store.value("t.p") == pytest.approx((2 + 3) * -4 // 3 % 5 + 2**3 / 4)
    # A quantity divides wholly only by one of its dimension.
    store.set("t.q", "10[mm] // 3")
    assert error_code(store.snapshot()["t.q"]) is ErrorCode.UNIT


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
    assert Ref((), "t", "bad") in resolved.depends_on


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
        store.set("t.half", "1 / 2")  # a computed plain value, not a literal (sin(0.5) is an error)
        store.set("t.ok", f"{name}({', '.join(['half'] * fewest)})")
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


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-014")
@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("0.1 + 0.2 == 0.3", True),
        ("0.1 + 0.2 != 0.3", False),
        ("0.1 + 0.2 <= 0.3", True),
        ("0.1 + 0.2 > 0.3", False),
        ("0.1[m] + 0.2[m] == 0.3[m]", True),
        ("0.1[m] + 0.2[m] <= 300[mm]", True),
        ("0.1[m] + 0.2[m] < 0.3[m]", False),
        ("0.3[m] >= 0.1[m] + 0.2[m]", True),
        ("1 + 1e-11 == 1", False),
        ("1 + 1e-11 > 1", True),
        ("10**13 == 10**13 + 1", False),
        ("10**13 < 10**13 + 1", True),
        ("20[degC] == 293.15[K]", True),
        ("50[percent] == 0.5", True),
        ("1e-20 == 0", False),
        ("1 < 2 <= 2.0", True),
    ],
)
def test_one_comparison_rule(store: Store, expression: str, expected: bool) -> None:
    store.set("t.p", expression, type=ParamType.BOOL)
    assert store.value("t.p") is expected


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-014")
def test_min_and_max_and_comparison_errors_are_unchanged(store: Store) -> None:
    store.set("t.p", "max(1[m], 300[mm])")
    assert (store.value("t.p"), store.unit("t.p")) == (1, "m")
    for expression in ("1[m] < 1[s]", "1[m] == 1", "20[degC] == 20[delta_degC]"):
        store.set("t.q", expression, type=ParamType.BOOL)
        assert error_code(store.snapshot()["t.q"]) is ErrorCode.UNIT, expression


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-002")
@pytest.mark.parametrize(
    ("expression", "value", "unit"),
    [
        ("floor(12.7[mm], 5[mm])", 10, "mm"),
        ("ceil(12.1[mm], 5[mm])", 15, "mm"),
        ("round(12.4[mm], 5[mm])", 10, "mm"),
        ("round(12.6[mm], 5[mm])", 15, "mm"),
        ("ceil(1.2[m], 300[mm])", 1.2, "m"),
        ("floor(0.3[m], 0.1[m])", 0.3, "m"),
        ("ceil(0.7[m], 0.1[m])", 0.7, "m"),
        ("floor(-0.3[m], 0.1[m])", -0.3, "m"),
        ("round(53.7[percent], 1[percent])", 54, "percent"),
        ("floor(293.7[K], 0.5[K])", 293.5, "K"),
        ("floor(25.7[delta_degC], 1[K])", 25, "delta_degC"),
        ("round(0.537, 1[percent])", 0.54, ""),
        ("floor(3.14159, 2)", 3.14, ""),
        ("ceil(3.14159, 2)", 3.15, ""),
        ("round(3.14159, 2)", 3.14, ""),
        ("floor(1250, -2)", 1200, ""),
        ("round(2.5)", 2, ""),
        ("round(3.5)", 4, ""),
        ("floor(2.7)", 2, ""),
        ("ceil(2.1)", 3, ""),
    ],
)
def test_rounding_with_a_step(store: Store, expression: str, value: float, unit: str) -> None:
    """A quantity rounds to a whole number of steps; a plain number to decimal digits.
    Ties go to the even number, as in Python."""
    store.set("t.p", expression)
    assert store.value("t.p") == pytest.approx(value, rel=1e-15)
    assert store.unit("t.p") == unit


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-002")
@pytest.mark.parametrize(
    ("expression", "code"),
    [
        ("floor(2.7[m])", ErrorCode.UNIT),  # a quantity needs a step
        ("round(50[percent])", ErrorCode.UNIT),
        ("round(2.345[m], 2)", ErrorCode.UNIT),  # digits are for plain numbers
        ("floor(20.55[degC], 0.1[delta_degC])", ErrorCode.UNIT),  # a point
        ("floor(25[K], 1[degC])", ErrorCode.UNIT),  # a point as the step
        ("floor(1[m], 1[s])", ErrorCode.UNIT),
        ("floor(1[m], 0[m])", ErrorCode.EVALUATION),
        ("ceil(1[m], -1[mm])", ErrorCode.EVALUATION),
        ("floor(2.5, 0.5)", ErrorCode.EVALUATION),  # digits are whole numbers
    ],
)
def test_rounding_errors(store: Store, expression: str, code: ErrorCode) -> None:
    store.set("t.p", expression)
    assert error_code(store.snapshot()["t.p"]) is code


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-001")
@pytest.mark.parametrize(
    ("expression", "value", "unit"),
    [
        ("1[m] // 300[mm]", 3, ""),
        ("1[m] % 300[mm]", 0.1, "m"),
        ("-1[m] % 300[mm]", 0.2, "m"),  # the sign of the divisor, as in Python
        ("1000[mm] % 0.3[m]", 100, "mm"),
        ("150[percent] // 1", 1, ""),
        ("0.3 // 0.1", 3, ""),  # within the comparison rule of 3
        ("0.3 % 0.1", 0, ""),
        ("5.5 % 2", 1.5, ""),
        ("7 // 2", 3, ""),
        ("-7 % 3", 2, ""),
    ],
)
def test_whole_division(store: Store, expression: str, value: float, unit: str) -> None:
    store.set("t.p", expression)
    assert store.value("t.p") == pytest.approx(value, rel=1e-15)
    assert store.unit("t.p") == unit


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-001")
@pytest.mark.parametrize(
    ("expression", "code"),
    [
        ("1[m] // 1[s]", ErrorCode.UNIT),
        ("1[m] % 1", ErrorCode.UNIT),
        ("20[degC] % 1[delta_degC]", ErrorCode.UNIT),  # depends on the origin of the scale
        ("1[m] // 0[mm]", ErrorCode.EVALUATION),
        ("1.0 % 0.0", ErrorCode.EVALUATION),
    ],
)
def test_whole_division_errors(store: Store, expression: str, code: ErrorCode) -> None:
    store.set("t.p", expression)
    assert error_code(store.snapshot()["t.p"]) is code


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-005")
@pytest.mark.parametrize("expression", ["sin(30)", "cos(-30)", "tan(0)", "sin(+1.5)"])
def test_a_number_written_as_an_angle_needs_its_unit(store: Store, expression: str) -> None:
    store.set("t.p", expression)
    resolved = store.snapshot()["t.p"]
    assert error_code(resolved) is ErrorCode.UNIT
    assert "[deg] or" in str(resolved.error)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-005")
def test_a_computed_plain_angle_is_radians(store: Store) -> None:
    store.set("t.arc", "3[mm]")
    store.set("t.radius", "6[mm]")
    store.set("t.p", "sin(arc / radius) + sin(pi / 6) - sin(0.5[rad])")
    assert store.value("t.p") == pytest.approx(0.5)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-011")
@pytest.mark.parametrize("name", ["radians", "degrees"])
def test_radians_and_degrees_were_removed(store: Store, name: str) -> None:
    with pytest.raises(ExpressionNotAllowedError, match="was removed"):
        store.set("t.p", f"{name}(x)")
    with pytest.raises(ModelError, match="reserved"):
        store.set(f"t.{name}", "1")
