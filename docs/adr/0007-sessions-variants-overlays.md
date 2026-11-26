# ADR-0007: Sesiones, variantes, overlays copy-on-write y commit

- **Estado**: Accepted (2026-11-02); `materialize()`, decidido el 2026-11-24 (paso 6 de M4), se retiró el 2026-11-26
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-OVL-001…014, REQ-CON-003

## Contexto
La spec pide: (a) que un usuario pueda editar, evaluar e iterar sin penalizar a otros, quizá con tablas temporales por sesión y commit; (b) tablas de exploración que referencian a otra tabla y solo guardan lo nuevo o modificado (overlay / copy-on-write). La spec pide explícitamente iterar este concepto antes de diseñar.

## Decisión
Dos conceptos explícitos en la API pública — **`Session`** y **`Variant`** — implementados sobre un mecanismo común interno, el **`Overlay`**.

### Overlay (mecanismo común)
- Tiene una **revisión base** y un conjunto de cambios (`set`, `delete`, `create table`…) respecto a esa base.
- La lectura resuelve primero en el overlay y, si no, en la base (copy-on-write transparente).
- Mantiene su propio grafo y snapshot derivados (evaluación incremental sobre el snapshot de la base).
- Operaciones comunes: `set/delete/...`, `evaluate`, `diff()` (definiciones y valores vs base).
- Granularidad: parámetro (no tabla completa).

### Session
- **Opcional**: un script puede escribir directamente en el store (cada escritura es un commit implícito, sin conflictos posibles). Las sesiones son para aislamiento y multiusuario.
- Efímera. En librería: context manager (`with store.session() as s:`); salir sin commit equivale a `discard()`. En servicio: TTL por inactividad configurable (p.ej. 8 h) y la sesión pertenece al token que la crea.
- Puede crear y borrar tablas, no solo parámetros.
- `commit(message, on_conflict=...)`, `discard()`, `save_as_variant(name)`.
- **Commit optimista**: si `base == head`, se aplica; si `head` avanzó, se comprueba si los parámetros tocados fueron modificados en `(base, head]`. Sin solapamiento → rebase automático y commit; con solapamiento → se aplica la política `on_conflict`.

### Dos capas: núcleo determinista e interacción fuera del núcleo
Acordado el 2026-11-02:

- **Núcleo (librería)**: solo operaciones **deterministas**, nunca un ciclo de revisión. Un script no debe depender de una intervención humana.
  - `on_conflict="fail"` (por defecto): lanza `ConflictError` con la lista de conflictos; el script decide.
  - `on_conflict="ours"` (gana la sesión) / `"theirs"` (gana la base).
  - Rebase automático cuando no hay solapamiento.
  - Primitivas para construir la interacción en otras capas: `diff()`, `conflicts()`, `apply(resolution)`.
  - El commit devuelve un **informe** (valores que cambiaron respecto a lo que la sesión veía, efectos del rebase); consultarlo es opcional. Política `strict` de ADR-0005, que manda: por defecto la del store (`commit(strict=None)`); `True` rechaza el commit si introduce algún error **nuevo** (no presente en el head antes del commit).
- **Interacción (API, UI, CLI)**: revisión y resolución conflicto a conflicto, construida sobre las primitivas.
  - API: `GET /sessions/{s}/conflicts`, `POST /sessions/{s}/commit?on_conflict=…`, `POST /variants/{v}/promote`.
  - UI: vista de diff y resolución parámetro a parámetro.
  - CLI con vocabulario tipo git, **no interactiva por defecto** (falla con código de salida y lista de conflictos); modo `--interactive` como mejora posterior. Las sesiones son efímeras en memoria y no sobreviven entre invocaciones, así que **no hay comando `cosmovars session`**: la CLI escribe directamente (una revisión por comando), importa hojas (una sesión dentro de un mismo comando) y gestiona variantes, que sí persisten:
    ```bash
    cosmovars set proyA.cvstore chasis.largo "1250[mm]" -m "alargar chasis"
    cosmovars import proyA.cvstore chasis.ods --on-conflict fail
    cosmovars variant promote ligero --on-conflict ours
    cosmovars log
    cosmovars tag v1.0-PDR
    ```

