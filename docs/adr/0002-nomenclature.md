# ADR-0002: Nomenclatura del modelo

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-PAR-001…008, REQ-OVL-*

## Contexto
La spec usa indistintamente *constantes, parámetros, valores*. Necesitamos términos estables para código, API y documentación. Ver [glosario](../glossary.md).

## Decisión
- **Proyecto/paquete**: `cosmovars` (el nombre era tentativo; se mantiene). "vars" actúa como término paraguas.
- **Elemento base**: `Parameter`. Un único concepto editable.
- **Constantes**: no son un tipo ni un `kind`; una constante es un `Parameter` cuya expresión es un literal y con `locked=True`. Las constantes físicas universales (g₀, c, h…) no se definen en tablas: las aporta la librería en la tabla reservada `const` de la raíz (ADR-0003, ADR-0010); el catálogo depende de ADR-0004.
- **Definición**: siempre una expresión (texto); un literal es una expresión sin referencias (ADR-0003). No hay tipos `Literal`/`Definition` separados.
- **Valor calculado**: `ResolvedValue` (valor, unidad, estado, error), agrupado en un `Snapshot` inmutable. Es visible en la API (type hints, docs) pero rara vez se escribe; para el caso habitual se ofrece el atajo `store.value(ref)`, que devuelve directamente el valor/cantidad y lanza excepción si el parámetro está en error. En el servicio solo se exponen sus campos (`value`, `unit`, `status`, `error`). Alternativas descartadas: `Value` (ambiguo con el literal), `Result` (genérico), `EvaluatedValue` (equivalente, más largo).
- **Agrupación**: `Table`; el conjunto de tablas con grafo e historial común es el **`Store`**. Se descarta `Database` porque se confunde con el backend de persistencia (SQLite, etc.), y `Project` porque colisiona con los proyectos de Redmine.
- **Edición aislada**: dos términos explícitos en la API pública, aunque compartan implementación:
  - **`Session`**: efímera, edición/evaluación aislada hasta `commit` o `discard`.
  - **`Variant`**: persistente y con nombre (tabla/escenario de exploración).
  - Ambas se apoyan en un mecanismo común interno, el **`Overlay`** (copy-on-write sobre una revisión base). Ver ADR-0007.

### Bloqueo de parámetros (acordado 2026-11-02)
- `locked=True` hace del parámetro una constante: `set`, `delete` y `rename` lanzan `LockedParameterError` (`rename` también, porque reescribe referencias en otras tablas).
- Desbloquear es un acto explícito y trazable: `store.lock(ref)` / `store.unlock(ref)`, cada uno registrado como cambio propio (`ChangeKind.LOCK`) en el historial.
- Un parámetro `locked` de un store montado no se puede sobrescribir en el anfitrión (ADR-0015).

### Tipos de dato: sin `Fraction`, `Decimal` ni `complex` (acordado 2026-11-02)
`ParamType` se mantiene en `float`, `int`, `str`, `bool`:
- `Fraction`: la exactitud se pierde en cuanto interviene una función o un factor de conversión de unidades, y cambiaría la semántica de `a / b` entre enteros.
- `Decimal`: no se mezcla con `float` y tiene un contexto de precisión global que comprometería la reproducibilidad; los backends de unidades apenas lo soportan.
- `complex`: rompe comparaciones y `min`/`max`, requiere `cmath` y no tiene representación en JSON. Queda como posible evolución si aparecen casos eléctricos (backlog).
Tolerancia e incertidumbre no son tipos sino campos del parámetro (ADR-0017).

### Acceso a tablas: nombres cualificados y vistas (acordado 2026-11-02)
- **Regla única**: un nombre es **relativo dentro de una tabla y cualificado en todo lo demás**, igual que en las expresiones.
  - Parámetros: `tabla.param` / `ns.tabla.param`.
  - Tablas: `tabla` / `ns.tabla`. `create_table`, `delete_table` y `rename_table` reciben el nombre cualificado (no hay argumento `namespace=`).
- **`TableView`**: `store.table("chasis")` (o `"ligero.chasis"`) devuelve una vista **viva** de la tabla en su espacio (store, sesión o variante); `create_table` también la devuelve.
  - Métodos con nombres relativos: `set`, `delete`, `rename`, `parameter`, `value`, `names()`.
  - Cada método solo antepone `tabla.` y delega en el espacio: no duplica lógica ni guarda estado.
  - Un nombre cualificado dentro de una vista es un error.
- **Sin `vista["largo"]`**: sería ambiguo (¿definición o valor?). Se usan `parameter()` y `value()`, como en el store. Los valores por nombre cualificado siguen en el `Snapshot`.
- Alternativas descartadas: solo nombres cualificados (repetitivo en scripts de una tabla); `store.table()` devolviendo el `Table` inmutable del modelo (no ayuda a escribir).

