# ADR-0018: Unidades por defecto

- **Estado**: Accepted (2026-11-08)
- **Fecha**: 2026-11-08
- **Requisitos relacionados**: REQ-UNI-010 (nuevo), REQ-PAR-008, REQ-UNI-009, REQ-UNI-005

## Contexto
En una tabla de CAD se escribe `largo + 5` o `sin(30)` pensando en milímetros y grados. Hoy:
- un literal suelto en un parámetro con unidad declarada se completa al guardar (`"120"` con `unit="mm"` → `120[mm]`, REQ-PAR-008, ADR-0004 cuarta ronda);
- cualquier otro literal sin unidad que se suma, resta o compara con una cantidad es `UnitError` (`1[m] + 5`), y con un ángulo también (regla H, ADR-0004 sexta ronda: `90[deg] + 1`);
- `sin(30)` lee el 30 como radianes.

La idea del autor (estudio de unidades §9.3) es que cada dimensión tenga una unidad por defecto (`longitud: mm`, `ángulo: deg`) con la que se completan esos literales **al guardar**, para que lo guardado quede explícito y el usuario vea qué unidad se va a usar. Lo que quedaba abierto era el ámbito (store, namespace, tabla, herencia) y su relación con un concepto de "proyecto".

Hechos que condicionan la decisión:
- **El proyecto ya existe en la práctica: es el store.** ADR-0015 fija "un store por ámbito (p.ej. por proyecto raíz)" y ADR-0013 mapea un proyecto raíz de Redmine a un store. El versionado, los tags y los permisos de escritura van por store.
- **Los namespaces no son proyectos.** Son montajes de otros stores (ADR-0015) o copias de variantes (`materialize()`, ADR-0007), y su texto ya llega explícito desde su origen.
- **Completar al guardar hace que las unidades por defecto no afecten a la evaluación.** Las mismas definiciones dan los mismos valores aunque las unidades por defecto cambien después. No entran en la semántica de evaluación (ADR-0016) ni hay que resolverlas en el borde de un montaje.

## Decisión
### 1. Ámbito: el store
- Cada store tiene un conjunto de unidades por defecto. Por defecto está **vacío**, y entonces el comportamiento es el de hoy. Al crear el store se puede pasar una lista o uno de los presets de la librería:
  ```python
  from cosmovars.units import ENGINEERING_DEFAULTS, SI_DEFAULTS

  Store(default_units=ENGINEERING_DEFAULTS)
  Store(default_units=["mm", "deg"])
  ```
  Los presets son tuplas de unidades, no un tipo aparte: siempre se escribe una lista de unidades (una sola forma, AGENTS.md). Contenido inicial, revisable al implementar:
  - `SI_DEFAULTS`: `m`, `kg`, `s`, `A`, `mol`, `cd`, `rad`, `rad/s`, `Hz`, `m/s`, `m/s**2`, `N`, `Pa`, `J`, `W`, `V`. El par (`N*m`) tiene la dimensión de `J`, así que un literal junto a un par se completa en `J`: el valor es correcto, pero el texto se lee peor.
  - `ENGINEERING_DEFAULTS` (mecánica, CAD): `mm`, `kg`, `s`, `deg`, `rpm`, `Hz`, `N`, `MPa`, `N*m`, `W`, `A`, `V`.
  - `default_units` solo vale al crear el store. Con un backend que ya tiene revisiones es `ModelError`, y se cambian con `set_default_units()`. `Store.open()` no lo admite: las lee del store.
- Se dan como una lista de unidades. La dimensión de cada una la deduce el motor (`["mm", "deg", "kg", "s", "N", "N*m"]`), y dos unidades de la misma dimensión son un error. El ángulo es una dimensión propia (regla H), así que `deg` (ángulo) y `rpm` (ángulo/tiempo) no chocan con `Hz` (1/tiempo).
- No se deducen unidades derivadas: `mm` y `s` no implican `mm/s`. Si se quiere un valor por defecto para la velocidad, se declara.
- Las temperaturas (`degC`, `degF` y sus diferencias) se excluyen: un literal junto a una temperatura es ambiguo entre punto y salto (REQ-UNI-006).
- Las unidades por defecto son **contenido versionado del store**, como las tablas. Cambiarlas es una escritura (una revisión), y queda en el historial quién las cambió y cuándo. No reescribe ninguna expresión existente. En M1 viven en el store en memoria; el formato `jsonfile` las incluye en M2.
- API: `store.default_units()` → `tuple[str, ...]` y `store.set_default_units(units)`. Esta segunda es una escritura directa más y se puede agrupar en `update()`/`transaction()`. Las que se pasan al constructor se registran como la primera escritura del store.
- El usuario ve lo que se completó leyendo la expresión guardada (`parameter(ref).expression`, la UI, la CLI), igual que con REQ-PAR-008. `set()` no cambia de firma.

### 2. Qué se completa al guardar
Sobre el AST de la expresión, solo **literales numéricos** (con o sin signo), nunca subexpresiones ni referencias:

| Contexto del literal | Se completa con | Ejemplo (por defecto `mm`, `deg`) |
|---|---|---|
| Es toda la expresión y el parámetro declara unidad | la unidad **declarada** (REQ-PAR-008, sin cambios) | `"120"`, `unit="m"` → `120[m]` |
| Operando de `+`, `-`, `<`, `==`… cuyo otro operando es una cantidad | la unidad por defecto de la dimensión de ese otro operando | `largo + 5` → `largo + 5[mm]` (aunque `largo` esté en `m`) |
| Argumento de `sin`, `cos`, `tan` | la unidad por defecto del ángulo | `sin(30)` → `sin(30[deg])` |
| Factor de `*`, `/`, exponente, argumento de otras funciones (incluidas `min`, `max`, `abs`) | nada | `2 * radio`, `radio ** 2`, `max(espesor, 2)` (sigue siendo error de unidades) |

