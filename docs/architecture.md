# Arquitectura

> Estado: **vigente** para lo implementado (M0–M1); lo de hitos posteriores sigue siendo propuesta. Resume los [ADRs](adr/); si hay discrepancia, manda el ADR. Terminología en el [glosario](glossary.md).

## 1. Visión general

Cosmovars es un **núcleo Python** con toda la semántica (modelo, expresiones, unidades, grafo, evaluación, sesiones/variantes, versionado) y **adaptadores** alrededor: persistencia, formatos de import/export, CLI y servicio de red. El servicio es una capa fina: no contiene lógica de dominio.

```mermaid
flowchart TB
  subgraph Clientes
    PY[Script / notebook Python]
    CLI[CLI cosmovars]
    RM[Plugin Redmine cosmoSys]
    UI[UI web]
    OTH[Otros lenguajes]
  end

  subgraph Adaptadores
    SVC["service (extra)<br/>REST/JSON + auth"]
    IO["io: formatos<br/>csv, json, ods · xlsx, yaml (extras)"]
  end

  subgraph Núcleo
    ST[store<br/>Store · historial · tags · montajes]
    WS[overlay · mounts<br/>Session · Variant · commit]
    ENG[engine<br/>evaluación · snapshots]
    GR[graph<br/>DAG · ciclos]
    EXP[expr<br/>parser · evaluador]
    BK[backends<br/>memory · jsonfile · sqlite]
    UN[units<br/>puerto UnitSystem]
    MOD[model<br/>Parameter · Table]
  end

  PY --> ST
  CLI --> ST
  CLI --> IO
  RM --> SVC
  UI --> SVC
  OTH --> SVC
  SVC --> ST
  IO --> ST
  ST --> WS --> ENG --> GR
  ST --> BK
  ENG --> EXP --> UN
  GR --> MOD
  BK --> MOD
```

## 2. Grupos y reglas de dependencia

Tres reglas (ADR-0019), comprobadas por `tests/architecture/test_layering.py` (REQ-NFR-009):

1. **Cuatro grupos**, de abajo arriba: base → núcleo → formatos → entradas. Un módulo importa de su propio grupo o de uno inferior. Ningún módulo importa la fachada, y la fachada no importa formatos ni entradas.
2. **Sin ciclos** entre los paquetes del núcleo.
3. **Hojas**: `units` y `model` solo importan base; `expr` solo importa base y el puerto de unidades (`units.base`).

Los imports solo de tipos (`TYPE_CHECKING`) cuentan igual. Un paquete nuevo es del núcleo salvo que se diga otra cosa; el test solo lista los grupos base, formatos y entradas, y las hojas.

| Grupo | Paquete / módulo | Responsabilidad |
|---|---|---|
| Base | `errors`, `_planned`, `_version`, `_names`, `_layered` | Excepciones y avisos, marcador de funcionalidad planificada, versión, nombres del lenguaje (funciones, constantes, reservados), mapa inmutable por capas del estado publicado |
| Base | `_features` | Carga perezosa de extras (`require`) |
| Núcleo (hoja) | `units` | Puerto `UnitSystem`, `Quantity`; motor propio `native`, solo stdlib (ADR-0004) |
| Núcleo (hoja) | `model` | `Parameter`, `Table`, `Ref`, `ResolvedValue`, tipos, validación |
| Núcleo (hoja) | `expr` | Parser AST con whitelist, extracción y reescritura de referencias, evaluador, funciones |
| Núcleo | `semantics` | `FORMAT_VERSION`, ediciones (`ENGINE_EDITION`, `UNITS_EDITION`, `CONSTANTS_EDITION`) y las compatibles, `Semantics`, `current_semantics()`, `compatible()`, cabecera del store (ADR-0016) |
| Núcleo | `backends` | Protocol `Backend` (CAS `append_revision`), `memory`, `jsonfile`, `sqlite` (solo stdlib) |
| Núcleo | `graph` | DAG del store, orden topológico, ciclos, dependientes |
| Núcleo | `engine` | Evaluación completa/incremental, `Snapshot` inmutable |
| Núcleo | `overlay` | `ParameterSpace`, `Overlay` → `Session`/`Variant`, `Track`, commit, conflictos, diff |
| Núcleo | `mounts` | `Mount`: store montado como namespace |
| Núcleo | `store` | `Store`: tablas, escrituras, historial, tags, variantes, montajes, semántica |
| Formatos | `io` | Formatos de import/export (registro enchufable; `xlsx`/`yaml` como extras) |
| Entradas | `cli`, `service` *(extra)* | Línea de comandos; app HTTP |
| Fachada | `cosmovars` | API pública; no importa `io`, `cli` ni `service` |

