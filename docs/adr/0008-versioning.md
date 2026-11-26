# ADR-0008: Versionado (historial, revisiones, tags)

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-VER-001…008, REQ-OVL-005, REQ-OVL-014, REQ-SEM-*

## Contexto
La spec sugiere un control de versiones tipo git sobre las tablas (historial, tags, ramas) y menciona Dolt/doltlite, aceptando algo más sencillo si cumple.

## Decisión
Versionado propio y simple, **por store**.

### Revisiones
- Identificador **entero incremental por store**: `int` en la API de Python (`42`); la CLI y la API REST lo escriben `r42`. Un `str` en la API de Python es siempre un tag, por lo que los nombres de tag con forma `r<n>` están prohibidos (`ModelError`).
- Cada revisión guarda: `parent`, autor, fecha, mensaje, **semántica de evaluación** usada (ADR-0016) y **changeset** (definiciones antes/después de cada parámetro o tabla tocado).
- Historial **append-only**: nunca se reescribe.
- **El changeset es una diferencia de estado** (acordado 2026-11-17): para cada entidad tocada, su valor antes y después (`Change(entity, key, before, after)`, con `None` para "no existe"). Hay tres tipos de entidad: parámetro (`Ref` → `Parameter`), tabla (`(namespace, nombre)` → descripción) y ajuste del store (`default_units`; en M4 la semántica y los montajes). Un renombrado es la desaparición de una definición y la aparición de otra, más las reescrituras de quienes la referencian. Aplicar los cambios a las definiciones del padre da las de la revisión, sin el motor, e intercambiar antes y después los deshace: eso es lo que necesitan `jsonfile` (que solo recibe la revisión), `read()`, `revert`, `diff` y los conflictos de las sesiones.
  - **Diferencia neta**: lo que una escritura hace y deshace dentro de la misma revisión no aparece, y **una escritura que no cambia nada no crea revisión** (el head no avanza).
  - Se calcula en un único sitio al publicar, comparando el estado publicado con el de trabajo, no en cada método de escritura. Orden: tablas que aparecen o cambian, parámetros, tablas que desaparecen y ajustes.
  - Cada revisión lleva además las **operaciones** pedidas (`Operation(kind, target, detail)`: `rename t.a → t.x`), **solo informativas** para el historial y la UI. Nada reconstruye, deshace ni compara a partir de ellas.
  - Alternativas descartadas: un registro de operaciones (para reconstruir hay que repetirlas con el motor y con las reglas de resolución de su época, y `revert` necesita un inverso por operación), y la diferencia sin operaciones (el historial pierde la intención). Detalle del análisis previo en el historial.
- Estados completos de **definiciones** cada N revisiones (p.ej. 50) para reconstruir rápido cualquier revisión.
- Las sesiones descartadas no dejan rastro; solo el commit crea revisiones.
- Las variantes tienen su propia cadena de revisiones sobre la base que siguen o a la que están ancladas (ADR-0007).

### Escrituras agrupadas
- Una escritura directa suelta (sin sesión) que cambia algo es una revisión.
- `store.update({...}, message=...)` y `with store.transaction(): …` agrupan varias escrituras en **una sola revisión** (scripts que fijan muchos parámetros).

### Lectura de revisiones antiguas
- `store.at(42)` / `store.at("v1.0-PDR")`: vista de **solo lectura**.
- `store.diff(40, 42)`: diferencias de definiciones y valores.
- En un tag, los valores son los **congelados**; en otra revisión se reevalúan con la semántica registrada en esa revisión si está disponible (si no, con aviso; ADR-0016).

### Deshacer
- `store.revert(42)` crea una **revisión nueva** que deshace los cambios de r42. No hay `reset` destructivo.

### Tags
- Nombre → revisión de la línea principal o de una variante.
- **Inmutables**; congelan valores resueltos, semántica y versión del paquete (reproducibilidad, ADR-0016).
- Mover un tag = borrarlo y crearlo de nuevo, de forma explícita y quedando registrado.