### ¿Por qué no git por debajo?
- git trabaja con líneas de fichero, no con parámetros: sus conflictos no conocen el grafo ni los valores resultantes.
- Requiere el binario de git en el despliegue y no funciona en pyodide.
- En el servicio multiusuario habría que orquestar git (worktrees, locks) por sesión: más complejo que un historial propio, donde detectar conflictos es una intersección de conjuntos.
- git **sí** encaja en modo librería con ficheros: tablas en JSON diff-friendly dentro del repositorio del usuario (ADR-0008, ADR-0009), sin código de cosmovars.

### Variant
- Persistente y con nombre (escenario de exploración).
- **Abarca varias tablas**: el overlay es del store, no de una tabla; una variante puede modificar parámetros de cualquier número de tablas (acordado 2026-11-02).
- Puede **seguir** la base (`track="head"`, **por defecto**: ve cambios nuevos de la base salvo lo que sobrescribe) o **anclarse** a una revisión/tag. El snapshot de la variante indica de qué revisión de la base procede cada valor.
- Se edita abriendo una sesión sobre la variante (`variant.session()`), cuyo commit actualiza la variante, no la línea principal.
- **Historial propio**: cada commit sobre una variante genera una revisión de la variante (ADR-0008).
- **Parámetros huérfanos**: si la base borra un parámetro que la variante sobrescribe, el override sigue vivo como parámetro propio de la variante, marcado como *huérfano* (aviso visible en `diff()`, API y UI). Nunca se pierde nada en silencio.
- **Un solo nivel**: no hay variantes de variantes (por ahora). El diseño no lo impide.
- Dos formas de "consolidar" una variante:
  - `promote(on_conflict=...)`: aplica los cambios de la variante a la línea principal, con las mismas reglas de conflicto que un commit. La variante puede archivarse después.
  - *(Retirado el 2026-11-26; ver el historial.)* `materialize(...)`: crea **tablas nuevas e independientes** en la línea principal copiando las tablas base y aplicando los cambios de la variante. El resultado deja de ser un overlay: ya no sigue a la base. Se apoya en **namespaces** (ADR-0010): `variant.materialize(namespace="ligero")` crea `ligero.chasis`, `ligero.materiales`…, manteniendo los nombres de tabla; las referencias entre tablas copiadas se resuelven solas por la regla relativa, sin reescribir expresiones.

```text
head: r12 ──────────────────────▶ r13 ─────────────▶ r14
          ▲                        ▲                  ▲
   Session alice (base r12)   commit {chasis.largo}   │
   Session bob   (base r12) ── commit {motor.par}: no solapa → rebase ┘

Variant "ligero" (track=head): overlay {materiales.densidad = 2.7[g/cm**3]}
   → lee r14 + su overlay
```

## Alternativas consideradas
### A. Copias completas de tablas por sesión
- Pros: simple.
- Contras: duplica datos; pierde la herencia transparente que pide la spec; difícil de fusionar.

### B. Locks pesimistas por tabla durante la edición
- Pros: sin conflictos.
- Contras: bloquea a otros usuarios; malo para exploración larga.

### C. Ramas tipo git completas (merge 3-way)
- Pros: potencia máxima.
- Contras: complejidad alta; a esta escala el conflicto por parámetro basta. Se deja como evolución (ADR-0008).

### D. Un único concepto `Workspace`
- Pros: un solo término.
- Contras: menos explícito; descartado en ADR-0002.

## Consecuencias
- Sesiones y variantes comparten implementación (`Overlay`) y gran parte de los tests.
- Una variante que "sigue" la base puede cambiar de valor sin que el usuario la edite (porque cambió la base): debe quedar claro en UI/API.

