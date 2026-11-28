---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# Tolerances, uncertainty and bounds

In this tutorial you will check that a steel pin always fits in its hole. You will give
a value limits it must stay within, give the parts their manufacturing tolerances,
attach the uncertainty of a measurement, and see how cosmovars flags what does not add
up. It takes about fifteen minutes.

## 1. Bounds

The pin goes into a bored hole, and the gap between them, the **clearance**, must stay
between 0.01 and 0.08 mm. Those limits are requirements of their own, so they get a
table:

```{code-cell} ipython3
import cosmovars as cvars

store = cvars.Store()
requirements = store.create_table("requirements", description="What the joint must do")
requirements.set("min_clearance", "0.01[mm]", unit="mm")
requirements.set("max_clearance", "0.08[mm]", unit="mm")
```

Now the joint. `min` and `max` are the **bounds** of the clearance; like the value, they
are expressions, here references to the requirements:

```{code-cell} ipython3
joint = store.create_table("joint", description="Steel pin in a bored hole")
joint.set("hole", "20[mm]", unit="mm")
joint.set("pin", "19.995[mm]", unit="mm")
joint.set(
    "clearance",
    "hole - pin",
    unit="mm",
    min="requirements.min_clearance",
    max="requirements.max_clearance",
)
joint
```

A table left as the last line of a cell shows as a table of its parameters. The
clearance, 0.005 mm, is below its minimum, and it carries a **notice** that says so. A
notice does not stop anything: the value is computed and used, its status is `ok`.

A thinner pin gives a clearance within the bounds, and the notice goes away:

```{code-cell} ipython3
joint.set("pin", "19.97[mm]", unit="mm")
joint
```

## 2. Tolerances

No hole is bored at exactly 20 mm, and no pin is turned at exactly 19.97 mm. A
**tolerance** says how far each one may be from its nominal value, as the deviations
above and below it. The hole may be up to 0.02 mm larger but never smaller; the pin may
be 0.01 mm off either way, which is written as a single value:

```{code-cell} ipython3
joint.set("hole", "20[mm]", unit="mm", tolerance=("0.02[mm]", "0[mm]"))
joint.set("pin", "19.97[mm]", unit="mm", tolerance="0.01[mm]")
joint
```

The clearance has no tolerance of its own: cosmovars computes only nominal values, and
**does not add up tolerances** for you. How the parts combine (the worst case, a
statistical sum) is a choice of the engineer, so a result declares its tolerance like
any other parameter.

## 3. A tolerance on a result

Try a tolerance of ±0.01 mm for the clearance:

```{code-cell} ipython3
joint.set(
    "clearance",
    "hole - pin",
    unit="mm",
    tolerance="0.01[mm]",
    min="requirements.min_clearance",
    max="requirements.max_clearance",
)
joint
```

The notice says that the hole and the pin, in the worst case, give a range twice as
wide: the clearance cannot be held that tightly with these parts. cosmovars estimates
that from the tolerances that the inputs of the formula declare, one level deep; it is
a check, not a budget.

The worst case is the largest hole with the thinnest pin (+0.02 + 0.01 = +0.03 mm), and
the smallest hole with the thickest pin (0 − 0.01 = −0.01 mm). Declared as such:

```{code-cell} ipython3
joint.set(
    "clearance",
    "hole - pin",
    unit="mm",
    tolerance=("0.03[mm]", "-0.01[mm]"),
    min="requirements.min_clearance",
    max="requirements.max_clearance",
)
joint
```

A snapshot holds the fields as they resolve, in the unit of the parameter. From them,
the range of the clearance:

```{code-cell} ipython3
clearance = store.snapshot()["joint.clearance"]
upper, lower = clearance.tolerance
round(clearance.value + lower, 4), round(clearance.value + upper, 4)
```

From 0.02 to 0.06 mm: inside the bounds, so the pin always fits.

## 4. Tolerances against bounds

A cheaper drill bores holes up to 0.05 mm larger. The clearance follows, with its new
worst case:

```{code-cell} ipython3
joint.set("hole", "20[mm]", unit="mm", tolerance=("0.05[mm]", "0[mm]"))
joint.set(
    "clearance",
    "hole - pin",
    unit="mm",
    tolerance=("0.06[mm]", "-0.01[mm]"),
    min="requirements.min_clearance",
    max="requirements.max_clearance",
)
joint
```

The nominal clearance is still within its bounds, but the tolerance takes it past the
maximum, and a notice says by how much. Bounds are checked against the nominal value
and against the whole range of its tolerance.

A tolerance can also be relative: its expression may use the parameter's own value. The
length of the pin, within half a percent:

```{code-cell} ipython3
joint.set("length", "60[mm]", unit="mm", tolerance="0.5[percent] * length")
store.snapshot()["joint.length"].tolerance
```

## 5. Uncertainty

A tolerance is what a part is allowed to be; an **uncertainty** is how well you know a
value, such as a measurement. cosmovars keeps it as one standard deviation (1σ). One pin
and one hole, measured:

```{code-cell} ipython3
measured = store.create_table("measured", description="One pin and one hole, measured")
measured.set("hole", "20.031[mm]", unit="mm", uncertainty="0.003[mm]")
measured.set("pin", "19.968[mm]", unit="mm", uncertainty="0.002[mm]")
measured.set(
    "clearance", "hole - pin", unit="mm", uncertainty="0.002[mm]", min="requirements.min_clearance"
)
measured
```

As with tolerances, the uncertainty of a result is declared, and checked against what
its inputs give: here the root of the sum of squares of the two, about 0.0036 mm. Claiming
less than that is claiming a precision the measurements do not have. Declare it so:

```{code-cell} ipython3
measured.set(
    "clearance", "hole - pin", unit="mm", uncertainty="0.004[mm]", min="requirements.min_clearance"
)
measured
```

## 6. Fields that contradict each other

A slip of the keyboard swaps the deviations of the pin, the upper one below the lower one:

```{code-cell} ipython3
joint.set("pin", "19.97[mm]", unit="mm", tolerance=("-0.01[mm]", "0.01[mm]"))
pin = store.snapshot()["joint.pin"]
pin.status, [notice.message for notice in pin.notices]
```

It is a notice too, not an error: a field can come from another table and turn wrong
because of a change far away, like a value out of its bounds. Bounds with the minimum
above the maximum and a negative uncertainty are flagged the same way. Put it right:

```{code-cell} ipython3
joint.set("pin", "19.97[mm]", unit="mm", tolerance="0.01[mm]")
joint
```

## What you have done

You have seen that:

- `min` and `max` are bounds, checked against the value and against the range of its
  tolerance; crossing them gives a notice, never an error;
- a tolerance is a pair of signed deviations, or one value when it is symmetric, and an
  uncertainty is one standard deviation; all of them are expressions, which may use the
  parameter's own value or other tables;
- cosmovars does not combine tolerances or uncertainties: a result declares its own, and
  a notice says when it is tighter than what its inputs give.

Next:

- [From a spreadsheet and back](spreadsheets.md), the next tutorial, takes a store to a
  spreadsheet and back.
- [Concepts](../concepts.md) puts notices next to errors and the other pieces of a store.
- The [mechanics example](../examples/02-mechanics-and-structures.ipynb) adds up the
  tolerances of an assembly, and the [optics example](../examples/04-optical-systems.ipynb)
  follows a tolerance and an uncertainty through a camera design.