- La dimensión del otro operando se obtiene evaluando esa subexpresión contra el snapshot actual, con el evaluador de siempre. Si no se puede (referencia sin resolver, en error, otro operando sin unidad) o su dimensión no tiene unidad por defecto, el literal se deja como está, y la evaluación dará el error de siempre.
- Solo se inserta `[unidad]` tras el literal, usando las posiciones del AST. El resto del texto del usuario no cambia.
- Se aplica en todos los caminos de escritura, igual que REQ-PAR-008: API (`set`, `update()`, `transaction()`), CLI e importación de hojas, completando antes de comparar con la base (M2).
- Afecta a la expresión nominal y a los campos-expresión (tolerancia, incertidumbre, límites; ADR-0017), con el mismo contexto. Un campo que sea un literal suelto se completa con la unidad del parámetro.

### 3. Montajes, variantes y sesiones
- El texto montado o materializado ya está completado en su origen: no se vuelve a tocar.
- Un override local sobre un parámetro montado lo escribe el anfitrión, así que se completa con las unidades por defecto del anfitrión.
- Las sesiones y variantes (M3–M4) completan con las unidades por defecto de su base. En v1 cambiarlas solo se hace sobre el store, no dentro de una sesión.

## Alternativas consideradas
### A. Store (propuesta)
- Pros: coincide con el proyecto real (ADR-0013/0015), un solo sitio donde mirar, versionado y permisos ya resueltos, y no hace falta resolver los montajes porque llegan explícitos.
- Contras: un store con tablas de convenios distintos (p.ej. mecánica en `mm`, obra en `m`) no puede tener los dos.

### B. Namespace
- Pros: separa convenios dentro de un store.
- Contras: los namespaces son montajes o copias de variantes, no proyectos. Habría que definir qué hacen las tablas de la raíz y cómo se reparten las unidades por defecto entre un montaje y sus overrides.

### C. Tabla
- Pros: máxima granularidad.
- Contras: demasiado granular para el uso previsto (lo dijo el autor). Obliga a repetir la configuración en cada tabla, y el mismo `5` significa cosas distintas según la tabla.

### D. Herencia store → namespace → tabla
- Pros: cubre todos los casos.
- Contras: hay que explicar de dónde sale cada unidad. Como el texto queda explícito, el beneficio es solo de comodidad al escribir. Se puede añadir más adelante sobre A sin romper nada: una tabla que sobrescribe la unidad de alguna dimensión.

### E. Preferencia de quien escribe, sin versionar (UI, CLI o argumento de la llamada)
- Pros: como el texto queda explícito, técnicamente no hace falta guardar las unidades por defecto. Sin cambio de formato.
- Contras: dos personas del mismo proyecto obtienen unidades distintas al escribir lo mismo, y la importación de hojas y la API darían resultados distintos según quién las use. Se pierde el convenio de proyecto, que es lo que se busca.

### F. Interpretar los literales al evaluar, sin reescribir
- Contras: cambiar las unidades por defecto cambiaría valores sin que cambie ninguna definición. Afectaría a la semántica (ADR-0016) y a la reproducibilidad. Se descartó por lo mismo en REQ-PAR-008.

## Consecuencias
- Requisito nuevo **REQ-UNI-010** (SHOULD, M1). El estudio §9.3 lo llamaba "REQ-UNI-009, provisional", id que ahora es el de los ángulos.
- Hace falta un reescritor de literales en `expr`, junto al parser, que inserta texto por posición. Necesita el snapshot para inferir dimensiones, así que se llama desde el store al guardar, no desde el parser.
- Formato (M2): la revisión guarda las unidades por defecto. Cambia el formato (ADR-0016, versión de formato), no la semántica.
- La regla H no se relaja: sin unidades por defecto, `90[deg] + 1` sigue siendo error. Con `deg` por defecto se guarda `90[deg] + 1[deg]`.
- `sin(30)` cambia de significado al configurar `deg`, pero solo para lo que se escriba a partir de entonces, y queda visible en el texto guardado.

## Preguntas abiertas
- ~~¿Un store nuevo nace sin unidades por defecto o con un preset?~~ Vacío, con la opción de pasar una lista o un preset (`SI_DEFAULTS`, `ENGINEERING_DEFAULTS`) al constructor.
- ~~¿Se completan los literales de `min()`/`max()`/`abs()`?~~ No en v1: solo operadores y trigonometría.
- ~~¿`set()` informa de lo que completó?~~ No: se lee la expresión guardada.

## Historial de acuerdos
- 2026-11-08: **ámbito store**, completar con la **unidad por defecto de la dimensión** del otro operando (no con la unidad de ese operando: `largo + 5` → `largo + 5[mm]` aunque `largo` esté en `m`), al guardar y en todos los caminos de escritura; versionadas como contenido del store. Store vacío por defecto, o con una lista o un preset (`SI_DEFAULTS`, `ENGINEERING_DEFAULTS`) en el constructor. `min`/`max`/`abs` no se completan en v1. Lo completado se ve en la expresión guardada. Se acepta el ADR.
- 2026-11-26: `materialize()` se retira (ADR-0007): los namespaces de un store son suyos o de sus montajes.
