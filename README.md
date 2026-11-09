# cosmovars

Manager of named parameters with a type, a unit and a mathematical expression, in the style of the parameter tables of a parametric CAD. Meant to be used as a **Python library** and as a **service** (e.g. integrated into cosmoSys).

```python
import cosmovars as cvars

store = cvars.Store()  # or cvars.Store.open("projA.cvstore") (M2)
chassis = store.create_table("chassis")  # view: names relative to the table
chassis.set("length", "1200[mm]", unit="mm")
chassis.set("margin", "15[mm]", unit="mm")
chassis.set("total_length", "length + 2 * margin", unit="mm")
store.value("chassis.total_length")  # 1230.0; outside the table, the qualified name

with store.session() as s:  # isolated editing (M3)
    s.table("chassis").set("margin", "20[mm]", unit="mm")
    s.commit("larger margin")
```

## Status
**M1 — in-memory core.** Tables, parameters with units and expressions, dependency graph, incremental evaluation and immutable snapshots, in an in-memory `Store`. See the [examples](examples/README.md): Jupyter notebooks on getting started, mechanics and structures, mechatronics, and optical systems. Next comes persistence, import/export and the CLI (M2). Tests of future milestones are `xfail(strict=True)` and turn on as they are implemented.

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
