# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/) (0.x until the API stabilises).

Changes that can alter resolved values go under a separate **Semantics changes** heading and require a bump of the evaluation semantics version (ADR-0016).

## [Unreleased]

### Added
- Design documentation: spec analysis, requirements catalogue, glossary, architecture, ADRs 0001–0017, roadmap, trade-offs, testing strategy, and development workflow.
- Project skeleton: packaging (`uv`, hatchling), lint/format (ruff), type checking (mypy), tests (pytest + hypothesis), pre-commit hooks, GitHub Actions CI, Docker service stub.
- Public API outline of the core (model, units port, expressions, graph, engine, overlays, store, backends, io, CLI, service) with milestone-gated tests traceable to requirement IDs.
- ODS as reference spreadsheet format (stdlib), XLSX with the same layout, three-way sheet import (`cosmovars.io.sheets`).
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

### Changed
- The package version lives only in `src/cosmovars/_version.py` (read by hatch at build time) instead of being read from the distribution metadata at import: `import cosmovars` no longer loads `importlib.metadata` (~60 % faster import, less than half the modules).
- Exceptions renamed with an `Error` suffix and warnings with `Warning` (`UnresolvedReferenceError`, `HeadMovedError`, `FeatureNotInstalledError`, `ReferenceRetargetedWarning`…).
- Table operations take qualified names (`"ligero.chasis"`) instead of a `namespace=` argument.
- `ValueWarning`, `WarningCode` and `ResolvedValue.warnings` renamed to `Notice`, `NoticeCode` and `ResolvedValue.notices`.
- Unknown or export-only formats raise `FormatNotSupportedError` instead of `ValueError`.
- Relative references resolve by table existence; creating or deleting the table emits `ReferenceRetargetedWarning`.
- `CommitReport.warnings` replaced by `CommitReport.new_errors` (ref -> error).
- `Variant.promote(message, *, on_conflict, strict, author)` mirrors `Session.commit`; `Store.update_mount` and `Store.adopt_semantics` return a `CommitReport`; `Store.open` accepts `units=`.
- `UpstreamError.cause` holds the `Ref` of the parameter in error.
- mypy checks `tests/` too; CI syncs with `--locked`; the Docker image installs from `uv.lock` with uv.

### Fixed
- Sorting `Ref`s with and without namespace no longer raises `TypeError` (root first).
