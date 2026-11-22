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
**M2 — persistence, exchange and command line.** On top of the core of M1 (tables, parameters with units and expressions, dependency graph, incremental evaluation and immutable snapshots): stores saved as a directory of JSON files, meant for git, or as a SQLite file; import and export in CSV, JSON and ODS, plus XLSX and YAML as extras; search; and the `cosmovars` command (`check`, `eval`, `find`, `set`, `export`, `import`, `serve`). See the [examples](examples/README.md): Jupyter notebooks on getting started, mechanics and structures, mechatronics, optical systems, and files, exchange and the command line. Next come sessions and concurrency (M3). Tests of future milestones are `xfail(strict=True)` and turn on as they are implemented.

The design documentation is in Spanish:

- [Requirements](docs/requirements.md) · [Glossary](docs/glossary.md)
- [Architecture](docs/architecture.md) · [ADRs](docs/adr/README.md) · [Trade-offs](docs/tradeoffs.md)
- [Roadmap](docs/roadmap.md) · [Guide for AI assistants](AGENTS.md) · [Tests](docs/testing.md) · [Development](docs/development.md)

[Contributing](CONTRIBUTING.md) is in English.

## Installation (development)
```bash
uv sync                 # core, no runtime dependencies
uv sync --all-extras    # + xlsx, yaml, astropy, service
uv run pytest
```
Extras: `cosmovars[xlsx]`, `[yaml]`, `[astropy]`, `[service]`, `[all]`.

## License
MIT.
