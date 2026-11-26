# Catálogo de requisitos

> Fuente de verdad para la trazabilidad requisito → test. Estado: **vigente**; se amplía y se corrige junto con los ADRs.
>
> - **Prioridad**: `MUST` (imprescindible), `SHOULD` (importante), `COULD` (deseable).
> - **Hito**: ver [roadmap](roadmap.md).
> - **Verificación**: `test` (automático, marcado con `@pytest.mark.req("ID")`), `review` (revisión de diseño/código), `manual`.
> - **Origen**: sección de la especificación original o de su análisis (`Análisis x.y`), ambos internos y no publicados; o el ADR del que sale el requisito.
>
> El test `tests/architecture/test_traceability.py` comprobará que todo requisito con verificación `test` tiene al menos un test asociado. Formato de tabla estable: no cambiar el orden de columnas.

## Parámetros (PAR)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-PAR-001 | Un parámetro tiene un nombre que es un identificador válido (`[A-Za-z_][A-Za-z0-9_]*`), único dentro de su tabla y distinto de los nombres reservados del lenguaje (palabras clave, `True`/`False`/`None`, `pi`/`e`/`tau`, funciones incorporadas, `const`, `root`); lo mismo aplica a tablas y namespaces. | MUST | M1 | test | Features |
| REQ-PAR-002 | Un parámetro tiene un tipo de dato entre `float`, `int`, `str`, `bool`. | MUST | M1 | test | Features |
| REQ-PAR-003 | Un parámetro numérico puede tener una unidad; `str` y `bool` no. | MUST | M1 | test | Features |
| REQ-PAR-004 | Un parámetro se define siempre mediante una expresión; un literal es una expresión sin referencias, con la misma sintaxis (`1200[mm]`). | MUST | M1 | test | Features, ADR-0003 |
| REQ-PAR-005 | Un parámetro tiene descripción opcional y metadatos (`tags`, `meta`). | SHOULD | M1 | test | Features |
| REQ-PAR-006 | Un parámetro puede marcarse como `locked` (constante): no se puede editar, borrar ni renombrar salvo desbloqueo explícito (`unlock`), que queda en el historial. | SHOULD | M1 | test | Análisis 3.1 |
| REQ-PAR-007 | El valor evaluado se almacena separado de la definición e incluye valor, unidad, estado (`ok`/`error`) y mensaje de error. Un valor en error conserva la unidad declarada. | MUST | M1 | test | Features |
| REQ-PAR-008 | El valor resultante se convierte al tipo y unidad declarados; incompatibilidad → estado `error`. Si la expresión es un único literal numérico sin unidad y el parámetro declara unidad, se completa al guardar (`120` con `unit="mm"` → `120[mm]`), en todos los caminos de escritura. | MUST | M1 | test | Análisis 3.3 |
| REQ-PAR-009 | Un parámetro numérico puede declarar una tolerancia como desviaciones con signo (superior, inferior), con forma abreviada simétrica. | SHOULD | M1 | test | ADR-0017 |
| REQ-PAR-010 | Un parámetro numérico puede declarar una incertidumbre típica (1σ). | SHOULD | M1 | test | ADR-0017 |
| REQ-PAR-011 | Un parámetro numérico puede declarar límites `min`/`max`. | SHOULD | M1 | test | ADR-0017 |
| REQ-PAR-012 | Tolerancia, incertidumbre y límites son expresiones con unidad compatible (tolerancia e incertidumbre son diferencias: en un parámetro en °C se escriben en `delta_degC`, un número sin unidad se completa así y `2[degC]` da error; los límites son puntos), pueden referenciar otros parámetros y el nominal del propio parámetro, y no se propagan a los dependientes (ni sus valores ni sus errores). | SHOULD | M1 | test | ADR-0017 |
| REQ-PAR-013 | Un nominal o rango de tolerancia fuera de límites, o una tolerancia/incertidumbre más estrecha que la inducida por sus entradas directas, o unos campos que se contradicen (tolerancia invertida, `min` mayor que `max`, incertidumbre negativa), produce un aviso en el valor resuelto sin marcarlo como error. | SHOULD | M1 | test | ADR-0017 |

