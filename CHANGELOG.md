# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/) (0.x until the API stabilises).

Changes that can alter resolved values go under a separate **Semantics changes** heading and require a bump of the evaluation semantics version (ADR-0016), from the first public release on.

## [Unreleased]

### Added
- Variants: `store.create_variant(name, track="head" | revision | tag, message=…, author=…)` creates a persistent, named variant over the main line, `store.variant(name)` returns it and `store.variants()` lists them. A variant reads and writes like the store, across any tables; each write that changes something is a revision of the variant (its own ids), never of the main line. It keeps only what it changed: everything else comes from its base. Following the head, it moves onto a new head on its first read after it, evaluating only what the head changed; pinned to a revision or a tag, it keeps that base. `variant.diff()` lists the definitions, tables and values that differ from the base; `snapshot().revision` and `variant.base_revision` give the base revision, `variant.head` its own last revision. An override outlives the base parameter or table it replaced. A `sqlite` store keeps variants and their history (`variants`, `variant_revisions`, `variant_changes`); a `jsonfile` store keeps `variants/<name>.json`, with the definitions of the base when pinned to a revision (the head or a tagged one).
- Semantics: the store header holds the complete evaluation semantics it is pinned to (engine, edition of the constants, fingerprint of the unit registry), never `"unset"`; `cosmovars.current_semantics()` gives the one of this cosmovars, the only one available. A store pinned to another one opens with `SemanticsUnavailableWarning`, evaluates with the current one and takes no writes until `store.adopt_semantics(cvars.current_semantics(), message=…, author=…)` pins it with a new revision (a `semantics` setting change). It returns a `SemanticsReport`: the values of the head that change, and each tag whose frozen values differ from its revision evaluated with the new semantics. Adopting any other semantics raises `ModelError`.
- Each revision keeps its own semantics: `store.at(n)` of a revision whose semantics is not available warns (`SemanticsUnavailableWarning`) and evaluates with the current one, and a tag records the semantics that computed its values.
- Tags: `store.tag(name, revision=…, message=…, author=…)` names a revision (the head by default) and freezes its resolved values with the semantics and the cosmovars version that computed them; it does not move the head. Tags are immutable: a name taken by another tag, ignoring case, raises `ModelError`. Names use letters, digits, `.`, `_` and `-`, never look like a revision id (`r42`) and are never `head`. `store.tags()` lists them, `store.at("v1")` shows the frozen values of a tag without evaluating them again, and `diff` accepts tag names. A `sqlite` store keeps them in a `tags` table; a `jsonfile` store in `tags/<name>.json`, with the definitions of the revision, so `at()` can read a tagged revision without git.
- History: `store.log(limit=…)` lists the revisions newest first, with author, timestamp, message, semantics, changes and operations. `store.at(n)` returns a read-only `RevisionView` of revision `n`, and `store.diff(a, b)` the definitions, tables and values that differ between two revisions. A `jsonfile` store keeps only its head: its history is the git history of its files, and `log()` raises `ModelError`.
- `store.revert(n, message=…, on_conflict=…, author=…)` undoes revision `n` with a new revision and returns a `CommitReport`. What changed again since `n` is a conflict, decided like in a session commit; a lock set since wins.
- A `sqlite` store rebuilds a revision from the closest full state: the head, moved back, or a checkpoint, moved forward. It keeps a checkpoint (table `checkpoints`) each time the changes since the last one reach the number of parameters, and at least 1000, so reading any revision replays about one store's worth of changes at most, and checkpoints take about as much room as the history. The `memory` backend replays its history from the start.
- Sessions: `store.session()` opens a private copy of the store over its current head, with the same reads and writes; its changes are seen by nobody else until `commit(message, author=…)` publishes them as one revision, or `discard()` (or leaving the `with` block) drops them. `diff()` lists the definitions it changed and every value that changes because of them. Writes in a session are evaluated on its next read, so many writes cost about as much as a `transaction()`.
- Session commits are optimistic: when the head moved, the changes are rebased onto it and evaluated again. A parameter or table changed on both sides, differently, is a conflict: `on_conflict="fail"` (the default) raises `ConflictError` and keeps the session open, `"ours"` or `"theirs"` decide every conflict at once, and `conflicts()` and `apply({ref: "ours" | "theirs"})` decide them one by one. A lock set in the head is kept.
- `CommitReport`: `revision`, `rebased`, `new_errors` (the errors the `strict` policy accepted) and `changed_values` (the values that came out different from what the session read, because of the rebase). A rejected commit (`StrictCommitError`, `ConflictError`) publishes nothing.
- Sessions can be used from several threads; a commit or discard closes the session atomically, and later writes raise.
- Three-way sheet import: importing an ODS or XLSX sheet applies only the rows changed in the sheet since the export, as a session, so changes made in the store after the export are kept. A row deleted from the sheet deletes its parameter; a missing table sheet keeps its table and raises `MissingSheetWarning`. A row changed both in the sheet and in the store is a conflict, decided with `on_conflict` (`"ours"` is the sheet).
- CLI: `cosmovars import <store> <file> --on-conflict ours|theirs`; without it, conflicts are listed on stderr, nothing is written and the exit code is 3.
- Service: `cosmovars serve <directory>` serves every `<name>.cvstore` and `<name>.sqlite3` store of a directory (extra `service`; no authentication yet, it listens on `127.0.0.1` by default). `GET /v1/stores/{store}/snapshot?refs=a.b,ns.c.d` returns the resolved values of several references in one read-only request; references that do not exist are listed under `missing`. Stores open on first use and reopen when their files change.
- `jsonfile` backend: `Store.open("project.cvstore")` saves a store as a directory with `store.json` and one JSON file per table, written in a canonical, diff-friendly form. Hand edits load as long as they are valid JSON; unknown fields raise `UnknownFieldWarning`. Writes are compare-and-swap against the head and a fingerprint of the files (`HeadMovedError`).
- `Store.header`.
- `sqlite` backend: `Store.open("project.sqlite3")` keeps the definitions and the full history in one SQLite file (WAL mode; keep it on a local volume, never on NFS/SMB). Writes are compare-and-swap against the head (`HeadMovedError`) and roll back as a whole. The service also serves `<name>.sqlite3` stores, and the CLI opens them.
- Search: `Store.find(text, tags=…)` returns the parameters whose reference or description holds every word of `text`, ignoring case and accents, and that have every given tag. `cosmovars find <store> [text] [--tag T]` prints the matches like `eval`.
- CLI: `cosmovars check <store>` lists parameters in error and notices, and `cosmovars eval <store> [ref]` prints `ref = value unit`. Exit code 0 if everything resolves, 1 if some parameter is in error, 2 if the command cannot run.
- CLI: `cosmovars set <store> <ref> <expression> [--unit U] [--type T] [-m message]` writes one parameter as a revision and prints it; it never creates tables. `cosmovars export <store> <file> [--mode definitions|values] [--table T]` writes a file in the format of its suffix. Both exit with 1 if a written or exported value is in error.
- CLI: `cosmovars import <store> <file> [--format F] [-m message]` imports definitions in one revision; it exits with 1 if a value of the store is in error afterwards.
- `Store.table_description()` and `Store.set_table_description()`.
- Readable computed units when a parameter declares none: related dimensions merge (`1000[kg/m**3] * 2[L]` gives `2 kg`), units that cancel out leave none (`50[Hz] * 2[s]` gives `100`), and `rpm` expands when that cancels a term (`1000[rpm] * 2[min]` gives `2000 rev`). SI derived units are never introduced or expanded (`kW*h` stays).
- Import and export of tables (`cosmovars.io.export`, `cosmovars.io.import_`; the format comes from the file suffix). `definitions` mode carries what you write and can be imported back; `values` mode carries the evaluated snapshot and is export-only. An import is one revision: it creates missing tables, keeps the parameters the file does not mention and skips rows equal to the current definition.
- CSV: one file holds several tables, with the qualified table name in the first column, `table`.
- JSON: `{"mode", "tables"}` with each table in the form of a `jsonfile` table file. YAML (extra `yaml`) is the same document, read with YAML 1.2 rules (`no` stays text).
- ODS spreadsheets with the standard library, and XLSX (extra `xlsx`) with the same layout: one sheet per table with the expression as text and the evaluated `value` and `value_unit` next to it, never native formulas; a `cosmovars` manifest sheet and a hidden `cosmovars_base` sheet.
- Notices for fields that contradict themselves: `inverted_tolerance` (upper deviation below the lower one), `inconsistent_bounds` (`min` above `max`) and `negative_uncertainty`. They were accepted silently.
- pyodide check: `tests/pyodide` runs the core test suite inside pyodide 314 (Node, Docker: `docker compose --profile pyodide run --build --rm pyodide`), and a CI `pyodide` job gates the merge (REQ-NFR-005, now in M2).
- Example notebooks in `examples/`: getting started, mechanics and structures, mechatronics, optical systems, files, exchange and the command line, and sessions, each with several related tables; `tests/examples` runs them in the default suite without Jupyter and refreshes their stored outputs.
- `README.md` in English, like the rest of the user-facing documentation (the design documentation stays in Spanish).
- Design documentation: spec analysis, requirements catalogue, glossary, architecture, ADRs 0001–0019, roadmap, trade-offs, testing strategy, and development workflow.
- Project skeleton: packaging (`uv`, hatchling), lint/format (ruff), type checking (mypy), tests (pytest + hypothesis), pre-commit hooks, GitHub Actions CI, Docker service stub.
- Public API outline of the core (model, units port, expressions, graph, engine, overlays, store, backends, io, CLI, service) with milestone-gated tests traceable to requirement IDs.
- Spreadsheet layout shared by ODS and XLSX (`cosmovars.io.sheets`).
- `TableView`: table-relative parameter names (`store.table("chasis").set("largo", …)`).
- Parameter fields `tolerance` (signed deviations), `uncertainty` (1σ) and `min`/`max`, with non-blocking `ValueWarning`s.
- Store-level `strict` policy, explicit `lock()`/`unlock()`, structured `Origin` for mounted values, `CommitError` base class.
- Guide for AI assistants and contributors in `AGENTS.md` (loaded by Claude Code through `CLAUDE.md`).
- Reserved names for parameters, tables and namespaces (keywords, `True`/`False`/`None`, `pi`/`e`/`tau`, built-in functions, `const`) in `cosmovars._names`.
- `FieldRef`: internal graph node for tolerance, uncertainty and bounds fields.
- `FormatNotSupportedError` and `SemanticsUnavailableWarning`.
- `current_semantics()`, read at call time, as the semantics new stores are pinned to.
- Named evaluation limits `MAX_EXPONENT` and `MAX_STRING_LENGTH`; arithmetic and comparison declared on the `Quantity` protocol.
- Performance: Linux environment for budgets and profiling for any supported Python (`PYTHON_VERSION=3.14 docker compose run --rm perf`), results kept per platform and Python version, and a CI `perf` job over 3.12–3.14 that uploads the report; import footprint split into cosmovars' own cost (budgeted everywhere), stdlib modules pulled in, and cold import (budgeted on Linux only).
- Performance: deterministic dense workloads (many tables, cross references, a hub, tolerances), budgets for a 3020-parameter store and for the `import cosmovars` footprint, and a stdlib-only profiling report (`python -m tests.performance.report`: time, `tracemalloc`, RSS, import cost, `cProfile`, saved baselines and comparisons).
- Spreadsheet columns `tol_upper`, `tol_lower`, `uncertainty`, `min`, `max` and informative `notices`.
- Native unit engine (stdlib only, ADR-0004): SI base dimensions plus angle as an eighth one, CODATA 2022 constants, offset temperatures with `delta_degC`, `u` as the micro prefix, and minimal simplification of results.
- Angle rule (ADR-0004, REQ-UNI-009): angles are checked only where the rest of the dimension is a pure power of time, so `1[rpm] + 1[Hz]` or `1[rad] + 1` raise `UnitError` with a hint (`* 1[rev]`, `* 1[rad]`, `/ 1[rev]`), while `omega * r` gives a speed.
- `astropy` extra: `to_astropy()` converts a value and its unit to an `astropy` quantity at the edge.
- Expression parser and evaluator (ADR-0003): arithmetic, comparisons, `and`/`or`/`not`, built-in functions and constants over `Quantity` values, with the named evaluation limits.
- Model, dependency graph, engine and in-memory `Store`: direct writes, `update()` and `transaction()`, tables and `TableView`s, `rename()`/`rename_table()`, locks and the `strict` policy, and the `value()`, `unit()` and `quantity()` accessors.
- Default units per store (ADR-0018, REQ-UNI-010): `Store(default_units=…)`, `default_units()`/`set_default_units()` (versioned), presets `SI_DEFAULTS` and `ENGINEERING_DEFAULTS`; on save, bare literals added to, subtracted from or compared with a quantity take the default unit of its dimension, and literal arguments of `sin`/`cos`/`tan` the default angle unit.

