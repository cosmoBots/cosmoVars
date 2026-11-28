# Concepts

How the pieces of cosmovars fit together, and when to use each one. The details of every
function are in the [API reference](api/index.rst); the [examples](examples/index.md)
show them on engineering cases. The code on this page runs as it is shown, in order.

<figure class="cv-diagram">
<svg viewBox="0 0 770 380" role="img" aria-labelledby="cv-diagram-title cv-diagram-desc" xmlns="http://www.w3.org/2000/svg">
<title id="cv-diagram-title">The pieces of cosmovars</title>
<desc id="cv-diagram-desc">A store contains namespaces or mounts, which contain tables, which contain parameters. A parameter evaluates to a resolved value, collected in the snapshot of a revision. The store records revisions; a tag names a revision, and sessions and variants start from one.</desc>
<defs><marker id="cv-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="cv-head"/></marker></defs>
<rect class="cv-store" x="20" y="16" width="730" height="48" rx="8"/>
<text class="cv-title" x="385" y="46" text-anchor="middle">Store<tspan class="cv-sub" dx="8">tables with one dependency graph and one history</tspan></text>
<g class="cv-box"><rect x="20" y="110" width="190" height="56" rx="8"/><text class="cv-title" x="115" y="134" text-anchor="middle">Namespace</text><text class="cv-sub" x="115" y="154" text-anchor="middle">or a mount: another store</text></g>
<g class="cv-box"><rect x="20" y="210" width="190" height="56" rx="8"/><text class="cv-title" x="115" y="234" text-anchor="middle">Table</text><text class="cv-sub" x="115" y="254" text-anchor="middle">a named group of parameters</text></g>
<g class="cv-box"><rect x="20" y="310" width="190" height="56" rx="8"/><text class="cv-title" x="115" y="334" text-anchor="middle">Parameter</text><text class="cv-sub" x="115" y="354" text-anchor="middle">expression, type, unit, bounds</text></g>
<g class="cv-box"><rect x="290" y="110" width="190" height="56" rx="8"/><text class="cv-title" x="385" y="134" text-anchor="middle">Revision</text><text class="cv-sub" x="385" y="154" text-anchor="middle">the store after a write</text></g>
<g class="cv-box"><rect x="290" y="210" width="190" height="56" rx="8"/><text class="cv-title" x="385" y="234" text-anchor="middle">Snapshot</text><text class="cv-sub" x="385" y="254" text-anchor="middle">the values of a revision</text></g>
<g class="cv-box"><rect x="290" y="310" width="190" height="56" rx="8"/><text class="cv-title" x="385" y="334" text-anchor="middle">Resolved value</text><text class="cv-sub" x="385" y="354" text-anchor="middle">value, unit, error, notices</text></g>
<g class="cv-box"><rect x="560" y="110" width="190" height="56" rx="8"/><text class="cv-title" x="655" y="134" text-anchor="middle">Tag</text><text class="cv-sub" x="655" y="154" text-anchor="middle">a revision, values frozen</text></g>
<g class="cv-box"><rect x="560" y="210" width="190" height="56" rx="8"/><text class="cv-title" x="655" y="234" text-anchor="middle">Session · Variant</text><text class="cv-sub" x="655" y="254" text-anchor="middle">private changes, then commit</text></g>
<g class="cv-link">
<line x1="115" y1="64" x2="115" y2="108" marker-end="url(#cv-arrow)"/><text x="123" y="91">contains</text>
<line x1="115" y1="166" x2="115" y2="208" marker-end="url(#cv-arrow)"/><text x="123" y="191">contains</text>
<line x1="115" y1="266" x2="115" y2="308" marker-end="url(#cv-arrow)"/><text x="123" y="291">contains</text>
<line x1="385" y1="64" x2="385" y2="108" marker-end="url(#cv-arrow)"/><text x="393" y="91">records</text>
<line x1="385" y1="166" x2="385" y2="208" marker-end="url(#cv-arrow)"/><text x="393" y="191">has one</text>
<line x1="385" y1="310" x2="385" y2="268" marker-end="url(#cv-arrow)"/><text x="393" y="291">collected in</text>
<line x1="210" y1="338" x2="288" y2="338" marker-end="url(#cv-arrow)"/><text x="249" y="330" text-anchor="middle">evaluates</text>
<line x1="560" y1="138" x2="482" y2="138" marker-end="url(#cv-arrow)"/><text x="521" y="130" text-anchor="middle">names</text>
<line x1="560" y1="224" x2="482" y2="158" marker-end="url(#cv-arrow)"/><text x="502" y="198" text-anchor="end">starts</text>
</g>
</svg>
</figure>

## Stores, tables and namespaces

A **store** is a set of tables that share one dependency graph and one history: a
parameter of one table can use any other of the store, and every change is a revision of
the whole store. It is the equivalent of a database, usually one per project.