## Expresiones (EXP)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-EXP-001 | Las expresiones admiten aritmética (`+ - * / // % **` con números y cantidades), paréntesis y signo. `//` y `%` con cantidades de la misma dimensión: `1[m] // 300[mm]` = 3 y `1[m] % 300[mm]` = `0.1 m` (unidad del primer operando); un cociente a menos de la regla de comparación de un entero cuenta como ese entero (`0.3 // 0.1` = 3); con un punto de una escala (°C), error. | MUST | M1 | test | Features |
| REQ-EXP-002 | Las expresiones admiten funciones matemáticas (trigonométricas, `sqrt`, `exp`, `log`, `abs`, `min`, `max`, `round`, `floor`, `ceil`…) de una lista blanca. `round`, `floor` y `ceil` redondean una cantidad a un paso explícito con unidad (`floor(x, 5[mm])`) y un número sin unidad a decimales (`round(x, 2)`); sin paso, una cantidad o un punto de una escala (°C) dan error. | MUST | M1 | test | Features |
| REQ-EXP-003 | Las expresiones referencian parámetros de la misma tabla por nombre, de otra tabla del mismo namespace como `tabla.param` y de cualquier tabla en forma absoluta, `root.[ruta.]tabla.param`. | MUST | M1 | test | Features, ADR-0020 |
| REQ-EXP-004 | Las expresiones admiten literales con unidad, con una única sintaxis. | MUST | M1 | test | Features, ADR-0003 |
| REQ-EXP-014 | Una sola regla de comparación: `==`, `!=`, `<`, `<=`, `>`, `>=` (con cantidades y sin ellas) y los avisos de límites toman como iguales dos valores con diferencia relativa de hasta 1e-12 (`0.1 + 0.2 == 0.3`); `<=` es "`<` o `==`". Dos enteros se comparan exactos. | MUST | M4 | test | Revisión de semántica 2026-11-25 |
| REQ-EXP-005 | Las expresiones admiten comparaciones y operadores lógicos (resultado `bool`); `and`/`or` evalúan todos sus operandos (sin cortocircuito). El condicional `a if c else b` no se admite en v1. | SHOULD | M1 | test | Análisis 3.2, ADR-0003 |
| REQ-EXP-006 | La evaluación de expresiones es segura: no permite acceso a atributos, imports, llamadas fuera de la lista blanca, lambdas, comprehensions ni ejecución de código arbitrario. | MUST | M1 | test | Análisis 5 |
| REQ-EXP-007 | Se limitan expresiones costosas o abusivas (longitud máxima, profundidad del AST, exponentes enormes). | MUST | M1 | test | Features |
| REQ-EXP-008 | Los errores de sintaxis se reportan con posición y mensaje comprensible. | SHOULD | M1 | test | Análisis 3.2 |
| REQ-EXP-009 | Las referencias de una expresión se pueden extraer sin evaluarla (para construir el grafo). | MUST | M1 | test | Features |
| REQ-EXP-010 | Las expresiones con strings admiten concatenación y comparación. | SHOULD | M1 | test | ADR-0003 |
| REQ-EXP-011 | Solo se pueden usar las funciones que incorpora cosmovars; no hay mecanismo de funciones definidas por el usuario. | MUST | M1 | test | ADR-0003 |
| REQ-EXP-012 | Una expresión (y su parámetro) se puede representar de forma legible para humanos, p.ej. en LaTeX. | COULD | Por definir | test | Autor (2026-11-02), ver `studies/expression-rendering.md` |
| REQ-EXP-013 | Las constantes físicas (CODATA 2022 y valores nominales IAU 2015: `GM_earth`, `GM_sun`, `R_earth`, `R_sun`, `L_sun`, `M_earth`, `M_sun`) están disponibles en la tabla reservada `const` de la raíz (`const.g0`); `const` no puede usarse como nombre de tabla en ningún ámbito ni como namespace. | SHOULD | M1 | test | ADR-0003 |