Hoy las dependencias dentro del núcleo son: `graph`, `backends` y `mounts` importan `model`; `engine` importa las tres hojas y `graph`; `overlay` importa `backends`, `engine` y `model`; `mounts` importa `overlay` (`Track`); `store` importa todo el núcleo.

Los backends están en el núcleo (no junto a `io`) porque `Store` necesita un backend por defecto y `Store.open()` elige `jsonfile`/`sqlite` por la ruta; solo usan stdlib.

Reglas adicionales:
- Ningún módulo importa estáticamente dependencias fuera de la stdlib salvo las de la allowlist (`[tool.cosmovars] core-allowed-deps`, hoy vacía); las dependencias opcionales se cargan solo con `require()` y un extra declarado — REQ-NFR-001 (`tests/architecture/test_dependency_policy.py`).
- Los módulos de features opcionales importan su dependencia **de forma perezosa** y lanzan `FeatureNotInstalledError` si falta — REQ-NFR-002/003.
- `service` nunca es importado por nada más; `import cosmovars` no carga ninguna dependencia opcional aunque esté instalada (`tests/architecture/test_optional_features.py`).

## 3. Modelo de datos

```mermaid
classDiagram
  class Store {
    tables: dict~str, Table~
    head: int|None
    strict: Strict
  }
  class Table {
    name: str
    description: str
    parameters: dict~str, Parameter~
  }
  class Parameter {
    name: str
    type: ParamType  float|int|str|bool
    unit: str|None
    expression: str
    description: str
    tags: frozenset~str~
    locked: bool
    tolerance: (str, str)|None
    uncertainty: str|None
    min: str|None
    max: str|None
    meta: dict
  }
  class ResolvedValue {
    value: Any
    unit: str|None
    status: ok|error
    error: ErrorInfo|None
    depends_on: frozenset~Ref~
    origin: Origin|None
    tolerance: (float, float)|None
    uncertainty: float|None
    min: float|None
    max: float|None
    notices: tuple~Notice~
  }
  class Origin {
    mount: str
    at: str
    override: bool
  }
  class Snapshot {
    revision: int|None
    values: Mapping~Ref, ResolvedValue~
  }
  Store "1" o-- "*" Table
  Table "1" o-- "*" Parameter
  Snapshot "1" o-- "*" ResolvedValue
  ResolvedValue "1" o-- "0..1" Origin
```

- `Ref` = `(path, table, name)`, con `path` la tupla de namespaces (vacía en la raíz); textualmente `table.name` o `ns1.ns2.table.name`: los dos últimos segmentos son tabla y parámetro. Árbol de namespaces de profundidad libre, sin caída implícita a la raíz (ADR-0020). `const` es una tabla reservada (constantes físicas de la librería) visible desde cualquier sitio; `const` y `root` están prohibidos como nombre en cualquier ámbito, igual que el resto de nombres reservados (ADR-0003).
- `expression` es siempre texto del lenguaje de expresiones; un literal es una expresión sin referencias (`1200[mm]`). `unit` es la unidad declarada, a la que se convierte el resultado.
- `tolerance` (desviaciones con signo), `uncertainty` (1σ) y `min`/`max` son expresiones opcionales que pueden usar el nominal del propio parámetro; no se propagan (ni sus valores ni sus errores). Las violaciones son avisos (`notices`), no errores (ADR-0017). En el grafo cada campo es un nodo interno `FieldRef` (ADR-0005).
- Validación (ADR-0002): `Parameter` comprueba solo lo independiente del contexto (nombre no reservado, unidad solo en numéricos, campos solo en numéricos); la sintaxis y las unidades las comprueba `set()`, y los cargadores dejan las definiciones rotas como valores en error.
- Los ids de revisión son `int` (`r42` solo en CLI/REST); un `str` es siempre un tag (ADR-0008). `Origin` es la procedencia estructurada de los valores que vienen de un montaje (ADR-0015).
- Las **definiciones** (`Parameter`) y los **valores** (`ResolvedValue` en un `Snapshot`) viven separados (ADR-0006). Los objetos del modelo son inmutables (`dataclass(frozen=True)`); editar = crear una versión nueva.

## 4. Lenguaje de expresiones

Subconjunto de Python parseado con `ast.parse(expr, mode="eval")` y validado contra una whitelist de nodos (ADR-0003):