## Alcance por hito
- **M1**: escrituras directas (commit implícito, una revisión por escritura) y agrupadas con `update()`/`transaction()`; no dependen del overlay.
- **M3**: sesiones, rebase automático, políticas `fail`/`ours`/`theirs`, `diff()`, `conflicts()`, informe de commit, import de hojas con `--on-conflict` en la CLI.
- **M4**: variantes (seguir/anclar, historial, huérfanos), `promote()`, `materialize()`, comandos CLI de variantes, log y tags.
- **M5/M6**: resolución interactiva en API/UI. CLI `--interactive` como mejora posterior.

## Preguntas abiertas
**Aplazado hasta M4** (acordado 2026-11-02). Propuestas iniciales:
- `materialize()` multi-tabla. Con namespaces (ADR-0010) quedan resueltos los nombres (se mantienen dentro del namespace) y las referencias cruzadas (resolución relativa, sin reescritura). Queda por decidir:
  - qué tablas se copian: solo las tocadas (`include="touched"`; las demás se siguen resolviendo en la raíz, de la que el resultado sigue dependiendo) o también todas las referenciadas (`include="closure"`, resultado totalmente independiente).
  - **Resuelto**: las tablas afectadas (2026-11-23) y el resto de detalles el 2026-11-24 (paso 6 de M4, ver el historial).

## Historial de acuerdos
- 2026-11-02: nomenclatura `Session`/`Variant`/`Overlay` (ADR-0002).
- 2026-11-02: núcleo determinista (`on_conflict`), interacción en API/UI/CLI; no usar git por debajo.
- 2026-11-02: variantes con `track="head"` por defecto o ancladas; huérfanos se conservan con aviso; historial por variante; sin variantes de variantes; ciclo de vida de sesiones (context manager, TTL, tablas, `save_as_variant`).
- 2026-11-02: `promote()` en v1 y nueva operación `materialize()` para convertir una variante en tablas nuevas independientes.
- 2026-11-02: una variante puede abarcar varias tablas; los detalles de `materialize()` multi-tabla se deciden en M4.
- 2026-11-02: `materialize()` se apoya en namespaces de un nivel (ADR-0010).
- 2026-11-02: confirmado que cada escritura directa es una revisión; se agrupan con `update()`/`transaction()`, sin agrupación automática.
- 2026-11-03: `strict` del commit según ADR-0005 (errores nuevos; por defecto la política del store).
- 2026-11-03: las escrituras directas y `update()`/`transaction()` pasan a M1 (REQ-OVL-007, REQ-VER-005).
- 2026-11-03: sin comando `cosmovars session`; la CLI usa escrituras directas (`set`), import de hojas y variantes.
- 2026-11-22 (inicio de M3): el overlay guarda la **definición completa** de cada parámetro que toca (granularidad parámetro, sin fusión por campo; ampliable después). Los conflictos se detectan **a tres bandas por definición**: la sesión guarda su base publicada fijada y hay conflicto en `ref` si la sesión lo tocó y su definición en el head ya no es igual a la de la base. No hace falta historial del backend (vale para `jsonfile` y ediciones a mano); un cambio deshecho en el head no es conflicto.
- 2026-11-22 (M3, paso 2): commit con el head movido.
  - **Rebase aplicando las definiciones finales** de la sesión sobre el head, no repitiendo sus operaciones. Un renombrado no reescribe las referencias añadidas en el head después de la base: quedan en error, visibles en `CommitReport.new_errors` (y `strict=True` lo rechaza).
  - **Tablas** siguen la misma regla a tres bandas (las unidades por defecto no se editan en una sesión, así que no entran en conflicto). Además, una tabla está en conflicto si un lado la borra y el otro cambió parámetros suyos desde la base. `Conflict.entity` (`Entity` de `Change`) dice si es un parámetro o una tabla. Resolución por tabla: `ours` aplica lo de la sesión (borrar la tabla con todo, o recrearla con los parámetros de la sesión); `theirs` deja la tabla como en el head y descarta lo que la sesión hizo en ella.
  - **El mismo cambio en los dos lados no es conflicto** y no se escribe.
  - **`conflicts()`** se calcula contra el head actual en cada llamada. **`apply({ref: "theirs"})`** hace que la sesión adopte lo del head (ve lo que se publicará); **`apply({ref: "ours"})`** anota la versión del head vista: si el head la vuelve a cambiar, el conflicto reaparece. `commit(on_conflict=…)` aplica la política a los conflictos que queden.
  - **Un bloqueo puesto en el head prevalece**: `ours` no pisa un parámetro bloqueado (o cambiado estando bloqueado) en el head desde la base; el commit lanza `LockedParameterError`.
