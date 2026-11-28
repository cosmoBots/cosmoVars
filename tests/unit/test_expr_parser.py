"""Expression parsing, reference extraction and rewriting (ADR-0003)."""

from __future__ import annotations

import pytest

from cosmovars import ExpressionNotAllowedError, ExpressionSyntaxError
from cosmovars.expr import parse, rename_reference

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-EXP-001")
@pytest.mark.parametrize("text", ["1 + 2 * 3", "-(a - b) / c", "a // 2 % 3", "a ** 2", "+a"])
def test_arithmetic_parses(text: str) -> None:
    parse(text)


@pytest.mark.req("REQ-EXP-004")
def test_unit_literal_has_single_syntax() -> None:
    assert parse("5[mm] + 2.5[kg*m/s**2]").references == ()  # units are not references
    for alternative in ["5mm", "5 mm"]:
        with pytest.raises(ExpressionSyntaxError):
            parse(alternative)
    assert [r.text for r in parse("5 * mm").references] == ["mm"]  # a parameter named mm


@pytest.mark.req("REQ-EXP-004")
def test_unit_literal_has_a_single_form_for_inverses() -> None:
    parse("5[1/s]")
    with pytest.raises(ExpressionNotAllowedError):
        parse("5[s**-1]")


@pytest.mark.req("REQ-EXP-005")
def test_conditional_expression_is_not_allowed() -> None:
    with pytest.raises(ExpressionNotAllowedError):
        parse("a if c else b")


@pytest.mark.req("REQ-EXP-008")
def test_syntax_error_reports_position() -> None:
    with pytest.raises(ExpressionSyntaxError) as info:
        parse("largo * (2 + ")
    assert info.value.col is not None
    assert info.value.text == "largo * (2 + "


@pytest.mark.req("REQ-EXP-009", "REQ-EXP-003", "REQ-TAB-005")
def test_references_are_extracted_without_evaluating() -> None:
    expr = parse("largo + materiales.densidad * root.ns.sub.tabla.param - sqrt(largo)")
    assert [r.text for r in expr.references] == [
        "largo",
        "materiales.densidad",
        "root.ns.sub.tabla.param",
        "largo",
    ]
    assert expr.references[1].col == len("largo + ")


@pytest.mark.req("REQ-EXP-003", "REQ-TAB-005")
@pytest.mark.parametrize(
    "text",
    [
        "ns.tabla.param",  # another namespace needs root
        "root.param",  # root needs at least table.param
        "root",
        "root.const.g0",  # const is not a table of the root path
        "root." + "ns." * 9 + "t.p",  # deeper than MAX_NAMESPACE_DEPTH
    ],
)
def test_absolute_references_start_with_root(text: str) -> None:
    with pytest.raises(ExpressionNotAllowedError):
        parse(text)


@pytest.mark.req("REQ-EXP-003")
def test_root_and_const_heads_are_references() -> None:
    expr = parse("root.t.p + root." + "ns." * 8 + "t.p + const.g0")
    assert [r.text for r in expr.references] == [
        "root.t.p",
        "root." + "ns." * 8 + "t.p",
        "const.g0",
    ]


@pytest.mark.req("REQ-EXP-009")
def test_function_names_and_math_constants_are_not_references() -> None:
    assert [r.text for r in parse("sin(pi * x) + e").references] == ["x"]


@pytest.mark.req("REQ-TAB-003")
def test_rename_preserves_formatting() -> None:
    expr = parse("largo  *  2 + otra.largo + (largo)")
    assert rename_reference(expr, "largo", "longitud") == (
        "longitud  *  2 + otra.largo + (longitud)"
    )


@pytest.mark.req("REQ-EXP-008")
def test_caret_points_to_the_power_operator() -> None:
    with pytest.raises(ExpressionNotAllowedError, match=r"'\^' \(a power is written \*\*"):
        parse("2^3")