```text
largo_total = largo + 2 * margen
area        = largo_total * chasis.ancho
masa        = area * espesor * materiales.densidad_al
holgura     = max(5[mm], 0.01 * largo)
angulo_rad  = atan2(alto, largo)
cumple_masa = masa < 2[kg]
etiqueta    = "chasis-" + materiales.nombre
```

- Referencias: `Name` (`param`, misma tabla), `Attribute(Name)` (`tabla.param`, mismo namespace) o una cadena de atributos con cabeza `root` (`root.tabla.param`, `root.aero.alas.masa`, absoluta), ADR-0020. Constantes físicas en la tabla reservada `const` (`const.g0`). No se permite ningún otro acceso a atributos.
- Unidades literales: una única forma, `5[mm]` (sintácticamente un `Subscript` sobre una constante; verificado con `ast.parse` en las versiones soportadas, 3.12+).
- Sin condicionales en v1; sin funciones de usuario (solo las incorporadas).
- La extracción de referencias se hace sobre el AST, sin evaluar (REQ-EXP-009).
- La expresión se compila una vez y se cachea por texto.

## 5. Evaluación

```mermaid
sequenceDiagram
  participant W as Session
  participant G as Graph
  participant E as Engine
  participant S as Snapshot (nuevo)
  W->>G: set(param, nueva definición)
  G->>G: actualizar aristas, detectar ciclo
  G-->>E: dependientes transitivos en orden topológico
  loop por cada afectado
    E->>E: evaluar(expr, valores ya resueltos)
  end
  E->>S: copiar snapshot anterior + valores nuevos
  S-->>W: snapshot publicado (swap atómico)
```

- Evaluación completa: orden topológico (Kahn) sobre todo el grafo; los ciclos se localizan con Tarjan y sus nodos se marcan `error` (REQ-DEP-001/002).
- Evaluación incremental: solo el cierre de dependientes del parámetro cambiado (REQ-DEP-004); el resultado debe ser idéntico a la completa (REQ-DEP-005, test de propiedad).
- Errores como valores: un error no aborta la evaluación; se propaga a dependientes con causa (REQ-DEP-006). Se guarda como `ErrorInfo` inmutable (código, mensaje y datos); `value()` lanza una excepción nueva construida a partir de él (ADR-0005).

## 6. Concurrencia, sesiones, variantes y commit

```mermaid
flowchart LR
  R5[(Revisión 5<br/>snapshot 5)] --> R6[(Revisión 6<br/>snapshot 6)]
  R5 -. base .-> WA[Session A<br/>cambios: x]
  R5 -. base .-> WB[Session B<br/>cambios: y]
  WA -- commit OK --> R6
  WB -- commit: base=5 ≠ head=6<br/>¿toca lo mismo que 6? --> D{conflicto?}
  D -- no: rebase automático --> R7[(Revisión 7)]
  D -- sí --> P{on_conflict}
  P -- fail --> X[ConflictError]
  P -- ours / theirs --> R7
```

- **Lectores**: obtienen la referencia al estado publicado (definiciones, tablas, snapshot y head de una revisión; una asignación atómica en CPython) y leen sin bloqueo (REQ-CON-001/002). Dentro de una transacción también se lee lo último publicado (ADR-0006).
- **Escritores** en el store: serializados con un `RLock` alrededor de commit (REQ-CON-003).
- **Overlay** (mecanismo común): `dict` copy-on-write de cambios sobre la revisión base. Evalúa en local con su propio snapshot derivado. No bloquea a nadie (ADR-0007).
- **Session**: overlay efímero con `commit`/`discard`. Commit con concurrencia optimista: si `base == head`, aplica; si no, comprueba si los parámetros tocados fueron modificados entre `base` y `head`: si no, rebase automático; si sí, aplica la política `on_conflict` del commit: `fail` (por defecto, `ConflictError`), `ours` o `theirs` (REQ-OVL-003, REQ-OVL-008). El core nunca espera a un humano; la resolución interactiva la hacen API/UI/CLI con `conflicts()` y `apply()`.
- **`strict`** (ADR-0005): política de consistencia del store, sobrescribible en cada `commit(strict=…)`. Con `"cycles"` (por defecto) se rechazan los ciclos nuevos y el resto de errores nuevos se aceptan y se listan en `CommitReport.new_errors`; `True` rechaza cualquier error nuevo (`StrictCommitError`). Las escrituras directas (`set()`, `update()`, `transaction()`) son commits implícitos con la misma política, pero sin informe.
- **Variant**: overlay persistente con nombre; puede seguir la base que evoluciona o anclarse a una revisión (REQ-OVL-005). Vive en un store privado (base más overlay); siguiendo el head, avanza de forma incremental en la primera lectura tras un cambio. Se escribe como el store (cada escritura, una revisión de la variante) o mediante una sesión sobre la variante.

