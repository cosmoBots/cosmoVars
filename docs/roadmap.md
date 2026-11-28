# Roadmap y features planeadas

> Estado: **vigente**: M0, M1, M2 y M3 completados; M4 es el siguiente. Los hitos siguientes se ajustan al cerrar sus ADRs. Cada hito tiene criterio de salida: sus tests (`@pytest.mark.milestone("Mx")`) pasan y dejan de ser `xfail`.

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

## M2 — Persistencia, import/export y CLI (completado 2026-11-22)
Se hace en tres pasos (acordado el 2026-11-21): primero lo mínimo para guardar un store, después un corte vertical hasta cosmoSys y por último el resto, con lo aprendido del uso real.

- ~~Compatibilidad con pyodide vigilada antes de añadir features~~: hecho (2026-11-09). Job de CI `pyodide` con la suite del núcleo (REQ-NFR-005); lo nuevo de M2 (backends, ficheros, CLI) debe pasar también allí o quedar fuera de esa suite con motivo.

**Paso 1 — guardar un store** (hecho el 2026-11-21)
- Backend `jsonfile` (formato canónico).
- CLI mínima para probarlo: `cosmovars check <file>` y `cosmovars eval <file> [ref]`.

**Paso 2 — corte vertical hacia cosmoSys** (hecho el 2026-11-22): el caso de uso que origina el proyecto se valida pronto, antes de sesiones, variantes y montajes, para comprobar con uso real el modelo de tablas, las referencias y las unidades.
- Un `GET` de solo lectura del snapshot (adelanto mínimo de M5; sin ACL, sesiones de servicio ni escritura). Antes de implementarlo se fija solo lo que pide de ADR-0011 y ADR-0013.
- Referencias `${cv:…}` en el plugin Redmine `cosmosys_vars` (adelanto mínimo de M6, repo aparte).
- Lo que salga del uso se registra antes del paso 3 y puede reordenar lo que queda.
- Aprendido (2026-11-22), con un store de demostración en una instancia de pruebas de cosmoSys; falta uso real:
  - Tablas, referencias con namespace y unidades bastan para el caso de uso; nada obliga a reordenar el paso 3.
  - Las referencias se resuelven en vistas, informes y exportaciones mediante el registro de textos de presentación de cosmoSys, sin parches.
  - Las baselines de presentación aprobada de cosmoSys no incluyen `${cv:…}`: un cambio de valor no marca un item aprobado. Necesita un cambio en cosmoSys; pasa a M6.
  - Con el servicio caído, las referencias se muestran sin resolver. Guardar en cosmoSys el último valor conocido (caché o espejo) pasa a M6.

**Paso 3 — el resto** (hecho el 2026-11-22)
- Backend `sqlite`.
- Registro de formatos; CSV, JSON y **ODS** (definitions/values; ODS con stdlib, manifiesto y hoja base).
- Extras `xlsx` (mismo layout que ODS) y `yaml`.
- Fixtures `.ods` guardados con LibreOffice.
- Resto de la CLI: `cosmovars set <file> <ref> <expr>`, `cosmovars export --format csv --mode values`, `cosmovars import` y `cosmovars find`.
- Búsqueda/filtrado de parámetros (`Store.find`).
- Unidades resultantes legibles cuando el parámetro no declara unidad: la simplificación fusiona términos de la misma dimensión (`rpm*min` → `rev`), porque la exportación y la CLI las muestran.
- Notebook de ejemplo con ficheros, intercambio y CLI (`examples/05-files-and-exchange.ipynb`).

**Salida**: un store se guarda en ficheros JSON o en SQLite, se intercambia con hojas de cálculo y otros formatos, y se usa desde la línea de comandos; el servicio sirve sus valores a cosmoSys. La suite del núcleo pasa en pyodide.

## M3 — Sesiones y concurrencia (completado 2026-11-22)
- Overlay copy-on-write; sesiones opcionales con diff, discard, commit optimista determinista (`on_conflict=fail|ours|theirs`), rebase automático, informe de commit.
- CLI sin comando de sesión (son efímeras): los conflictos se ven al importar hojas.
- Import de hojas ODS/XLSX como sesión con conflictos a tres bandas (`cosmovars import proyA.cvstore x.ods --on-conflict ours`).
- Garantías de thread-safety y tests de concurrencia.

Se hace en pasos pequeños (acordado el 2026-11-22):
1. **Sesión básica** (hecho el 2026-11-22): copia privada del store fijada al head, con lecturas y escrituras, `diff()`, `discard()`, context manager y `commit()` cuando el head no se ha movido; política `strict` y `new_errors` en el informe.
2. **Commit con el head movido** (hecho el 2026-11-22): conflictos a tres bandas de parámetros y tablas, rebase automático, `on_conflict`, `conflicts()`, `apply()`, `rebased` en el informe.
3. **Resto del informe de commit** (hecho el 2026-11-22): `changed_values`, lo que el rebase cambió respecto a lo que veía la sesión.
4. **Concurrencia** (hecho el 2026-11-22): sesiones usables desde varios hilos con cierre atómico en el commit; tests de hilos con commits que se cruzan (REQ-CON-001/003/004).
5. **Sesiones baratas** (hecho el 2026-11-22): `transaction()` y las escrituras directas siguen como están (ADR-0006); la sesión evalúa de forma perezosa y el commit sin rebase publica sus valores sin reevaluar.
6. **Import de hojas a tres bandas** (hecho el 2026-11-22): REQ-IO-013 como sesión, filas borradas, `cosmovars import --on-conflict` con salida 3 (ADR-0009).

