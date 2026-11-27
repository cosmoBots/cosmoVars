# Expressions

The definition of every parameter is an expression: `1200[mm]`, `length + 2 * margin`,
`mass * const.g0`. A value written by hand is simply an expression without references,
so there is a single syntax for literals and formulas, the same in Python, in the
`cosmovars` command and in exported files.

The language is a small subset of Python: what is not listed on this page is not
allowed. Expressions are never run by Python itself; cosmovars reads and evaluates
them, so they are safe to accept from other people.

The examples on this page run as they are shown. They share one store:

```pycon
>>> import cosmovars as cvars
>>> store = cvars.Store()
>>> beam = store.create_table("beam")
>>> beam.set("length", "1200[mm]", unit="mm")
>>> beam.set("margin", "15[mm]", unit="mm")
>>> beam.set("total", "length + 2 * margin", unit="mm")
>>> store.value("beam.total")
1230.0
```

## Literals

| Kind | Examples |
|---|---|
| Number | `3`, `0.25`, `1.5e-3` |
| Quantity: a number and a unit in brackets | `5[mm]`, `9.81[m/s**2]`, `1500[rpm]` |
| Text, in single or double quotes | `"S235"`, `'aluminium'` |
| Boolean | `True`, `False` |

A unit is always written in brackets right after its number. `5mm`, `5 mm` and `5*mm`
are not quantities; the first two are syntax errors:

```pycon
>>> beam.set("width", "5 mm")
Traceback (most recent call last):
    ...
cosmovars.errors.ExpressionSyntaxError: invalid syntax (line 1, column 3)
```

What can go in the brackets, and how units combine, is on the page
[Units and constants](units.md).

### Numbers without a unit

When the whole expression is a number and the parameter declares a unit, the number
takes that unit, and the saved expression says so:

```pycon
>>> beam.set("width", "120", unit="mm")
>>> store.parameter("beam.width").expression
'120[mm]'
```

A store can also have *default units*, one per dimension. Then a bare number next to a
quantity in a sum or a comparison, or the argument of `sin`, `cos` and `tan`, takes the
default unit of its dimension when the expression is saved (see
{meth}`Store.set_default_units() <cosmovars.Store.set_default_units>`):

```pycon
>>> drawing = cvars.Store(default_units=["mm", "deg"])
>>> part = drawing.create_table("part")
>>> part.set("hole", "8[mm]", unit="mm")
>>> part.set("clearance_hole", "hole + 0.5")
>>> drawing.parameter("part.clearance_hole").expression
'hole + 0.5[mm]'
```

## References

A name in an expression is another parameter. Where to look for it depends on how many
parts the name has:

| Reference | Means |
|---|---|
| `length` | the parameter `length` of the same table |
| `material.density` | the table `material` of the **same namespace** |
| `root.material.density` | the table `material` of the root of the store |
| `root.aero.wing.mass` | the table `wing` of the namespace `aero`, from the root |
| `const.g0` | a built-in constant, from anywhere ([the list](units.md)) |

Tables can be grouped in namespaces (`aero.wing` is the table `wing` of the namespace
`aero`). A name with a table, `material.density`, never looks outside the namespace of
the table that uses it: a table in another namespace is reached from the root, with
`root.`.

```pycon
>>> store.create_table("material").set("density", "7850[kg/m**3]")
>>> spar = store.create_table("aero.spar")
>>> spar.set("section", "20[cm**2]", unit="cm**2")
>>> spar.set("density", "root.material.density")
>>> spar.set("linear_mass", "section * density", unit="kg/m")
>>> store.value("aero.spar.linear_mass")
15.7
```

Outside expressions (in {class}`~cosmovars.Store`, the command line and files) a
reference is always written in full and without `root.`: `aero.spar.density`.

In a mounted store, `root` is the root of the mounted store: its expressions read as
they do in their own store.

## Operators

