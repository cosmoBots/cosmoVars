# cosmovars

Manager of named parameters with a type, a unit and a mathematical expression, in the style of the parameter tables of a parametric CAD. Meant to be used as a **Python library** and as a **service** (e.g. integrated into cosmoSys).

```python
import cosmovars as cvars

store = cvars.Store.open("projA.cvstore")  # one JSON file per table; or cvars.Store()
chassis = store.create_table("chassis")  # view: names relative to the table
chassis.set("length", "1200[mm]", unit="mm")
chassis.set("margin", "15[mm]", unit="mm")
chassis.set("total_length", "length + 2 * margin", unit="mm")
store.value("chassis.total_length")  # 1230.0; outside the table, the qualified name
store.find("length")  # ['chassis.length', 'chassis.total_length']
```

```bash
cosmovars eval projA.cvstore chassis.total_length   # chassis.total_length = 1230 mm
cosmovars export projA.cvstore chassis.ods          # for LibreOffice; also .csv, .json, .xlsx, .yaml
```

## Status
**M4 — versioning.** On top of the core (tables, parameters with units and expressions, dependency graph, incremental evaluation and immutable snapshots): sessions, private copies of the store that are committed in one revision, rebased automatically when someone else wrote meanwhile, with conflicts decided by the caller, and safe to use from several threads; history (`log`, `at`, `diff`, `revert`) and tags that freeze values; variants, named scenarios that follow the main line or are pinned to a tag, and can be promoted to it; mounts, other stores read as namespaces with local overrides; stores saved as a directory of JSON files, meant for git, or as a SQLite file with history; import and export in CSV, JSON and ODS, plus XLSX and YAML as extras; three-way import of edited sheets; search; and the `cosmovars` command (`check`, `eval`, `find`, `set`, `export`, `import`, `log`, `diff`, `revert`, `tag`, `variant`, `mount`, `adopt-semantics`, `serve`). See the [examples](examples/README.md): Jupyter notebooks on getting started, mechanics and structures, mechatronics, optical systems, files, exchange and the command line, sessions, and versions, variants and mounts. Tests of future milestones are `xfail(strict=True)` and turn on as they are implemented.

The design documentation is in Spanish:

- [Requirements](docs/requirements.md) · [Glossary](docs/glossary.md)
- [Architecture](docs/architecture.md) · [ADRs](docs/adr/README.md) · [Trade-offs](docs/tradeoffs.md)
- [Roadmap](docs/roadmap.md) · [Guide for AI assistants](AGENTS.md) · [Tests](docs/testing.md) · [Development](docs/development.md)

[Contributing](CONTRIBUTING.md) is in English.

## Stability
cosmovars promises more about stored data than about its API: stores outlive the scripts
that write them. Within 0.x, *stable* means no breaking change without a note in the
[changelog](CHANGELOG.md), with a migration when it touches stored data; *experimental*
means it may change or go away in any release without that process.

- **Data, a strong commitment** (always readable, or migrated): the expression language
  and the unit syntax; the semantics a store is pinned to; the `jsonfile` format,
  version 1; `sqlite` stores, with a migration promised when the schema changes (it is
  not frozen).
- **Stable API**: `Store` (opening and creating, tables, `set`/`delete`/`rename`/`lock`,
  reads, `find`, `snapshot`, `update`/`transaction`); `TableView`, `Snapshot`,
  `ResolvedValue`, `ErrorInfo`, `Notice` and the exceptions; sessions; history and tags
  (`log`, `at`, `diff`, `revert`, `tag`); import and export with their columns; the
  commands `check`, `eval`, `find`, `set`, `export`, `import`, `log`, `diff`, `revert` and
  `tag`.
- **Experimental**: variants (expected to become stable in 0.2); mounts and
  `ResolvedValue.origin`; `adopt_semantics`; the network service; the commands `variant`,
  `mount`, `adopt-semantics` and `serve`, and the `--variant` options. Their docstrings
  and help say so.

## Installation (development)
```bash
uv sync                 # core, no runtime dependencies
uv sync --all-extras    # + xlsx, yaml, astropy, service
uv run pytest
```
Extras: `cosmovars[xlsx]`, `[yaml]`, `[astropy]`, `[service]`, `[all]`.

## License
MIT.
