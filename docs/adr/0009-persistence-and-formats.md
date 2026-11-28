# ADR-0009: Persistencia e import/export

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-IO-001…013

## Contexto
La spec menciona CSV, YAML, JSON, quizá SQLite para persistencia, y CSV/Excel para import/export, distinguiendo si se exporta el snapshot evaluado o también las expresiones.

## Decisión
Separar **persistencia** (backend del store, con fidelidad completa) de **import/export** (intercambio, posiblemente con pérdida):

### Backends de persistencia (`cosmovars.backends`)
| Backend | Uso | Dependencia |
|---|---|---|
| `memory` | Tests, scripts efímeros | stdlib |
| `jsonfile` | **Formato canónico** en modo librería: un directorio por store con **un fichero por tabla** (ver estructura abajo); claves ordenadas, indentación estable, una línea por campo → diff-friendly en git | stdlib |
| `sqlite` | **Backend por defecto del servicio**; también en librería si se quiere historial sin git. Modo WAL, transacciones, historial (ADR-0008) | stdlib (`sqlite3`) |
| `postgres` *(futuro, extra)* | Opcional, para unificar operación (backups, monitorización) con el PostgreSQL que ya despliega `cosmoSys_deploy` | extra `postgres` (psycopg) |

Estructura de `jsonfile` (acordado 2026-11-02):
```text
proyA.cvstore/
├── .gitignore              # .local/ y .lock (desde 2026-11-26)
├── .local/head             # head de esta copia, fuera de git (desde 2026-11-26)
├── store.json              # cabecera: format_version, semantics, store_id, written_by (ADR-0016)
├── tables/
│   ├── chasis.json         # un fichero por tabla de la raíz
│   └── ligero/             # un subdirectorio por namespace (ADR-0010)
│       └── chasis.json
├── mounts/corp.json        # referencia fijada + copia de definiciones + overrides (ADR-0015)
├── variants/ligero.json    # overlay de la variante (ADR-0007)
└── tags/v1.0-PDR.json      # revisión + valores congelados + semántica + definiciones (ADR-0008)
```
Diffs y conflictos de git quedan localizados por tabla. Un fichero JSON único sigue disponible como **formato de export/intercambio**.

#### Papel de la base de datos (acordado 2026-11-02)
- La BD es el **registro persistente**, no el coordinador de concurrencia. El aislamiento multiusuario (sesiones/variantes) y la serialización de escrituras los hace el core (ADR-0006, ADR-0007); las lecturas se sirven del snapshot en memoria.
- **Contrato compare-and-swap**: `append_revision(expected_head, revision)` escribe la revisión (con sus cambios, `Change`) y avanza el head **solo si** el head persistido sigue siendo `expected_head`; si no, no escribe nada y lanza `HeadMovedError(actual=…)`. Todo en una operación atómica.
  - *Por qué, si el core ya tiene lock*: el lock solo protege dentro de un proceso. CAS protege frente a la CLI escribiendo mientras corre el servicio, dos instancias apuntando por error a la misma BD, cambios externos en ficheros JSON (`git pull`, edición manual) y un futuro PostgreSQL multi-proceso. Sin CAS, un commit podría pisar a otro en silencio.
  - *Si falla*: el core no publica nada (memoria intacta), recarga el head real y repite el rebase (ADR-0007): sin solapamiento reintenta; con solapamiento aplica `on_conflict`.
  - *Implementación*: SQLite con `BEGIN IMMEDIATE` → leer head → comparar → insertar → actualizar head → `COMMIT`. PostgreSQL con transacción y `SELECT … FOR UPDATE` (o `UPDATE … WHERE head = :expected`). `jsonfile`: el head es un **contador entero** guardado en `store.json` (como en los demás backends; cada escritura lo incrementa). Al cargar se calcula además una **huella del contenido** de los ficheros; al escribir se toma un fichero de bloqueo, se comprueba que el head y la huella no cambiaron (si alguien editó los ficheros a mano o hizo `git pull`, `HeadMovedError`) y se escribe mediante fichero temporal + renombrado atómico. Sin historial interno, `read(revision)` solo admite el head; otra revisión lanza `ModelError`.
  - Añadir un backend SQL servidor no cambia el core.