| Operators | With |
|---|---|
| `+` `-` | numbers, quantities of the same dimension; `+` also joins two texts |
| `*` `/` | numbers and quantities; units multiply and divide |
| `**` | a number or quantity raised to a number |
| `//` `%` | numbers, and quantities of the same dimension (see below) |
| `-x` `+x` | numbers and quantities |
| `==` `!=` `<` `<=` `>` `>=` | numbers, quantities of the same dimension, texts |
| `and` `or` `not` | booleans |

Parentheses group as usual, and the precedence is that of Python (`**` binds tighter
than `-x`, so `-2**2` is `-4`).

### Units in operations

A sum or a difference is expressed in the unit of its left operand; adding two different
dimensions is an error:

```pycon
>>> beam.set("overhang", "1[m] + 30[cm]")
>>> store.value("beam.overhang"), store.unit("beam.overhang")
(1.3, 'm')
>>> beam.set("wrong", "1[m] + 1[s]")
>>> store.snapshot()["beam.wrong"].error.message
'cannot add m and s'
```

When the parameter declares a unit, the result is converted to it, and a result of
another dimension is an error:

```pycon
>>> beam.set("overhang", "1[m] + 30[cm]", unit="mm")
>>> store.value("beam.overhang")
1300.0
```

`//` gives how many times the right operand fits in the left one, as a plain number,
and `%` what is left over, in the unit of the left operand. A quotient within rounding of
a whole number counts as that number, so `0.3 // 0.1` is `3`, not `2` as in Python:

```pycon
>>> beam.set("bolts", "length // 300[mm]")
>>> store.value("beam.bolts")
4.0
>>> beam.set("remainder", "1[m] % 300[mm]", unit="mm")
>>> store.value("beam.remainder")
100.0
```

### Comparisons and logic

Comparisons and `and`, `or` and `not` give booleans, for parameters declared with
`type=ParamType.BOOL`:

```pycon
>>> Bool = cvars.ParamType.BOOL
>>> beam.set("fits", "total < 1.5[m]", type=Bool)
>>> beam.set("standard", "1[m] <= length <= 2[m] and not margin > 20[mm]", type=Bool)
>>> store.value("beam.fits"), store.value("beam.standard")
(True, True)
```

- Two numbers or quantities are equal when they differ by less than one part in 10¹²,
  so rounding does not change a comparison: `0.1 + 0.2 == 0.3` is `True`. Two integers
  compare exactly.
- Comparisons chain as in Python: `a < b < c` is `a < b and b < c`.
- `and` and `or` always evaluate both sides: if either is in error, so is the result.
  `True or missing` is an error when `missing` does not exist, not `True`.

### Text

Texts join with `+` and compare with `==`, `!=`, `<`… (alphabetically), for parameters
declared with `type=ParamType.STR`:

```pycon
>>> Text = cvars.ParamType.STR
>>> beam.set("grade", '"S235"', type=Text)
>>> beam.set("designation", '"IPE 200 " + grade', type=Text)
>>> store.value("beam.designation")
'IPE 200 S235'
```

## Functions

Only these functions exist. Their arguments are given by position (no `name=value`).

| Function | Arguments and units |
|---|---|
| `sin(x)` `cos(x)` `tan(x)` | an angle (`30[deg]`, `0.5[rad]`) or a computed plain number, taken as radians; a number written directly (`sin(30)`) is an error |
| `asin(x)` `acos(x)` `atan(x)` | a plain number; the result is an angle |
| `atan2(y, x)` | two values of the same dimension; the result is an angle |
| `sqrt(x)` | a number or a quantity; the unit takes its square root (`sqrt(4[m**2])` is `2 m`) |
| `exp(x)` `log(x)` `log10(x)` | a plain number; `log` is the natural logarithm |
| `hypot(x, y, …)` | one or more values of the same dimension, in the unit of the first |
| `abs(x)` | a number or a quantity, in its unit |
| `min(x, y, …)` `max(x, y, …)` | one or more values of the same dimension, in the unit of the chosen one |
| `round(x)` `floor(x)` `ceil(x)` | a plain number, to a whole number; `round` breaks ties to even, as Python (`round(2.5)` is `2`) |
| `round(x, n)` `floor(x, n)` `ceil(x, n)` | a plain number to `n` decimals; a quantity to a step with a unit (`floor(x, 5[mm])`) |

