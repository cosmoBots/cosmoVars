# ADR-0014: Features opcionales como extras

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-NFR-001…003, REQ-IO-005, REQ-IO-006, REQ-IO-008

## Contexto
Algunas features necesitan dependencias que no todos los usuarios quieren (Excel, YAML, servicio HTTP, posiblemente pint). Se quiere instalar la dependencia solo si se quiere la feature.

## Decisión
- Cada feature con dependencia propia es un **extra** en `pyproject.toml`:

  | Extra | Dependencias | Feature | Estado |
  |---|---|---|---|
  | `xlsx` | openpyxl | Import/export Excel (mismo layout que ODS, sin fórmulas nativas) | v1 (M2) |
  | `yaml` | PyYAML | Import/export YAML | v1 (M2) |
  | `astropy` | astropy | `quantity()`: valores como `astropy.units.Quantity` (conversor de borde, ADR-0004) | v1 (M1) |
  | `service` | starlette, uvicorn | Servicio REST + UI | v1 (M5) |
  | `postgres` | psycopg | Backend PostgreSQL (ADR-0009) | futuro |
  | ~~`pint`~~ | ~~pint~~ | ~~Backend de unidades pint~~ | retirado el 2026-11-05 (ADR-0004: motor propio) |
  | `all` | todas las anteriores | — | — |

- **ODS no es un extra**: es el formato de hoja de cálculo de referencia y se implementa con la stdlib (ADR-0009).
- **Import perezoso**: el módulo de la feature solo importa su dependencia al usarse, dentro de una función auxiliar `require("openpyxl", extra="xlsx")` que lanza `FeatureNotInstalledError("Excel support requires: pip install cosmovars[xlsx]")`.
- **Registro enchufable** de formatos (`cosmovars.io.registry`): los formatos se registran por nombre y extensión; los opcionales se registran siempre (aparecen como disponibles/no disponibles) pero fallan con el mensaje anterior si falta la dependencia.
- Posibilidad de formatos de terceros mediante *entry points* (`cosmovars.formats`), en el futuro.
- CI ejecuta la suite **sin extras** y **con todos**.

## Alternativas consideradas
### A. Todo en el núcleo
- Pros: instalación única.
- Contras: dependencias obligatorias innecesarias; contradice los design drivers.

### B. Paquetes separados (`cosmovars-xlsx`, `cosmovars-service`)
- Pros: separación máxima.
- Contras: más paquetes que versionar; prematuro. Posible evolución para el servicio.

## Consecuencias
- Los tests de features opcionales usan `pytest.importorskip`.
- Test de arquitectura que garantiza que `import cosmovars` no importa ninguna dependencia opcional.

## Historial de acuerdos
- 2026-11-02: features con dependencias propias como extras, import perezoso con `FeatureNotInstalledError`, registro enchufable de formatos, CI con y sin extras.
- 2026-11-02: ODS en el núcleo (stdlib), no como extra.
- 2026-11-05: se retira el extra `pint`; el ADR-0004 eligió el motor de unidades propio.