## Unidades (UNI)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-UNI-001 | Las operaciones entre cantidades con unidades compatibles convierten implícitamente. | MUST | M1 | test | Features |
| REQ-UNI-002 | Sumar/restar/comparar cantidades dimensionalmente incompatibles es un error. | MUST | M1 | test | Features |
| REQ-UNI-003 | Se soportan las unidades SI base y derivadas, prefijos y unidades habituales de ingeniería (mm, km, g, kg, s, min, h, N, Pa, J, W, V, A, deg, rad…), imperiales, de electrónica (`gauss`, `Oe`), de astronomía (`AU`, `ly`, `pc`, `Jy`, `mas`) e información (`bit`, `B`, con prefijos SI desde kilo y binarios), y niveles (REQ-UNI-012). El README las lista, y un test lo compara con el catálogo. | MUST | M1 | test | Features |
| REQ-UNI-004 | Las unidades se serializan a texto y se parsean desde texto de forma estable (round-trip). | MUST | M1 | test | Análisis 3.3 |
| REQ-UNI-005 | Las funciones trigonométricas aceptan ángulos en cualquier unidad angular y adimensionales; un valor sin unidad calculado es radianes (`sin(arco/radio)`), y un número escrito directamente como argumento (`sin(30)`) da error. No hay `radians()` ni `degrees()`: la unidad lo dice. | SHOULD | M1 | test | Análisis 3.3 |
| REQ-UNI-006 | Las unidades con offset (°C, °F) no participan en aritmética ambigua; solo conversión absoluta o error explícito. Diferencia (o kelvin) + punto da un punto en cualquier orden (`5[K] + 20[degC]` = 25 °C); diferencia − punto, error. `abs`, `hypot` y el redondeo de un punto son error (dependen del origen de la escala). | SHOULD | M1 | test | Análisis 3.3 |
| REQ-UNI-009 | Ángulos con la regla H: dos unidades que solo difieren en el ángulo son compatibles (`omega*r` → `m/s`), salvo cuando el resto de la dimensión es solo una potencia del tiempo (frecuencia, aceleración angular, adimensional); ahí convertir, sumar, restar o comparar un valor con ángulo y otro sin él (`rpm` → `Hz`, `1[rpm] == 1[1/min]`, `90[deg] + k`, un valor sin unidad en un parámetro en `deg`) es un error que sugiere `* 1[rev]` o `* 1[rad]`. | SHOULD | M1 | test | ADR-0004 |
| REQ-UNI-010 | Cada store tiene unidades por defecto (vacías, una lista o un preset `SI_DEFAULTS`/`ENGINEERING_DEFAULTS` al crearlo; `set_default_units()` después), versionadas como contenido del store. Al guardar, un literal numérico que es operando de `+`, `-` o una comparación con una cantidad se completa con la unidad por defecto de la dimensión de esa cantidad (`largo + 5` → `largo + 5[mm]`), y un argumento literal de `sin`/`cos`/`tan` con la del ángulo (`sin(30)` → `sin(30[deg])`), en todos los caminos de escritura. | SHOULD | M1 | test | ADR-0018 |
| REQ-UNI-011 | Sin unidad declarada, la unidad de un producto o cociente se simplifica de forma legible: los términos cuya dimensión es potencia entera de la de otro se funden (`kg*L/m**3` → `kg`), si las dimensiones se cancelan no queda unidad (`Hz*s`), y una unidad compuesta no prefijable se expande solo si eso cancela un término (`rpm*min` → `rev`). Nunca se introducen nombres derivados (`kW*h`, `N*mm` se quedan), el ángulo sigue a la vista (`rad*m/s`) y las unidades escritas o declaradas no se tocan. `percent` y `ppm` pasan a su factor en un producto o cociente con otras unidades (`10[m]*50[percent]` = `5 m`) y solo se conservan solas. Términos de la misma dimensión toman la unidad del primer operando (`2[m]*3[mm]` → `m**2`): conviene declarar la unidad. | SHOULD | M2 | test | ADR-0004 |
| REQ-UNI-012 | Unidades logarítmicas, modelo T: los niveles absolutos (`dBm`, `dBW`, `dBV`, `dBuV`, `ABmag`, `STmag`) son puntos de una escala, `L = k·log10(x/ref)`, y los relativos (`dB`, `Np`, `dex`, `mag`) sus diferencias. Nivel ± relativo da un nivel, nivel − nivel un relativo en la escala del primero, nivel + nivel es error con la pista de declarar en una unidad lineal. Un nivel convierte a su unidad lineal y desde ella (error para x ≤ 0), y entre niveles de la misma dimensión de referencia; no se compara con una cantidad lineal ni `mag` con `dex`. Va solo en una unidad (`dBm/Hz` es error) y no es unidad por defecto; sus desviaciones están en la unidad relativa. | SHOULD | M4 | test | Revisión de semántica, estudio de unidades logarítmicas |
| REQ-UNI-007 | El motor de unidades está aislado tras una interfaz (`UnitSystem`) intercambiable. | MUST | M0 | test | ADR-0004 |
| REQ-UNI-008 | Es posible registrar unidades personalizadas, versionadas como contenido del store. Fuera de v1: una constante con unidad es un parámetro (`medidas.furlong = 201.168[m]`). | COULD | Futuro | test | Análisis 3.3, ADR-0004 |