- 2026-11-22 (M3, paso 3): `CommitReport.changed_values` compara **lo que veía la sesión con lo que quedó publicado**: solo los efectos del rebase (cambios del head que afectan a la sesión y lo que `theirs` descartó); vacío sin rebase. Misma forma que `Diff.values`: `ref → (antes, después)`, cambiado si difiere el valor, la unidad o el estado de error; `None` en el lado donde no existe.
- 2026-11-22 (M3, paso 4): **una sesión se puede usar desde varios hilos**: `commit()`, `diff()`, `conflicts()` y `apply()` toman el lock de la sesión (siempre antes que el del store), y el commit la cierra de forma atómica: una escritura que llega después lanza `ModelError`, nunca se pierde en silencio. **`store.session()` espera a que termine una `transaction()` de otro hilo** (copia el estado de trabajo); copiar desde el publicado exigiría publicar el grafo, y se puede hacer más adelante sin cambiar la API.
- 2026-11-22 (M3, paso 5): **la sesión evalúa de forma perezosa**: sus escrituras acumulan lo cambiado y se evalúa en la siguiente lectura de valores (`value`, `unit`, `snapshot`, `diff`) o cuando el commit lo necesita. Lo que se lee siempre está al día; varias escrituras seguidas se evalúan de una vez, como en una transacción (100 literales del store denso: 10 s antes). Un commit sin rebase publica los valores ya evaluados en la sesión (fuera del lock del store), sin reevaluar: 100 literales del denso, 0,70 s en sesión frente a 0,60 s en transacción. Principio: las sesiones tienen que ser baratas o no se usarán. Queda el coste de abrirla, proporcional al store (copia de diccionarios y grafo): 0,2 ms con 300 parámetros, 4 ms con 3020, 21 ms con 10 040.
- 2026-11-23 (inicio de M4):
  - **`materialize()` no es un merge** (eso es `promote()`): crea en una revisión de la línea principal copias de tablas en un namespace nuevo, con las definiciones que ve la variante; no toca las tablas originales ni la variante. Copia las tablas **afectadas** (tocadas y sus dependientes, transitivamente), un único modo: `include="closure"` y `"touched"` desaparecen. Lo no tocado sigue siendo común a las dos versiones; la independencia total ya la dan un tag, una variante anclada o un store copiado. La copia es por tabla, así que los parámetros no tocados de una tabla copiada dejan de seguir a la original. Dónde van las copias y cómo se reescriben sus referencias: ADR-0020.
  - **Procedencia en variantes**: sin campo nuevo en `ResolvedValue`. Un snapshot de la variante se evalúa sobre una única revisión de la base, que el snapshot indica; `diff()` dice qué está sobrescrito. `Origin` queda para los montajes.
  - Una variante puede tocar cualquier parámetro, también los de namespaces y montajes; `promote()` no tiene restricciones de estructura.
