# Contributing to cosmovars

Full details (in Spanish) in [`docs/development.md`](docs/development.md) and [`docs/testing.md`](docs/testing.md).

## Quick start

```bash
uv sync --all-extras
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
uv run pytest
```

## Workflow
- Trunk-based: `main` is always green. Short-lived branches: `feat/…`, `fix/…`, `docs/…`, `chore/…`, `refactor/…`, `test/…`, `spike/…`.
- [Conventional Commits](https://www.conventionalcommits.org/) (`feat(expr): …`, `fix(units): …`, `docs(adr): …`), enforced by the `commit-msg` hook.
- Merge to `main` through a PR with green CI.
- Design changes go through an ADR in `docs/adr/` (new ADRs start as *Proposed*).

## Definition of done
1. Tests added/updated with `@pytest.mark.req("REQ-…")` and `@pytest.mark.milestone("Mx")`.
2. `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest` pass.
3. Docs (requirements, ADRs, CHANGELOG) updated when relevant.

## Language
Design docs are written in Spanish; code, docstrings, API and commit messages in English.
