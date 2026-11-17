"""The expression language cannot escape its sandbox (REQ-EXP-006/007/011)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ErrorCode,
    ExpressionError,
    ExpressionNotAllowedError,
    ExpressionTooComplexError,
    ParamType,
    Store,
)
from cosmovars.expr import ALLOWED_FUNCTIONS, parse
from cosmovars.expr.parser import MAX_DEPTH, MAX_INT_BITS, MAX_LENGTH, MAX_STRING_LENGTH
from tests.support import error_code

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
    assert error_code(store.snapshot()["t.p"]) is ErrorCode.TOO_COMPLEX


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
    assert error_code(store.snapshot()[f"t.s{steps}"]) is ErrorCode.TOO_COMPLEX


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-EXP-007")
def test_integers_cannot_grow_without_bound(store: Store) -> None:
    """Each ``**`` is within ``MAX_EXPONENT``, but chained they would not fit in memory."""
    store.set("t.nested", "((2 ** 64) ** 64) ** 64")
    assert error_code(store.snapshot()["t.nested"]) is ErrorCode.TOO_COMPLEX
    store.set("t.a", "(2 ** 64) ** 15", type=ParamType.INT)  # 960 bits: within the limit
    assert store.value("t.a") == 2**960
    assert MAX_INT_BITS < 2 * 960
    store.set("t.b", "a * a", type=ParamType.INT)  # through a reference
    assert error_code(store.snapshot()["t.b"]) is ErrorCode.TOO_COMPLEX
    store.set("t.literal", "9" * 400, type=ParamType.INT)
    assert error_code(store.snapshot()["t.literal"]) is ErrorCode.TOO_COMPLEX
