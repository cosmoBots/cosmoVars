# ADR-0020: Árbol de namespaces y referencias explícitas

- **Estado**: Accepted (2026-11-23); sustituye a ADR-0010
- **Fecha**: 2026-11-23
- **Requisitos relacionados**: REQ-TAB-005…007, REQ-EXP-003, REQ-DEP-010, REQ-OVL-013, REQ-STO-002…008

## Contexto
ADR-0010 eligió namespaces de un único nivel con resolución relativa: dentro de `ns`, `tabla.param` busca `ns.tabla` y, si no existe, cae a la raíz. El número de segmentos de una referencia decidía su significado (2 = tabla, 3 = namespace). Al preparar M4 (variantes, `materialize()`, montajes) salieron tres problemas con el mismo origen:

1. **`materialize()` de tablas que ya están en un namespace.** Una variante puede tocar `aero.alas`; su copia en `ligero` tendría que ser `ligero.aero.alas` (dos niveles). Aplanarla en `ligero.alas` rompe sus referencias: `perfil.cl` apuntaba a `aero.perfil` y pasaría a buscar `ligero.perfil` y después la raíz.
2. **Montar un store que tiene namespaces** (`corp.normas.iso.x`) también necesita dos niveles.
3. **La caída a la raíz escapa de un montaje**: si `corp.materiales` referencia una tabla que no existe en `corp`, la regla la buscaría en la raíz del anfitrión y podría resolverla contra otra tabla sin avisar.

La resolución implícita por niveles (subir de namespace en namespace, como los ámbitos de Python) no lo arregla: desde `ligero.aero.alas`, la búsqueda `ligero.aero.perfil` → `ligero.perfil` → `perfil` no pasa nunca por `aero.perfil`, que era el destino original.

## Decisión
**Un árbol de namespaces de profundidad libre con referencias explícitas: sin caída implícita a otro namespace.**

### Estructura
- Un store contiene tablas y namespaces; un namespace contiene tablas y otros namespaces. Un namespace existe mientras contiene algo (como hasta ahora, no se crea vacío).
- Dentro de un mismo namespace, los nombres de tablas y namespaces son únicos entre sí: no puede haber una tabla `aero` y un namespace `aero` en el mismo sitio.
- `root` pasa a ser un nombre reservado, como `const`: no puede usarse como tabla, namespace ni parámetro.

### Referencias en expresiones
| Referencia | Significado |
|---|---|
| `largo` | parámetro de la misma tabla |
| `alas.masa` | tabla `alas` del **mismo** namespace; si no existe, error |
| `root.materiales.densidad` | absoluta: tabla `materiales` de la raíz |
| `root.aero.alas.masa` | absoluta: namespace `aero`, tabla `alas` |
| `const.g0` | constantes integradas, válida desde cualquier sitio (ADR-0003) |

- Detrás de `root`, los dos últimos segmentos son siempre `tabla.param` y los anteriores la ruta de namespaces, así que la profundidad no introduce ambigüedad.
- `tabla.param` **no cae** a otro namespace. Si la tabla no existe en el mismo namespace, la referencia queda en error (`UnresolvedReferenceError`) y el mensaje sugiere la forma absoluta cuando la tabla existe en la raíz.
- Todo es Python válido para `ast.parse` (ADR-0003): una cadena de atributos con `root` como cabeza. No hace falta ninguna pasada léxica propia.
- Las expresiones de las tablas de la raíz se escriben igual que antes.

### Referencias en la API, la CLI y los formatos
- No hay contexto, así que toda referencia cualificada es absoluta y se escribe **sin** `root`: `aero.alas.masa`, `materiales.densidad`. Los dos últimos segmentos son tabla y parámetro; un nombre de tabla cualificado es la ruta más la tabla (`aero.alas`).
- `root.` solo aparece dentro de expresiones, donde marca la diferencia entre "mismo namespace" y "absoluta".

### Montajes (ADR-0015)
- Un montaje es un namespace de la raíz (`root.corp`) cuyo contenido es otro store en una revisión.
- **Dentro de un montaje, `root` es la raíz del store montado.** Sus expresiones se evalúan como en su store de origen y ninguna referencia sale del montaje (como `crate::` en Rust).
- El store montado puede tener namespaces propios: `root.corp.normas.iso.limite`.
- Un override local sobre un parámetro montado se evalúa en el contexto del montaje: solo ve el store montado, no el anfitrión.
- Sigue sin haber montajes de montajes (ADR-0015), por reproducibilidad, no por la estructura.

