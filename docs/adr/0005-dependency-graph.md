# ADR-0005: Grafo de dependencias y evaluación incremental

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-DEP-001…010, REQ-TAB-003, REQ-TAB-007, REQ-NFR-006, REQ-NFR-007

## Contexto
Los parámetros forman un grafo de dependencias que puede cruzar tablas y namespaces (incluidos montajes). Es obligatorio detectar ciclos; es deseable reevaluar solo lo afectado por un cambio. Las tablas son pequeñas (≤ ~200 parámetros) pero un store puede tener varias.

## Decisión
### Grafo
- Grafo **global del store**: nodos = `Ref(namespace, table, name)` (incluye namespaces montados, ADR-0015); aristas = referencias extraídas del AST sin evaluar.
- Índices directo (`depends_on`) e inverso (`dependents`) mantenidos incrementalmente al cambiar una definición.
- **Resolución relativa** (ADR-0010): una arista `tabla.param` desde un namespace depende de qué tablas existen. Al crear o borrar una tabla se recalculan solo las referencias relativas potencialmente afectadas; si alguna cambia de destino se emite el aviso de cambio de destino.
- **Nodos por campo** (ADR-0017): además del nominal, cada campo declarado (`tolerance`, `uncertainty`, `min`, `max`) es un nodo (`ancho#max`). Un campo puede depender del nominal de su propio parámetro (tolerancias relativas); el nominal nunca depende de sus campos, por lo que no hay ciclo.
  - **Representación interna** (acordado 2026-11-03): el nodo de un campo es un `FieldRef(ref, field)` que solo existe dentro de `graph` y `engine` (nodos `Ref | FieldRef`). La API pública no cambia: `Ref` sigue teniendo tres partes, el `Snapshot` solo contiene parámetros y los campos resueltos se leen en su `ResolvedValue` (`.tolerance`, `.max`…), porque las expresiones nunca pueden leer un campo.
  - Así se evitan ciclos falsos: dos piezas que se acotan mutuamente (`eje.d` con `max="agujero.d"` y `agujero.d` con `min="eje.d"`) no forman ciclo, porque los nominales no dependen de sus límites. Y cambiar la referencia de un límite solo reevalúa ese campo, no el nominal ni sus dependientes.
  - Alternativas descartadas: un cuarto componente `field` en `Ref` (superficie pública nueva para algo que las expresiones no leen); un nodo por parámetro con la unión de dependencias (ciclos falsos y reglas especiales para la autorreferencia).
- Referencias a parámetros inexistentes: el nodo queda en error (`UnresolvedReferenceError`) y se mantiene una arista "pendiente" que se resuelve si el parámetro se crea después.

### Evaluación
- **Completa** en orden topológico, con el algoritmo de Kahn sobre los nodos que no están en ciclos (unas 20 líneas en `graph`). Los ciclos se identifican antes con Tarjan (componentes fuertemente conexas); sus nodos se marcan `error(CycleError(path))` y se evalúa el resto. No se usa `graphlib.TopologicalSorter` (stdlib) porque lanza `CycleError` al primer ciclo, y aquí hay que apartar los ciclos y seguir.
- **Incremental**: al cambiar `p`, cierre transitivo de dependientes de `p`, ordenado topológicamente; solo se reevalúan esos nodos.
- **Errores como valores**: un nodo en error propaga `error(UpstreamError(cause=ref))` a sus dependientes; nunca aborta la evaluación global.
- **El error guardado es un dato, no una excepción** (acordado 2026-11-17): `ResolvedValue.error` es un `ErrorInfo` inmutable, paralelo a `Notice`: `code` (`ErrorCode`: `unit`, `cycle`, `unresolved_reference`, `upstream`, `syntax`, `not_allowed`, `too_complex`, `evaluation`), `message`, y los datos que hagan falta (`ref` del parámetro que falta o está en error, `path` del ciclo, `field` que falló, `position` de un error de sintaxis). Se compara por valor y se puede serializar; el motor sigue lanzando y capturando excepciones y las convierte al guardarlas. `value()` lanza una excepción **nueva** construida con `ErrorInfo.exception()`, de la clase que corresponde al código, así que `except EvaluationError` sigue funcionando. Motivo: una instancia de excepción compartida entre lectores se comparaba por identidad, no se serializaba y relanzarla la modificaba (traceback). Alternativa descartada: guardar la clase de la excepción en vez de un código; conserva la jerarquía para `issubclass`, pero exige traducir nombres para serializar.
- **Los campos no se propagan, ni sus valores ni sus errores** (acordado 2026-11-03): los dependientes de un parámetro solo dependen de su nominal. Un campo que no se puede evaluar deja el parámetro en error (ADR-0017), pero sus dependientes se siguen evaluando con el nominal, que es válido. Propagarlo haría depender a los dependientes de los campos y reintroduciría los ciclos falsos anteriores.
- Propiedad verificable: *incremental ≡ completa* (test con hypothesis sobre grafos aleatorios). La evaluación completa se mantiene como modo de referencia.

