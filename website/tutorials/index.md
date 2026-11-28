# Tutorials

Step-by-step lessons for a first contact with cosmovars. Each one builds something small
from scratch; type the code as you go, in Python or in a Jupyter notebook. The pages run
every time the site is built, so what you see is what cosmovars does.

| Tutorial | You will learn to |
|---|---|
| [Your first parameter table](first-table.md) | create tables of parameters with units and formulas, connect two tables, read the results and save them to a file |
| [When something goes wrong](errors.md) | find, read and fix the errors of a store, and tell an error from a notice |
| [Tolerances, uncertainty and bounds](tolerances.md) | give values limits, tolerances and uncertainties, and read the notices that flag what does not add up |
| [From a spreadsheet and back](spreadsheets.md) | export a store to a spreadsheet, import the edited file, and settle a conflict with changes made in the store meanwhile |
| [Collaborating with sessions](sessions.md) | try changes in private, keep or drop them, and settle a conflict with a colleague who changed the same parameter |
| [Versioning a design](versioning.md) | list what changed, read and compare past states, undo a change, and freeze the values of a design review |
| [Command line only](command-line.md) | create, change, check and version a store from a terminal, without writing Python |

Then [Concepts](../concepts.md) explains how the pieces fit together, and the
[examples](../examples/index.md) show cosmovars on larger engineering cases.

```{toctree}
:hidden:

first-table
errors
tolerances
spreadsheets
sessions
versioning
command-line
```