### Backends
| Backend | Historial |
|---|---|
| `memory` | En memoria (tests, deshacer dentro de un script) |
| `jsonfile` | Solo estado actual (+ variantes, montajes y tags con sus valores congelados y las definiciones de su revisión); el historial lo aporta git si el usuario versiona los ficheros |
| `sqlite` | Completo: tablas `revisions`, `changes`, `checkpoints`, `tags` (con snapshot congelado) |

Escritura con compare-and-swap del head (ADR-0009).

### Ámbito
- Los parámetros transversales a varios proyectos se resuelven con stores compartidos **montados** y fijados a una revisión (ADR-0015), no versionando por tabla.

## Alternativas consideradas
### A. Dolt / doltlite
- Pros: git real para datos (diff, merge, branches) maduro.
- Contras: binario/servidor externo (Go) o librería C no estándar; peso operativo y de despliegue; no funciona en pyodide; acopla el modelo de datos a SQL.

### B. Delegar en git (ficheros JSON en un repo)
- Pros: cero código de versionado; herramientas conocidas.
- Contras: no sirve para el modo servicio multiusuario; las operaciones de alto nivel requieren invocar git. **Útil y compatible en modo librería** con `jsonfile`, cuyo formato es diff-friendly a propósito.

### C. Event sourcing completo sin estados completos periódicos
- Pros: más simple.
- Contras: reconstrucción lineal con el número de revisiones.

### D. Versionado por tabla
- Contras: pierde atomicidad de commits multi-tabla y reproducibilidad de referencias cruzadas. Sustituido por montajes (ADR-0015).

### E. Valores congelados en todas las revisiones
- Contras: más almacenamiento sin beneficio claro; la reproducibilidad garantizada se concentra en los tags.

### F. Identificadores hash
- Contras: solo útiles con historiales distribuidos que se fusionan; menos legibles en UI y en baselines de cosmoSys.

## Consecuencias
- Un commit puede tocar varias tablas atómicamente.
- Sin merge 3-way avanzado en v1 (ver [tradeoffs](../tradeoffs.md)); el papel de las ramas lo cumplen las variantes.
- La reproducibilidad garantizada de valores está en los tags; el resto de revisiones son reproducibles en definiciones.