### Consistencia en el commit: `strict`
Dentro de una sesión todo está permitido (trabajo en curso). El commit exige un mínimo de consistencia:

| `strict` | Ciclos nuevos | Otros errores nuevos (referencia rota, unidades incompatibles…) |
|---|---|---|
| `"cycles"` **(por defecto)** | rechaza el commit | permite, con aviso en el informe |
| `True` | rechaza | rechaza |
| `False` | permite, con aviso | permite, con aviso |

"Nuevo" = no presente en el head antes del commit.

**La política es del store** (`Store(strict="cycles")`, por defecto) y cada `commit(strict=…)` puede sobrescribirla. Escrituras directas sin sesión (acordado 2026-11-02):
- Un ciclo nuevo se rechaza con `StrictCommitError` (con `"cycles"` o `True`).
- Otros errores nuevos se aceptan **sin aviso**: al construir una tabla paso a paso hay referencias rotas temporales en cada línea (`a = b + 1` antes de definir `b`), y avisar de cada una sería ruido. Siguen visibles como valores y en `cosmovars check`.
- Con `strict=True` una escritura directa que introduzca cualquier error se rechaza.
- Los errores nuevos aceptados solo se informan en commits de sesión, en `CommitReport.new_errors` (referencia → error); "con aviso" en la tabla significa eso, no un `Notice` ni un warning de Python.

### Renombrar y borrar
- `rename()` **reescribe automáticamente** todas las expresiones del store que referencian el parámetro (también desde otras tablas y namespaces), en el mismo commit. La reescritura sustituye solo el token, usando las posiciones del AST, y conserva el formato del usuario.
- `delete()` está permitido; los dependientes quedan en error y el informe del commit los lista. Con `strict=True` se rechaza.
- Los overrides sobre montajes no se reescriben si el origen renombra: aplica la regla de huérfanos (ADR-0015).

## Alternativas consideradas
### A. Reevaluar siempre todo
- Pros: trivial, imposible que quede desincronizado.
- Contras: escala peor con varias tablas enlazadas y con el servicio. Se mantiene como modo de referencia para tests.

### B. Evaluación perezosa con memoización (pull) por parámetro
- Contras: las lecturas mutarían caché (complica concurrencia) y contradice el snapshot listo para leer. (La pereza sí se usa a nivel de snapshot de variantes/montajes que siguen el head, ADR-0006.)

### C. Librería de grafos (networkx)
- Contras: dependencia innecesaria; Kahn y Tarjan son pocas líneas.

### D. Rechazar cualquier error en el commit por defecto
- Contras: impide pasos intermedios legítimos (p.ej. referenciar un parámetro que se creará en el siguiente commit).

### E. Renombrar sin reescritura (romper referencias)
- Contras: mantener las ecuaciones sería tedioso y propenso a errores.

## Consecuencias
- El grafo es parte del estado del store y de cada overlay (sesión o variante), que tiene su grafo derivado copy-on-write.
- La reescritura de referencias necesita conservar texto original y posiciones de los nodos del AST.

## Historial de acuerdos
- 2026-11-02: nodos por campo para tolerancia, incertidumbre y límites (ADR-0017).
- 2026-11-02: política `strict` con `"cycles"` por defecto; `rename()` con reescritura automática; `delete()` con dependientes en error; recálculo de referencias relativas al crear/borrar tablas.
- 2026-11-23: sin caída implícita (ADR-0020), una referencia apunta siempre a la misma tabla aunque se creen o borren otras: desaparecen el recálculo de destinos y el aviso de cambio de destino. Los nodos son `Ref(path, table, name)`.
- 2026-11-02: política `strict` a nivel de store; escrituras directas rechazan ciclos y aceptan otros errores sin aviso.
- 2026-11-03: nodos de campo como `FieldRef` interno a `graph`/`engine`; los campos no propagan ni valores ni errores a los dependientes.
- 2026-11-03: el informe del commit lista los errores nuevos aceptados en `CommitReport.new_errors` (antes `warnings: tuple[str]`).
- 2026-11-17: el orden topológico es un Kahn propio, no `graphlib` (corrige el texto, que no coincidía con el código desde M1).
- 2026-11-17: `ResolvedValue.error` y `CommitReport.new_errors` guardan `ErrorInfo` (código, mensaje y datos) en lugar de la instancia de excepción; `value()` lanza una excepción nueva cada vez.