```pycon
>>> beam.set("slope", "atan2(30[mm], length)", unit="deg")
>>> round(store.value("beam.slope"), 3)
1.432
>>> beam.set("stock_length", "ceil(total, 100[mm])", unit="mm")
>>> store.value("beam.stock_length")
1300.0
>>> beam.set("tilt", "sin(30)")
>>> store.snapshot()["beam.tilt"].error.message
'sin(30): write the unit of the angle, 30[deg] or 30[rad]'
```

`abs`, `hypot`, `round`, `floor` and `ceil` refuse a point of a scale such as `degC`
or `dBm`: the result would depend on where the scale starts.

## Constants

`pi`, `e` and `tau` (2π) are the mathematical constants. Physical constants are the
parameters of the built-in table `const` (`const.g0`, `const.c`, `const.k_B`…), listed
on the page [Units and constants](units.md):

```pycon
>>> beam.set("load", "120[kg] * const.g0", unit="kN")
>>> round(store.value("beam.load"), 4)
1.1768
```

## The type and unit of a parameter

Each parameter has a type ({class}`~cosmovars.ParamType`): `float` by default, or `int`,
`bool` or `str`. The result of the expression must be of that type: a boolean or a text
in a `float` parameter is an error, and so is `7 / 2` in an `int` one.

The unit of a parameter is the one it declares, or, if it declares none, the unit the
expression gives: `1[m] + 30[cm]` is in `m`.

## Errors

A parameter whose expression cannot be evaluated is not rejected: it holds an error, as
a value ({class}`~cosmovars.ErrorInfo`), and every parameter that uses it is in error
too. {meth}`Store.value() <cosmovars.Store.value>` raises that error as an exception;
a snapshot gives it as data:

```pycon
>>> beam.set("deflection", "load * length**3 / stiffness", unit="mm")
>>> error = store.snapshot()["beam.deflection"].error
>>> print(error.code, "|", error.message)
unresolved_reference | unresolved reference: beam.stiffness
```

| Code | When |
|---|---|
| `syntax` | the text is not a valid expression (`5 mm`) |
| `not_allowed` | it uses something the language does not have (an unknown function, `a if c else b`) |
| `too_complex` | it is longer or deeper than the limits below, or an exponent is too large |
| `unresolved_reference` | it names a parameter that does not exist |
| `cycle` | it depends on itself, directly or through other parameters |
| `upstream` | a parameter it uses is in error |
| `unit` | the units do not fit (adding metres and seconds, `sin(30)`) |
| `evaluation` | anything else: a division by zero, `sqrt(-1)`, a wrong type |

Writing an expression with a syntax error, or one that is not allowed, raises the
exception at once ({class}`~cosmovars.ExpressionSyntaxError`,
{class}`~cosmovars.ExpressionNotAllowedError`), as does a write that creates a cycle;
the other errors stay in the parameter as its value. The exceptions are listed in
[Errors and warnings](api/errors.rst).

The fields `tolerance`, `uncertainty`, `min` and `max` of a parameter are expressions
too, and follow the same rules.

## What the language does not have

- Conditionals (`a if c else b`), loops, lists, indexing and slicing.
- Functions of your own, or other than those above; arguments by name.
- Attributes: `length.real` is a reference to the table `length`, not an attribute.
- Formatting or slicing text.

## Reserved names

No parameter, table or namespace can be named like something the language already
means: the Python keywords (`if`, `and`, `lambda`…), `True`, `False` and `None`, the
constants `pi`, `e` and `tau`, the functions above, `const` and `root`. Some names of
functions that may come later, and of functions that were removed, are reserved too.

```pycon
>>> beam.set("min", "1")
Traceback (most recent call last):
    ...
cosmovars.errors.ModelError: parameter name 'min' is reserved by the expression language
```

## Limits

An expression has at most 2000 characters, 500 elements and a nesting depth of 50. An
exponent is at most 64, an integer at most 1024 bits and a text at most 256 characters.
Going over any of them is a `too_complex` error.