- **SQLite es suficiente** para la escala comprometida (un proceso, 10–20 usuarios, commits humanos de pocos por minuto, datos de megas). Requisito operativo: fichero en volumen local, nunca sobre NFS/SMB.
- **PostgreSQL** se añadiría como extra en un hito posterior si se prefiere unificar operación con cosmoSys; seguiría con un solo proceso de servicio. Multi-proceso / alta disponibilidad (coordinación en BD, `LISTEN/NOTIFY` para refrescar snapshots) solo si aparece la necesidad. MariaDB no aporta ventajas frente a PostgreSQL en este contexto.

### Formatos de import/export (`cosmovars.io`)
Dos modos:
- `definitions`: nombre, tipo, unidad, expresión (los literales usan la misma sintaxis, `1200[mm]`), tolerancia (`tol_upper`, `tol_lower`), incertidumbre, `min`, `max` (todas expresiones, ADR-0017), descripción, tags, locked. Al importar con valor y unidad en columnas separadas se construye `valor[unidad]`.
- `values`: nombre, valor resuelto, unidad, estado, campos resueltos de ADR-0017 y avisos (`notices`) (snapshot).

| Formato | definitions | values | Dependencia |
|---|---|---|---|
| CSV | import/export | export | stdlib |
| JSON | import/export | export | stdlib |
| **ODS** | import/export (expresión como texto) | export | **stdlib** (`zipfile` + `xml.etree`) |
| XLSX | import/export (expresión como texto) | export | extra `xlsx` (openpyxl) |
| YAML | import/export | export | extra `yaml` (PyYAML) |

Registro enchufable de formatos (ADR-0014).

### Hojas de cálculo: ODS como formato de referencia (acordado 2026-11-02)
LibreOffice es la herramienta de hoja de cálculo del ecosistema cosmoSys, que ya hace ida y vuelta con ODS (`cosmoSys/lib/cosmosys/ods_*.rb`). cosmovars adopta **ODS como formato de hoja de cálculo de referencia** y XLSX como alternativa opcional con **el mismo layout**.

- **ODS en el núcleo, solo stdlib**: un `.ods` es un zip con XML; se escribe y lee con `zipfile` y `xml.etree`. Sin extra, compatible con pyodide.
- **Layout común ODS/XLSX**:
  - Una hoja por tabla (nombre cualificado `ns.tabla`), columnas `name`, `expression`, `unit`, `type`, `tol_upper`, `tol_lower`, `uncertainty`, `min`, `max`, `description`, `tags`, `locked` y, solo informativas, `value`, `value_unit` (añadida el 2026-11-22), `status` y `notices` (`DEFINITION_COLUMNS`/`VALUE_COLUMNS` en `io/sheets.py`).
  - Hoja `cosmovars` (manifiesto): `format` (`cosmovars-sheet-v1`), `store_id`, `base_head`, `semantics`, `export_id`, `exported_at`, `written_by`.
  - Hoja de control `cosmovars_base` (oculta): definición base de cada fila en el momento de exportar.
  - Nunca fórmulas nativas: las celdas se escriben como texto o número (ver Consecuencias).
- **Robustez frente a LibreOffice** (lecciones de cosmoSys):
  - Al leer: expandir `table:number-columns-repeated` / `number-rows-repeated`, interpretar `text:s`, `text:line-break` y varios `text:p`, e ignorar celdas con fórmula (error en la fila).
  - Al escribir: `mimetype` como primera entrada, sin comprimir.
  - Fixtures reales guardados con LibreOffice en `tests/fixtures/`.
- **Importar una hoja = sesión con conflictos a tres bandas** (ADR-0007):
  - Para cada fila se compara la **base** (`cosmovars_base`), el valor **actual** en el store y el **propuesto** en la hoja.
  - Solo se aplican las filas con propuesto ≠ base.
  - Hay conflicto si actual ≠ base y propuesto ∉ {base, actual}; se resuelve con `on_conflict` (`fail` por defecto, `ours`, `theirs`), como cualquier commit.
  - La base viaja en el fichero, así que funciona con cualquier backend, incluido `jsonfile`, que no guarda historial.
  - Si el `store_id` del manifiesto no coincide con el del store, se rechaza salvo `force=True`.
  - Una hoja sin manifiesto (hecha a mano) se importa contra el head actual, sin detección de conflictos.