### Excepciones y avisos (acordado 2026-11-02)
- **Una sola convención** (PEP 8, como la stdlib): toda excepción termina en `Error` y todo aviso en `Warning` (`UnresolvedReferenceError`, `FeatureNotInstalledError`, `SemanticsUnavailableWarning`). La comprueban ruff (`N818`) y `tests/unit/test_errors.py` (los avisos, que ruff no cubre).
- Jerarquía con raíces `CosmovarsError` y `CosmovarsWarning`:
  ```text
  CosmovarsError
  ├── ExpressionError ── ExpressionSyntaxError, ExpressionNotAllowedError, ExpressionTooComplexError
  ├── EvaluationError ── UnitError, CycleError, UnresolvedReferenceError, UpstreamError
  ├── ModelError ─────── LockedParameterError
  ├── CommitError ────── ConflictError, StrictCommitError
  ├── HeadMovedError     (CAS del backend; el core reintenta, no es CommitError)
  ├── FormatVersionError
  ├── FormatNotSupportedError (también ValueError)
  ├── SheetError
  └── FeatureNotInstalledError (también ImportError)
  CosmovarsWarning ───── SemanticsUnavailableWarning, …
  ```
- Ninguna operación de cosmovars lanza excepciones genéricas (`ValueError`, `KeyError`…) por errores del usuario (acordado 2026-11-03): un formato desconocido o solo de exportación es `FormatNotSupportedError` (que sigue siendo un `ValueError`), un tag duplicado es `ModelError`, y la semántica no disponible avisa con `SemanticsUnavailableWarning` (ADR-0016).

### Avisos de un valor: `Notice` (acordado 2026-11-03)
- Los hallazgos no bloqueantes sobre un valor resuelto (límites, tolerancias…, ADR-0017) son **datos** del valor, no warnings de Python: no se emiten con `warnings.warn` ni se filtran. Se llaman **`Notice`** (con `code: NoticeCode` y `message`) y viven en `ResolvedValue.notices`, igual que el error vive en `ResolvedValue.error`.
- Así el sufijo `Warning` queda reservado, sin excepciones, a subclases de `CosmovarsWarning`.
- Alternativas descartadas: llamarlo `ValueWarning` sin ser un `Warning` (rompe la convención); convertirlo en subclase de `CosmovarsWarning` (los filtros de `warnings` no aplican porque la evaluación no emite avisos, ADR-0005, y las instancias de excepción se comparan por identidad, lo que rompe la igualdad de valores resueltos).
- Si `cosmovars check` u otra capa quisiera emitirlos como warnings de Python, los convertiría en ese momento sin cambiar el modelo.

### Validación de las definiciones (acordado 2026-11-03)
- `Parameter` solo valida lo que no depende del contexto: nombre (identificador no reservado, ADR-0003), que `str`/`bool` no lleven unidad y que tolerancia, incertidumbre y límites solo se usen en tipos numéricos (ADR-0017). Lanza `ModelError`.
- La sintaxis de la expresión y la validez de las unidades se comprueban en `set()` del espacio (store, sesión o variante), que conoce el `UnitSystem` del store: lanza `ExpressionError` o `UnitError` en el momento.
- Los cargadores (backends, import) no lanzan por una expresión o unidad rota: la definición se carga y el parámetro queda en error como valor (ADR-0005), para no impedir abrir un store.
- Motivo: las capas impiden que `model` importe `expr` o `units`, y la validez de una unidad depende del `UnitSystem` de cada store (unidades propias, backend), así que no se puede decidir al construir el objeto.
- `CommitError` agrupa todo commit rechazado sin publicar nada (commit de sesión, `promote`, actualización de montaje, import de hoja), para capturarlos con un solo `except`.

## Alternativas consideradas
### A. Tipos distintos `Constant`, `Parameter`, `Value`
- Pros: refleja literalmente la spec.
- Contras: la diferencia es solo de mutabilidad/definición; multiplica tipos y casos en API y formatos.

### B. `Variable` / `Var` (en línea con el nombre "cosmovars")
- Pros: coherente con el nombre del proyecto; familiar para programadores.
- Contras: en contexto CAD "parámetro" es el término habitual; "variable" sugiere mutabilidad arbitraria.

### C. `Datum` (como cosmoSys)
- Pros: continuidad con `csDatum`.
- Contras: en cosmoSys es texto libre sin semántica; reutilizar el nombre puede confundir.

### D. Campo `kind: constant|parameter`
- Pros: distinción visible y filtrable.
- Contras: sin reglas propias que lo justifiquen; `locked` basta.