A **table** is a named group of parameters (`frame`, `motor`, `material`). Tables can
be grouped in **namespaces**, which nest like folders: `aero.wing` is the table `wing`
of the namespace `aero`.

```pycon
>>> import cosmovars as cvars
>>> store = cvars.Store()
>>> frame = store.create_table("frame", description="Welded frame")
>>> frame.set("length", "1200[mm]", unit="mm")
>>> frame.set("width", "800[mm]", unit="mm")
>>> frame.set("perimeter", "2 * (length + width)", unit="mm")
>>> store.value("frame.perimeter")
4000.0
```

`create_table()` returns a **table view** ({class}`~cosmovars.TableView`), which names
parameters relative to its table (`length`); the store names them in full
(`frame.length`, `aero.wing.mass`). Both are live views of the same data.

## Parameters

A **parameter** has a name, a type (`float` by default, or `int`, `bool`, `str`), an
optional unit and an **expression**, plus a description, tags and free metadata. The
expression is what defines it, always a text in the [expression language](expressions.md),
even for a plain value (`1200[mm]`).

A parameter can be **locked**: then it cannot be set, deleted or renamed until it is
unlocked, and both changes are recorded. A *constant* is just a locked parameter whose
expression is a value; the physical constants come built in, in the table `const`.

## Definitions and resolved values

What you write and what you read are different things. You write **definitions**:
expressions. You read **resolved values**, computed from them: a
{class}`~cosmovars.ResolvedValue` holds the value, its unit, a status (`ok` or `error`),
the error if there is one, and the parameters it depends on.

```pycon
>>> resolved = store.snapshot()["frame.perimeter"]
>>> resolved.value, resolved.unit, resolved.status
(4000.0, 'mm', <Status.OK: 'ok'>)
>>> sorted(str(ref) for ref in resolved.depends_on)
['frame.length', 'frame.width']
```

When a parameter changes, only the parameters that depend on it are computed again, and
the store publishes a new **snapshot**: an immutable set of all the resolved values.
Whoever holds an older snapshot keeps reading it unchanged, so reading never waits for a
write and never sees half of one.

## Errors and notices are values

A parameter whose expression cannot be evaluated is not rejected: it holds its error,
and so does every parameter that uses it. The store stays usable, and fixing the cause
fixes all of them at once. A snapshot gives the error as data; `value()` raises it as an
exception:

```pycon
>>> frame.set("area", "length * depth", unit="m**2")
>>> frame.set("mass", "area * 25[kg/m**2]", unit="kg")
>>> error = store.snapshot()["frame.mass"].error
>>> print(error.code, "|", error.message)
upstream | depends on a parameter in error: frame.area
>>> store.value("frame.area")
Traceback (most recent call last):
    ...
cosmovars.errors.UnresolvedReferenceError: unresolved reference: frame.depth
>>> frame.set("depth", "0.5[m]", unit="m")
>>> store.value("frame.mass")
15.0
```