- El formato básico (export e import sin conflictos) llega en M2; el import como sesión con conflictos, en M3 junto con las sesiones.
- Para la detección de store equivocado, `StoreHeader` incorpora un `store_id` (UUID generado al crear el store).

Alternativas descartadas:
- **odfpy** (puro Python): API de DOM de bajo nivel; las celdas repetidas y `text:s` se siguen tratando a mano, así que aporta poco a cambio de una dependencia.
- **ezodf / pyexcel-ods3**: dependen de lxml (extensión C) y están poco mantenidos.
- **ODS como extra**: contradice que sea el formato de referencia del ecosistema.
- **Plantillas de usuario** (como `csExportTemplate.ods` de cosmoSys, con estilos propios): se aplaza; el layout generado es fijo en v1.

## Alternativas consideradas
### A. YAML como formato canónico
- Pros: muy legible, comentarios.
- Contras: no está en la stdlib; ambigüedades de tipos (`no` → false).

### B. SQLite también en modo librería
- Pros: un único backend.
- Contras: binario, no diff-friendly, peor para versionar con git.

### C. TOML canónico
- Pros: legible, `tomllib` en stdlib (lectura).
- Contras: escritura no está en la stdlib.

## Consecuencias
- El fichero JSON es la forma recomendada de guardar tablas en repositorios.
- **Ninguna hoja de cálculo (ODS o Excel) lleva fórmulas nativas** (decisión de principio, no solo de v1): abrirían una evaluación paralela no trazable. Se exportan los valores evaluados y la expresión como texto. Al importar, una celda con fórmula es un error de esa fila.
- Mantenemos un lector/escritor ODS propio (acotado al layout de cosmovars) y su batería de fixtures de LibreOffice.

## Historial de acuerdos
- 2026-11-22 (M3, paso 6): import de hojas a tres bandas.
  - Se comparan las **celdas editables como texto**, tal como las muestra la hoja (`RowChange` guarda celdas, no `Parameter`): una fila sin tocar es idéntica a su base. Una fila que escribe `150` donde el store ya tiene `150[mm]` cuenta como distinta.
  - **Una fila de la base que falta en la hoja borra el parámetro**, con la misma regla de conflictos (`theirs` lo conserva si el store lo cambió). **Una hoja de tabla que falta deja la tabla intacta** con `MissingSheetWarning`. Una hoja nueva crea su tabla.
  - **Store vacío o `force=True`**: la hoja va contra el head ignorando el manifiesto, como una hoja sin él.
  - Se ejecuta como **sesión**: `three_way()` da los cambios, la política se aplica a la hoja (`fail` lanza `ConflictError`) y las filas que quedan se escriben en una sesión sobre el head, con commit con el mismo `on_conflict` (cubre escrituras concurrentes). `apply_workbook` devuelve su `CommitReport`; los imports contra el head siguen con `transaction()` y devuelven `None`.
  - CLI: `cosmovars import … --on-conflict fail|ours|theirs` (`fail` por defecto); con conflictos, la lista a stderr y **código de salida 3**. `--on-conflict` en un fichero que no es una hoja con manifiesto se ignora con un aviso. Sin `--force` por ahora.
