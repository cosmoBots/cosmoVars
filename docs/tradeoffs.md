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
| `import cosmovars` (sin extras), en frío, **en Linux** | < 100 ms | — |
| `import cosmovars`: coste del código propio, con sus dependencias de la stdlib ya cargadas (cualquier plataforma) | < 100 ms | Provisional |
| Módulos de la stdlib que arrastra `import cosmovars` | ≤ 40 | Provisional |
| Memoria del servicio en reposo | < 100 MB | — |

### Store denso (`dense-design`)
Escenario en el límite de diseño: 20 tablas de 150 parámetros en 4 namespaces más una tabla `hub` de 20 literales (3020 parámetros, ~6800 referencias, más de la mitad entre tablas, profundidad ~33, un 10 % con tolerancia, unidades `mm`/`cm`/`m` con conversión). Los presupuestos de tiempo extienden REQ-NFR-006/007/008 por parámetro, sin cifras absolutas nuevas; los de memoria son **provisionales** hasta medir la implementación de M1.

| Operación | Objetivo | Origen |
|---|---|---|
| Construir y evaluar el store (una escritura por parámetro; incluye parsear) | < 1 ms por parámetro | REQ-NFR-006, relajado el 2026-11-09: en M1 se midieron 0,35 ms en Windows y 0,46–0,78 en Linux (Docker), el 70 % en aritmética de unidades; una transacción solo ahorra un 12 % |
| Cambiar un parámetro sin dependientes | < 5 ms, sin depender del tamaño del store | REQ-NFR-007 |
| Cambiar el literal con más dependientes | < 5 ms + 0,25 ms por parámetro afectado | REQ-NFR-006/007 |
| Lectura por referencia textual | < 20 µs | REQ-NFR-008 |
| Memoria retenida por el store evaluado | < 8 KiB por parámetro | Provisional |
| Memoria extra por snapshot retenido tras un cambio pequeño, promediada sobre 100 cambios (incluye los aplanados cada 32 capas) | < 64 B por parámetro (una copia completa son ~100 B) | Provisional (ADR-0006: capas sobre el snapshot anterior) |

El import en frío lo dominan los módulos de la stdlib (`dataclasses`, `typing`, `pathlib`…), cuyo coste depende mucho de la máquina: solo `import dataclasses` cuesta ~37 ms en Linux y ~160 ms en un Windows lento. Por eso el presupuesto en frío se mide solo en Linux (plataforma de referencia: CI y Docker) y en todas se presupuestan el código propio y el número de módulos de la stdlib (2026-11-07, Python 3.12: frío 75 ms en Linux y 210 ms en Windows; propio 35 y 78 ms; 30 y 28 módulos). En Linux con 3.13 y 3.14: frío 60 y 64 ms, propio 29 y 31 ms, 32 y 33 módulos de la stdlib. La máquina de desarrollo es algo antigua: en un equipo actual las cifras deberían ser mejores.

Se verifican en `tests/performance` (marcador `perf`, no se ejecuta por defecto; en CI solo los deterministas, módulos y memoria, porque los tiempos dependen del runner; los de tiempo llevan el marcador `timing` y se comprueban en Docker). El seguimiento detallado (tiempos, memoria `tracemalloc`, RSS, huella de `import cosmovars`, perfil `cProfile`) y su evolución entre hitos se hace con el informe de profiling descrito en [testing](testing.md#rendimiento-y-profiling).

## Riesgos que aceptamos
- Python más lento que un lenguaje compilado: irrelevante a esta escala.
- Mantener un contrato OpenAPI manual.
- Si se elige motor de unidades propio: cobertura de unidades menor que pint/astropy.