Only what can never become valid is refused when written: a syntax error, something
the language does not allow, and (by default) a cycle. The page
[Expressions](expressions.md#errors) lists the kinds of errors.

A **notice** is a finding that does not stop the value: it is computed and usable, with a
note attached. A parameter can declare **bounds** (`min`, `max`), a **tolerance** and
an **uncertainty**, all of them expressions; they are checked against the value, and a
value out of its bounds carries a notice:

```pycon
>>> frame.set("thickness", "2[mm]", unit="mm", min="3[mm]")
>>> resolved = store.snapshot()["frame.thickness"]
>>> resolved.status, [notice.message for notice in resolved.notices]
(<Status.OK: 'ok'>, ['2 mm is below the minimum 3 mm'])
```

Tolerances and uncertainties are recorded and checked, not propagated: a computed
parameter does not get a tolerance from its inputs. Notebooks
[02](examples/02-mechanics-and-structures.ipynb) and
[04](examples/04-optical-systems.ipynb) show them at work.

## Writing

Every write ends in a **revision**: a numbered state of the store, recorded in its
history. There are three ways to write, depending on what you need:

| You want | Use | Revisions |
|---|---|---|
| to change one thing now | `store.set()`, `delete()`, `rename()`… | one per call |
| to change several things together | `store.update({...})` or `with store.transaction():` | one for all |
| to try changes privately, see their effect, then keep or drop them | `store.session()` | one, at `commit()` |

```pycon
>>> before = store.head
>>> with store.transaction("thicker sheet"):
...     store.set("frame.thickness", "4[mm]")
...     store.set("frame.depth", "0.6[m]")
>>> store.head - before
1
```

Inside a transaction, reads still see the last published state; the changes appear all
at once when the block ends. A **session** is a private copy instead: its reads see its
own changes, and nobody else sees them until it is committed:

```pycon
>>> session = store.session()
>>> session.set("frame.length", "1500[mm]")
>>> session.value("frame.length"), store.value("frame.length")
(1500.0, 1200.0)
>>> session.diff().values["frame.perimeter"]
(4000.0, 4600.0)
>>> report = session.commit(message="longer frame")
>>> store.value("frame.length")
1500.0
```

If someone else committed while the session was open, the commit is replayed on top of
their revision. When both changed the same parameter, that is a **conflict**, and the
commit decides with `on_conflict`: fail (the default), keep ours or keep theirs.
Notebook [06](examples/06-sessions.ipynb) goes through it.

The store's `strict` policy says which new errors a write may introduce: by default
every one but a cycle, which the write refuses; with `strict=True`, none.

## History

The history of a store is its list of revisions, newest first, each with what it
changed, a message and an author: `store.log()`. Any revision can be read back
(`store.at(revision)`), compared with another (`store.diff(a, b)`) or undone by a new
revision (`store.revert(revision)`); history is never rewritten.

A **tag** names a revision and freezes its resolved values, such as the state of a design
at a review. Tags cannot be changed or deleted:

```pycon
>>> tag = store.tag("design-review-1")
>>> frame.set("length", "1600[mm]")
>>> store.at("design-review-1").value("frame.length"), store.value("frame.length")
(1500.0, 1600.0)
```

## Variants

:::{admonition} Experimental
:class: warning
Variants may change in a 0.x release (see [Stability](stability.md)).
:::

A **variant** is a named scenario of the whole store: a lighter frame, another motor. It
holds only what it changes, and follows the main line as it evolves, or stays pinned to a
tag. A variant is written and read like the store; when it is decided, it is
**promoted** to the main line, and when it is not, archived. Notebook
[07](examples/07-versions-variants-and-mounts.ipynb) shows the whole cycle.

## Mounts

:::{admonition} Experimental
:class: warning
Mounts may change in a 0.x release (see [Stability](stability.md)).
:::

A **mount** reads another store, such as a catalogue of parts or materials shared by
several projects, as a namespace of the root: `root.catalogue.bearings.d`. The mount is
pinned to a revision or a tag of that store, and moves only when updated. Its parameters
can be overridden locally without touching the original; when the mount is updated, the
overrides are kept, and one whose parameter also changed in the original is a conflict.

## Where a store lives

| Store | Created with | History |
|---|---|---|
| in memory | `cvars.Store()` | while the program runs |
| a `.cvstore` directory: one JSON file per table | `cvars.Store.open("project.cvstore")` | in git: the files are sorted and stable, made to be committed and merged |
| a `.sqlite3` file | `cvars.Store.open("project.sqlite3")` | in the file: `log()`, `at()`, `diff()` and `revert()` on any revision |

The same API works on all three, except where history is concerned: a `.cvstore` store
keeps only its current state, so it has no `log()` and its tags are read by name. Stores
also export and import tables as CSV, JSON and ODS sheets, plus XLSX and YAML with their
extras; notebook [05](examples/05-files-and-exchange.ipynb) covers both.

## Semantics

A value depends on more than its expression: on how cosmovars evaluates it, and on its
catalogues of units and constants. Each store is pinned to the **semantics** that
computed it, recorded in its header, so updating cosmovars never changes a value
silently. Newer releases only add names to the catalogues; a store moves to a new
semantics only when asked to (`store.adopt_semantics()`, experimental).

```pycon
>>> store.header.semantics
Semantics(engine=1, constants='cosmovars-1', units=3)
```

## Glossary

| Term | Meaning |
|---|---|
| Store | Tables with one dependency graph and one history. |
| Table | A named group of parameters. |
| Namespace | A group of tables and namespaces: `aero.wing`. |
| Table view | Access to one table with relative names. |
| Parameter | Name, type, unit, expression and metadata. |
| Expression | The text that defines a parameter; a value is an expression too. |
| Reference | A parameter named in an expression: `length`, `frame.length`, `root.aero.wing.mass`. |
| Resolved value | The result of an expression: value, unit, status and error. |
| Snapshot | The immutable set of resolved values of a store at a moment. |
| Notice | A non-blocking finding about a value, such as being out of bounds. |
| Tolerance, uncertainty, bounds | Expressions attached to a parameter, checked against its value. |
| Lock | A parameter that cannot be changed until unlocked. |
| Revision | A numbered state of the store after a write. |
| Transaction | Several writes that make one revision. |
| Session | A private copy for changes, committed or discarded. |
| Conflict | A parameter changed both in a session and in the store since it was opened. |
| Tag | A fixed name for a revision, with its values frozen. |
| Variant | A named scenario that follows the main line or is pinned, and can be promoted. |
| Mount | Another store read as a namespace, with local overrides. |
| Semantics | The evaluation rules and catalogues a store is pinned to. |