## Dependencias y evaluación (DEP)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-DEP-001 | Se detectan dependencias circulares (incluida la auto-referencia) y se reporta el ciclo completo. | MUST | M1 | test | Features |
| REQ-DEP-002 | Un ciclo no impide evaluar el resto de parámetros: los implicados quedan en estado `error`. | MUST | M1 | test | Análisis 3.4 |
| REQ-DEP-003 | La evaluación sigue un orden topológico. | MUST | M1 | test | Features |
| REQ-DEP-004 | Al cambiar un parámetro solo se reevalúan sus dependientes transitivos. | SHOULD | M1 | test | Features |
| REQ-DEP-005 | El resultado de la evaluación incremental es idéntico al de una evaluación completa. | MUST | M1 | test | Análisis |
| REQ-DEP-006 | Un error en un parámetro se propaga como error a sus dependientes, con causa identificable. | MUST | M1 | test | Análisis 3.4 |
| REQ-DEP-007 | Una referencia a un parámetro inexistente es un error del parámetro que la contiene. | MUST | M1 | test | Análisis 3.4 |
| REQ-DEP-008 | Se puede consultar el grafo: dependencias y dependientes de un parámetro. | SHOULD | M1 | test | Features |
| REQ-DEP-009 | El commit aplica una política `strict`, la del store salvo que se indique otra: por defecto (`"cycles"`) rechaza ciclos nuevos y permite otros errores nuevos con aviso; `True` rechaza cualquier error nuevo; `False` permite todo con aviso. | MUST | M3 | test | ADR-0005 |
| REQ-DEP-010 | Al crear o borrar una tabla, las referencias a ella se resuelven o quedan en error, y sus dependientes se reevalúan. | SHOULD | M1 | test | ADR-0005, ADR-0020 |
| REQ-DEP-011 | Los campos de un parámetro (tolerancia, incertidumbre, límites) son nodos del grafo; su autorreferencia al nominal no es un ciclo, ni lo son los límites cruzados entre parámetros (`a.max = b`, `b.min = a`). | SHOULD | M1 | test | ADR-0017 |
| REQ-DEP-012 | Las escrituras directas aplican la política `strict` del store: con `"cycles"` (por defecto) un ciclo nuevo se rechaza y otros errores nuevos se aceptan sin aviso. | MUST | M1 | test | ADR-0005 |

