---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# When something goes wrong

In this tutorial you will break the box of [the first tutorial](first-table.md) in
every way cosmovars knows, and fix it again. You will learn where an error shows up, how
to read it, how to find every error of a store at once, and what a notice is.

```{code-cell} ipython3
:tags: [remove-cell]

# Show only the last line of a traceback (the error), not the internals of cosmovars.
%xmode Minimal
```

## The box

If you followed the first tutorial, open its store with
`store = cvars.Store.open("box.cvstore")`. Otherwise this builds the same box, in a new
folder:

```{code-cell} ipython3
import cosmovars as cvars

store = cvars.Store.open("box.cvstore")
store.create_table("box", description="Open box of folded sheet")
store.create_table("sheet", description="Galvanised steel sheet")
store.update({
    "box.width": "400[mm]",
    "box.depth": "300[mm]",
    "box.height": "250[mm]",
    "box.sheet_area": "width * depth + 2 * (width + depth) * height",
    "sheet.thickness": "1.2[mm]",
    "sheet.density": "7850[kg/m**3]",
    "box.mass": "sheet_area * sheet.thickness * sheet.density",
})
box, sheet = store.table("box"), store.table("sheet")
store.value("box.mass"), store.unit("box.mass")
```

`update()` writes several parameters at once. Without a declared unit, a value keeps the
unit its expression gives, here `kg`.

## 1. A typo

The box gets a lid, and its area has a typo: `widht`.

```{code-cell} ipython3
box.set("lid_area", "widht * depth", unit="m**2")
box.set("total_area", "sheet_area + lid_area", unit="m**2")
```

Nothing complained: a parameter in error is still saved, and **holds its error** as its
value. Asking for the value raises it as an exception:

```{code-cell} ipython3
:tags: [raises-exception]

box.value("lid_area")
```

`total_area` uses `lid_area`, so it is in error too, for that reason. A snapshot gives
the error as data, without raising:

```{code-cell} ipython3
error = store.snapshot()["box.total_area"].error
error.code, error.message
```

The code says which kind of error it is (`upstream`: something it uses is in error), and
the message says where to look.

## 2. Finding every error

In a large store, look for all the errors at once. A snapshot holds every value with its
status:

```{code-cell} ipython3
for ref, resolved in store.snapshot().items():
    if resolved.status == "error":
        print(ref, "|", resolved.error.code, "|", resolved.error.message)
```

The command line does the same with `cosmovars check`, which exits with 1 when something
is in error:

```{code-cell} ipython3
from cosmovars.cli import main

print("exit", main(["check", "box.cvstore"]))
```

Fix the cause, and everything that depended on it is computed again:

```{code-cell} ipython3
box.set("lid_area", "width * depth", unit="m**2")
store.value("box.total_area")
```

## 3. Units that do not fit

A handle, as a fraction of the width, written with the wrong unit:

```{code-cell} ipython3
box.set("handle", "width + 2[kg]", unit="mm")
store.snapshot()["box.handle"].error.message
```

Adding a length and a mass is an error of units, kept in the parameter like the typo.
Fix it:

```{code-cell} ipython3
box.set("handle", "width * 0.25", unit="mm")
store.value("box.handle")
```

## 4. What is refused at once

Some mistakes can never become right by fixing another parameter, so the write itself is
refused, and nothing is saved. A formula that is not valid:

```{code-cell} ipython3
:tags: [raises-exception]

box.set("rim", "2 * (height", unit="mm")
```

And a **cycle**: a parameter that depends on itself, here through `volume`:

```{code-cell} ipython3
:tags: [raises-exception]

box.set("volume", "width * depth * height", unit="L")
box.set("width", "volume / (depth * height)", unit="mm")
```

The store still has the last good width:

```{code-cell} ipython3
box.value("width")
```

## 5. A notice is not an error

A parameter can declare limits. The sheet must be at least 0.8 mm thick; try a thinner
one:

```{code-cell} ipython3
sheet.set("thickness", "0.6[mm]", unit="mm", min="0.8[mm]")

resolved = store.snapshot()["sheet.thickness"]
resolved.status, resolved.value, [notice.message for notice in resolved.notices]
```

The value is computed and used (its status is `ok`), with a **notice** attached: a
finding to look at, not something broken. `cosmovars check` lists notices too, but they
do not make it fail:

```{code-cell} ipython3
print("exit", main(["check", "box.cvstore"]))
```

## What you have done

You have seen that:

- a parameter in error keeps its error as its value, and passes it on to what uses it;
- `value()` raises the error, a snapshot gives it as data, and `cosmovars check` finds
  all of them;
- a syntax error or a cycle is refused when written;
- a notice flags a value without stopping it.

Next:

- [Tolerances, uncertainty and bounds](tolerances.md), the next tutorial, gives values
  limits and tolerances, and shows the notices they raise.
- [Expressions](../expressions.md#errors) lists every kind of error.
- [Concepts](../concepts.md) explains how sessions let you try changes before anybody
  else sees them.
