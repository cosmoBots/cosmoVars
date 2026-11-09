# cosmovars

Gestor de parámetros con nombre, tipo, unidad y expresiones matemáticas, al estilo de las tablas de parámetros de un CAD paramétrico. Pensado para usarse como **librería Python** y como **servicio** (p.ej. integrado en cosmoSys).

```python
# Núcleo en memoria disponible desde M1; sesiones en M3 (ver docs/roadmap.md)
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
**M1 — núcleo en memoria.** Tablas, parámetros con unidades y expresiones, grafo de dependencias, evaluación incremental y snapshots inmutables, en un `Store` en memoria. Hay [ejemplos](examples/README.md) en notebooks de Jupyter: primeros pasos, mecánica y estructuras, mecatrónica y sistemas ópticos. Lo siguiente es la persistencia, la importación y exportación y la CLI (M2). Los tests de hitos futuros están en `xfail(strict=True)` y se activan al implementarlos.

- [Requisitos](docs/requirements.md) · [Glosario](docs/glossary.md)
- [Arquitectura](docs/architecture.md) · [ADRs](docs/adr/README.md) · [Compromisos](docs/tradeoffs.md)
- [Roadmap](docs/roadmap.md) · [Guía para asistentes de IA](AGENTS.md) · [Tests](docs/testing.md) · [Desarrollo](docs/development.md) · [Contribuir](CONTRIBUTING.md)

## Instalación (desarrollo)
```bash
uv sync                 # núcleo, sin dependencias de runtime
uv sync --all-extras    # + xlsx, yaml, astropy, service
uv run pytest
```
Extras: `cosmovars[xlsx]`, `[yaml]`, `[astropy]`, `[service]`, `[all]`.

## Licencia
MIT.
