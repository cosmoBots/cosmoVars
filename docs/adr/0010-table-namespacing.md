# ADR-0010: Tablas y namespaces

- **Estado**: Superseded by [ADR-0020](0020-namespace-tree.md) (2026-11-23); antes Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-TAB-001…007, REQ-EXP-003, REQ-OVL-013

## Contexto
Los parámetros se agrupan en tablas, con acceso `tabla.param`. La spec pregunta si las tablas deben ser jerárquicas. Además, `materialize()` (ADR-0007) necesita crear copias de varias tablas que se referencian entre sí sin colisionar con las originales.

## Decisión
**Namespaces de un único nivel**, sin jerarquías.

- Un store contiene tablas en la **raíz** y tablas dentro de **namespaces**. Un namespace es solo un nombre identificador que agrupa tablas; no se anidan.
- Nombres de tabla y namespace: identificadores únicos en su ámbito. `const` está reservado como tabla de la raíz (constantes físicas, ADR-0003): no puede usarse como nombre de tabla en ningún namespace ni como namespace. Se aplican además los nombres reservados de ADR-0003.
- **Sintaxis de referencia**: el número de segmentos indica el significado, sin ambigüedad:

  | Referencia | Significado |
  |---|---|
  | `largo` | parámetro de la misma tabla |
  | `materiales.densidad` | tabla + parámetro (resolución relativa, ver abajo) |
  | `ligero.materiales.densidad` | namespace + tabla + parámetro (absoluta) |

- **Resolución relativa**: dentro de una tabla del namespace `ns`, la referencia `tabla.param` se busca primero en `ns.tabla` y, si no existe, en la `tabla` de la raíz. Desde la raíz, `tabla.param` siempre es la raíz.
  - **Se decide por existencia de la tabla, no del parámetro** (acordado 2026-11-03): si existe `ns.tabla`, la referencia apunta a ella aunque `param` no exista todavía, y queda en error (`UnresolvedReferenceError`) hasta que se defina. El cambio de destino, y su aviso, ocurren al crear o borrar la tabla. Es predecible y coincide con `materialize()`, que copia tablas completas.
  - Alternativa descartada: resolver por parámetro, cayendo a la raíz si falta en `ns.tabla`. Sería un overlay implícito por parámetro, con más sombras posibles y difícil de razonar.
- **Aviso de cambio de destino**: si la creación o el borrado de una tabla hace que una referencia relativa pase a resolverse en otra tabla (p.ej. se crea `ligero.materiales` y `materiales.densidad` en `ligero.chasis` deja de apuntar a la raíz), el grafo lo detecta y lo notifica, igual que los parámetros huérfanos (ADR-0007).
- **Uso en `materialize()`**: `variant.materialize(namespace="ligero")` copia las tablas al namespace manteniendo sus nombres; las referencias entre tablas copiadas se resuelven solas por la regla relativa, sin reescribir expresiones. Las tablas no copiadas siguen resolviéndose en la raíz (detalles en M4, ADR-0007).
- Permisos asignables por namespace además de por tabla (ADR-0012).
- Rutas REST: `/tables/{t}` (raíz) y `/namespaces/{ns}/tables/{t}` (o `{ns}.{t}` como identificador; se concreta en ADR-0011).

## Alternativas consideradas
### A. Tablas planas sin namespaces
- Pros: lo más simple.
- Contras: `materialize` tendría que inventar nombres (`chasis_ligero`) y reescribir referencias cruzadas; sin forma de agrupar.

### B. Namespaces jerárquicos (`a.b.c.tabla.param`)
- Pros: organización arbitraria; podría reflejar el árbol de proyectos de Redmine.
- Contras: la resolución relativa exige buscar subiendo niveles (como los ámbitos de Python), con ambigüedad sobre qué tabla gana; permisos, UI y export se complican. El caso Redmine se cubre con un store por proyecto raíz (ADR-0013).

### C. Namespace por convención en el nombre (`ligero_chasis`)
- Pros: cero coste.
- Contras: sin semántica; obliga a reescribir referencias.

### D. Sin resolución relativa (siempre absoluta)
- Pros: sin efectos de "sombra".
- Contras: `materialize` volvería a requerir reescribir referencias; expresiones más verbosas.

## Consecuencias
- `Ref` pasa a ser `(namespace | None, table, name)`.
- La resolución relativa introduce un posible efecto sombra (una tabla nueva en el namespace tapa la de la raíz); se mitiga con el aviso de cambio de destino.
- Pasar a jerarquía en el futuro implicaría revisar la regla de resolución; la sintaxis por segmentos no lo impide.

## Historial de acuerdos
- 2026-11-02: namespaces de un único nivel con resolución relativa (namespace propio → raíz); `materialize` se apoya en ellos.
- 2026-11-03: resolución relativa por existencia de la tabla; aviso de cambio de destino al crear o borrar la tabla; `const` prohibido como tabla en cualquier namespace.
