---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# Versioning a design

In this tutorial you will follow the box of [the first tutorial](first-table.md) through
several changes, and use its history: list what changed, read the box as it was, compare
two moments, undo a change, and freeze the values shown at a design review. It takes
about fifteen minutes.

```{code-cell} ipython3
:tags: [remove-cell]

# Show only the last line of a traceback (the error), not the internals of cosmovars.
%xmode Minimal
```

## 1. A store that keeps its history

The `box.cvstore` of the other tutorials is a folder of JSON files, meant for git: it
keeps only the current state, and git keeps the history of its files. A store in a
SQLite file keeps the history itself, so this tutorial builds the box in `box.sqlite3`:

```{code-cell} ipython3
import cosmovars as cvars

store = cvars.Store.open("box.sqlite3")
with store.transaction("first box"):
    box = store.create_table("box", description="Open box of folded sheet")
    sheet = store.create_table("sheet", description="Galvanised steel sheet")
    box.set("width", "400[mm]")
    box.set("depth", "300[mm]")
    box.set("height", "250[mm]")
    box.set("sheet_area", "width * depth + 2 * (width + depth) * height")
    sheet.set("thickness", "1.2[mm]")
    sheet.set("density", "7850[kg/m**3]")
    box.set("mass", "sheet_area * sheet.thickness * sheet.density")
store.head
```

Every write to a store publishes a **revision**, numbered from 1; `store.head` is the
last one. A transaction publishes one revision for all its writes, with a message: the
whole box is revision 1.

## 2. What changed, and who changed it

Three more changes: one with `update()` and a message, one from Ana's session, and a
direct write, which has no message:

```{code-cell} ipython3
store.update({"box.height": "300[mm]", "box.depth": "320[mm]"}, message="taller and deeper box")

with store.session() as session:
    session.set("sheet.thickness", "1.5[mm]")
    session.commit("thicker sheet", author="ana")

store.set("box.depth", "350[mm]")
```

`log()` lists the revisions, newest first. Each one has its message, its author, its
time, and the operations that made it:

```{code-cell} ipython3
for revision in store.log():
    targets = [operation.target for operation in revision.operations]
    shown = ", ".join(targets) if len(targets) <= 3 else f"{len(targets)} operations"
    print(f"r{revision.id}  {revision.author or '-':4} {revision.message or '-':22} {shown}")
```

## 3. Reading the past

`at()` reads the store as it was at a revision: the definitions of then, evaluated
again. It reads like the store, but takes no writes:

```{code-cell} ipython3
first = store.at(1)
first.value("box.mass"), store.value("box.mass")
```

It shows as a table too:

```{code-cell} ipython3
first.table("box")
```

`diff()` compares two revisions: the definitions that differ, and every value that comes
out different because of them, as a pair (before, after):

```{code-cell} ipython3
diff = store.diff(1, store.head)
print("definitions:", list(diff.definitions))
for ref, (before, after) in diff.values.items():
    print(f"{ref}: {before:g} -> {after:g}")
```

## 4. Undoing a change

The thicker sheet makes the box too heavy. `revert()` undoes revision 3 with a **new**
revision; the history is never rewritten, so the change and its undoing both stay in it:

```{code-cell} ipython3
report = store.revert(3, message="back to the thinner sheet")
report.revision, store.value("sheet.thickness")
```

Undoing revision 2 is not so simple: it changed the depth to 320 mm, and revision 4
changed it again, to 350 mm. Taking the depth back to 300 mm would undo revision 4 too,
so the revert stops, and writes nothing:

```{code-cell} ipython3
:tags: [raises-exception]

store.revert(2, message="back to the first height")
```

It is a conflict, as in a session, and is decided the same way. `on_conflict="theirs"`
keeps the depth of now and undoes the rest of revision 2, the height:

```{code-cell} ipython3
store.revert(2, message="back to the first height", on_conflict="theirs")
store.value("box.height"), store.value("box.depth")
```

## 5. Freezing a design review

The box goes to a design review. A **tag** names a revision, the head by default, and
freezes its values:

```{code-cell} ipython3
review = store.tag("review-1", message="values shown at the review", author="ana")
review.name, review.revision
```

The work goes on after the review:

```{code-cell} ipython3
store.set("box.width", "450[mm]")
```

`at()` takes the name of a tag as well as a number, and gives back the values of the
review:

```{code-cell} ipython3
at_review = store.at("review-1")
at_review.value("box.mass"), store.value("box.mass")
```

A tag cannot be moved or deleted, and its name cannot be used again. Its values are the
ones computed when it was made, with the units and constants of then, so a later version
of cosmovars that computed some value differently would still give back what was shown.

## What you have done

You have seen that:

- every write publishes a revision, one per transaction or session commit, with a
  message and an author; `log()` lists them;
- `at()` reads the store at a revision or a tag, and `diff()` compares two of them;
- `revert()` undoes a revision with a new one, and stops at a conflict, like a session;
- a tag names a revision and freezes its values, for good.

Next:

- [Command line only](command-line.md), the last tutorial, does all of this from a
  terminal.
- [Versions, variants and shared stores](../examples/07-versions-variants-and-mounts.ipynb)
  adds variants, scenarios kept beside the design, and stores shared between projects.
- [Concepts](../concepts.md#history) explains how a store keeps its history.
