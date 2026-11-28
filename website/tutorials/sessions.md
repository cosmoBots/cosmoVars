---
file_format: mystnb
kernelspec:
  name: python3
  display_name: Python 3
mystnb:
  execution_mode: force
---

# Collaborating with sessions

In this tutorial you will try changes to the box of [the first tutorial](first-table.md)
without anybody else seeing them, keep them or drop them, and work on it at the same
time as a colleague. You will learn what a session is, what a commit does when someone
else wrote meanwhile, and how to settle a conflict. It takes about fifteen minutes.

```{code-cell} ipython3
:tags: [remove-cell]

# Show only the last line of a traceback (the error), not the internals of cosmovars.
%xmode Minimal
```

## The box

If you followed the first tutorial, open its store with
`store = cvars.Store.open("box.cvstore")`. Otherwise this builds the same box:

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
store.value("box.mass")
```

## 1. A private copy

Would a thinner sheet make the box much lighter? Try it in a **session**, a private copy
of the store:

```{code-cell} ipython3
session = store.session()
session.set("sheet.thickness", "1[mm]")
session.value("box.mass"), store.value("box.mass")
```

A session has the same methods to read and write as the store (`set`, `update`,
`value`, `table`…). Its reads see its own changes; the store, and anyone reading it,
still sees the old values. A session shows as a table like the store:

```{code-cell} ipython3
session.table("sheet")
```

## 2. What a change changes

`diff()` lists what the session changed: the definitions you wrote, and every value that
comes out different because of them, as a pair (before, after):

```{code-cell} ipython3
diff = session.diff()
print("definitions:", list(diff.definitions))
for ref, (before, after) in diff.values.items():
    print(f"{ref}: {before:.4g} -> {after:.4g}")
```

In a large store, that is how you find out what a change reaches before anybody else
sees it.

## 3. Keeping or dropping

A sheet of 1 mm is too thin for this box. Drop the change:

```{code-cell} ipython3
session.discard()
store.value("sheet.thickness")
```

A taller box, on the other hand, is a keeper. A session also works as a `with` block;
`commit()` publishes its changes as **one** revision of the store, with a message and
an author:

```{code-cell} ipython3
before = store.head
with store.session() as session:
    session.set("box.height", "300[mm]")
    session.set("box.depth", "320[mm]")
    report = session.commit("taller and deeper box", author="ana")

store.head - before, store.value("box.mass")
```

Leaving the block without committing discards the session. Either way it is closed, and
cannot be used again.

## 4. Two people at the same time

Ana and Ben each open a session. Here both are in one program, but they could be two
people, or two programs, opening the same store. Ana switches to a thicker sheet; Ben
makes the box wider:

```{code-cell} ipython3
ana = store.session()
ben = store.session()

ana.set("sheet.thickness", "1.5[mm]")
ben.set("box.width", "450[mm]")
ben.value("box.mass")
```

Ben sees the mass of a wider box of the old sheet. Ana commits first:

```{code-cell} ipython3
ana.commit("thicker sheet", author="ana")
report = ben.commit("wider box", author="ben")
report.rebased
```

The store had moved since Ben opened his session, but nobody had touched the width, so
his commit is **rebased**: his change is applied on top of Ana's, and the store is
computed with both. The report lists the values that came out different from what Ben
saw in his session, because of Ana's change:

```{code-cell} ipython3
for ref, (seen, now) in report.changed_values.items():
    print(f"{ref}: Ben saw {seen:.4g}, it is now {now:.4g}")
```

## 5. A conflict

Now both change the height, to different values. Ben also lowers the density, for a
lighter steel:

```{code-cell} ipython3
ana = store.session()
ben = store.session()

ana.set("box.height", "280[mm]")
ben.set("box.height", "350[mm]")
ben.set("sheet.density", "7800[kg/m**3]")
ana.commit("lower box", author="ana")
store.value("box.height")
```

Ana committed first, and the store has her height. cosmovars cannot know which height is right, so Ben's commit stops and publishes
nothing:

```{code-cell} ipython3
:tags: [raises-exception]

ben.commit("taller box", author="ben")
```

His session stays open, with his changes. `conflicts()` gives each conflict in three
versions: `base` (when the session was opened), `ours` (the session) and `theirs` (the
store now):

```{code-cell} ipython3
for conflict in ben.conflicts():
    print(conflict.ref, "|", conflict.base.expression, "|", conflict.ours.expression,
          "|", conflict.theirs.expression)
```

Ben agrees with Ana. `apply()` decides conflicts one by one; `"theirs"` takes the
store's version into the session, so the session shows exactly what the commit will
publish:

```{code-cell} ipython3
ben.apply({"box.height": "theirs"})
ben.commit("lighter steel", author="ben")
store.value("box.height"), store.value("sheet.density")
```

To decide every conflict at once, `commit(on_conflict="ours")` lets the session win, and
`commit(on_conflict="theirs")` the store. The changes without a conflict are published
either way.

## 6. Checked at the commit

A session may pass through broken states while you edit it; the store is checked when
the session is committed. A depth that depends on the mass, which depends on the depth,
is a cycle:

```{code-cell} ipython3
:tags: [raises-exception]

session = store.session()
session.set("box.depth", "box.mass / 0.02[kg/mm]")
session.commit("depth from the mass")
```

Nothing is published, and the session stays open, so you can fix it or drop it:

```{code-cell} ipython3
session.discard()
store.value("box.depth")
```

By default a commit refuses only cycles, and other new errors are published and listed
in `report.new_errors`. With `strict=True` it refuses any new error.

## What you have done

You have seen that:

- a session is a private copy of the store: its changes are seen only in it, and
  `diff()` lists what they change;
- `commit()` publishes them as one revision, and `discard()`, or leaving a `with` block,
  drops them;
- when someone else committed meanwhile, a commit is rebased on top, and the report says
  which values changed because of it;
- a parameter changed on both sides is a conflict: the commit stops until it is decided,
  with `apply()` one by one or `on_conflict` for all.

Next:

- [Versioning a design](versioning.md), the next tutorial, uses the history the commits
  leave behind.
- [Sessions: editing without getting in each other's way](../examples/06-sessions.ipynb)
  goes through the same on a quadcopter, with a spreadsheet edited meanwhile.
- [Concepts](../concepts.md#writing) puts sessions next to transactions and direct
  writes.
