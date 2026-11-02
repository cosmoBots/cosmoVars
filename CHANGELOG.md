# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: [SemVer](https://semver.org/) (0.x until the API stabilises).

Changes that can alter resolved values go under a separate **Semantics changes** heading and require a bump of the evaluation semantics version (ADR-0016).

## [Unreleased]

### Added
- Design documentation: spec analysis, requirements catalogue, glossary, architecture, ADRs 0001–0016, roadmap, trade-offs, testing strategy and development workflow.
- Project skeleton: packaging (`uv`, hatchling), lint/format (ruff), type checking (mypy), tests (pytest + hypothesis), pre-commit hooks, GitHub Actions CI, Docker service stub.
- Public API outline of the core (model, units port, expressions, graph, engine, overlays, store, backends, io, CLI, service) with milestone-gated tests traceable to requirement IDs.
