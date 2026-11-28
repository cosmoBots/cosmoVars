---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# Command line only

In this tutorial you will build the box of [the first tutorial](first-table.md) without
writing any Python: a text file, a terminal and the `cosmovars` command. You will create
a store from a CSV file, read and change it, find its errors, look at its history, and
hand it over as a spreadsheet. It takes about fifteen minutes.

```{code-cell} ipython3
:tags: [remove-cell]

# This page runs each command through cosmovars.cli.main() and prints what a terminal
# would show: the command after "$", then its output.
import contextlib
import shlex
import sys
from pathlib import Path

from cosmovars.cli import main


def sh(command):
    print("$", command)
    with contextlib.redirect_stderr(sys.stdout):
        code = main(shlex.split(command)[1:])
    if code:
        print(f"[exit code {code}]")


def write_file(name, text):
    Path(name).write_text(text, encoding="utf-8")
    print(text, end="")
```

Install cosmovars, which brings the `cosmovars` command (see
[Installation](../index.md#installation)), and check that it answers:

```bash
pip install "cosmovars @ git+https://github.com/cosmoBots/cosmoVars"
cosmovars --version
```

## 1. The box as a file

A store can start from a CSV file, written in any text editor: one row per parameter,
with its table, its name, its expression and the unit to show it in. Save this as
`box.csv`:

```{code-cell} ipython3
:tags: [remove-input]

write_file("box.csv", """\
table,name,expression,unit
box,width,400[mm],mm
box,depth,300[mm],mm
box,height,250[mm],mm
box,sheet_area,width * depth + 2 * (width + depth) * height,m**2
box,mass,sheet_area * sheet.thickness * sheet.density,kg
sheet,thickness,1.2[mm],mm
sheet,density,7850[kg/m**3],kg/m**3
""")
```

The expressions are the same as in Python: units in brackets, and names of the same
table without the table (`width`), or with it when they are in another one
(`sheet.thickness`).

## 2. Creating the store

`cosmovars import` reads the file into a store. The store `box.sqlite3` does not exist
yet, so it is created; a SQLite file keeps the history of the store, which section 5
uses:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars import box.sqlite3 box.csv -m 'first box'")
```

The first line says that the store is new: a typo in its name would show here. Every
command that writes then prints the new **revision**, `r1`, and every value that
changed with it, here all of them.

## 3. Reading

`cosmovars eval` prints the values, all of them or the one you name:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars eval box.sqlite3")
sh("cosmovars eval box.sqlite3 box.mass")
```

`cosmovars find` looks for words in the names and the descriptions:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars find box.sqlite3 area")
```

## 4. Changing

`cosmovars set` writes one parameter:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars set box.sqlite3 box.height '300[mm]' -m 'taller box'")
```

The height changed, and with it the area and the mass. Put expressions **in quotes**:
brackets and `*` mean something to the shell, and an expression often has spaces. The
quotes in this page work in the shells of Linux and macOS and in PowerShell.

`set` also adds a parameter to a table that exists. A lid, with a typo:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars set box.sqlite3 box.lid 'widht * depth' --unit 'm**2'")
```

The lid is written, holding its error, and the command ends with **exit code** 1. The
exit code is how a script knows what happened; this page shows it in brackets when it
is not 0:

| Code | Meaning |
|---|---|
| 0 | everything resolves |
| 1 | some parameter is in error |
| 2 | the command cannot run, and nothing was written |
| 3 | an import or a revert found conflicts, and nothing was written |

`cosmovars check` lists every error of a store, and exits with 1 while there is any:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars check box.sqlite3")
```

Fix the lid, and check again:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars set box.sqlite3 box.lid 'width * depth' --unit 'm**2' -m 'lid'")
sh("cosmovars check box.sqlite3")
```

A script, or a build that must stop when the design is broken, needs only that:
`cosmovars check box.sqlite3 || exit 1`.

## 5. History

`cosmovars log` lists the revisions, newest first, with their time, their message and
what they did:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars log box.sqlite3 --limit 3")
```

Revisions are written `r1`, `r2`… `cosmovars diff` compares two of them, definitions
first, then values:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars diff box.sqlite3 r1 r4")
```

Before a design review, freeze the values with a **tag**; after it, read them back with
`--at`, while the store moves on:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars tag create box.sqlite3 review-1 -m 'values shown at the review'")
sh("cosmovars set box.sqlite3 box.width '450[mm]'")
sh("cosmovars eval box.sqlite3 box.mass --at review-1")
```

## 6. Handing it over

`cosmovars export` writes the store to a file, in the format its name ends with. A
spreadsheet for someone who works in LibreOffice:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars export box.sqlite3 box.ods")
```

They can edit it and give it back, and `cosmovars import box.sqlite3 box.ods` brings
their changes in, as [the spreadsheet tutorial](spreadsheets.md) shows. To pass the
values on to another program instead, export them as a CSV:

```{code-cell} ipython3
:tags: [remove-input]

sh("cosmovars export box.sqlite3 box-values.csv --mode values")
print(Path("box-values.csv").read_text(encoding="utf-8"), end="")
```

A file keeps every digit of a value, so the program that reads it gets exactly what
cosmovars computed, `5.510699999999999` for the mass; the terminal shows 15 significant
digits, `5.5107`, and hides the last digits of binary arithmetic.

## What you have done

You have built and maintained a store with the command line alone, and seen that:

- `import` creates a store from a CSV file, and `set` changes it one parameter at a
  time; both print the revision and every value that changed;
- `eval`, `find` and `check` read it, and the exit code says whether something is in
  error;
- `log`, `diff`, `tag` and `eval --at` work on its history;
- `export` hands it over as a spreadsheet or as values.

Next:

- [Command line](../cli.md) lists every command with its options, including `revert`.
- [Files, exchange and the command line](../examples/05-files-and-exchange.ipynb) shows
  the other formats, and what each column of a file means.