### Changed
- `Diff.tables` lists the tables created, deleted or described anew, as `(description before, description after)`; a session `diff()` fills it too.
- Namespaces nest (`aero.sub.perfil`, up to 8 levels) and references never fall back to another namespace: `table.param` is a table of the same namespace, and anything else is written from the root, `root.materials.density` or `root.aero.wings.mass`. `root` is a reserved name. A table and a namespace cannot share a name in the same namespace. `Ref.namespace` and `Table.namespace` become `Ref.path` and `Table.path`, a tuple of names (`()` for the root). A jsonfile store keeps nested namespaces as nested folders, and the SQLite `namespace` columns hold the path with dots.
- `Store.unit()` and `TableView.unit()` raise the error of a value in error, like `value()`, instead of returning `""`.
- `and` and `or` evaluate every operand, without short-circuit: an operand in error makes the result an error whatever its position (`True or bad` was `True`, `bad or True` an error), and `depends_on` lists every reference.
- A revision records the net difference of definitions (`Change(entity, key, before, after)` for each parameter, table and setting it touches) and, for the history only, the operations asked for (`Revision.operations`). Renames now record the definitions before and after, `rename_table` the parameters it moves and the references it rewrites inside the table, and tables their description. `ChangeKind` is replaced by `Entity` and `OperationKind`.
- A write that changes nothing (the same definition again, or a transaction that undoes itself) creates no revision.
- `ResolvedValue.error` is an immutable `ErrorInfo` (`code`, `message`, and `ref`, `path`, `field`, `position` where they apply) instead of the exception instance: resolved values compare by value and errors can be serialised. `value()` raises a new exception built from it each time (`ErrorInfo.exception()`), of the same classes as before. `CommitReport.new_errors` holds `ErrorInfo` too. Check the kind with `error.code is ErrorCode.UNIT` instead of `isinstance`.
- Built-in functions have a single table, `cosmovars._names.FUNCTIONS`, with the number of arguments each one takes; a wrong count says so (`round() takes 1 or 2 arguments, got 3`).
- The package version lives only in `src/cosmovars/_version.py` (read by hatch at build time) instead of being read from the distribution metadata at import: `import cosmovars` no longer loads `importlib.metadata` (~60 % faster import, less than half the modules).
- Exceptions renamed with an `Error` suffix and warnings with `Warning` (`UnresolvedReferenceError`, `HeadMovedError`, `FeatureNotInstalledError`, `SemanticsUnavailableWarning`…).
- Table operations take qualified names (`"light.chassis"`) instead of a `namespace=` argument.
- `ValueWarning`, `WarningCode` and `ResolvedValue.warnings` renamed to `Notice`, `NoticeCode` and `ResolvedValue.notices`.
- Unknown or export-only formats raise `FormatNotSupportedError` instead of `ValueError`.
- `CommitReport.warnings` replaced by `CommitReport.new_errors` (ref -> error).
- `Variant.promote(message, *, on_conflict, strict, author)` mirrors `Session.commit`; `Store.update_mount` and `Store.adopt_semantics` return a `CommitReport`; `Store.open` accepts `units=`.
- `UpstreamError.cause` holds the qualified name of the parameter in error (`"table.name"`).
- mypy checks `tests/` too; CI syncs with `--locked`; the Docker image installs from `uv.lock` with uv.
- The `pint` backend, its extra and `BACKENDS` are gone: the native engine is the only unit system.
- Custom units are out of v1: `define()` left the `UnitSystem` port (REQ-UNI-008 moved to future work).
- A bare literal for a parameter with a declared unit takes that unit (REQ-PAR-008), in tolerance, uncertainty and bound fields too.
- Angle and frequency notices replaced by errors: mixing angles with plain numbers or turns with hertz now raises `UnitError`, and a plain number for a declared angular unit is refused (the unit must be written).
- Negative exponents in unit brackets are written as fractions (`5[1/s]`, not `5[s**-1]`).
- The `mixed-line-ending` pre-commit hook was removed; `.gitattributes` normalises line endings to LF on add.
- The import-footprint probe compiles the package bytecode first, so `PYTHONDONTWRITEBYTECODE` no longer inflates the figures.
- Performance budgets are firm; the dense store build budget is 1 ms per parameter. Time budgets carry a `timing` marker and are checked with Docker; the CI `perf` job runs only the deterministic ones (stdlib modules, `tracemalloc` memory) and gates the merge.

