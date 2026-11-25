# Compromisos asumidos

> Estado: **vigente**. Lo que cosmovars decide **no** hacer (o hacer de forma limitada) para mantenerse simple. Revisar si cambian los casos de uso.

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
- **Sin caída implícita entre namespaces** (ADR-0020): fuera de su namespace, una referencia se escribe en absoluto (`root.materiales.densidad`), más larga pero sin sombras.
- **Montajes de un solo nivel**: un store montado no monta otros.
- **Conflictos por parámetro**, sin merge 3-way de expresiones.
- **Versionado propio y simple** (changesets + checkpoints), no un git de datos completo; Dolt descartado por peso operativo.
- **Hojas de cálculo (ODS, XLSX)**: expresiones como texto, nunca fórmulas nativas (ADR-0009).
- **Permisos por tabla**, no por parámetro.
- **Sin caché distribuida**, sin cola de mensajes, sin base de datos servidor.

## Presupuestos de rendimiento (hardware de desarrollo)
Firmes desde el cierre de M1 (2026-11-09). La columna "M1" da lo medido en Linux con Docker en la máquina de desarrollo, con Python 3.12 / 3.13 / 3.14 (`python -m tests.performance.report`, referencia `m1` en `.perf/`). Los de tiempo llevan el marcador `timing` y no se comprueban en CI (ver abajo).

| Operación | Objetivo | M1 (3.12 / 3.13 / 3.14) | Requisito |
|---|---|---|---|
| Evaluación completa, tabla sintética de 200 params con unidades | < 50 ms | 20,7 / 19,5 / 21,2 ms | REQ-NFR-006 |
| Reevaluación incremental tras cambiar un parámetro | < 5 ms | 0,32 / 0,25 / 0,26 ms | REQ-NFR-007 |
| Lectura de un valor del snapshot por referencia textual (`snapshot["t.p"]`, incluye parsear la referencia) | O(1), < 20 µs | 3,4 / 3,0 / 2,7 µs | REQ-NFR-008 |
| `import cosmovars` (sin extras), en frío, **en Linux** | < 100 ms | 79 / 65 / 77 ms | — |
| `import cosmovars`: coste del código propio, con sus dependencias de la stdlib ya cargadas (cualquier plataforma) | < 100 ms | 40 / 38 / 43 ms (Windows: ~80 ms) | — |
| Módulos de la stdlib que arrastra `import cosmovars` | ≤ 40 | 30 / 33 / 36 | — |
| Módulos de la stdlib de un uso típico: `import cosmovars`, abrir y usar un store de cada backend, evaluar y buscar | ≤ 55 | 46 / 49 / 50 (M2) | — |
| Memoria del servicio en reposo | < 100 MB | (M5) | — |

### Store denso (`dense-design`)
Escenario en el límite de diseño: 20 tablas de 150 parámetros en 4 namespaces más una tabla `hub` de 20 literales (3020 parámetros, ~6800 referencias, más de la mitad entre tablas, profundidad ~33, un 10 % con tolerancia, unidades `mm`/`cm`/`m` con conversión). Los presupuestos de tiempo extienden REQ-NFR-006/007/008 por parámetro, sin cifras absolutas nuevas.

| Operación | Objetivo | M1 (3.12 / 3.13 / 3.14) | Origen |
|---|---|---|---|
| Construir y evaluar el store (una escritura por parámetro; incluye parsear) | < 1 ms por parámetro | 0,78 / 0,51 / 0,46 ms (Windows: 0,35 ms) | REQ-NFR-006, relajado el 2026-11-09 desde 0,5 ms: el 70 % es aritmética de unidades (cada operación convierte), y una transacción solo ahorra un 12 % |
| Cambiar un parámetro sin dependientes | < 5 ms, sin depender del tamaño del store | 0,36 / 0,35 / 0,32 ms | REQ-NFR-007 |
| Cambiar el literal con más dependientes (2480 afectados: 625 ms) | < 5 ms + 0,25 ms por parámetro afectado | 552 / 553 / 547 ms (~0,22 ms por afectado) | REQ-NFR-006/007 |
| Lectura por referencia textual | < 20 µs | 4,5 / 4,3 / 4,2 µs | REQ-NFR-008 |
| Memoria retenida por el store evaluado | < 8 KiB por parámetro | 2,6 KiB | — |
| Memoria extra por snapshot retenido tras un cambio pequeño, promediada sobre 100 cambios (incluye los aplanados cada 32 capas) | < 64 B por parámetro (una copia completa son ~100 B) | 2,0 B | ADR-0006: capas sobre el snapshot anterior |

Los dos ajustados son construir el store y cambiar el literal con más dependientes (88 % del objetivo). En ambos domina la aritmética de unidades, que es lo primero que habría que optimizar; aun así, el motor propio es 4–7 veces más rápido que astropy en esas operaciones (2026-11-09, aritmética aislada: 52 µs frente a 211 µs por parámetro con unidades mezcladas).

El import en frío lo dominan los módulos de la stdlib (`dataclasses`, `typing`, `pathlib`…), cuyo coste depende mucho de la máquina: solo `import dataclasses` cuesta ~37 ms en Linux y ~160 ms en un Windows lento. Por eso el presupuesto en frío se mide solo en Linux (plataforma de referencia: Docker) y en todas se presupuestan el código propio y el número de módulos de la stdlib. Los módulos crecen con cada versión de Python (en 3.14 entran `warnings` y `math`, que 3.12 ya tiene cargados al arrancar). Los dos presupuestos de módulos van juntos: lo que solo se usa con un store (`json`, `hashlib`, `sqlite3`, `decimal`…) se importa al usarlo, para que `import cosmovars` siga ligero, y el uso típico lo cuenta, para que diferir un import no esconda su coste. Así se vio que `Path.as_uri()` importa en 3.14 `urllib.request` (http, email, ssl…: más de 50 módulos) solo para abrir un store SQLite. En el código propio pesa crear clases: cada dataclass cuesta unos 2–3 ms en Linux (una `NamedTuple`, 0,75; una clase con `__slots__`, casi nada), así que las clases internas que no necesitan igualdad generada se escriben a mano con `__slots__` (`_Mounted` y `_Source` en `store`, desde el paso 8 de M4). La máquina de desarrollo es algo antigua: en un equipo actual las cifras deberían ser mejores.

Se verifican en `tests/performance` (marcador `perf`, no se ejecuta por defecto; en CI solo los deterministas, módulos y memoria, porque los tiempos dependen del runner; los de tiempo llevan el marcador `timing` y se comprueban en Docker). El seguimiento detallado (tiempos, memoria `tracemalloc`, RSS, huella de `import cosmovars`, perfil `cProfile`) y su evolución entre hitos se hace con el informe de profiling descrito en [testing](testing.md#rendimiento-y-profiling).

## Riesgos que aceptamos
- Python más lento que un lenguaje compilado: irrelevante a esta escala.
- Mantener un contrato OpenAPI manual.
- Si se elige motor de unidades propio: cobertura de unidades menor que pint/astropy.