- 2026-11-24 (paso 4 de M4, V1–V10):
  - **Escrituras directas en una variante**, como en el store: cada escritura que cambia algo es una revisión de la variante, con ids propios (1, 2, 3…), y nunca de la línea principal. `variant.session()` llega en el paso 5 y sigue siendo la forma de agrupar y aislar cambios.
  - **`store.create_variant(name, *, track="head", message, author)`** crea (nombre ocupado sin distinguir mayúsculas → `ModelError`) y **`store.variant(name)`** solo obtiene (`ModelError` si no existe): obtener-o-crear convertía una errata en una variante vacía persistida. `variants()` da los nombres ordenados. Nombres con las reglas de los tags, en su propio espacio.
  - **El overlay guarda las entidades tocadas** (definición completa de cada parámetro o su borrado; tablas creadas, descritas o borradas) con su versión en la variante. Un override lo sigue siendo aunque acabe igual que la base: una base que se mueve no lo recupera. Quitar un override es del paso 5.
  - **Evaluación**: la variante vive en un store privado (la base más el overlay). Anclada a una revisión o a un tag, la base se evalúa una vez (las definiciones de la revisión del tag, no sus valores congelados). Siguiendo el head, en la primera lectura tras un cambio del head **avanza de forma incremental**: aplica lo que el head cambió salvo lo sobrescrito y reevalúa desde sus propios valores, así que cuesta lo que la escritura en la base que lo provocó (medido en el store denso: 4 / 199 / 1101 ms con 320 / 3020 / 10 070 parámetros frente a 5 / 202 / 1148 ms de la escritura). Reconstruir desde la base reevaluaba todo lo que depende de los overrides (372 ms con 3020). `snapshot().revision` y `base_revision` son la revisión de la base; `head`, la última de la variante.
  - **Persistencia**: memoria en el backend; SQLite con `variants(name, variant)` (JSON con `track`, metadatos, head y overlay), `variant_revisions` y `variant_changes`; jsonfile con `variants/<nombre>.json`, sin historial. Escrituras con compare-and-swap sobre el head de la variante. En jsonfile, una variante anclada a una revisión guarda las definiciones de esa revisión (que tiene que ser el head o tener un tag), como los tags.
  - Sin borrar variantes ni cambiar su `track` en el paso 4: lo primero se decide con `promote` y el archivado (paso 6); lo segundo, cuando haga falta.
  - Reglas del store: las revisiones de la variante registran la semántica y no se admiten escrituras con la semántica fijada no disponible (ADR-0016); política `strict` del store; las unidades por defecto no se editan en una variante.
  - Cuando la base borra algo que la variante sobrescribe, el override se conserva y su tabla sigue en la variante; un renombrado en la base no reescribe los overrides. `orphans()` y `Diff.orphans` llegan en el paso 5.
- 2026-11-24 (paso 5 de M4, W1–W7):
  - **`variant.session()`**: una sesión sobre el store privado de la variante; su commit es una revisión de la variante. Los conflictos son a tres bandas contra el estado de la variante en el commit, que incluye lo que cambió el head si la variante lo sigue (el commit la pone al día primero) y las escrituras directas en la variante. Mismos `on_conflict`, `conflicts()` y `apply()` que en el store. Una sesión de una variante no se guarda como otra variante (`ModelError`).
  - **`Session.save_as_variant(name, *, track="head", message="", author=None)`** es atómico: evalúa la variante en memoria, aplica la política `strict` del store y persiste la variante con su revisión 1 de una vez (`Backend.create_variant(record, revision)`). Los cambios de la sesión sobrescriben su base aunque esta se haya movido (no hay conflictos: eso es una variante), salvo un parámetro bloqueado en la base desde que empezó la sesión (`LockedParameterError`). Si se rechaza, la sesión sigue abierta; si no, se cierra. Sin cambios, crea la variante vacía.
  - **`variant.log(*, limit=None)`**, lo más nuevo primero; en jsonfile, `ModelError` (el historial es el de git). Cada revisión de una variante guarda en `Revision.base` la revisión de la línea principal sobre la que se hizo.
  - **Huérfanos**: `orphans()` da, ordenados, los overrides con definición de parámetros que la base ya no tiene (borrados o renombrados allí) y que la variante no creó; `VariantOverlay.added` recuerda los que creó (no existían cuando los escribió por primera vez). `variant.diff()` los da en `Diff.orphans`.
  - **Quitar un override**: `variant.reset(ref)` y `variant.reset_table(name)` (que suelta también los overrides de los parámetros de la tabla). Cada uno es una revisión de la variante con cambios `Entity.OVERRIDE` y la operación `RESET`; la entidad vuelve a seguir la base o desaparece si la base no la tiene. Lo que no está sobrescrito da `ModelError`, y `reset` de un parámetro de una tabla que la variante borró remite a `reset_table`.
  - Una tabla que la variante borra sigue borrada aunque la base le añada parámetros (corregido al avanzar sobre un head nuevo).
  - Los tags de variantes y `variant.at(n)` se aplazan a un paso nuevo (7), antes de los montajes.
  - Siguen las reglas del store: sin escrituras con la semántica fijada no disponible, política `strict` del store (la que tenga en cada momento), unidades por defecto no editables y ninguna sesión de variante dentro de una transacción.