### Mover y renombrar
- Renombrar o mover una tabla o un namespace reescribe las referencias absolutas que apuntan a ella.
- Si al mover una tabla una referencia de mismo namespace dejaría de encontrar su destino, se reescribe en forma absoluta.
- Desaparece el aviso de cambio de destino de ADR-0010: sin caída implícita, crear o borrar una tabla ya no cambia a qué apunta otra referencia.

### `materialize()` (ADR-0007)
- `variant.materialize("ligero")` crea en una revisión de la línea principal una copia de cada tabla **afectada** (las que la variante toca y las que dependen de ellas), **conservando su ruta** bajo `ligero`: `materiales` → `ligero.materiales`, `aero.alas` → `ligero.aero.alas`.
- Las copias tienen las definiciones que la variante ve en ese momento. Sus referencias se reescriben:
  - a una tabla también copiada → a la copia;
  - a una tabla no copiada → en forma absoluta a la original (`motor.masa` en `ligero.chasis` pasa a `root.motor.masa`).
- Una tabla de un montaje que la variante toca se copia como tabla propia del anfitrión (`ligero.corp.materiales`), con sus referencias reescritas en forma absoluta hacia `root.corp`.
- El namespace destino no puede existir (`ModelError`). No toca las tablas originales ni la variante.

## Alternativas consideradas
### A. Un nivel con caída a la raíz (ADR-0010)
- Pros: expresiones cortas y `materialize()` sin reescritura para tablas de la raíz.
- Contras: los tres problemas del contexto; la caída implícita obliga a avisar del cambio de destino.

### B. Varios niveles con resolución implícita subiendo niveles
- Pros: expresiones cortas a cualquier profundidad.
- Contras: ambigüedad sobre qué tabla gana; `materialize()` de un subárbol sigue rompiendo referencias; los montajes necesitan una frontera especial.

### C. Sintaxis propia (`::`, `$`, `#`)
- Pros: la ruta se ve de un vistazo (`aero::alas.masa`, `::materiales.densidad`).
- Contras: ninguna es Python válido (`#` empieza un comentario, `$` y `::` no existen), así que exigen una pasada léxica antes de `ast.parse` y que todas las herramientas que reescriben expresiones la conozcan. `$` choca además con `${cv:…}` de cosmoSys y con LaTeX.

### D. Siempre absoluta, sin forma de mismo namespace
- Pros: una sola forma de referencia entre tablas.
- Contras: las tablas de la raíz, el caso más común, tendrían que escribir `root.` en todas sus referencias.

## Consecuencias
- Se pierde la caída implícita: un subsistema escribe `root.materiales.densidad`, más largo pero sin sorpresas.
- `Ref` pasa a llevar la ruta de namespaces (una tupla, vacía en la raíz) en lugar de un namespace opcional.
- Cambian el parser, el grafo (resolución), el modelo de tablas, el formato `jsonfile` (directorios anidados), la columna de namespace de SQLite, los formatos de hoja, la CLI y las rutas REST. Sin usuarios todavía, no hace falta migración (ADR-0016).
- `materialize()` reescribe expresiones; reutiliza la reescritura que ya hace `rename`.
- Los permisos por namespace (ADR-0012) se aplican a un subárbol.

## Historial de acuerdos
- 2026-11-23: árbol de namespaces de profundidad libre, sin caída implícita, con `root` como cabeza de las referencias absolutas; sustituye a ADR-0010. Dentro de un montaje, `root` es la raíz del store montado. `materialize()` copia las tablas afectadas conservando su ruta y reescribe las referencias.
- 2026-11-23: aceptado con sus detalles: referencias de la API, la CLI y los formatos sin `root`; tablas y namespaces con nombres únicos entre sí en el mismo sitio; overrides de un montaje evaluados en el contexto del montaje; montajes solo en la raíz.
- 2026-11-25 (paso 8 de M4, ADR-0015): `resolve_reference(text, origin, mounts)` recibe los nombres de los montajes; si `origin` está dentro de uno, `root.` resuelve en ese montaje. `materialize()` resuelve las referencias de una tabla montada con esa regla y las reescribe hacia la ruta absoluta del anfitrión. Un montaje ocupa su nombre en la raíz como una tabla o un namespace.
- 2026-11-26: `materialize()` se retira (ADR-0007); lo dicho aquí sobre sus copias y la reescritura de referencias queda sin uso. La reescritura de `rename` y la resolución con montajes no cambian.
