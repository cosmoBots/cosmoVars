# cosmovars

```{include} ../README.md
:start-after: <!-- docs:intro:start -->
:end-before: <!-- docs:intro:end -->
```

## Installation

cosmovars needs Python 3.12 or later and has no runtime dependencies. Install it from
the repository:

```bash
pip install "cosmovars @ git+https://github.com/cosmoBots/cosmoVars"
```

Optional features are extras: `xlsx` (Excel sheets), `yaml`, `astropy` (conversion to
astropy quantities), `service` (the HTTP service), or `all`:

```bash
pip install "cosmovars[all] @ git+https://github.com/cosmoBots/cosmoVars"
```

## Where to go next

- [Examples](examples/index.md): Jupyter notebooks from getting started to versions,
  variants and mounts.
- [Tutorials](tutorials/index.md): a first parameter table, and what to do when
  something goes wrong.
- [Concepts](concepts.md): how stores, values, sessions and history fit together.
- [Expressions](expressions.md): what can be written in a parameter.
- [Units and constants](units.md): what can go in brackets.
- [Command line](cli.md): the `cosmovars` command.
- [API reference](api/index.rst): every public name.
- [Stability](stability.md): what is stable and what may still change.

The design documentation (requirements, architecture, decision records) is written in
Spanish and lives in the
[`docs/` folder of the repository](https://github.com/cosmoBots/cosmoVars/tree/main/docs).

```{toctree}
:hidden:

tutorials/index
concepts
expressions
units
stability
examples/index
cli
api/index
CHANGELOG
```
