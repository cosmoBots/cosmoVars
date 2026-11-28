---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# From a spreadsheet and back

In this tutorial you will hand the box of [the first tutorial](first-table.md) to
someone who works in a spreadsheet, and bring their changes back. You will export the
store to an ODS file, edit it, import it again, and see what happens when the store
changed in the meantime. You will need LibreOffice Calc (or any program that saves ODS);
it takes about fifteen minutes.

```{code-cell} ipython3
:tags: [remove-cell]

# This page plays the person with the spreadsheet: edit_sheet() changes a cell of an
# exported file, as LibreOffice would, and show_sheet() prints a sheet. Both use
# internals of cosmovars; in your own work, you use the spreadsheet program instead.
%xmode Minimal
from pathlib import Path

from cosmovars.io.ods_io import read_workbook, write_workbook
from cosmovars.io.sheets import Workbook


def edit_sheet(path, ref, expression):
    table, name = ref.rsplit(".", 1)
    book = read_workbook(Path(path))
    header, *rows = book.sheets[table]
    col = header.index("expression")
    rows = [[*r[:col], expression, *r[col + 1 :]] if r[0] == name else r for r in rows]
    write_workbook(Workbook({**book.sheets, table: [header, *rows]}, book.hidden), Path(path))


def show_sheet(path, sheet, columns):
    header, *rows = read_workbook(Path(path)).sheets[sheet]
    picked = [[("" if row[header.index(c)] is None else str(row[header.index(c)]))
               for c in columns] for row in [header, *rows]]
    widths = [max(len(row[i]) for row in picked) for i in range(len(columns))]
    for row in picked:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
```

## 1. The box

If you followed the first tutorial, open its store with
`store = cvars.Store.open("box.cvstore")`. Otherwise this builds the same box:

```{code-cell} ipython3
import cosmovars as cvars
import cosmovars.io  # export and import of files: cvars.io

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
store
```

A store left as the last line of a cell shows as a table of its parameters, one group
per table.

## 2. Exporting

`cvars.io.export()` picks the format from the end of the file name:

```{code-cell} ipython3
cvars.io.export(store, "box.ods")
```

Open `box.ods`. Each table is a sheet, with a row per parameter: its expression, its
unit, its other fields (tolerance, bounds, description…) and, on the right, the value
cosmovars computed. Some of the columns of the `box` sheet:

```{code-cell} ipython3
:tags: [remove-input]

show_sheet("box.ods", "box", ["name", "expression", "unit", "value", "value_unit"])
```

The cells hold text and numbers, **never spreadsheet formulas**: the values are computed
by cosmovars, so the sheet cannot disagree with the store about how. The `value` column
is there to read; changing it does nothing.

Two more sheets make the way back safe: `cosmovars` says which store and which moment
the file comes from, and `cosmovars_base`, hidden, keeps every row as it was exported.

## 3. Editing and importing

In the `box` sheet, change the `expression` of `height` from `250[mm]` to `300[mm]`,
and save the file, keeping the ODS format.

```{code-cell} ipython3
:tags: [remove-cell]

edit_sheet("box.ods", "box.height", "300[mm]")
```

`cvars.io.import_()` brings it back (the name ends in `_` because `import` is a word of
Python):

```{code-cell} ipython3
cvars.io.import_(store, "box.ods", message="taller box, from the sheet")
store.table("box")
```

The height changed, and with it the area and the mass. The whole import is **one
change** of the store, with its message. A sheet with an error in it (an expression
that is not valid, a unit that does not exist) is refused as a whole: nothing is
imported, and the error names the sheet and the row.

## 4. When the store changed meanwhile

Export again and give the file to the person with the spreadsheet:

```{code-cell} ipython3
cvars.io.export(store, "box.ods")
```

While they work, someone else switches to a thicker sheet, in the store:

```{code-cell} ipython3
store.set("sheet.thickness", "1.5[mm]")
```

In the spreadsheet, the box gets wider: change the `expression` of `width` to
`450[mm]`, and save.

```{code-cell} ipython3
:tags: [remove-cell]

edit_sheet("box.ods", "box.width", "450[mm]")
```

The sheet still says 1.2 mm for the thickness, as when it was exported. Importing it
does not undo the thicker sheet:

```{code-cell} ipython3
cvars.io.import_(store, "box.ods", message="wider box, from the sheet")
store
```

Both changes are there. The import compares each row three ways: as it was exported
(the hidden sheet), as the store has it now, and as the sheet has it. Only the rows
**changed in the sheet** are applied; the thickness was not, so the store keeps its own.

## 5. A conflict

Now both sides change the same parameter. Export, then change the depth in the store:

```{code-cell} ipython3
cvars.io.export(store, "box.ods")
store.set("box.depth", "320[mm]")
```

In the spreadsheet, change the `expression` of `depth` to `350[mm]`, and save.

```{code-cell} ipython3
:tags: [remove-cell]

edit_sheet("box.ods", "box.depth", "350[mm]")
```

cosmovars cannot know which depth is right, so the import stops and writes nothing:

```{code-cell} ipython3
:tags: [raises-exception]

cvars.io.import_(store, "box.ods", message="deeper box")
```

Someone has to decide. `on_conflict="ours"` takes the sheet's version (the sheet is the
one being imported), `"theirs"` keeps the store's. Here the sheet wins:

```{code-cell} ipython3
cvars.io.import_(store, "box.ods", message="deeper box", on_conflict="ours")
store.value("box.depth")
```

## 6. From the command line

`cosmovars import` does the same without Python, which suits a script or a colleague
without it. Export once more, and change the depth on both sides again:

```{code-cell} ipython3
from cosmovars.cli import main

cvars.io.export(store, "box.ods")
store.set("box.depth", "340[mm]")
```

```{code-cell} ipython3
:tags: [remove-cell]

edit_sheet("box.ods", "box.depth", "360[mm]")
```

In a terminal:

```bash
cosmovars import box.cvstore box.ods
```

Here it runs from Python, which prints the same. With a conflict it names the
parameters, writes nothing and exits with 3:

```{code-cell} ipython3
print("exit", main(["import", "box.cvstore", "box.ods"]))
```

`--on-conflict theirs` keeps the store's depth and imports the rest:

```{code-cell} ipython3
print("exit", main(["import", "box.cvstore", "box.ods", "--on-conflict", "theirs"]))
cvars.Store.open("box.cvstore").value("box.depth")
```

The command wrote to the files of the store, so the `store` of this program is now
behind them; open it again before writing through it.

## What you have done

You have exported a store to a spreadsheet and imported the edited file back, and seen
that:

- a sheet holds expressions and computed values, never formulas;
- an import is one change, and applies only the rows changed in the sheet, so changes
  made in the store meanwhile are kept;
- a parameter changed on both sides is a conflict, decided with `on_conflict` (or
  `--on-conflict`), and nothing is written until it is.

Next:

- [Collaborating with sessions](sessions.md), the next tutorial, works on the store
  with a colleague at the same time.
- [Files, exchange and the command line](../examples/05-files-and-exchange.ipynb) shows
  the other formats: CSV, JSON, and XLSX for Excel.
- [Concepts](../concepts.md#writing) explains the sessions an import uses inside.
