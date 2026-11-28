# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/) (0.x until the API stabilises).

Changes that can alter resolved values go under a separate **Semantics changes** heading and require a bump of the evaluation semantics version (ADR-0016), from the first public release on.

## [Unreleased]

### Added
- **Display in Jupyter**: a table, a store, a session, a variant or a revision left as the last line of a cell shows as a table of its parameters, with their expression, value, unit, tolerance, uncertainty, bounds and notices or error; the IPython console shows it as aligned text. Units are typeset (`kg/m³`, `N·m`, `µm`, `kΩ`, `°C`), with the written form as a tooltip. References to other tables show the parameter name (`root.material.density` as `density`), with the qualified reference as a tooltip; a name shared with another one in the same expression keeps enough of its path to tell them apart. The format is not part of the API.

### Changed
- `cosmovars import` creates the store when its path does not exist, so a store can be started from the command line with a CSV or a sheet written by hand. The other commands still need an existing store.
- `cosmovars set` and `cosmovars import` print the new revision and every value that changed (`value box.mass: 4.4274 kg -> 5.0868 kg`), as the help said and `revert` already did, instead of the parameter written or a count.

### Fixed
- A parameter type given as text (`type="str"`) was accepted and then evaluated as a number; it now raises `ModelError`. Use `ParamType.STR`.
- The command line printed floating-point noise (`5.510699999999999 kg`); it now prints values with 15 significant digits (`5.5107 kg`). Exported files still keep every digit.
- A tolerance range ending at zero read as floating-point noise in its notice ("can reach 1.44936e-15 mm"); it now reads 0.

## [0.1.0] - 2026-11-26

First release. The README section "Stability" says which parts are stable and which are experimental.

### Added
- **Parameters and tables**: named parameters with a type, a unit, an expression, and optional `tolerance` (signed deviations), `uncertainty` (1σ), `min`/`max` and `meta`, in tables that nest in namespaces (`aero.sub.profile`). `Store` with direct writes, `update()` and `transaction()`, `TableView` for names relative to a table, `rename()` and `rename_table()`, table descriptions, locks and a store-level `strict` policy. Reads with `value()`, `unit()`, `quantity()` and immutable `Snapshot`s of `ResolvedValue`s; evaluation errors are values (`ErrorInfo`), and crossed bounds are `Notice`s.
- **Expressions** (ADR-0003), never run through `eval`: arithmetic, `//` and `%` with quantities, comparisons under one rule (two values within a relative 1e-12 are equal), `and`/`or`/`not`, built-in functions (`round`, `floor` and `ceil` with a step, trigonometry, `min`, `max`, `abs`, `hypot`, `sqrt`…) and `pi`, `e`, `tau`, with named limits for integers and strings. A dependency graph evaluates only what a change touches.
- **Units** (ADR-0004), a native engine on the standard library: units in brackets (`5[mm]`, `9.81[m/s**2]`); SI with prefixes, imperial and US, astronomy and information (`bit`, `B`, with binary prefixes); temperatures as points of a scale (`degC`) with their differences (`delta_degC`); logarithmic levels (`dBm` as a point, `dB` as a difference); ratios; angles as a dimension, with a rule for where they count. Computed units read well (`1000[kg/m**3] * 2[L]` gives `2 kg`). The README lists every unit.
- **Constants** in the table `const` (`const.g0`): CODATA 2022 and IAU 2015 nominal values.
- **Default units** per store (ADR-0018): on save, a bare literal next to a quantity takes the default unit of its dimension (`length + 5` becomes `length + 5[mm]`); presets `SI_DEFAULTS` and `ENGINEERING_DEFAULTS`.
- **Semantics** (ADR-0016): a store is pinned to the editions of the engine, the units and the constants that compute it. A compatible edition opens quietly; an incompatible one evaluates with a warning and takes no writes until `adopt_semantics()`.
- **Persistence**: in memory; `jsonfile`, a directory of canonical JSON files meant for git (`Store.open("project.cvstore")`), which keeps only its head; and `sqlite`, one file with the full history. Writes are compare-and-swap against the head (`HeadMovedError`).
- **History and tags**: `log()`, `at(n)`, `diff(a, b)` and `revert(n)`; each revision records its net changes, the operations asked for, its author and its semantics (`Revision`, `Change`, `Operation`). A tag names a revision and freezes its values (`Tag`).
- **Sessions**: private copies of the store, committed as one revision and rebased when someone else wrote meanwhile; conflicts are decided with `on_conflict` (`OnConflict`) or one by one, and `CommitReport` says what changed. Safe to use from several threads.
- **Variants** (experimental): named scenarios over the main line that follow its head or are pinned to a tag, with their own history, sessions and tags, `promote()` and `archive()`.
- **Mounts** (experimental): other stores read as namespaces of the root, pinned or following their head, with local overrides, `update_mount()` and `ResolvedValue.origin`.
- **Import and export**: CSV, JSON and ODS with the standard library, XLSX and YAML as extras. `definitions` mode imports back, `values` mode is export only. Sheets carry expressions as text, never native formulas, and an edited sheet imports three-way.
- **Search**: `Store.find(text, tags=…)`, ignoring case and accents.
- **Command line** `cosmovars`: `check`, `eval`, `find`, `set`, `export`, `import`, `log`, `diff`, `revert` and `tag`, and the experimental `variant`, `mount`, `adopt-semantics` and `serve`. Exit codes: 0 everything resolves, 1 some value is in error, 2 the command cannot run, 3 conflicts.
- **Service** (experimental, extra `service`): `cosmovars serve` serves the snapshots of the stores of a directory over HTTP. It has no authentication yet and listens on `127.0.0.1`.
- Extra `astropy`: `to_astropy()` converts a value and its unit to an astropy quantity.
- Python 3.12 to 3.14 and pyodide; `import cosmovars` loads no dependency.
- Example notebooks in `examples/`, and the design documentation (in Spanish) in `docs/`.
- Documentation site built with Sphinx and published to GitHub Pages: the README sections, the example notebooks (which also run in the browser, with JupyterLite), the help of every command and an API reference generated from the docstrings (`uv run --group docs sphinx-build -b html website site`).

[Unreleased]: https://github.com/cosmoBots/cosmoVars/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/cosmoBots/cosmoVars/releases/tag/v0.1.0