- 2026-11-02: SQLite por defecto en servicio; PostgreSQL como extra futuro; BD como registro persistente con contrato compare-and-swap.
- 2026-11-02: `jsonfile` con un fichero por tabla en un directorio por store.
- 2026-11-02: Excel sin fórmulas nativas, nunca; solo valores + expresión como texto.
- 2026-11-02: ODS como formato de hoja de cálculo de referencia, en el núcleo con stdlib; XLSX con el mismo layout como extra; importar una hoja es una sesión con conflictos a tres bandas y la base viaja en el fichero.
- 2026-11-03: columnas de tolerancia, incertidumbre, límites y avisos en los modos y en el layout de hojas (ADR-0017, REQ-IO-014); TOML retirado de la tabla de formatos (no salía de la spec ni de ninguna decisión; queda solo como alternativa C descartada); correcciones de nombres (`cosmovars.backends`, `append_revision(expected_head, revision)`).
- 2026-11-03: head de `jsonfile` = contador entero en `store.json` + huella del contenido para detectar ediciones externas; `read()` solo del head.
- 2026-11-21: detalle de `jsonfile` al implementarlo (M2, paso 1):
  - Abrir una ruta que no existe crea el store (`store.json` con head `null`); su directorio padre debe existir. Un directorio sin `store.json` se rechaza. La CLI nunca crea stores.
  - `store.json`: `format_version`, `semantics`, `store_id`, `written_by` (el último paquete que escribió), `head` y `default_units` (si hay).
  - `tables/<t>.json`: `{"description": …, "parameters": {nombre: {…}}}`; el nombre y el namespace salen de la ruta. Cada parámetro lleva `expression` y solo los campos que difieren de su valor por defecto; `tags` como lista ordenada; `tolerance` como `{"upper", "lower"}`.
  - Forma canónica al escribir (claves ordenadas, sangría de 2, salto de línea final, LF). Al leer, cualquier orden o formato vale; abrir nunca reescribe, y una escritura solo reescribe las tablas que toca.
  - Ediciones a mano: JSON inválido, claves duplicadas, tipos incorrectos o lo que rechaza el modelo (nombres, unidad en `str`, sintaxis de la expresión) son `ModelError` con el fichero o la referencia; los campos desconocidos son un aviso (`UnknownFieldWarning`) y se pierden en la siguiente escritura de ese fichero.
  - Escritura: fichero de bloqueo `.lock` (`O_CREAT|O_EXCL`; si existe, `HeadMovedError` con una nota para borrarlo tras un fallo), comprobación de head y huella, todo se serializa antes de escribir nada, cada fichero con temporal y `os.replace`, `store.json` el último. Atómica por fichero, no en conjunto: tras una caída a mitad, git recupera el estado.
  - Dos tablas cuyos nombres solo difieren en mayúsculas se rechazan (`ModelError`): serían un único fichero en Windows y macOS.
- 2026-11-22: CSV al implementar su export (M2, paso 3):
  - Un fichero lleva cualquier número de tablas: la primera columna, `table`, tiene el nombre cualificado (`ns.tabla`) y `name` el nombre relativo. Se eligió frente a una tabla por fichero (exportar todo exigiría varias llamadas) y frente a `name` cualificado (mezcla nombre y tabla).
  - Columnas de `definitions`: `table` más las de las hojas. Columnas de `values`: `table`, `name`, `value`, `unit`, `status`, `tol_upper`, `tol_lower`, `uncertainty`, `min`, `max`, `notices` (códigos separados por `; `) y `error` (`código: mensaje`); un valor en error deja `value` vacío, como el servicio.
  - Celdas: `true`/`false`, floats enteros sin `.0` y los demás con todas sus cifras; `tags` ordenados y separados por `, `; los campos de ADR-0017 resueltos en la unidad del valor.
- 2026-11-22: import sin manifiesto (CSV y JSON; M2, paso 3):
  - Se aplica contra el head en una sola revisión (`-m` en la CLI), o no se aplica nada: la primera fila mal formada da `ModelError` con el fichero y la línea. Las unidades desconocidas y la sintaxis inválida se rechazan, como en `set()`.
  - Crea las tablas que falten y conserva los parámetros que el fichero no menciona; sincronizar (borrar) queda para el import de hojas con manifiesto (M3), que sabe qué se exportó.
  - Una columna ausente conserva el valor del campo y una celda vacía lo borra (`type` no se borra: vacío lo conserva). Una fila igual a la definición actual se salta, así que reimportar un export sin cambios no choca con un parámetro bloqueado ni crea revisión.
  - Un CSV en modo `values` se rechaza. Las columnas desconocidas dan `UnknownFieldWarning`; `value`, `status` y `notices` se ignoran en silencio. `tol_upper` y `tol_lower` van juntas.
  - La CLI `import` sale con 1 si algún valor del store queda en error tras importar, y con 2 si no puede ejecutarse (nada escrito).