### E. `Workspace` único para sesión y variante
- Pros: un solo término.
- Contras: menos explícito para el usuario; se prefiere nombrar los dos casos de uso.

### Nombres de proyecto evaluados
cosmotab, cosmoeq, cosmosheet, cosmopar, cosmoquant, cosmodim, cosmoform (libres en PyPI a 2026-11-02), cosmocalc (ocupado); cosmoval(s) descartado por proximidad a los "valis" de Valispace; `cosmoSys_*` reservado para el plugin Redmine (p.ej. `cosmoSys_Params`/`cosmoSys_Vars`).

## Consecuencias
- API: `store.table("chasis").value("largo")` (vista con nombres relativos), `store.snapshot()["chasis.largo"]` (→ `ResolvedValue`), `store.value("chasis.largo")` (→ valor), `store.session()`, `store.variant("ligero")` (creada antes con `store.create_variant("ligero")`).
- Formatos de fichero usan las mismas claves que el modelo (`parameters`, `expression`, `unit`, `locked`…).
- El servicio expone `/sessions` y `/variants` como recursos distintos.

## Preguntas abiertas
- Ninguna.

## Historial de acuerdos
- 2026-11-02: sin tipos `Fraction`, `Decimal` ni `complex`; `complex` al backlog.
- 2026-11-02: nombres relativos solo dentro de una `TableView`, cualificados en todo lo demás; operaciones de tabla con nombre cualificado.
- 2026-11-02: excepciones con sufijo `Error` y avisos con sufijo `Warning`, sin excepciones a la regla; base `CommitError` para commits rechazados.
- 2026-11-02: `lock()`/`unlock()` explícitos; un parámetro bloqueado rechaza `set`, `delete` y `rename`.
- 2026-11-03: `ValueWarning`/`WarningCode`/`ResolvedValue.warnings` pasan a `Notice`/`NoticeCode`/`ResolvedValue.notices`; nuevos `FormatNotSupportedError` y `SemanticsUnavailableWarning`; sin excepciones genéricas en la API.
- 2026-11-03: `Parameter` valida solo lo independiente del contexto; sintaxis y unidades en `set()`; los cargadores dejan las definiciones rotas como valores en error.
- 2026-11-03: `const` es una tabla reservada (no un namespace), ver ADR-0010.
- 2026-11-23: nombres cualificados en árbol (`aero.alas`, `aero.alas.masa`), ADR-0020.
- 2026-11-11: en `set()`, `None` conserva un campo y `""` lo borra (`unit`, `tolerance`, `uncertainty`, `min`, `max`); `set(meta=…)` sustituye los metadatos enteros, sin mezclarlos, y `Parameter.meta` es de solo lectura.
- 2026-11-22: `unit()` (store, sesión, variante y `TableView`) lanza la excepción del error de un valor en error, como `value()`. Antes devolvía `""`, y un parámetro declarado en `mm` y en error parecía no tener unidad. Se mantienen las dos convenciones: `None` en los datos (`Parameter.unit`, `ResolvedValue.unit`, `null` en JSON) y `""` en el acceso de conveniencia, que siempre devuelve `str`. Queda para cuando haga falta que `ResolvedValue.unit` conserve la unidad declarada de un valor en error (toca el motor).
- 2026-11-22: búsqueda (`find`, REQ-TAB-004; M2, paso 3):
  - `find(text=None, *, tags=())` devuelve las referencias cualificadas ordenadas como `Ref` (raíz primero). El texto se parte en palabras y cada una debe aparecer, como subcadena, en la referencia cualificada o en la descripción, sin distinguir mayúsculas ni acentos (`"presion"` encuentra `"presión"`); así `find("geom")` incluye toda la tabla `geom` y `find("geom.")` acota a ella. Los tags se exigen todos y exactos, y texto y tags se combinan con Y: cada criterio estrecha. Sin criterios, todos los parámetros. Un `str` en `tags` da `TypeError` (sería un conjunto de letras).
  - Sin más filtros (tabla, estado, `locked`) hasta que la UI de M6 diga cuáles hacen falta. Se descartaron la frase como una sola subcadena, distinguir acentos, glob/regex (otra sintaxis) y tags con O.
  - Lo implementa `Store`; en sesiones y variantes sigue el stub de `ParameterSpace` (M3).
  - CLI `cosmovars find <store> [texto] [--tag T]...`: imprime como `eval` (`ref = valor unidad`) y sale igual (1 si algún valor mostrado está en error); sin resultados, nada y 0.
- 2026-11-24 (paso 4 de M4): las variantes se crean con `store.create_variant(name, track=…)` y se obtienen con `store.variant(name)`, que ya no las crea (ADR-0007). Ningún tag se llama `head`: `track="head"` lo nombra.
