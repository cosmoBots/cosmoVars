# Roadmap y features planeadas

> Estado: **vigente**: M0 y M1 completados, M2 en curso. Los hitos siguientes se ajustan al cerrar sus ADRs. Cada hito tiene criterio de salida: sus tests (`@pytest.mark.milestone("Mx")`) pasan y dejan de ser `xfail`.

## M0 — Fundamentos (completado 2026-11-03)
- Análisis de spec, requisitos, glosario, arquitectura, ADRs (*Proposed*).
- Revisión e iteración de ADRs con el autor.
- Esqueleto del proyecto: `pyproject`, uv, ruff, mypy, pytest, pre-commit, CI, Docker stub.
- API pública esbozada (firmas, Protocols) y batería de tests por hito.
- Tests de arquitectura activos: política de dependencias, capas, features opcionales, trazabilidad.

**Salida**: CI verde, tests de M1+ en xfail, ADRs revisados.

## M1 — Núcleo en memoria (completado 2026-11-09)
- ~~Spike de unidades~~: hecho (2026-11-04), ADR-0004 aceptado (motor propio). Implementarlo según las consecuencias del ADR.
- ~~ADR de unidades por defecto~~: ADR-0018 aceptado (2026-11-08): ámbito store, completado al guardar (REQ-UNI-010). Implementarlo.
- Modelo: `Parameter`, `Table`, `Store` en memoria, validación.
- Escrituras directas sin sesión (una revisión cada una) y agrupadas con `update()`/`transaction()`; el head avanza como contador entero (ADR-0007, ADR-0008).
- Lenguaje de expresiones seguro (parser, whitelist, límites, extracción de referencias, evaluador).
- Unidades integradas en expresiones.
- Grafo de dependencias, ciclos, evaluación completa e incremental, errores como valores.
- Snapshots inmutables.
- Tolerancia, incertidumbre y límites como campos-expresión, avisos en el valor resuelto (ADR-0017).
- Presupuestos de rendimiento (REQ-NFR-006/007).

**Salida**: se puede definir una tabla en Python, evaluarla y leer valores con unidades. Presupuestos de rendimiento firmes y medidos en [tradeoffs](tradeoffs.md).

## M2 — Persistencia, import/export y CLI
- ~~Compatibilidad con pyodide vigilada antes de añadir features~~: hecho (2026-11-09). Job de CI `pyodide` con la suite del núcleo (REQ-NFR-005); lo nuevo de M2 (backends, ficheros, CLI) debe pasar también allí o quedar fuera de esa suite con motivo.
- Backend `jsonfile` (formato canónico) y `sqlite`.
- Registro de formatos; CSV, JSON y **ODS** (definitions/values; ODS con stdlib, manifiesto y hoja base).
- Extras `xlsx` (mismo layout que ODS) y `yaml`.
- Fixtures `.ods` guardados con LibreOffice.
- CLI: `cosmovars check <file>`, `cosmovars eval <file> [ref]`, `cosmovars set <file> <ref> <expr>`, `cosmovars export --format csv --mode values`.
- Búsqueda/filtrado de parámetros.
- Unidades resultantes legibles cuando el parámetro no declara unidad: la simplificación fusiona términos de la misma dimensión (`rpm*min` → `rev`), porque la exportación y la CLI las muestran.

## M3 — Sesiones y concurrencia
- Overlay copy-on-write; sesiones opcionales con diff, discard, commit optimista determinista (`on_conflict=fail|ours|theirs`), rebase automático, informe de commit.
- CLI sin comando de sesión (son efímeras): los conflictos se ven al importar hojas.
- Import de hojas ODS/XLSX como sesión con conflictos a tres bandas (`cosmovars import proyA.cvstore x.ods --on-conflict ours`).
- Garantías de thread-safety y tests de concurrencia.

## M4 — Versionado
- Revisiones con changesets, historial, lectura en revisión, tags.
- Variantes persistentes (seguir base / anclar a revisión), `promote`, `materialize` (detalles multi-tabla a decidir al empezar M4).
- Montajes de stores compartidos con overrides locales (ADR-0015).
- CLI: `cosmovars variant …`, `mount …`, `log`, `tag`.
- Comparación entre revisiones.

## M5 — Servicio
- API REST + OpenAPI, sesiones de servicio con TTL.
- Tokens, ACL por tabla, delegación.
- Resolución interactiva de conflictos vía API.
- Imagen Docker, `compose.yml`, documentación de despliegue.

## M6 — UI e integración cosmoSys
- UI web de tablas (ver/buscar/filtrar/editar/crear) servida por el servicio.
- Plugin Redmine `cosmosys_vars` (repo aparte): settings, referencias `${cv:…}`, pestaña.
- `compose.cosmovars.yml` + opción en `cosmoSys_deploy`.

## Futuro / backlog
- Job informativo de CI con Python free-threaded (arquitectura ya preparada, ADR-0006).
- Notificaciones de cambio (SSE / webhooks).
- Tipo `complex` si aparecen casos eléctricos (ADR-0002).
- `strict` con `"bounds"` para bloquear commits fuera de límites (ADR-0017).
- Librería de presupuestos (error, masa, óptico) sobre cosmovars, que use tolerancias e incertidumbres (ADR-0017).
- Namespaces jerárquicos (si aparece la necesidad; v1 usa un único nivel).
- Tipos compuestos (vectores/arrays).
- **Representación legible de expresiones (LaTeX, Unicode, MathML)**: idea del autor registrada el 2026-11-02, pendiente de discutir; ver [estudio](studies/expression-rendering.md) (REQ-EXP-012).
- Entry points para formatos de terceros.
- Interoperabilidad con astropy (`to_astropy()`), numpy.
- Unidades personalizadas como contenido versionado del store (REQ-UNI-008; ADR-0004).
- Merge avanzado entre variantes.
- Backend PostgreSQL (extra `postgres`) para unificar operación con cosmoSys_deploy.
