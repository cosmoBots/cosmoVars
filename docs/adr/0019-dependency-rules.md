# ADR-0019: Reglas de dependencia entre módulos

- **Estado**: Accepted (2026-11-17)
- **Fecha**: 2026-11-17
- **Requisitos relacionados**: REQ-NFR-009

## Contexto
Hasta ahora la arquitectura ordenaba los módulos en 11 niveles (0–10) y un módulo solo podía importar niveles estrictamente inferiores o su propio paquete. La tabla estaba escrita dos veces, en `architecture.md` §2 y en el test de capas, y nunca tuvo ADR.

El grafo real de importaciones es menos profundo que la tabla:
- `units`, `model` y `expr` no dependen del resto del núcleo (`expr` solo usa el puerto `units.base`). Es la propiedad más valiosa del diseño, porque se pueden leer, probar y cambiar por separado, y la regla de niveles no la nombraba.
- Entre `expr` y `model` no hay dependencia, aunque estuvieran en niveles distintos.
- El resto del núcleo tiene cuatro escalones de verdad: hojas → `graph`/`engine` → `overlay` → `store`.

Los niveles tenían costes: dos tablas que sincronizar con cada módulo nuevo, niveles que había que elegir sin motivo de comportamiento (`backends`, `mounts`) y tipos colocados donde la regla permitía, no donde correspondían (`Track` acabó en `model` porque `overlay` y `mounts` compartían nivel).

## Decisión
Tres reglas:

1. **Cuatro grupos**, de abajo arriba: **base** (`errors`, `_planned`, `_version`, `_names`, `_layered`, `_features`, `semantics`), **núcleo** (todo lo demás), **formatos** (`io`) y **entradas** (`cli`, `service`). Un módulo importa de su propio grupo o de uno inferior. Ningún módulo importa la fachada `cosmovars`, y la fachada no importa formatos ni entradas.
2. **Sin ciclos** entre los paquetes del núcleo.
3. **Hojas**: `units` y `model` solo importan base; `expr` solo importa base y el puerto de unidades.

Los imports solo de tipos (`TYPE_CHECKING`) cuentan como cualquier otro.

Lo comprueba `tests/architecture/test_layering.py`. Un paquete nuevo del núcleo no se declara en ninguna tabla.

## Alternativas consideradas
### A. Mantener los 11 niveles
- Pros: ya escrito y probado; fija un orden total.
- Contras: los costes del contexto.

### B. Grupos y prohibición de ciclos, sin hojas
- Pros: dos frases.
- Contras: `model` podría importar `expr` o `units` importar `model` mientras no cerraran un ciclo; se perdería la propiedad de las hojas.

### C. Herramienta externa (`import-linter`)
- Pros: contratos declarativos mantenidos por otros.
- Contras: una dependencia de desarrollo para lo que cabe en un test corto con la stdlib (ADR-0001).

## Consecuencias
- Desaparece la tabla de niveles; queda la lista corta de base, formatos y entradas.
- `graph`, `engine`, `overlay`, `mounts` y `store` quedan ordenados solo por la prohibición de ciclos. Una importación nueva que no cierre un ciclo (por ejemplo `graph` → `overlay`) no la detecta el test; se ve en revisión.
- `Track` vuelve a `overlay`, junto a las variantes, y `mounts` lo importa de ahí.
- Sin relación con las capas, pero revisado a la vez: `UpstreamError.cause` guarda el texto de la referencia (`str`), como `UnresolvedReferenceError.ref`, porque `errors` no puede importar `model` sin un ciclo.

## Historial de acuerdos
- 2026-11-17: aceptada la opción con hojas declaradas; los imports de `TYPE_CHECKING` cuentan; `Track` a `overlay` y `UpstreamError.cause` como `str`.