## Tablas (TAB)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-TAB-001 | Los parámetros se agrupan en tablas con nombre identificador único en el store. | MUST | M1 | test | Features |
| REQ-TAB-002 | Se pueden crear, renombrar y eliminar tablas y parámetros. | MUST | M1 | test | Features |
| REQ-TAB-003 | Renombrar un parámetro reescribe automáticamente todas las referencias del store conservando el formato; borrar un parámetro referenciado deja a sus dependientes en error y lo informa. | SHOULD | M1 | test | ADR-0005 |
| REQ-TAB-004 | Las tablas se pueden listar, y sus parámetros buscar/filtrar por nombre, tag y descripción. | SHOULD | M2 | test | cosmoSys |
| REQ-TAB-005 | Las tablas se agrupan en un árbol de namespaces de profundidad libre; el nombre cualificado de una tabla es su ruta más su nombre (`aero.alas`). | SHOULD | M1 | test | ADR-0020 |
| REQ-TAB-006 | `tabla.param` se resuelve solo en el namespace de la tabla que la contiene, sin caer a la raíz; si la tabla no existe allí, la referencia queda en error. | SHOULD | M1 | test | ADR-0020 |
| REQ-TAB-007 | Una tabla y un namespace no pueden tener el mismo nombre dentro del mismo namespace. | SHOULD | M1 | test | ADR-0020 |

## Sesiones, variantes y overlays (OVL)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-OVL-001 | Un usuario puede abrir una sesión sobre una revisión del store y editar/evaluar sin afectar a otros. | MUST | M3 | test | Features |
| REQ-OVL-002 | Los cambios de una sesión se publican mediante commit explícito; se pueden descartar. | MUST | M3 | test | Features |
| REQ-OVL-003 | Un commit cuya base ha cambiado en parámetros tocados por la sesión produce un conflicto detectable. | MUST | M3 | test | Features |
| REQ-OVL-004 | Sesiones y variantes solo almacenan los parámetros nuevos/modificados (copy-on-write); el resto se resuelve desde la base de forma transparente. | MUST | M3 | test | Features |
| REQ-OVL-005 | Se pueden crear variantes persistentes con nombre (tablas/escenarios de exploración), y una sesión puede guardarse como variante. | SHOULD | M4 | test | Features |
| REQ-OVL-006 | Se puede consultar el diff de una sesión o variante respecto a su base (definiciones y valores). | SHOULD | M3 | test | Análisis |
| REQ-OVL-007 | Las sesiones son opcionales: se puede escribir directamente en el store (commit implícito por escritura). | MUST | M1 | test | ADR-0007 |
| REQ-OVL-008 | El commit es determinista y no interactivo: aplica una política `on_conflict` (`fail` por defecto, `ours`, `theirs`) y rebase automático si no hay solapamiento. | MUST | M3 | test | ADR-0007 |
| REQ-OVL-009 | La resolución interactiva de conflictos está disponible en API/UI y en la CLI (`import`, `revert`, `variant promote` y `mount update` con `--on-conflict`; las sesiones no tienen comando propio porque no sobreviven entre invocaciones); la CLI es no interactiva por defecto y señala los conflictos con el código de salida 3. | SHOULD | M3–M6 | test | ADR-0007 |
| REQ-OVL-010 | Una variante puede seguir la base (`track="head"`, por defecto) o anclarse a una revisión/tag (en `jsonfile`, solo a un tag). | SHOULD | M4 | test | ADR-0007 |
| REQ-OVL-011 | Si la base borra un parámetro que la variante sobrescribe, el override se conserva y se marca como huérfano. | SHOULD | M4 | test | ADR-0007 |
| REQ-OVL-012 | Una variante se puede promover a la línea principal (`promote`) con las reglas de conflicto del commit. | SHOULD | M4 | test | ADR-0007 |
| REQ-OVL-014 | Cada variante tiene su propio historial de revisiones. | SHOULD | M4 | test | ADR-0007, ADR-0008 |

