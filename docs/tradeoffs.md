# Compromisos asumidos

> Estado: **borrador**. Lo que cosmovars decide **no** hacer (o hacer de forma limitada) para mantenerse simple. Revisar si cambian los casos de uso.

## Escala
| Supuesto | Valor de diseño | Si se supera… |
|---|---|---|
| Parámetros por tabla | ≤ ~200 (diseño probado hasta 1000) | Revisar copias de snapshot y evaluación |
| Tablas por store | decenas | Revisar grafo global |
| Usuarios concurrentes (servicio) | 10–20 activos, decenas en total | Varios procesos requerirían estado compartido externo |
| Procesos de servicio | **1** | Múltiples workers exigen coordinación (SQLite + notificación) |

No se diseña "por si un día hay 500 usuarios" (spec). Si llega, se abordará entonces.

## Funcionalidad limitada a propósito
- **Expresiones baratas y sin efectos**: sin bucles, sin condicionales en v1, sin funciones de usuario (nunca), sin acceso a I/O. Cálculos costosos se hacen fuera y se introducen como literales.
- **Unidades con offset** (°C, °F): solo conversión absoluta; sumar/multiplicar temperaturas con offset es error explícito.
- **Tipos**: `float`, `int`, `str`, `bool`. Sin arrays, structs ni fechas en v1.
- **Namespaces de un único nivel**, sin jerarquía.
- **Montajes de un solo nivel**: un store montado no monta otros.
- **Conflictos por parámetro**, sin merge 3-way de expresiones.
- **Versionado propio y simple** (changesets + checkpoints), no un git de datos completo; Dolt descartado por peso operativo.
- **Hojas de cálculo (ODS, XLSX)**: expresiones como texto, nunca fórmulas nativas (ADR-0009).
- **Permisos por tabla**, no por parámetro.
- **Sin caché distribuida**, sin cola de mensajes, sin base de datos servidor.

## Presupuestos de rendimiento (hardware de desarrollo)
| Operación | Objetivo | Requisito |
|---|---|---|
| Evaluación completa, tabla sintética de 200 params con unidades | < 50 ms | REQ-NFR-006 |
| Reevaluación incremental tras cambiar un parámetro | < 5 ms | REQ-NFR-007 |
| Lectura de un valor del snapshot por referencia textual (`snapshot["t.p"]`, incluye parsear la referencia) | O(1), < 20 µs | REQ-NFR-008 |
| `import cosmovars` (sin extras) | < 100 ms | — |
| Memoria del servicio en reposo | < 100 MB | — |

Se verifican en `tests/performance` (marcador `perf`, no se ejecuta por defecto; sí en CI en un job informativo).

## Riesgos que aceptamos
- Python más lento que un lenguaje compilado: irrelevante a esta escala.
- Mantener un contrato OpenAPI manual.
- Si se elige motor de unidades propio: cobertura de unidades menor que pint/astropy.
