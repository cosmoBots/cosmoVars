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
- Inmutabilidad práctica: `dataclass(frozen=True, slots=True)` y `types.MappingProxyType`.

### Lecturas
- El store guarda una referencia `current` al par `(state, snapshot)`; publicar = reasignar esa referencia (atómico). Los lectores toman la referencia una vez y trabajan sobre ella **sin locks** (lectura O(1)).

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
- Lectura O(1) sin bloqueo (REQ-NFR-008).
- Memoria: un snapshot por revisión viva más la caché LRU; los antiguos se liberan o se reconstruyen bajo demanda.
- Una variante que sigue el head puede tardar algo más en su primera lectura tras un cambio de base.

## Historial de acuerdos
- 2026-11-02: orden del commit con compare-and-swap en backend.
- 2026-11-02: evaluación de sesiones fuera del lock; reevaluación perezosa de variantes/montajes que siguen el head; caché LRU de snapshots reconstruidos; arquitectura preparada para free-threaded sin soporte oficial en v1.