- 2026-11-24 (paso 6 de M4, X1–X8):
  - **Ancestros**: el overlay guarda, para cada parámetro y tabla sobrescritos, la versión de la base que sustituyó cuando la variante lo escribió por primera vez (`VariantOverlay.ancestors` y `table_ancestors`; `None`: lo creó la variante). Sustituye a `added` (un parámetro creado es el de ancestro `None`, y un huérfano el de ancestro que la base ya no tiene). `reset` lo suelta junto con el override. Vale para jsonfile, que no tiene historial.
  - **`promote(message, *, on_conflict, strict, author)`** aplica **solo los overrides sobre el head actual** en una revisión de la línea principal: es el commit de una sesión cuya base es el head con los ancestros, así que hay conflicto donde el head cambió una entidad desde que la variante la sobrescribió, con las reglas del commit (`on_conflict`, `strict`, un bloqueo del head prevalece). Una variante anclada no deshace lo que el head hizo después de su revisión. Un huérfano es un conflicto (el head lo borró). Operación `PROMOTE` con la revisión de la variante promovida. Sin overrides no publica nada.
  - **`variant.conflicts()`** da los conflictos que encontraría `promote` ahora. Sin resolución uno a uno en M4 (`reset(ref)` equivale a quedarse con lo del head); una sesión de promoción con `apply()` puede llegar con la API o la UI (REQ-OVL-009).
  - **La variante no cambia al promoverla.** `variant.archive()` la archiva: sigue legible con su historial, no admite escrituras (directas, sesiones, `reset`; `ModelError`), sí `promote`, y conserva su nombre. `store.variants()` la omite y `store.variants(archived=True)` la incluye. Sin borrar ni desarchivar en M4.
  - **`materialize(namespace, *, message, strict, author)`**: copia en una revisión de la línea principal las tablas afectadas: las sobrescritas, las de sus parámetros sobrescritos y las que dependen de ellos en el grafo de la variante, transitivamente; no las que la variante borró, sí las que conserva por un huérfano. Las copias llevan la definición completa (`locked` incluido) y conservan su ruta bajo el namespace, que puede ser anidado y no puede existir. Una referencia se reescribe solo si deja de apuntar a su destino: a una tabla copiada, la copia; a cualquier otra, la original en forma absoluta (`root.…`). Las tablas no copiadas siguen siendo comunes: con una variante anclada, las copias leen su valor del head. Operación `MATERIALIZE` con el nombre y la revisión de la variante. Los montajes llegan con el paso 8.
  - Siguen las reglas del store: ni `promote` ni `materialize` dentro de una transacción, ni con la semántica fijada no disponible.