## Versionado (VER)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-VER-001 | Cada commit genera una revisión con autor, fecha, mensaje y conjunto de cambios. | SHOULD | M4 | test | Features |
| REQ-VER-002 | Se puede consultar el historial y leer el store en cualquier revisión. | SHOULD | M4 | test | Features |
| REQ-VER-003 | Se pueden crear tags sobre revisiones. | SHOULD | M4 | test | Features |
| REQ-VER-004 | Se pueden crear ramas/variantes y comparar revisiones. | COULD | M4 | test | Features |
| REQ-VER-005 | Varias escrituras se pueden agrupar en una sola revisión (`update`, `transaction`). | SHOULD | M1 | test | ADR-0008 |
| REQ-VER-006 | `revert` deshace una revisión creando una nueva; el historial nunca se reescribe. | SHOULD | M4 | test | ADR-0008 |
| REQ-VER-007 | Los tags son inmutables y congelan valores resueltos, semántica y versión del paquete. | SHOULD | M4 | test | ADR-0008, ADR-0016 |
| REQ-VER-008 | Se puede reconstruir cualquier revisión sin reproducir todo el historial (estados completos según el volumen de cambios, ADR-0008). | SHOULD | M4 | test | ADR-0008 |

## Stores y montajes (STO)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-STO-001 | Puede haber varios stores independientes; la evaluación nunca resuelve símbolos de otro store directamente. | MUST | M1 | test | ADR-0015 |
| REQ-STO-002 | Un store puede montar otro store como namespace de solo lectura, fijado a una revisión o tag (con origen `jsonfile`, solo a un tag). | SHOULD | M4 | test | ADR-0015 |
| REQ-STO-003 | Un montaje puede seguir el head del store de origen (`track="head"`): `update_mount` sin `track` lo lleva al último head del origen; nunca se mueve al leer. | COULD | M4 | test | ADR-0015 |
| REQ-STO-004 | Actualizar la revisión de un montaje es un commit explícito en el anfitrión, con informe de los valores afectados. | SHOULD | M4 | test | ADR-0015 |
| REQ-STO-005 | El anfitrión guarda una copia de las definiciones montadas y funciona sin acceso al store de origen. | SHOULD | M4 | test | ADR-0015 |
| REQ-STO-006 | El anfitrión puede sobrescribir localmente parámetros montados, salvo los `locked`; las actualizaciones del montaje aplican las reglas de conflicto y huérfanos de los overlays. | SHOULD | M4 | test | ADR-0015 |
| REQ-STO-007 | El snapshot indica la procedencia estructurada de cada valor montado (montaje, revisión/tag, override local) y se pueden listar los overrides. | SHOULD | M4 | test | ADR-0015 |
| REQ-STO-008 | Un store montado no puede montar a su vez otros stores (un solo nivel). | MUST | M4 | test | ADR-0015 |

## Formato y semántica (SEM)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-SEM-001 | Los stores (JSON y SQLite) incluyen cabecera con `format_version`, `semantics` y `written_by`. | MUST | M2 | test | ADR-0016 |
| REQ-SEM-002 | Cada revisión registra la semántica con la que se hizo commit. | SHOULD | M4 | test | ADR-0016 |
| REQ-SEM-003 | Cada tag congela los valores resueltos, la semántica y la versión del paquete. | SHOULD | M4 | test | ADR-0008, ADR-0016 |
| REQ-SEM-004 | Un formato antiguo se migra solo de forma explícita o con aviso, con copia de seguridad; un formato más nuevo se rechaza o abre en solo lectura. | MUST | M2 | test | ADR-0016 |
| REQ-SEM-005 | Un store evalúa con la semántica fijada en su cabecera aunque se actualice cosmovars. | SHOULD | M2 | test | ADR-0016 |
| REQ-SEM-006 | Adoptar una semántica nueva es un commit explícito con informe de valores afectados. | SHOULD | M4 | test | ADR-0016 |
| REQ-SEM-007 | Si la semántica fijada no está disponible, se avisa y se comparan los tags con sus valores congelados. | SHOULD | M4 | test | ADR-0016 |
| REQ-SEM-008 | Una suite de valores de referencia en CI detecta cualquier cambio de valor no intencionado. | MUST | M1 | test | ADR-0016 |
| REQ-SEM-009 | Cada componente de la semántica (motor, unidades, constantes) tiene ediciones; un store fijado a ediciones que el motor declara compatibles se abre sin aviso y admite escrituras, que suben su cabecera. Añadir unidades, constantes o funciones no obliga a adoptar. | SHOULD | M4 | test | ADR-0016 |
| REQ-SEM-010 | CI guarda cada edición de los catálogos de unidades y constantes y comprueba que una edición compatible solo añade nombres que antes no se leían. | SHOULD | M4 | test | ADR-0016 |