- 2026-11-22: JSON de import/export (M2, paso 3):
  - Un fichero con cualquier número de tablas: `{"mode": "definitions", "tables": {"ns.tabla": {"description": …, "parameters": {…}}}}`, cada tabla con la misma forma que un fichero de tabla de `jsonfile` (reutiliza su serializador, forma canónica). Se eligió frente a una lista de filas como el CSV.
  - En `definitions` se exportan también las tablas vacías. Al importar, un parámetro se sustituye entero (un campo ausente toma su valor por defecto, porque la forma canónica omite los valores por defecto), y la descripción de la tabla también. Nuevos `Store.table_description(nombre)` y `Store.set_table_description(nombre, descripción)` (este último registra `OperationKind.SET_TABLE_DESCRIPTION`; el historial ya representaba el cambio como `Change(TABLE, …)`).
  - En `values`, cada parámetro da `value` (`null` en error), `unit` y `status`, y además `tolerance`, `uncertainty`, `min`, `max`, `notices` (códigos) y `error` (`code`, `message`) cuando los hay. No se puede importar.
- 2026-11-22: hojas de cálculo en M2 (ODS; XLSX seguirá el mismo layout):
  - **Import con manifiesto en M2**: se aplica contra el head solo cuando eso da lo mismo que el import a tres bandas de M3, es decir, si el store está vacío, o si es el mismo `store_id` y nadie ha escrito desde el export (`head == base_head`). En los demás casos (otro store no vacío, o el head se movió) lanza `planned("M3")` y no escribe nada: M2 nunca deshace en silencio un cambio posterior al export. Una hoja sin manifiesto va contra el head, como un CSV (también en M3).
  - **Las hojas solo tienen el modo `definitions`** (opción b): siempre llevan la expresión como texto y los valores informativos, así que `mode="values"` da `FormatNotSupportedError`. Se descartaron escribir el mismo fichero en los dos modos (el modo no significaría nada) y una hoja solo de valores (otro layout que mantener).
  - Celdas: lo editable como texto y `value` como número (vacío si está en error). Al leer, un número tecleado en una columna de texto se convierte con las mismas reglas que el CSV (`150` → `"150"`, que se completa con la unidad declarada). Una fórmula en una columna editable da `SheetError` con la hoja, la fila y el nombre; en las informativas se ignora, como el resto de esas columnas.
  - Todas las hojas menos `cosmovars` y `cosmovars_base` son tablas; una tabla con alguno de esos nombres da `SheetError` al exportar. Las tablas vacías salen como una hoja con solo la cabecera. Las hojas no llevan la descripción de la tabla: el import la conserva.
  - Manifiesto: una fila `clave, valor` por clave; `semantics` como JSON; `base_head` vacío si el store no tiene revisiones.
  - Lector y escritor con la stdlib (`zipfile`, `xml.etree`); el escritor pone una fecha fija en el zip (ficheros iguales para libros iguales). Probado con LibreOffice 6.0 en modo headless (abrir y guardar conserva la hoja oculta, los espacios dobles y los saltos de línea).
  - Columna informativa `value_unit` tras `value`, con la unidad del valor resuelto, siempre rellena (vacía si no tiene unidad o está en error). Sin ella, un parámetro sin unidad declarada (`alto = ancho * 2`) mostraba `240` sin unidad visible. Se descartaron `value` como texto (`"240 mm"`, deja de ser un número), un formato de número con sufijo (estilos por unidad en ODS y XLSX, frágil entre versiones) y rellenar `unit` con la unidad calculada (al reimportar cambiaría la definición).