## Historial de acuerdos
- 2026-11-02: versionado por store; transversales vía montajes (ADR-0015).
- 2026-11-02: backends `jsonfile` (estado actual, git para historial), `sqlite` (completo), `memory`.
- 2026-11-02: revisiones con entero incremental + tags.
- 2026-11-02: changeset de definiciones + semántica por revisión; estados completos periódicos de definiciones; valores congelados en tags (ADR-0016).
- 2026-11-02: lectura `at()`/`diff()`, escrituras agrupadas (`update`, `transaction`), `revert` no destructivo, tags inmutables.
- 2026-11-03: ids de revisión `int` en Python y `r42` solo en CLI/REST; `str` = tag; prohibidos los tags `r<n>`.
- 2026-11-17: el changeset pasa a ser la diferencia neta de estado por entidad (parámetro, tabla, ajuste), calculada al publicar, más operaciones informativas; sin cambios no hay revisión. Antes cada operación registraba a mano su `Change(kind, …)`: `rename` no guardaba antes ni después, `rename_table` no registraba sus miembros ni las referencias reescritas dentro de la tabla, y las tablas perdían la descripción. La forma serializada se decide con los backends de M2.
- 2026-11-23 (paso 1 de M4): `log(*, limit=None)`, de la más nueva a la más antigua. `at(n)` es una `RevisionView` de solo lectura (escribir lanza `ModelError`), evaluada con la semántica actual hasta el paso 3. `diff(a, b)` compara los estados de las dos revisiones, en cualquier orden, y añade `Diff.tables`. `revert(n, *, message, on_conflict, author) -> CommitReport` es una fusión a tres bandas como el commit de una sesión (ADR-0007): base = el estado tras rN, "ours" = el estado antes de rN, "theirs" = el head; un lock puesto en el head gana, y un revert que no cambia nada no crea revisión. Estados completos en `sqlite` (tabla `checkpoints`), según la entrada siguiente. En `jsonfile`, `log()` y la lectura de revisiones que no son el head lanzan `ModelError`: el historial es el de git. Las escrituras directas siguen con `author=""`; el autor llega por las sesiones y `revert`.
- 2026-11-23 (paso 1 de M4, tras medir): **estados completos por volumen, no cada N revisiones**. Con un intervalo fijo de 50, en un store de 3020 parámetros, la escritura que crea un checkpoint en SQLite pasaba de 24 a 188 ms y el fichero se triplicaba en 400 revisiones (~250 kB por checkpoint), para ahorrar 80-120 ms de una lectura de ~800 ms dominada por la evaluación; en memoria, rehacer 3000 revisiones cuesta 8 ms. Queda así: `memory` no guarda estados y rehace desde el principio; `sqlite` reconstruye desde el punto con menos cambios de por medio, el checkpoint anterior hacia delante o el head (que ya guarda completo) hacia atrás, y crea un checkpoint cuando los cambios desde el último llegan a `max(parámetros, CHECKPOINT_MIN_CHANGES = 1000)`. Así cada escritura paga de media una parte acotada del checkpoint, los checkpoints ocupan como mucho lo que el historial y una lectura rehace como mucho unos cambios equivalentes a un store; el mínimo evita checkpoints continuos en stores pequeños.
- 2026-11-23 (paso 2 de M4): `tag(name, *, revision=None, message="", author=None) -> Tag`, al head por defecto; `variant=` queda para el paso 4. Un tag no es una revisión: no mueve el head. `Tag` añade `created`, `author` y `message` (para las baselines de M6). Nombres `[A-Za-z0-9][A-Za-z0-9._-]*` de hasta 100 caracteres (sirven de fichero, URL y palabra de la CLI), nunca `r<n>`, y únicos sin distinguir mayúsculas (en Windows y macOS chocarían como ficheros). Se congela el `ResolvedValue` completo salvo `depends_on` (lo dan las definiciones) y `origin` (montajes, paso 7); los del head son los publicados y los de una revisión antigua se evalúan con la semántica actual, que es la que registra el tag hasta el paso 3. `at("v1")` da las definiciones de su revisión con los valores congelados, sin reevaluar; `at(tag.revision)` reevalúa. `tags()` carga todos con sus valores. SQLite: tabla `tags(name COLLATE NOCASE, revision, tag)`; jsonfile: `tags/<nombre>.json`, creado en modo exclusivo, que guarda también las definiciones de la revisión, así que `read()` sirve las revisiones con tag sin git. El JSON de los valores congelados no tiene pérdida (avisos con su mensaje, el error completo); la exportación JSON en modo `values` mantiene su forma documentada (ADR-0009), alineada con CSV y el servicio.
- 2026-11-23 (inicio de M4): **sin `delete_tag` en M4**: los tags no se pueden borrar ni mover. Se decide con las baselines de cosmoSys (M6), que es quien necesita moverlos, incluido cómo registrar el borrado (p. ej. conservar la marca para que `at()` lo explique).
- 2026-11-24 (paso 3 de M4): cada revisión evalúa con su propia semántica: `at(n)` usa la que registró rN si está disponible y, si no, la actual con `SemanticsUnavailableWarning` (ADR-0016). Un tag registra la semántica que calculó sus valores, la actual, también el de una revisión antigua. `adopt_semantics` crea una revisión con el cambio de ajuste `semantics`, que `apply_changes` aplica a `StoreState.header`.
- 2026-11-24 (paso 4 de M4): las revisiones de una variante tienen ids propios (1, 2, 3…) y la misma forma que las de la línea principal (changeset neto, semántica, operaciones); SQLite las guarda en `variant_revisions` y `variant_changes`. `Backend` añade `create_variant`, `variants`, `append_variant_revision` (CAS sobre el head de la variante) y `variant_revisions`. El tag `head` queda prohibido.
- 2026-11-24 (paso 5 de M4): `Revision.base` es, en una revisión de una variante, la revisión de la línea principal sobre la que se hizo (`None` en la línea principal). `Entity.OVERRIDE` (solo en variantes) suelta un override: la clave es un `Ref` o una `TableKey`, `before` el override y `after` `None`; la operación es `RESET`. `Backend.create_variant(variant, revision=None)` persiste la variante con su primera revisión de una vez. SQLite añade `variant_revisions.base` y guarda un override con su tipo (`{"kind": "parameter" | "table", …}`), porque `aero.alas` puede nombrar una tabla o un parámetro. El roadmap añade el paso 7 (tags de variantes y `variant.at(n)`): los montajes pasan al paso 8 y la CLI al 9.
- 2026-11-24 (paso 6 de M4): operaciones `PROMOTE` (objetivo: la variante; detalle: `head`, su revisión promovida) y `MATERIALIZE` (objetivo: el namespace; detalle: `variant` y `head`). `VariantRecord.archived` y `Backend.archive_variant`; `append_variant_revision` rechaza una variante archivada.
- 2026-11-25 (paso 7 de M4): **tags de variantes** con `variant.tag(name, *, message, author)` (ADR-0007); `store.tag` pierde `variant=`, para que haya una sola forma. Un tag de variante tiene `Tag.variant`, `Tag.revision` = la revisión de la variante (sus ids) y un campo nuevo `Tag.base` = la revisión de la línea principal que leía (`None` en la línea principal). Congela lo mismo que uno de la línea principal: valores, semántica y versión del paquete. **Un único espacio de nombres** para todos los tags, con las mismas reglas: un nombre identifica un estado congelado en todo el store (baselines de cosmoSys, CLI). `store.at(nombre)` lee cualquier tag y `store.diff` compara tags de líneas distintas; `RevisionView` añade `variant` y `base_revision` y pasa a `cosmovars.overlay`, porque `Variant.at` la devuelve. `Backend.read_tag(name)` da las definiciones de un tag: memoria y SQLite las reconstruyen del historial (la base con el overlay de la revisión, `tag_state`); jsonfile las guarda en `tags/<nombre>.json`, que añade `variant` y `base`, y `read(n)` ignora los tags de variante. SQLite: `tags(name, revision, variant, base, tag)`, sin clave ajena en `revision` (es de su línea) y con ella en `variant` y `base` (regenerar los stores anteriores). `adopt_semantics` informa también de los tags de variantes.
- 2026-11-25 (paso 8 de M4): **montajes en el changeset** (ADR-0015). `Entity.MOUNT`: la clave es el nombre del montaje y `before`/`after` su `MountRef` (`None` si no existe); va primero en el changeset. La copia del origen se registra con cambios `TABLE` y `PARAMETER` corrientes bajo el namespace del montaje. Los overrides del anfitrión usan `Entity.OVERRIDE` generalizado: `before`/`after` son el override o `None`, así que un montaje también los crea y los cambia (en las variantes `after` sigue siendo siempre `None`). Orden del changeset: montajes, tablas que aparecen, parámetros, parámetros de la copia y overrides, tablas que desaparecen y ajustes. Operaciones `MOUNT` y `UPDATE_MOUNT` (objetivo: el montaje; detalle: `track` y `revision` del origen). `StoreState.mounts` (nombre → `MountState(ref, overrides)`) y `apply_changes` los aplica. SQLite: tabla `mounts(name, mount)` con la referencia y los overrides en JSON, la copia en `tables`/`parameters`, y checkpoints con `"mounts"`; el `before` de un override guarda su tipo y `after` puede no ser nulo (regenerar los stores anteriores). jsonfile: `mounts/<nombre>.json` con la referencia, la copia (`tables`, nombres relativos al montaje) y los overrides; `tables/` no incluye lo montado. `revert` de una revisión con un cambio `MOUNT` da `ModelError`.
- 2026-11-26: en `jsonfile` los tags se leen solo por nombre y su número de revisión es informativo, porque el head es local a cada copia (ADR-0009).
