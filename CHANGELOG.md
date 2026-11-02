# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/) (0.x until the API stabilises).

Changes that can alter resolved values go under a separate **Semantics changes** heading and require a bump of the evaluation semantics version (ADR-0016).

## [Unreleased]

### Added
- Design documentation: spec analysis, requirements catalogue, glossary, architecture, ADRs 0001–0017, roadmap, trade-offs, testing strategy, development workflow and project status (`docs/status.md`).
- Project skeleton: packaging (`uv`, hatchling), lint/format (ruff), type checking (mypy), tests (pytest + hypothesis), pre-commit hooks, GitHub Actions CI, Docker service stub.
- Public API outline of the core (model, units port, expressions, graph, engine, overlays, store, backends, io, CLI, service) with milestone-gated tests traceable to requirement IDs.
- ODS as reference spreadsheet format (stdlib), XLSX with the same layout, three-way sheet import (`cosmovars.io.sheets`).
- `TableView`: table-relative parameter names (`store.table("chasis").set("largo", …)`).
- Parameter fields `tolerance` (signed deviations), `uncertainty` (1σ) and `min`/`max`, with non-blocking `ValueWarning`s.
- Store-level `strict` policy, explicit `lock()`/`unlock()`, structured `Origin` for mounted values, `CommitError` base class.
- AI assistant context in `CLAUDE.md`.

### Changed
- Exceptions renamed with an `Error` suffix and warnings with `Warning` (`UnresolvedReferenceError`, `HeadMovedError`, `FeatureNotInstalledError`, `ReferenceRetargetedWarning`…).
- Table operations take qualified names (`"ligero.chasis"`) instead of a `namespace=` argument.
