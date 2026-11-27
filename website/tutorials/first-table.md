---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# Your first parameter table

In this tutorial you will model a small object, an open box folded from steel sheet,
and let cosmovars compute its sheet area, volume, mass and cost. You will need Python 3.12
or later with cosmovars installed (see [Installation](../index.md#installation)); it takes
about fifteen minutes.

```{code-cell} ipython3
:tags: [remove-cell]

# Show only the last line of a traceback (the error), not the internals of cosmovars.
%xmode Minimal
```

## 1. A store and a table

Everything in cosmovars lives in a **store**. This one is saved in a folder,
`box.cvstore`, created the first time you open it; every change is written at once.

```{code-cell} ipython3
import cosmovars as cvars

store = cvars.Store.open("box.cvstore")
box = store.create_table("box", description="Open box of folded sheet")
```

A store holds **tables** of parameters. `create_table()` returns the table, ready to
add parameters to it. Start with the three dimensions of the box. Each parameter has a
name, a value with its unit in brackets and the unit to show it in:

```{code-cell} ipython3
box.set("width", "400[mm]", unit="mm")
box.set("depth", "300[mm]", unit="mm")
box.set("height", "200[mm]", unit="mm")

box.value("width"), box.unit("width")
```

## 2. Formulas

A parameter can also be a formula of other parameters. The box has a bottom and four
sides; the sheet it takes is in square metres, and what it holds in litres:

```{code-cell} ipython3
box.set("sheet_area", "width * depth + 2 * (width + depth) * height", unit="m**2")
box.set("volume", "width * depth * height", unit="L")

box.value("sheet_area"), box.value("volume")
```

The dimensions are in millimetres and the results in `m**2` and `L`: cosmovars converts
the units, and a formula whose units do not fit (adding a length to an area, for
instance) is an error, as the [next tutorial](errors.md) shows.

## 3. Changing a value

Make the box taller. Only the parameters that depend on the height are computed again;
a **snapshot**, the set of all the values at a moment, tells which ones:

```{code-cell} ipython3
box.set("height", "250[mm]", unit="mm")

snapshot = store.snapshot()
sorted(str(ref) for ref in snapshot.touched)
```

```{code-cell} ipython3
box.value("volume")
```

## 4. A second table

The sheet is a choice of its own, so it gets its own table. The price has no currency
(currencies are not units): it is a number per kilogram.

```{code-cell} ipython3
sheet = store.create_table("sheet", description="Galvanised steel sheet")
sheet.set("thickness", "1.5[mm]", unit="mm")
sheet.set("density", "7850[kg/m**3]", unit="kg/m**3")
sheet.set("price", "1.2[1/kg]", unit="1/kg")
```

A formula reaches a parameter of another table by its table name, `sheet.density`. Now
the mass and the cost of the box:

```{code-cell} ipython3
box.set("mass", "sheet_area * sheet.thickness * sheet.density", unit="kg")
box.set("cost", "mass * sheet.price")

box.value("mass"), box.value("cost")
```

## 5. Reading the results

The store names every parameter in full, `table.parameter`. A loop over the table
shows all of it:

```{code-cell} ipython3
for name in box.names():
    print(f"{name:12} {box.value(name):10.4g} {box.unit(name)}")
```

A thinner sheet changes the mass and the cost, and nothing else:

```{code-cell} ipython3
sheet.set("thickness", "1.2[mm]", unit="mm")
store.value("box.mass"), store.value("box.cost")
```

## 6. Opening it again

The store was saved as you went: a folder with one JSON file per table, readable and
ready for git. Open it again, from this program or another one:

```{code-cell} ipython3
again = cvars.Store.open("box.cvstore")
again.tables(), again.value("box.cost")
```

The `cosmovars` command reads the same folder from a terminal:

```bash
cosmovars eval box.cvstore box.mass
cosmovars check box.cvstore
```

Here it runs from Python, which prints the same. The exit code is 0 when every value
resolves, so scripts and CI can use it:

```{code-cell} ipython3
from cosmovars.cli import main

print("exit", main(["eval", "box.cvstore", "box.mass"]))
print("exit", main(["check", "box.cvstore"]))
```

## What you have done

You have created a store with two tables, written values with units and formulas that
use them across tables, changed a value and seen what it changed, and saved it all to
a folder that both Python and the command line read.

Next:

- [When something goes wrong](errors.md), the next tutorial, works on this same box.
- [Concepts](../concepts.md) explains stores, values, sessions and history.
- [Expressions](../expressions.md) lists everything a formula can use.
