"""The expression language cannot escape its sandbox (REQ-EXP-006/007/011)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ExpressionError,
    ExpressionNotAllowedError,
    ExpressionTooComplexError,
    ParamType,
    Store,
)
from cosmovars.expr import ALLOWED_FUNCTIONS, parse
from cosmovars.expr.parser import MAX_DEPTH, MAX_LENGTH, MAX_STRING_LENGTH

FORBIDDEN = [
    "__import__('os')",
    "().__class__",
    "x.__dict__",
    "a.b.c.d",  # deeper than ns.table.param
    "lambda: 1",
    "[x for x in y]",
    "{x: 1}",
    "f'{x}'",
    "open('f')",
    "eval('1')",
    "round(x, ndigits=2)",
    "x[0]",
    "(y := 1)",
    "*a",
]


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-006")
@pytest.mark.parametrize("text", FORBIDDEN)
def test_forbidden_constructs(text: str) -> None:
    with pytest.raises(ExpressionError):
        parse(text)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-011")
def test_unknown_functions_are_not_allowed() -> None:
    with pytest.raises(ExpressionNotAllowedError):
        parse("my_function(1)")


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-EXP-011")
def test_whitelist_has_no_dangerous_builtins() -> None:
    assert not ALLOWED_FUNCTIONS & {"eval", "exec", "open", "compile", "getattr", "__import__"}


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-007")
@pytest.mark.parametrize(
    "text",
    ["1 + " * (MAX_LENGTH // 4) + "1", "(" * (MAX_DEPTH + 1) + "1" + ")" * (MAX_DEPTH + 1)],
)
def test_oversized_expressions_are_rejected(text: str) -> None:
    with pytest.raises(ExpressionTooComplexError):
        parse(text)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-007")
def test_huge_exponent_is_an_error_not_a_hang(store: Store) -> None:
    store.set("t.p", "2 ** 10 ** 10")
    assert isinstance(store.snapshot()["t.p"].error, ExpressionTooComplexError)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-007")
def test_string_growth_is_limited(store: Store) -> None:
    """Doubling a string through references hits ``MAX_STRING_LENGTH``.

    ``s<n>`` is ``2**n`` characters long, so ``s<bit_length>`` is the first over the limit;
    the ones after it depend on it and fail upstream.
    """
    store.set("t.s0", '"x"', type=ParamType.STR)
    steps = MAX_STRING_LENGTH.bit_length()
    for i in range(1, steps + 1):
        store.set(f"t.s{i}", f"s{i - 1} + s{i - 1}", type=ParamType.STR)
    assert isinstance(store.snapshot()[f"t.s{steps}"].error, ExpressionTooComplexError)