Notebook de ejemplo de sesiones (`examples/06-sessions.ipynb`).

**Salida**: varias personas o hilos editan un store en sesiones aisladas y publican sus cambios en una revisión, con rebase automático y conflictos explícitos; una hoja editada mientras el store cambiaba se importa a tres bandas.

## M4 — Versionado
- Revisiones con changesets, historial, lectura en revisión, tags.
- Variantes persistentes (seguir base / anclar a revisión), `promote` (ADR-0007). `materialize` se hizo en el paso 6 y se retiró el 2026-11-26 (revisión de arquitectura).
- Montajes de stores compartidos con overrides locales (ADR-0015).
- CLI: `cosmovars variant …`, `mount …`, `log`, `tag`.
- Comparación entre revisiones.

Se hace en pasos pequeños (acordado el 2026-11-23):
0. **Árbol de namespaces** (hecho el 2026-11-23; ADR-0020): namespaces anidados, referencias absolutas con `root.`, sin caída implícita a la raíz.
1. **Historial** (hecho el 2026-11-23): `log()`, lectura de revisiones desde el estado completo más cercano, `at()`, `diff()`, `revert()`.
2. **Tags** (hecho el 2026-11-23): inmutables, con valores, semántica y versión del paquete congelados.
3. **Semántica** (hecho el 2026-11-24): cabecera con la semántica completa y `adopt_semantics`.
4. **Variantes, base** (hecho el 2026-11-24): crear, persistir, seguir el head o anclarse, leer y escribir directamente (cada escritura, una revisión de la variante; acordado el 2026-11-24).
5. **Variantes, edición** (hecho el 2026-11-24): `variant.session()`, `save_as_variant`, `log()`, huérfanos, quitar un override (`reset`, `reset_table`).
6. **`promote()` y `materialize()`** (hecho el 2026-11-24; `materialize()` retirado el 2026-11-26).
7. **Variantes, historial** (hecho el 2026-11-25): tags de variantes y `variant.at(n)` (aplazados desde el paso 5 el 2026-11-24).
8. **Montajes** (hecho el 2026-11-25): fijados o siguiendo el head, overrides salvo `locked`, procedencia, anfitrión autocontenido.
9. **CLI** (hecho el 2026-11-25): `log`, `diff`, `revert`, `tag`, `variant`, `mount` y `adopt-semantics`; `eval --at/--variant` y `set --variant`. Notebook de ejemplo 07.

## M5 — Servicio
- API REST + OpenAPI (el `GET` de solo lectura del snapshot ya llega en el paso 2 de M2), sesiones de servicio con TTL.
- Tokens, ACL por tabla, delegación.
- Resolución interactiva de conflictos vía API.
- Representación en Jupyter de `Diff`, `CommitReport` y `Conflict` (pregunta abierta de ADR-0022): encaja con la resolución de conflictos, que los muestra.
- Imagen Docker, `compose.yml`, documentación de despliegue.

## M6 — UI e integración cosmoSys
- UI web de tablas (ver/buscar/filtrar/editar/crear) servida por el servicio.
- Plugin Redmine `cosmosys_vars` (repo aparte): settings, referencias `${cv:…}` (primera versión en el paso 2 de M2), pestaña.
- Valores de cosmovars en las baselines de presentación aprobada de cosmoSys (cambio en cosmoSys).
- Último valor conocido guardado en cosmoSys para cuando el servicio no responde: caché de lectura o espejo sincronizado por revisión. Se decide junto con una posible consolidación con los datos de proyecto de cosmoSys (csDatum).
- `compose.cosmovars.yml` + opción en `cosmoSys_deploy`.

## Futuro / backlog
- Job informativo de CI con Python free-threaded (arquitectura ya preparada, ADR-0006).
- Notificaciones de cambio (SSE / webhooks).
- **Servidor MCP** para agentes de IA (idea del autor del 2026-11-22; candidato tras M4/M5). Una entrada más, como `cli` y `service` (ADR-0019), con su extra (ADR-0014). Primero local y de solo lectura sobre la librería: buscar, evaluar, explicar errores y dependencias. Escritura solo a través de sesiones (M3) y con el ACL del servicio (M5).
- Tipo `complex` si aparecen casos eléctricos (ADR-0002).
- `strict` con `"bounds"` para bloquear commits fuera de límites (ADR-0017).
- Librería de presupuestos (error, masa, óptico) sobre cosmovars, que use tolerancias e incertidumbres (ADR-0017).
- Namespaces jerárquicos (si aparece la necesidad; v1 usa un único nivel).
- Tipos compuestos (vectores/arrays).
- **Representación legible de expresiones (LaTeX, Unicode, MathML)**: idea del autor registrada el 2026-11-02; fases acordadas el 2026-11-28 (unidades, expresiones, símbolos), la primera con la tabla de Jupyter de ADR-0022; ver [estudio](studies/expression-rendering.md) (REQ-EXP-012).
- Entry points para formatos de terceros.
- Interoperabilidad con astropy (`to_astropy()`), numpy.
- Equivalencias de unidades (espectral: longitud de onda ↔ frecuencia ↔ energía; impedancia: `dBm` ↔ `dBV`), hoy escritas como física explícita (`const.h * const.c / lambda`).
- Unidades logarítmicas con álgebra de producto (densidades absolutas como `dBm/Hz`), ampliación compatible del modelo de [unidades logarítmicas](studies/logarithmic-units.md).
- Unidades personalizadas como contenido versionado del store (REQ-UNI-008; ADR-0004).
- Merge avanzado entre variantes.
- Backend PostgreSQL (extra `postgres`) para unificar operación con cosmoSys_deploy.
