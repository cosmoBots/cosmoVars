# Examples

Jupyter notebooks with typical engineering cases. Each one spreads its parameters over
several tables, as a real project would, and shows what happens when something changes.

| Notebook | What it shows |
|---|---|
| [01 · Getting started](01-getting-started.ipynb) | Tables, parameters and units; references between tables; recalculation and snapshots; errors as values; `update`/`transaction`, renaming and locking; default units; astropy |
| [02 · Mechanics and structures](02-mechanics-and-structures.ipynb) | Support beam: material, section, loads and analysis with bounds (deflection, safety factor); changing the material and the section; tolerance stack-up in an assembly |
| [03 · Mechatronics](03-mechatronics.ipynb) | Linear axis with motor, gearbox, ball screw and encoder: rpm, mm/rev and the automatic 2π; required against rated torque; angle mistakes; several axes with namespaces |
| [04 · Optical systems](04-optical-systems.ipynb) | Inspection camera: magnification, field and resolution against requirements; choosing the sensor; diffraction and depth of field; exposure; tolerance and uncertainty |
| [05 · Files, exchange and the command line](05-files-and-exchange.ipynb) | Water tank saved as files (`.cvstore`) and in SQLite (`.sqlite3`); hand edits and two writers; finding parameters; CSV, ODS and JSON export and import; the `cosmovars` command |
| [06 · Sessions](06-sessions.ipynb) | Quadcopter design edited by several people: private sessions and their diff; commit and discard; automatic rebase of concurrent changes; conflicts and how to resolve them; consistency checks; a sheet edited while the store changed, and `cosmovars import --on-conflict` |
| [07 · Versions, variants and shared stores](07-versions-variants-and-mounts.ipynb) | The quadcopter's history: log, reading an old revision, diff and revert; a tag frozen at a design review; variants that follow the design or stay pinned, compared, promoted with a conflict and archived; a catalogue of parts mounted in the design, with local overrides and a new edition; `cosmovars log`, `tag`, `variant` and `mount` |

`show.py` is a display helper for the notebooks (a readable table of parameters), not
part of cosmovars.

Notebooks 05, 06 and 07 write their files to `examples/output/05/`, `examples/output/06/`
and `examples/output/07/`, which git ignores; each is emptied at the start of every run.

## Opening them

From the repository root, with the development environment (`uv sync --all-extras`):

```bash
uv run --with jupyterlab jupyter lab examples
```

Jupyter is not a project dependency: `--with` adds it for that run only. VS Code also
opens the `.ipynb` files directly with the `.venv` interpreter. The astropy example in
the first notebook needs the `astropy` extra (included in `--all-extras`).

<!-- docs:examples:end -->
## Maintenance

`tests/examples/test_notebooks.py` runs every notebook in the default test suite,
without Jupyter, so an API change that breaks them fails the tests. After editing a
notebook, or when results change, refresh the stored outputs with:

```bash
uv run python -m tests.examples.notebooks
```
