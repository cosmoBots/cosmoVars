# cosmovars

Gestor de parámetros con nombre, tipo, unidad y expresiones matemáticas, al estilo de las tablas de parámetros de un CAD paramétrico. Pensado para usarse como **librería Python** y como **servicio** (p.ej. integrado en cosmoSys).

```python
# API pública definida; la lógica se implementa a partir de M1 (ver docs/roadmap.md)
import cosmovars as cv

store = cv.Store()  # o cv.Store.open("proyA.cvstore")
chasis = store.create_table("chasis")  # vista: nombres relativos a la tabla
chasis.set("largo", "1200[mm]", unit="mm")
chasis.set("margen", "15[mm]", unit="mm")
chasis.set("largo_total", "largo + 2 * margen", unit="mm")
store.value("chasis.largo_total")  # 1230.0; fuera de la tabla, nombre cualificado

with store.session() as s:  # edición aislada
    s.table("chasis").set("margen", "20[mm]", unit="mm")
    s.commit("margen mayor")
```

## Estado
**M0 — diseño y esqueleto.** API pública, arquitectura y batería de tests definidas; la lógica llega por hitos. Los tests de hitos futuros están en `xfail(strict=True)` y se activan al implementarlos.

- [Análisis de la spec](docs/analysis/spec-analysis.md) · [Requisitos](docs/requirements.md) · [Glosario](docs/glossary.md)
- [Arquitectura](docs/architecture.md) · [ADRs](docs/adr/README.md) · [Compromisos](docs/tradeoffs.md)
- [Estado actual](docs/status.md) · [Roadmap](docs/roadmap.md) · [Contexto IA](CLAUDE.md) · [Tests](docs/testing.md) · [Desarrollo](docs/development.md) · [Contribuir](CONTRIBUTING.md)

## Instalación (desarrollo)
```bash
uv sync                 # núcleo, sin dependencias de runtime
uv sync --all-extras    # + xlsx, yaml, pint, service
uv run pytest
```
Extras: `cosmovars[xlsx]`, `[yaml]`, `[pint]`, `[service]`, `[all]`.

## Licencia
MIT.