- 2026-11-22: XLSX (extra `xlsx`, openpyxl; M2, paso 3), con el layout y las reglas de import del ODS (`io/sheets.py`):
  - La hoja `cosmovars_base` va con estado `hidden` (no `veryHidden`), que Excel deja volver a mostrar, como en ODS.
  - Las celdas de texto se fuerzan a tipo texto: openpyxl tomaría por fórmula cualquier cadena que empiece por `=` (una descripción `= ancho total`).
  - Al leer, los números salen como float (igual que en ODS), las fechas y horas como texto ISO (que luego falla como expresión con su fila), las celdas de error (`#DIV/0!`) como su texto y las fórmulas como `Formula`, con las mismas reglas que en ODS.
  - Los ficheros no son idénticos byte a byte entre dos exports iguales (openpyxl pone la hora actual en las propiedades y en el zip): el XLSX es para intercambio, y el que se versiona es el ODS. Se descartó reempaquetar el zip con una fecha fija.
  - Decisiones menores: un nombre de hoja de más de 31 caracteres, o dos que solo difieren en mayúsculas, dan `SheetError` al exportar (Excel no los admite); los caracteres de control también. El lector no exige el sufijo `.xlsx`.
- 2026-11-22: YAML (extra `yaml`, PyYAML; M2, paso 3):
  - El mismo documento que el JSON (`{mode, tables}`), en los dos modos (`values` solo se exporta); reutiliza `json_io.document` y `json_io.definitions_from`.
  - Lectura con un loader seguro (`SafeLoader`) con las reglas de YAML 1.2 core: solo `true`/`false` son booleanos y solo los números decimales son números, así que `no`, `1:30` y `2026-11-22` quedan como texto y `010` es el decimal 10 (no el octal 8). Un número en un campo de texto se convierte como en las hojas (`expression: 150` → `"150"`, que se completa con la unidad declarada); `true`, `false` o un valor vacío en un campo de texto dan `ModelError` pidiendo comillas. Las claves duplicadas son un error, como en JSON. Se descartaron `safe_load` tal cual (YAML 1.1: `no` → false, `010` → 8, `1:30` → 90) y leerlo todo como texto (`BaseLoader`: `meta` perdería sus tipos).
  - Escritura: claves ordenadas, estilo de bloque, Unicode sin escapar, textos de varias líneas con `|` y sin anclas. Se entrecomilla todo texto que YAML 1.1 o 1.2 leería con otro tipo (`'150'`, `'no'`, `'1e3'`), así que también se lee bien con un `safe_load` corriente.
  - Trampas documentadas, sin solución posible: las comillas son sintaxis de YAML (`expression: "panel"` es la referencia `panel`; el literal se escribe `'"panel"'`), y dentro de `{…}` los corchetes de `1[mm]` también lo son (se escribe en estilo de bloque, como hace el export).
- 2026-11-22: `sqlite` al implementarlo (M2, paso 3):
  - **Esquema**: `meta(key, value)` con los campos de `store.json` (cabecera, `head`, `default_units`) en JSON; `tables(namespace, name, description)` y `parameters(namespace, tbl, name, definition)` con las definiciones del head, así que abrir no reproduce el historial; `revisions` y `changes` (`before`/`after` en JSON) con todo el historial desde el primer commit. Namespace raíz = `''`. La definición de un parámetro es la forma de `jsonfile` (`parameter_to_json`), en JSON compacto: un solo serializador, y un campo nuevo del modelo no exige migrar el esquema. Se descartaron solo el log de cambios (abrir sería cada vez más lento) y solo el estado, como `jsonfile` (sin historial). `revisions()`, `read()` y las `checkpoints` siguen en M4, que leerá lo que ya se escribe.
  - **Elección al abrir**: solo el sufijo `.sqlite3` (una única forma); sin `.sqlite`, `.db` ni URL. Una ruta que no existe crea la BD (el padre debe existir); un fichero que no es SQLite o no tiene `meta` da `ModelError`. La CLI abre solo ficheros `.sqlite3` existentes.
  - **Cabecera**: se escribe al crear, de modo que el `store_id` persiste sin escrituras; `written_by` se actualiza en cada revisión, y la semántica de cada revisión va en su fila. `PRAGMA application_id` = `0x63766172` ("cvar").
  - **Versiones de formato**: la regla de `jsonfile` (`format_version` en `meta`; más nueva o más antigua → `FormatVersionError`). Se descartó `PRAGMA user_version`, que partiría la cabecera en dos sitios.
  - **Conexiones**: una por operación, cerrada al terminar, en modo WAL y con espera de 5 s a otro escritor; al cerrar la última se vuelca el `-wal`, así que en Windows el fichero no queda abierto. CAS con `BEGIN IMMEDIATE` como se acordó; cualquier fallo hace `ROLLBACK`, y todo se serializa antes de abrir la transacción. Un bloqueo que dura más de la espera da `ModelError`, no `HeadMovedError`. Se descartó una conexión persistente por backend (fichero abierto y cuidado con los hilos del servicio).
  - **Servicio**: `StoreRegistry` sirve también `<nombre>.sqlite3` y lo reabre si cambia `(store_id, head)` (`SQLiteBackend.changed_on_disk()`; toda escritura avanza el head). Un nombre con directorio `.cvstore` y fichero `.sqlite3` a la vez da `ModelError`: nunca elige uno en silencio. Se descartó `PRAGMA data_version`, que necesita una conexión abierta.
  - `sqlite3` se importa al abrir un store, no con `import cosmovars`.