## Persistencia e import/export (IO)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-IO-001 | Las tablas se persisten en disco y se recargan sin pérdida (round-trip). | MUST | M2 | test | Usos |
| REQ-IO-002 | Existe un formato de fichero canónico, legible y apto para control de versiones (diff-friendly): un directorio por store con un fichero por tabla. | MUST | M2 | test | Usos, ADR-0009 |
| REQ-IO-003 | Se exporta/importa CSV en modo *definiciones* (expresión, unidad, tipo, metadatos). | MUST | M2 | test | Features |
| REQ-IO-004 | Se exporta CSV en modo *valores* (snapshot evaluado). | MUST | M2 | test | Features |
| REQ-IO-005 | Se exporta/importa Excel (xlsx) como feature opcional, con el mismo layout que ODS (REQ-IO-011); nunca fórmulas nativas. | SHOULD | M2 | test | Features, ADR-0009 |
| REQ-IO-006 | Se soporta YAML como feature opcional. | COULD | M2 | test | Usos |
| REQ-IO-007 | Existe un backend SQLite con escrituras transaccionales. | SHOULD | M2 | test | Usos |
| REQ-IO-008 | Los formatos de import/export se registran de forma enchufable. | SHOULD | M2 | test | ADR-0014 |
| REQ-IO-009 | Los backends implementan escritura compare-and-swap del head (`append_revision(expected_head, …)`), de modo que un backend SQL servidor (PostgreSQL) se pueda añadir sin cambiar el core. | SHOULD | M2 | test | ADR-0009 |
| REQ-IO-010 | Backend PostgreSQL opcional (extra `postgres`). | COULD | Futuro | test | ADR-0009 |
| REQ-IO-011 | Se exporta/importa ODS (LibreOffice) sin dependencias externas, en modo *definiciones* con el valor evaluado como columna informativa, la expresión como texto y nunca fórmulas nativas; se leen correctamente ficheros guardados por LibreOffice. | MUST | M2 | test | Integración cosmoSys, ADR-0009 |
| REQ-IO-012 | Las hojas exportadas (ODS/XLSX) incluyen un manifiesto (formato, `store_id`, head base, semántica, id de export) y la definición base de cada fila. | SHOULD | M2 | test | ADR-0009 |
| REQ-IO-013 | Importar una hoja con manifiesto aplica solo las filas cambiadas respecto a la base, como una sesión con detección de conflictos a tres bandas (base/actual/propuesto) y política `on_conflict`; se rechaza si el `store_id` no coincide. | SHOULD | M3 | test | ADR-0007, ADR-0009 |
| REQ-IO-014 | Los formatos de import/export incluyen tolerancia, incertidumbre, límites y avisos. | SHOULD | M2 | test | ADR-0017 |

## Servicio (SVC)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-SVC-001 | El servicio expone las operaciones del núcleo mediante una API de red independiente del lenguaje. | MUST | M5 | test | Uso como servicio |
| REQ-SVC-002 | La API está documentada en un contrato (OpenAPI) y los tests validan el contrato. | SHOULD | M5 | test | Análisis |
| REQ-SVC-003 | El servicio se despliega en local, en contenedor o en servidor con configuración mínima. | MUST | M5 | manual | Uso como servicio |
| REQ-SVC-004 | El servicio expone un endpoint de salud. | MUST | M0 | test | Análisis |
| REQ-SVC-005 | El servicio puede notificar cambios a los clientes. | COULD | Futuro | test | Análisis |
| REQ-SVC-006 | Se puede desplegar como servicio opcional de cosmoSys_deploy. | SHOULD | M6 | manual | Integración |
| REQ-SVC-007 | Una instancia del servicio sirve varios stores de un directorio y da, en una sola petición de solo lectura, los valores resueltos de una lista de referencias de un store. | MUST | M2 | test | Integración |