- 2026-11-25 (paso 7 de M4, Y1–Y12):
  - **`variant.at(n)`** da una `RevisionView` de solo lectura de la revisión `n` de la variante (sus ids), con `variant` y `base_revision`. Muestra el overlay de esa revisión sobre la revisión de la línea principal en la que se hizo (`Revision.base`), no sobre la que lee ahora: es el estado que se vio al escribirla. En una variante anclada coinciden; en una que sigue el head, `variant.at(variant.head)` difiere de la variante si el head se movió después. `snapshot().revision` es la de la base, como en la variante.
  - El overlay de la revisión `n` se reconstruye en el núcleo aplicando los cambios de sus revisiones desde la primera (`overlay_of`), sin método nuevo de backend ni checkpoints: un overlay nunca pasa de las entidades que toca. Las definiciones son las de la base con el overlay encima (`overlay_state`, las mismas reglas que el store privado), evaluadas desde cero; si `n` es el head y la base no se movió, se copia el store privado ya evaluado. Se evalúa con la semántica que registró la revisión; si no está disponible, con la actual y `SemanticsUnavailableWarning`. En jsonfile, `at(n)` lanza `ModelError` (sin historial, como `log()`).
  - **`variant.tag(name, *, message, author)`** etiqueta la variante tal como se lee ahora: su head sobre la base que lee (siguiendo el head, primero se pone al día). Sin `revision=`: en una variante que sigue el head, etiquetar una revisión antigua no coincidiría con lo que se ve; se puede añadir después. Una variante sin revisiones no se etiqueta (`ModelError`, se etiqueta la base con `store.tag`). Un tag no es una escritura: una variante archivada se puede etiquetar. Los tags de variantes comparten espacio de nombres con los de la línea principal (ADR-0008).
  - Los tags de variante se leen con **`store.at(nombre)`**, la única forma de leer un tag; `variant.at` acepta solo ids. Así `store.diff("v1", "ligero-v1")` compara escenarios. `store.tags()` los da todos (`Tag.variant` dice la línea); no hay `variant.tags()`.
  - **Sin variantes de variantes**: una variante no se ancla a un tag de variante (`ModelError`).
  - `variant.diff(a, b)` entre revisiones de una variante se aplaza: ningún requisito lo pide, `log()` da los cambios de cada revisión y entre estados etiquetados basta `store.diff`.
- 2026-11-25 (paso 9 de M4, C1–C16): **CLI de versionado**. Los comandos con varias acciones llevan un verbo antes del store (`cosmovars variant promote proyA.sqlite3 ligero --on-conflict ours`, `cosmovars tag create proyA.sqlite3 v1.0-PDR`); el ejemplo de la sección de interacción, sin store, era ilustrativo. Revisiones escritas `r42` y tags por su nombre; salida solo en texto; códigos 0/1/2/3, con 3 para los conflictos de `revert`, `variant promote` y `mount update` y 2 para un rechazo de `strict`. Se escribe en una variante con `set --variant` (una revisión de la variante, con una sesión por dentro) y se suelta un override con `variant reset`; `--author` solo donde la API lo acepta. Sesiones, `save_as_variant`, `conflicts()`/`apply()` y el modo `--interactive` siguen fuera de la CLI.
- 2026-11-26: en `jsonfile` una variante se ancla solo a `head` o a un tag, no a un número de revisión, y su fichero ya no guarda la copia `base` (ADR-0009).
- 2026-11-26 (revisión de arquitectura del 2026-11-25, §9.4, antes de 0.1.0): **se quita `materialize()`** de la API, de la CLI (`variant materialize`), de `OperationKind` (`MATERIALIZE`) y de los requisitos (REQ-OVL-013). Congelar una variante ya está cubierto: anclarla a un tag congela su base, `variant.tag()` congela el estado combinado y `variant.archive()` impide más cambios. `materialize` solo añadía la copia desconectada que las variantes quieren evitar. Para congelar se documenta "etiquétala y archívala"; cambiar el anclaje de una variante (`variant.update_track(track)`) queda para después de 0.1.