### Fixed
- A result that is not finite (`inf`, `nan`) is an error of the parameter instead of a value in state `ok`.
- `2^3` is refused with a message that points to `**` instead of naming the Python node (`BitXor`).
- `set()` stores expressions and fields without the spaces around them: a leading space was a syntax error ("unexpected indent").
- Readers no longer see a write in progress: definitions, tables, values, default units and head are published together when the revision is appended. Before, `parameter()` and `tables()` showed uncommitted changes of an open transaction, to other threads too, next to the old values. Inside `transaction()` every read now returns the last published state.
- Writing methods read the working state under the store lock.
- Integers are limited to `MAX_INT_BITS` (1024 bits): nested powers and products chained through references no longer grow until they exhaust memory (REQ-EXP-007).
- A temperature difference (`delta_degC`, `delta_degF`) no longer converts to a point of a scale: `30[degC] - 20[degC]` with `unit="degC"` is a `UnitError` instead of −263.15.
- Fields of a parameter without unit: a dimensionless field is read by value (`max="50[percent]"` is 0.5) and a field with any other unit is a `UnitError` instead of losing its unit.
- Integer parameters accept the float noise of a unit conversion (`0.1[m] * 3` in `mm` is 300).
- `set()` clears `tolerance`, `uncertainty`, `min` and `max` with `""`, as it already did with `unit`, and takes `meta`; `Parameter.meta` is read-only.
- A snapshot read while another thread flattens its layers no longer misses existing values.
- Errors stored as values no longer retain the evaluation and the previous snapshot through a traceback.
- Sorting `Ref`s with and without namespace no longer raises `TypeError` (root first).
- `==` and `!=` between incompatible units raise `UnitError`, as `<` does, instead of returning `False` (REQ-UNI-002); text and booleans still compare unequal.
- Unit error messages name the dimensionless unit as `1` instead of leaving it empty.
- Notice messages name the bound that is crossed and show values with their unit and six significant digits (`15.5203 mm is above the maximum 8 mm`, not `15.520314327495198 is outside [None, 8.0]`).