## Control de acceso (ACL)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-ACL-001 | Los clientes del servicio se autentican (token). | MUST | M5 | test | Tablas |
| REQ-ACL-002 | Los permisos se asignan por tabla (lectura, escritura, administración). | SHOULD | M5 | test | Tablas |
| REQ-ACL-003 | Una tabla puede ser de solo lectura para todos. | SHOULD | M5 | test | Tablas |
| REQ-ACL-004 | Una expresión no permite leer valores de una tabla sin permiso de lectura. | MUST | M5 | test | Análisis 3.6 |

## Concurrencia (CON)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-CON-001 | La librería es thread-safe: lecturas concurrentes con escrituras nunca observan estados parciales. | MUST | M1 | test | Design drivers |
| REQ-CON-002 | Las lecturas no se bloquean por evaluaciones en curso. | SHOULD | M1 | test | Features |
| REQ-CON-003 | Las escrituras sobre el store se serializan o resuelven con concurrencia optimista. | MUST | M1 | test | Design drivers |
| REQ-CON-004 | La evaluación de una sesión no bloquea a otros usuarios; el lock del store solo cubre comprobación de head, rebase, persistencia y publicación. | MUST | M3 | test | ADR-0006 |
| REQ-CON-005 | Las variantes que siguen el head se reevalúan de forma perezosa en su siguiente lectura; los montajes que lo siguen solo se mueven con `update_mount` (ADR-0015). | SHOULD | M4 | test | ADR-0006 |

## Integración cosmoSys (INT)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-INT-001 | Los textos de cosmoSys pueden referenciar parámetros de cosmovars con una sintaxis que no colisione con `${KEY}`/`${KEY.value}`. | SHOULD | M2 | manual | Integración |
| REQ-INT-002 | Existe una UI para ver, buscar, filtrar, editar y crear tablas. | SHOULD | M6 | manual | Integración |

## No funcionales (NFR)

| ID | Requisito | Prioridad | Hito | Verificación | Origen |
|---|---|---|---|---|---|
| REQ-NFR-001 | El núcleo solo depende de la stdlib o de dependencias de una lista explícita aprobada por ADR. | MUST | M0 | test | Design drivers |
| REQ-NFR-002 | `import cosmovars` funciona sin ninguna dependencia opcional instalada. | MUST | M0 | test | ADR-0014 |
| REQ-NFR-003 | Usar una feature opcional no instalada produce un error claro indicando el extra a instalar. | MUST | M0 | test | ADR-0014 |
| REQ-NFR-004 | Compatible con CPython 3.12 y posteriores. | MUST | M0 | test | Design drivers |
| REQ-NFR-005 | El núcleo es ejecutable en pyodide. | SHOULD | M2 | test | Design drivers |
| REQ-NFR-006 | Evaluación completa de una tabla de 200 parámetros en < 50 ms en hardware de desarrollo. | SHOULD | M1 | test | Design drivers |
| REQ-NFR-007 | Reevaluación tras cambiar un parámetro en < 5 ms (tabla de 200). | SHOULD | M1 | test | Design drivers |
| REQ-NFR-008 | Lectura de un valor evaluado en O(1) sin evaluar: el coste no depende del número de parámetros (el snapshot recorre como mucho 32 capas, ADR-0006). | MUST | M1 | test | Features |
| REQ-NFR-009 | Las capas del núcleo respetan las reglas de dependencia de la arquitectura. | MUST | M0 | test | Arquitectura |
| REQ-NFR-010 | La API pública está tipada (`py.typed`) y documentada. | SHOULD | M0 | test | Mantenibilidad |
