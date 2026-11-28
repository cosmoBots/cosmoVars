# Architecture Decision Records

Formato basado en MADR ([plantilla](0000-template.md)). Cada ADR nace en estado **Proposed** y pasa a **Accepted** (con fecha) cuando se revisa y acuerda con el autor.

| ADR | Título | Estado |
|---|---|---|
| [0001](0001-language-and-dependency-policy.md) | Lenguaje, versiones de Python y política de dependencias | **Accepted** (2026-11-02) |
| [0002](0002-nomenclature.md) | Nomenclatura del modelo | **Accepted** (2026-11-02) |
| [0003](0003-expression-language.md) | Lenguaje de expresiones | **Accepted** (2026-11-02) |
| [0004](0004-units-engine.md) | Motor de unidades | **Accepted** (2026-11-04) |
| [0005](0005-dependency-graph.md) | Grafo de dependencias y evaluación incremental | **Accepted** (2026-11-02) |
| [0006](0006-definitions-vs-snapshots.md) | Definiciones, snapshots y concurrencia | **Accepted** (2026-11-02) |
| [0007](0007-sessions-variants-overlays.md) | Sesiones, variantes, overlays y commit | **Accepted** (2026-11-02); `materialize()` retirado el 2026-11-26 |
| [0008](0008-versioning.md) | Versionado | **Accepted** (2026-11-02) |
| [0009](0009-persistence-and-formats.md) | Persistencia e import/export | **Accepted** (2026-11-02) |
| [0010](0010-table-namespacing.md) | Tablas y namespaces | Superseded by [0020](0020-namespace-tree.md) |
| [0011](0011-service-api.md) | API del servicio | Proposed |
| [0012](0012-access-control.md) | Autenticación y control de acceso | Proposed |
| [0013](0013-cosmosys-integration.md) | Integración con cosmoSys | Proposed |
| [0014](0014-optional-features.md) | Features opcionales como extras | **Accepted** (2026-11-02) |
| [0015](0015-store-scope-and-mounts.md) | Ámbito de stores y montajes | **Accepted** (2026-11-02), nombre provisional |
| [0016](0016-format-and-semantics-versioning.md) | Versionado de formato y semántica | **Accepted** (2026-11-02) |
| [0017](0017-tolerances-uncertainty-bounds.md) | Tolerancias, incertidumbre y límites | **Accepted** (2026-11-02) |
| [0018](0018-default-units.md) | Unidades por defecto | **Accepted** (2026-11-08) |
| [0019](0019-dependency-rules.md) | Reglas de dependencia entre módulos | **Accepted** (2026-11-17) |
| [0020](0020-namespace-tree.md) | Árbol de namespaces y referencias explícitas | **Accepted** (2026-11-23) |
| [0021](0021-documentation-site.md) | Sitio de documentación | **Accepted** (2026-11-26) |
| [0022](0022-rich-display.md) | Representación de tablas en Jupyter | **Accepted** (2026-11-28) |

## Proceso
1. Nuevo ADR: copiar la plantilla con el siguiente número, estado `Proposed`.
2. Discusión e iteración (PR o revisión directa).
3. Acuerdo → `Accepted` + fecha. Desacuerdo → `Rejected` con motivo.
4. Un ADR aceptado no se reescribe: se crea uno nuevo que lo `Supersedes`.
