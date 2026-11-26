"""AST interpreter for validated expressions (ADR-0003).

Values are plain ``int``/``float``/``bool``/``str`` or quantities of the unit system.
Nothing here uses ``eval``/``compile``. Failures raise :class:`~cosmovars.errors.CosmovarsError`
subclasses (arithmetic and type errors are wrapped), so a caller can store them as values.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from cosmovars._names import FUNCTIONS, MATH_CONSTANTS
from cosmovars.errors import EvaluationError, ExpressionTooComplexError, UnitError
from cosmovars.expr.parser import MAX_EXPONENT, MAX_INT_BITS, MAX_STRING_LENGTH, Expression
from cosmovars.units.base import UnitSystem, close

#: Callback used to read the value of a referenced parameter, as written in the expression.
Resolver = Callable[[str], Any]

_MATH = {"pi": math.pi, "e": math.e, "tau": math.tau}
assert set(_MATH) == MATH_CONSTANTS

_BINARY: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_COMPARE: dict[type[ast.cmpop], Callable[[Any, Any], Any]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
#: Comparison of two numbers under the rule of ``close`` (``<=`` is "``<`` or ``==``").
_ORDER: dict[type[ast.cmpop], Callable[[float, float], bool]] = {
    ast.Eq: close,
    ast.NotEq: lambda a, b: not close(a, b),
    ast.Lt: lambda a, b: a < b and not close(a, b),
    ast.LtE: lambda a, b: a < b or close(a, b),
    ast.Gt: lambda a, b: a > b and not close(a, b),
    ast.GtE: lambda a, b: a > b or close(a, b),
}


_DISPATCH: dict[type[ast.AST], str] = {
    ast.Constant: "_constant",
    ast.Name: "_name",
    ast.Attribute: "_attribute",
    ast.Subscript: "_subscript",
    ast.UnaryOp: "_unary",
    ast.BoolOp: "_bool_op",
    ast.BinOp: "_binary",
    ast.Compare: "_compare",
    ast.Call: "_call",
}


def evaluate(
    expression: Expression,
    resolve: Resolver,
    units: UnitSystem,
) -> Any:
    """Evaluate ``expression``; references are looked up through ``resolve``."""
    try:
        return _Evaluator(resolve, units).visit(expression.tree.body)
    except ArithmeticError as error:  # division by zero, overflow
        raise EvaluationError(f"{type(error).__name__}: {error}") from error


def _is_quantity(value: Any) -> bool:
    return hasattr(value, "magnitude") and hasattr(value, "unit")


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _too_large() -> ExpressionTooComplexError:
    return ExpressionTooComplexError(
        f"expression is too complex: integer larger than {MAX_INT_BITS} bits"
    )


def _bounded(value: Any) -> Any:
    """``value``, unless it is an integer over ``MAX_INT_BITS`` (REQ-EXP-007)."""
    if isinstance(value, int) and value.bit_length() > MAX_INT_BITS:
        raise _too_large()
    return value


class _Evaluator:
    def __init__(self, resolve: Resolver, units: UnitSystem) -> None:
        self.resolve = resolve
        self.units = units
        self.functions = _Functions(units)

    # --- dispatch --------------------------------------------------------------------
    def visit(self, node: ast.expr) -> Any:
        name = _DISPATCH.get(type(node))
        if name is None:  # the parser whitelist makes this unreachable
            raise EvaluationError(f"cannot evaluate {type(node).__name__}")
        result: Any = getattr(self, name)(node)
        return result

    def _constant(self, node: ast.Constant) -> Any:
        return _bounded(node.value)

    def _name(self, node: ast.Name) -> Any:
        if node.id in _MATH:
            return _MATH[node.id]
        return self.resolve(node.id)

    def _attribute(self, node: ast.Attribute) -> Any:
        parts: list[str] = []
        current: ast.expr = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        assert isinstance(current, ast.Name)
        parts.append(current.id)
        return self.resolve(".".join(reversed(parts)))

    def _subscript(self, node: ast.Subscript) -> Any:
        assert isinstance(node.value, ast.Constant)
        unit_text: str = node.unit_text  # type: ignore[attr-defined]
        return self.units.quantity(float(node.value.value), unit_text)  # type: ignore[arg-type]

    # --- operators -------------------------------------------------------------------
    def _unary(self, node: ast.UnaryOp) -> Any:
        operand = self.visit(node.operand)
        if isinstance(node.op, ast.Not):
            return not self._boolean(operand, "not")
        if not (_is_number(operand) or _is_quantity(operand)):
            raise EvaluationError(f"unary {_symbol(node.op)} needs a number, got {_kind(operand)}")
        return -operand if isinstance(node.op, ast.USub) else operand

    def _bool_op(self, node: ast.BoolOp) -> Any:
        """``and``/``or`` evaluate every operand, without short-circuit (ADR-0003): an
        operand in error makes the result an error, whatever its position."""
        is_and = isinstance(node.op, ast.And)
        op = "and" if is_and else "or"
        values = [self._boolean(self.visit(value), op) for value in node.values]
        return all(values) if is_and else any(values)

    def _binary(self, node: ast.BinOp) -> Any:
        left, right = self.visit(node.left), self.visit(node.right)
        if isinstance(node.op, ast.Pow):
            return self._power(left, right)
        if isinstance(node.op, ast.Add) and isinstance(left, str) and isinstance(right, str):
            if len(left) + len(right) > MAX_STRING_LENGTH:
                raise ExpressionTooComplexError(
                    f"expression is too complex: string longer than {MAX_STRING_LENGTH}"
                )
            return left + right
        for value in (left, right):
            if not (_is_number(value) or _is_quantity(value)):
                raise EvaluationError(
                    f"'{_symbol(node.op)}' is not defined for {_kind(left)} and {_kind(right)}"
                )
        if isinstance(node.op, ast.FloorDiv | ast.Mod):
            return _bounded(self._whole_division(node.op, left, right))
        function = _BINARY[type(node.op)]
        try:
            return _bounded(function(left, right))
        except TypeError as error:
            raise EvaluationError(
                f"'{_symbol(node.op)}' is not defined for {_kind(left)} and {_kind(right)}"
            ) from error

    def _whole_division(self, op: ast.operator, left: Any, right: Any) -> Any:
        """``//`` (a plain number) and ``%`` (in the unit of the left operand), also with
        quantities: ``1[m] // 300[mm]`` is 3 and ``1[m] % 300[mm]`` is ``100 mm``.

        A quotient within the comparison rule of a whole number counts as that number
        (``0.3 // 0.1`` is 3 and ``0.3 % 0.1`` is 0); two integers divide exactly.
        """
        quantity = _is_quantity(left) or _is_quantity(right)
        if quantity:
            left, right = (
                v if _is_quantity(v) else self.units.quantity(v, "1") for v in (left, right)
            )
            for value in (left, right):
                if _is_point(value):
                    unit = self.units.format_unit(value.unit)
                    raise UnitError(
                        f"'{_symbol(op)}' of {unit!r} depends on the origin of its scale"
                    )
            a, b = left.magnitude, float(self.units.to(right, left.unit).magnitude)
        else:
            a, b = left, right
        if isinstance(a, int) and isinstance(b, int):
            return a // b if isinstance(op, ast.FloorDiv) else a % b
        if b == 0:
            raise ZeroDivisionError("division by zero")
        whole = _snap(math.floor, a / b)
        if isinstance(op, ast.FloorDiv):
            return float(whole)
        # 15 significant digits drop the noise of the difference, as in rounding.
        rest = 0.0 if close(whole * b, a) else float(f"{a - whole * b:.15g}")
        return self.units.quantity(rest, left.unit) if quantity else rest

    def _power(self, base: Any, exponent: Any) -> Any:
        if _is_quantity(exponent):
            exponent = self._plain(exponent, "exponent")
        if not _is_number(exponent) or not (_is_number(base) or _is_quantity(base)):
            raise EvaluationError(f"'**' is not defined for {_kind(base)} and {_kind(exponent)}")
        if abs(exponent) > MAX_EXPONENT:
            raise ExpressionTooComplexError(
                f"expression is too complex: exponent {exponent} exceeds {MAX_EXPONENT}"
            )
        if (
            isinstance(base, int)
            and isinstance(exponent, int)
            and base.bit_length() * exponent > MAX_INT_BITS
        ):  # checked before computing it: the result itself may not fit in memory
            raise _too_large()
        result = base**exponent
        if isinstance(result, complex):
            raise EvaluationError("the result is not a real number")
        return result

    def _compare(self, node: ast.Compare) -> Any:
        left = self.visit(node.left)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = self.visit(comparator)
            try:
                outcome = self._compare_pair(op, left, right)
            except TypeError as error:
                raise EvaluationError(
                    f"cannot compare {_kind(left)} with {_kind(right)}"
                ) from error
            if not outcome:
                return False
            left = right
        return True

    def _compare_pair(self, op: ast.cmpop, left: Any, right: Any) -> bool:
        """Numbers and quantities compare under one rule (``close``). Quantities compare
        as their unit system says (the native one: in the unit of the left operand, points
        by absolute value, never a level with a linear quantity). Text and booleans
        compare as Python does."""
        numeric = [_is_quantity(v) or _is_number(v) for v in (left, right)]
        if not all(numeric) or _is_quantity(left) or _is_quantity(right):
            return bool(_COMPARE[type(op)](left, right))
        return _ORDER[type(op)](left, right)

    @staticmethod
    def _boolean(value: Any, op: str) -> bool:
        if not isinstance(value, bool):
            raise EvaluationError(f"'{op}' needs boolean operands, got {_kind(value)}")
        return value

    # --- functions -------------------------------------------------------------------
    def _call(self, node: ast.Call) -> Any:
        assert isinstance(node.func, ast.Name)
        name = node.func.id
        if name in _ANGLE_ARGUMENT and len(node.args) == 1 and (literal := _literal(node.args[0])):
            # sin(30): degrees or radians? A computed plain value is radians (arc/radius).
            raise UnitError(
                f"{name}({literal}): write the unit of the angle, {literal}[deg] or {literal}[rad]"
            )
        args = [self.visit(arg) for arg in node.args]
        return self.functions.call(name, args)

    def _plain(self, value: Any, what: str) -> float:
        """Magnitude of a dimensionless quantity (``what`` names it for errors)."""
        if not self.units.is_dimensionless(value.unit):
            raise UnitError(
                f"{what} must be dimensionless, got {self.units.format_unit(value.unit)}"
            )
        return float(self.units.to(value, "1").magnitude)


class _Functions:
    """The built-in functions: the method ``f_<name>`` implements ``<name>``.

    Each one adds to its ``math`` counterpart the rule for units: what it accepts (an
    angle, a plain number, compatible quantities) and what unit the result has. The
    table of names and argument counts is ``cosmovars._names.FUNCTIONS``; ``_HANDLERS``
    below pairs it with these methods when the module is imported.
    """

    def __init__(self, units: UnitSystem) -> None:
        self.units = units

    def call(self, name: str, args: list[Any]) -> Any:
        fewest, most = FUNCTIONS[name]
        if len(args) < fewest or (most is not None and len(args) > most):
            raise EvaluationError(f"{name}() takes {_arity(fewest, most)}, got {len(args)}")
        try:
            return _HANDLERS[name](self, *args)
        except TypeError as error:
            raise EvaluationError(f"{name}() is not defined for these arguments") from error
        except ValueError as error:
            raise EvaluationError(f"{name}(): {error}") from error

    # --- helpers ---------------------------------------------------------------------
    def _radians(self, value: Any) -> float:
        """Angle in radians: quantities of any angular unit; plain values as radians."""
        if _is_quantity(value):
            if not self.units.is_dimensionless(value.unit):
                raise UnitError(f"expected an angle, got {self.units.format_unit(value.unit)}")
            target = "rad" if self.units.is_angle(value.unit) else "1"
            return float(self.units.to(value, target).magnitude)
        if not _is_number(value):
            raise EvaluationError(f"expected a number or an angle, got {_kind(value)}")
        return float(value)

    def _scalar(self, value: Any) -> float:
        """A dimensionless value as a float."""
        if _is_quantity(value):
            if not self.units.is_dimensionless(value.unit):
                raise UnitError(
                    f"expected a dimensionless value, got {self.units.format_unit(value.unit)}"
                )
            return float(self.units.to(value, "1").magnitude)
        if not _is_number(value):
            raise EvaluationError(f"expected a number, got {_kind(value)}")
        return float(value)

    def _angle(self, radians: float) -> Any:
        return self.units.quantity(radians, "rad")

    def _map(self, value: Any, function: Callable[[float], float | int]) -> Any:
        """Apply ``function`` to the magnitude, keeping the unit."""
        if _is_quantity(value):
            return self.units.quantity(function(value.magnitude), value.unit)
        if not _is_number(value):
            raise EvaluationError(f"expected a number, got {_kind(value)}")
        return function(value)

    # --- trigonometry ----------------------------------------------------------------
    def f_sin(self, x: Any) -> float:
        return math.sin(self._radians(x))

    def f_cos(self, x: Any) -> float:
        return math.cos(self._radians(x))

    def f_tan(self, x: Any) -> float:
        return math.tan(self._radians(x))

    def f_asin(self, x: Any) -> Any:
        return self._angle(math.asin(self._scalar(x)))

    def f_acos(self, x: Any) -> Any:
        return self._angle(math.acos(self._scalar(x)))

    def f_atan(self, x: Any) -> Any:
        return self._angle(math.atan(self._scalar(x)))

    def f_atan2(self, y: Any, x: Any) -> Any:
        y_value, x_value = self._same_unit(y, x)
        return self._angle(math.atan2(y_value, x_value))

    # --- exponentials and roots ------------------------------------------------------
    def f_sqrt(self, x: Any) -> Any:
        if _is_quantity(x):
            if x.magnitude < 0:
                raise ValueError("math domain error")
            return x**0.5
        return math.sqrt(self._scalar(x))

    def f_exp(self, x: Any) -> float:
        try:
            return math.exp(self._scalar(x))
        except OverflowError as error:
            raise EvaluationError("exp(): result too large") from error

    def f_log(self, x: Any) -> float:
        return math.log(self._scalar(x))

    def f_log10(self, x: Any) -> float:
        return math.log10(self._scalar(x))

    def f_hypot(self, *args: Any) -> Any:
        self._no_point("hypot", args[0])
        values = self._same_unit(*args)
        magnitude = math.hypot(*values)
        first = args[0]
        return self.units.quantity(magnitude, first.unit) if _is_quantity(first) else magnitude

    # --- rounding and comparison -----------------------------------------------------
    def f_abs(self, x: Any) -> Any:
        self._no_point("abs", x)
        return self._map(x, abs)

    def _no_point(self, name: str, value: Any) -> None:
        """``abs(-10[degC])`` or ``hypot`` of ``dBm``: the result would depend on the
        origin of the scale."""
        if _is_quantity(value) and _is_point(value):
            unit = self.units.format_unit(value.unit)
            raise UnitError(f"{name}() of {unit!r} depends on the origin of its scale")

    def f_floor(self, x: Any, step: Any = None) -> Any:
        return self._rounded("floor", math.floor, x, step)

    def f_ceil(self, x: Any, step: Any = None) -> Any:
        return self._rounded("ceil", math.ceil, x, step)

    def f_round(self, x: Any, step: Any = None) -> Any:
        return self._rounded("round", round, x, step)  # ties to even, as Python does

    def _rounded(self, name: str, to_int: Callable[[float], int], x: Any, step: Any) -> Any:
        """``x`` to a whole number of ``step``s: a quantity needs a step with a unit
        (``floor(x, 5[mm])``); a plain number takes decimal digits (``round(x, 2)``) or
        a dimensionless step. A quotient within the comparison rule of a whole number
        counts as that number: ``floor(0.3[m], 0.1[m])`` is 0.3 m."""
        if _is_quantity(x):
            unit = self.units.format_unit(x.unit)
            if _is_point(x):
                raise UnitError(
                    f"{name}() of {unit!r} depends on the origin of its scale: round a "
                    "difference (e.g. the value minus a reference) or a unit without one"
                )
            if step is None or not _is_quantity(step):
                example = f"{step}[{unit}]" if _is_number(step) else f"1[{unit}]"
                raise UnitError(
                    f"{name}() of a quantity needs a step with a unit: {name}(x, {example})"
                )
            if _is_point(step):
                raise UnitError(f"the step of {name}() is a difference, not a point of a scale")
            size = float(self.units.to(step, x.unit).magnitude)
            return self.units.quantity(_steps(to_int, x.magnitude, size, name), x.unit)
        if not _is_number(x):
            raise EvaluationError(f"expected a number, got {_kind(x)}")
        if step is None:
            return to_int(x)
        if _is_quantity(step):
            return _steps(to_int, x, self._scalar(step), name)
        if isinstance(step, bool) or not isinstance(step, int):
            raise EvaluationError(f"{name}() digits must be an integer")
        if to_int is round:
            return round(x, step)
        scale = 10**step
        return (
            _snap(to_int, x * scale) / scale
            if step > 0
            else _snap(to_int, x / 10**-step) * 10**-step
        )

    def f_min(self, *args: Any) -> Any:
        return self._extreme(args, min)

    def f_max(self, *args: Any) -> Any:
        return self._extreme(args, max)

    def _extreme(self, args: tuple[Any, ...], pick: Callable[..., Any]) -> Any:
        self._same_unit(*args)  # checks the kinds and the dimensions
        try:
            return pick(args)
        except TypeError as error:
            raise EvaluationError("cannot compare these values") from error

    def _same_unit(self, *args: Any) -> list[float]:
        """Magnitudes of ``args`` expressed in the unit of the first one."""
        first = args[0]
        if _is_quantity(first):
            values = []
            for value in args:
                quantity = self._as_quantity(value, first)
                converted = self.units.to(quantity, first.unit)  # its own error first
                if not self.units.is_compatible(quantity.unit, first.unit):  # level and linear
                    a, b = (self.units.format_unit(q.unit) for q in (first, quantity))
                    raise UnitError(f"cannot mix {a} and {b}: a level and a linear quantity")
                values.append(float(converted.magnitude))
            return values
        for value in args:
            if _is_quantity(value):
                raise UnitError("cannot mix quantities and plain numbers")
            if not _is_number(value):
                raise EvaluationError(f"expected a number, got {_kind(value)}")
        return [float(a) for a in args]

    def _as_quantity(self, value: Any, like: Any) -> Any:
        if _is_quantity(value):
            return value
        raise UnitError(f"cannot mix a plain number with {self.units.format_unit(like.unit)}")


#: Functions of an angle: a number written as their argument says no unit.
_ANGLE_ARGUMENT = frozenset({"sin", "cos", "tan"})


def _literal(node: ast.expr) -> str | None:
    """The text of a plain number written as it is (``30``, ``-30``), else ``None``."""
    sign = ""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        sign, node = ("-" if isinstance(node.op, ast.USub) else ""), node.operand
    value = node.value if isinstance(node, ast.Constant) else None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return f"{sign}{value}"
    return None


def _is_point(value: Any) -> bool:
    """True for a quantity in a point of a scale (``degC``): its differences change unit."""
    return bool((value - value).unit != value.unit)


def _snap(to_int: Callable[[float], int], ratio: float) -> int:
    """``to_int(ratio)``, with a ratio within the comparison rule of a whole number taken
    as that number (``0.3 / 0.1`` is 2.9999999999999996, and its floor is 3)."""
    whole = round(ratio)
    return whole if close(ratio, whole) else to_int(ratio)


def _steps(to_int: Callable[[float], int], value: float, size: float, name: str) -> float:
    if not size > 0:
        raise EvaluationError(f"the step of {name}() must be positive")
    # 15 significant digits drop the noise of the product: 3 * 0.1 is 0.3, not
    # 0.30000000000000004 (a change far below the comparison rule).
    return float(f"{_snap(to_int, value / size) * size:.15g}")


def _arity(fewest: int, most: int | None) -> str:
    """``(1, 2)`` as ``"1 or 2 arguments"``, for messages."""
    if most is None:
        return f"at least {fewest} argument{'s' if fewest != 1 else ''}"
    if fewest == most:
        return f"{fewest} argument{'s' if fewest != 1 else ''}"
    return f"{fewest} to {most} arguments" if most - fewest > 1 else f"{fewest} or {most} arguments"


#: The implementation of each function of the table. Importing the module fails if a
#: function has no ``f_<name>`` method, or a method has no entry in the table.
_HANDLERS: dict[str, Callable[..., Any]] = {
    name: getattr(_Functions, "f_" + name) for name in FUNCTIONS
}
_UNLISTED = {name[2:] for name in vars(_Functions) if name.startswith("f_")} - set(FUNCTIONS)
if _UNLISTED:
    raise ImportError(f"functions missing from cosmovars._names.FUNCTIONS: {sorted(_UNLISTED)}")


def _symbol(op: ast.AST) -> str:
    return {
        ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//",
        ast.Mod: "%", ast.Pow: "**", ast.UAdd: "+", ast.USub: "-", ast.Not: "not",
    }.get(type(op), type(op).__name__)  # fmt: skip


def _kind(value: Any) -> str:
    if _is_quantity(value):
        return "a quantity"
    return {bool: "a boolean", str: "text", int: "a number", float: "a number"}.get(
        type(value), type(value).__name__
    )