### Varios stores y montajes
Puede haber varios stores (p.ej. uno por proyecto raíz). Un store puede **montar** otro como namespace de solo lectura de la raíz fijado a una revisión o un tag (`corp@v3`), con overrides locales. Dentro del montaje, `root` es la raíz del store montado (ADR-0020); el anfitrión escribe `root.corp.tabla.param`. La evaluación siempre ocurre dentro de un único store. Ver ADR-0015.

- **Estado**: el anfitrión guarda una copia de las definiciones del origen entre sus tablas, bajo el namespace del montaje, y en `StoreState.mounts` la referencia (`MountRef`: ruta, `store_id`, `track`, revisión) y los overrides. Lo efectivo es la copia con los overrides encima; un override igual a la copia no es override. El motor recibe los nombres de los montajes para resolver `root.` (`resolve_reference(text, origin, mounts)`).
- **Escrituras**: `mount()` y `update_mount()` son revisiones del anfitrión; un montaje nunca se mueve al leer, ni siquiera con `track="head"`. `update_mount` mezcla cada override a tres bandas (copia anterior, copia nueva, override). Dentro de un montaje solo se puede hacer `set` sobre parámetros existentes no bloqueados en el origen, y `reset` para soltar el override.
- **Procedencia**: tras cada escritura, el store etiqueta los valores montados con `Origin(mount, at, override)`; los tags lo congelan.
- **Changeset**: un cambio `MOUNT` con la referencia, la copia como cambios `TABLE`/`PARAMETER` y los overrides como cambios `OVERRIDE` (ADR-0008).

## 7. Persistencia e import/export

- `backends.Backend` (Protocol): `load() -> StoreState`, `append_revision(expected_head, revision)` (compare-and-swap, `HeadMovedError`), `revisions()`, `read(revision)`, `save_tag()`, `tags()`, `read_tag(name)` (definiciones de un tag, también de uno de variante). `StoreState` lleva las tablas (también las copias de los montajes), los ajustes y `mounts` (referencia y overrides de cada montaje).
  - `memory` (tests, uso efímero), `jsonfile` (formato canónico: un directorio por store, un JSON por tabla y uno por montaje en `mounts/`, ordenado y estable para git), `sqlite` (servicio: transacciones, historial append-only; tabla `mounts`).
- `io` (registro de formatos): `csv`, `json` y `ods` en núcleo (stdlib); `xlsx` y `yaml` como extras. Cada formato declara si soporta modo `definitions`, `values` o ambos (ADR-0009, ADR-0014).
- Hojas de cálculo (`ods`, `xlsx`) comparten layout y lógica en `io/sheets.py`: una hoja por tabla, manifiesto `cosmovars`, hoja de control `cosmovars_base`. El import con manifiesto construye una `Session` y aplica el diff a tres bandas (ADR-0009).

## 8. Servicio

- API REST/JSON con las rutas de ADR-0011 (Proposed, se revisa antes de M5); borrador del contrato en `docs/api/openapi.yaml`, del que hoy solo está servido `/health`. Recursos: `tables` (nombre cualificado `ns.tabla`), `params`, `snapshot`, `sessions`, `variants`, `revisions`, `tags`, `evaluate`. Los ids de revisión se escriben `r42`.
- Sesiones de servicio identificadas por id y ligadas al token que las crea; caducan por inactividad. Las variantes son persistentes y compartibles.
- Autenticación por token; ACL por tabla (ADR-0012).
- Un único proceso (uvicorn) con backend SQLite. Despliegue: `pip install cosmovars[service]`, imagen Docker (instalada desde `uv.lock`), o servicio opcional en `cosmoSys_deploy` (patrón de `compose.kroki.yml`).

## 9. Integración con cosmoSys

```mermaid
flowchart LR
  RQ[Requisito / csDatum<br/>texto con referencias] --> P[Plugin Redmine<br/>cosmosys_vars]
  P -- REST + token --> CV[cosmovars service]
  CV --> DB[(SQLite)]
  P -- iframe --> UIV[UI de tablas<br/>servida por cosmovars]
```

- El plugin (repositorio aparte) resuelve referencias del tipo `${cv:tabla.param}` (propuesta) consultando el snapshot, con caché corta.
- Configuración en settings del plugin: URL y token (mismo patrón que kroki).
- La UI de tablas podría servirla el propio servicio (HTML + JS sin build) y embeberse en una pestaña de proyecto.