- 2026-11-26 (revisión de arquitectura del 2026-11-25, §9.3, antes de 0.1.0): **el head de `jsonfile` es local a cada copia**; sustituye en eso a la entrada del 2026-11-03.
  - El contador sale de `store.json` a `<store>/.local/head` (texto con el entero). Al crear el store se escribe su `.gitignore` con `.local/` y `.lock`.
  - Sin fichero local (un clon nuevo), el head es 1 si el store tiene tablas, montajes o unidades por defecto, y `None` si no tiene nada.
  - `store.json` solo se reescribe si cambia (cabecera o unidades por defecto), no en cada revisión. `format_version` sigue en 1: no había nada publicado.
  - La huella cubre los ficheros versionados, no `.local/`. Tras un `git pull` el head local no se mueve; la huella sigue rechazando la escritura de quien abrió antes (`HeadMovedError`).
  - **Regla**: en `jsonfile`, los números de revisión son etiquetas locales; lo compartido se identifica por nombre (tags) o por `head`. `read(n)` solo da el head; los tags se leen por nombre (`read_tag`) y su `revision` es informativa.
  - Variantes y montajes con origen `jsonfile` se anclan solo a `head` o a un tag (`ModelError` con un número); desaparece la copia `base` de las variantes ancladas a un número. `mount()` sin `track` sobre un origen `jsonfile` sigue el head (`track="head"`), porque no puede fijarse a un número.
  - `Backend.keeps_history` dice si un backend guarda sus revisiones (memoria y SQLite sí, `jsonfile` no). SQLite sigue guardando `head` en `meta`; `header_to_json` ya no lo incluye.
- 2026-11-28 (tutorial de la línea de órdenes, antes de publicar 0.1.0): **`cosmovars import` crea el store si la ruta no existe**; sustituye en eso a "la CLI nunca crea stores" (entradas de `jsonfile` y `sqlite` del 2026-11-21 y 2026-11-22).
  - Motivo: sin Python no había forma de empezar un store (`set` no crea tablas, a propósito). Importar un CSV o una hoja escritos a mano es el comienzo natural desde la línea de órdenes, y no hace falta una orden nueva.
  - Solo `import` crea; las demás órdenes siguen abriendo solo stores existentes (salida 2). La ruta debe acabar en `.cvstore` o `.sqlite3` y su directorio padre existir.
  - El fichero se lee antes en un store en memoria: un fichero con errores no crea nada. La primera línea de la salida es `new store <ruta>`, para que una errata en la ruta no pase inadvertida.
  - Con la misma fecha, la CLI imprime los floats con 15 cifras significativas, que ocultan el ruido de la aritmética binaria (`5.5107`, no `5.510699999999999`). Los ficheros siguen con todas sus cifras (entrada de CSV del 2026-11-22): son datos, y la salida de la CLI es para leer.
  - Con la misma fecha, `set` e `import` imprimen la revisión nueva y cada valor que cambia (`value ref: antes -> después`), como ya hacía `revert` y prometía la ayuda; `set` sigue saliendo con 1 solo si el parámetro escrito queda en error.
