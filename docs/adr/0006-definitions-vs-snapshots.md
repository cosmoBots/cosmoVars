# ADR-0006: Definiciones, snapshots evaluados y concurrencia

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-PAR-007, REQ-NFR-008, REQ-CON-001…005

## Contexto
El uso habitual es leer; la edición y reevaluación son menos frecuentes. La spec sugiere mantener por separado los parámetros con sus ecuaciones y un snapshot/cache evaluado para tener buen rendimiento de lectura. En multiusuario/multihilo las lecturas no deben ver estados intermedios.

## Decisión
### Definiciones y snapshots
- **Definiciones**: objetos inmutables (`Parameter`, `Table`) en un estado del store versionado.
- **Snapshot**: mapping inmutable `Ref -> ResolvedValue` asociado a una revisión. Se construye por evaluación (completa o incremental, copiando el snapshot anterior y sustituyendo lo reevaluado).
- Inmutabilidad práctica: `dataclass(frozen=True, slots=True)`; `Parameter.meta` es un `types.MappingProxyType`.

### Lecturas
- El store guarda una referencia `current` al par `(state, snapshot)`; publicar = reasignar esa referencia (atómico). Los lectores toman la referencia una vez y trabajan sobre ella **sin locks** (lectura O(1)).

### Estado publicado y estado de trabajo (acordado 2026-11-10)
- **Publicado**: definiciones, tablas, snapshot, unidades por defecto y head de una misma revisión, en un único objeto inmutable que el store sustituye con una asignación al añadir la revisión. Todas las lecturas (`parameter()`, `tables()`, `value()`, `snapshot()`, `head`, `default_units()`) salen de ahí.
- **De trabajo**: los diccionarios de definiciones y el grafo que el escritor modifica bajo el lock, con registro de deshacer. Pueden ir por delante del publicado mientras dura una escritura; nadie más los lee. Los métodos de escritura toman el lock antes de leerlos.
- Definiciones y valores comparten estructura con la revisión anterior mediante un mapa por capas (`cosmovars._layered.Layered`: delta sobre la base, aplanado cada 32 capas), así que publicar cuesta en proporción al cambio y no al tamaño del store. El estado de cada capa es una tupla que se sustituye entera, para que un aplanado concurrente no deje a un lector a medias.
- **Dentro de `transaction()` las lecturas devuelven lo último publicado**, definiciones y valores por igual, también para el hilo que escribe; lo escrito en el bloque se ve de golpe al terminar. Leer los propios cambios sin publicar es cosa de una `Session` (ADR-0007). `set()` sí ve lo pendiente para encadenar cambios.
- Alternativas descartadas: copiar el estado entero en cada escritura (0,8–3,4 ms con 3020 parámetros frente a 0,36 ms de una escritura de hoja; construir el store paso a paso pasaría a ser cuadrático y se saldría del presupuesto de 1 ms por parámetro); tomar el lock al leer definiciones (los lectores esperarían durante una transacción); rehacer las escrituras directas y `transaction()` como sesiones (descartado en M3, ver historial del 2026-11-22).

### Escrituras y commit
- La evaluación de una sesión ocurre **fuera** del lock: una sesión larga nunca bloquea a otros.
- El commit toma el `threading.RLock` del store solo para: comprobar el head → rebase si hace falta (reevaluación incremental) → comprobación `strict` (ADR-0005) → persistir → swap.

```text
RLock del core → [rebase] → strict → transacción en el backend (compare-and-swap del head) → si confirma: swap del snapshot publicado
                                                                                              → si falla: el estado en memoria no cambia
```
La base de datos aporta durabilidad; la concurrencia la gobierna el core (ADR-0009).

### Variantes y montajes que siguen el head: evaluación perezosa
- Un cambio en la línea principal no reevalúa en el momento las variantes ni los montajes con `track="head"`. Cada uno recalcula su snapshot (incrementalmente) la primera vez que se lee tras el cambio de base. Los commits de la línea principal no se ralentizan por el número de variantes.

### Caché de snapshots reconstruidos
- `store.at(revision)` reconstruye y evalúa la revisión; los resultados se guardan en una **caché LRU** de tamaño configurable. Los tags no la necesitan (valores congelados, ADR-0008).
- Se revisará solo si los tests de carga/rendimiento muestran fricción (compromiso entre velocidad, RAM y complejidad).

### Python free-threaded
- No soportado oficialmente en v1 (sigue siendo experimental). La arquitectura **no depende del GIL** salvo para el swap de una referencia, que sigue siendo atómico sin GIL; el resto del estado compartido se protege con el lock del store o es inmutable.
- Futuro: job informativo de CI con la build free-threaded ejecutando los tests de concurrencia.

## Alternativas consideradas
### A. Caché mutable compartida con invalidación
- Contras: requiere locks en lectura; difícil de razonar con hilos.

### B. Locks lector/escritor
- Contras: la stdlib no trae RWLock; los lectores se bloquean durante escrituras largas.

### C. Estructuras persistentes (HAMT)
- Contras: dependencia o implementación propia; innecesario con ≤ miles de valores.

### D. Reevaluar en el momento todas las variantes que siguen el head
- Contras: el coste de cada commit crece con el número de variantes.

## Consecuencias
- Lectura O(1) sin bloqueo (REQ-NFR-008): como mucho 32 capas por consulta, sea cual sea el tamaño del store.
- Memoria: un snapshot por revisión viva más la caché LRU; los antiguos se liberan o se reconstruyen bajo demanda.
- Una variante que sigue el head puede tardar algo más en su primera lectura tras un cambio de base.

## Historial de acuerdos
- 2026-11-22 (M3, paso 5): las escrituras directas y `transaction()` **no** pasan a ser sesiones; se conserva el registro de deshacer. Son mecanismos distintos: la transacción es pesimista (toma el lock, sin conflictos, lee lo publicado) y la sesión optimista y aislada (lee sus cambios). Medido en el store denso (Windows): escritura directa de una hoja 0,29 ms frente a 3,98 ms como sesión (2,95 ms de abrirla, por la copia del grafo); construir el store 1,2 s frente a 7,8 s, fuera del presupuesto de 1 ms por parámetro. Hacerlo exigiría un grafo por capas.
- 2026-11-10: estado publicado en un único objeto inmutable con mapas por capas; lecturas de lo último publicado dentro de una transacción. Hasta entonces solo se publicaba el snapshot y las definiciones se leían del estado de trabajo, así que otro hilo veía definiciones sin confirmar junto a valores antiguos.
- 2026-11-02: orden del commit con compare-and-swap en backend.
- 2026-11-02: evaluación de sesiones fuera del lock; reevaluación perezosa de variantes/montajes que siguen el head; caché LRU de snapshots reconstruidos; arquitectura preparada para free-threaded sin soporte oficial en v1.
