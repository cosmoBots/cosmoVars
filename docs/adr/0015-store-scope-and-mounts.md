# ADR-0015: Ámbito de los stores y montajes de stores compartidos

- **Estado**: Accepted (2026-11-02); nombre del concepto ("montaje" / `Mount`) provisional
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-STO-001…008, REQ-VER-*, REQ-OVL-*

## Contexto
- El versionado es por store (ADR-0008): una revisión define el estado completo de sus tablas y namespaces.
- La evaluación no resuelve símbolos de otro store.
- En cosmoSys_Req lo natural es un store por proyecto raíz, pero puede haber parámetros o constantes **transversales** a todos los proyectos (materiales, normativa, constantes corporativas).
- Meter todo el bosque de proyectos en un único store obligaría a elegir entre mezclar historial y tags de todos los proyectos (versionado por store) o perder reproducibilidad y atomicidad (versionado por tabla).

## Decisión
**Un store por ámbito (p.ej. por proyecto raíz) + montajes de stores compartidos.**

### Montaje
- Un store puede **montar** otro store como uno de sus namespaces: `proyA` monta `corp` → referencias `corp.materiales.densidad_al` (sintaxis de namespace, ADR-0010).
- El contenido montado forma parte del estado del store anfitrión: la evaluación sigue ocurriendo dentro de un único store (no hay resolución "viva" entre stores).
- **Fijado por defecto** a una revisión o tag (`corp@v3`): una revisión de `proyA` determina todos sus valores, incluidos los compartidos. Opción `track="head"` para seguir la última revisión de `corp`, renunciando a la reproducibilidad estricta. Mismo parámetro y tipo `Track` que las variantes (ADR-0007): `store.mount("corp", corp, track="v3")`, `track="head"`; sin `track` se fija al head actual del origen. `update_mount(name, track=…)` lo cambia.
- **Actualizar el montaje** (p.ej. de `corp@v3` a `corp@v4`) es un commit explícito en el anfitrión; el informe del commit muestra qué valores del proyecto cambian por ello.
- **Autocontenido**: el montaje guarda la referencia (store + revisión) **y** una copia de las definiciones montadas. El anfitrión funciona sin acceso al store de origen (backend `jsonfile`, export, traslado); solo se necesita el origen para actualizar.
- **Un solo nivel**: un store montado no puede a su vez montar otros (coherente con variantes de un nivel, ADR-0007). El diseño no lo impide en el futuro.
- `const` (constantes físicas de la librería, ADR-0003) es conceptualmente un montaje integrado, no editable.

### Overrides locales sobre un montaje
El montaje es un **overlay** (ADR-0007) cuya base es el store montado en la revisión fijada:
- El anfitrión puede sobrescribir parámetros del montaje; solo se guarda lo que cambia (copy-on-write).
- **No se pueden sobrescribir parámetros `locked=True`** del store de origen: así el administrador del store compartido decide qué es negociable (ADR-0002).
- Actualizar la revisión del montaje se comporta como un rebase:
  - Si el origen cambió un parámetro sobrescrito localmente → conflicto, resuelto con la política `on_conflict` (`fail` por defecto, `ours`, `theirs`), sin interacción en el core.
  - Si el origen borra un parámetro sobrescrito → el override queda como **huérfano**, con aviso.
- **Procedencia visible**: `ResolvedValue.origin` es un `Origin(mount="corp", at="v3", override=False)`, cuyo texto es `corp@v3` o `corp@v3+local` si hay override; `None` para parámetros propios del anfitrión. UI, formatos y `diff()` lo muestran. Se puede listar todos los overrides sobre un montaje (auditoría).
- Las variantes del anfitrión pueden tocar también parámetros montados: es un overlay normal sobre el estado del store (que ya incluye el montaje y sus overrides), no una variante de variante.

```text
store "corp"                       store "proyA"
  ├─ materiales                      ├─ chasis      masa = volumen * corp.materiales.densidad_al
  └─ normativa                       ├─ motor
                                     └─ corp/  = mount(corp@v3, overrides: {materiales.densidad_al})
```

### Permisos
- Montar o actualizar requiere permiso de lectura sobre el store de origen.
- Editar overrides requiere permiso de escritura en el anfitrión. Editar el origen solo lo hace quien administra el store compartido (ADR-0012).

### En cosmoSys
- Un store por proyecto raíz de Redmine, más uno o varios stores compartidos (constantes, materiales, normativa) montados donde haga falta (ADR-0013).

## Alternativas consideradas
| Opción | Problema principal |
|---|---|
| Store único, versionado por tabla | Reproducibilidad (qué revisión de la tabla referenciada se usa) y atomicidad de commits multi-tabla; acaba reinventando dependencias fijadas dentro del store |
| Store único, versionado por store | Historial y tags mezclados entre proyectos; cualquier cambio altera la revisión de todos |
| Stores independientes y copiar a mano | Duplicación y deriva de valores |
| Referencias vivas entre stores en la evaluación | Rompe la regla de evaluar dentro de un store; la reproducibilidad depende de otro sistema |
| Montajes sin overrides | Más estricto, pero obliga a cambiar todas las expresiones que usaban el valor compartido para sustituirlo localmente |

## Consecuencias
- El versionado se mantiene por store (ADR-0008) y sigue siendo simple.
- Los proyectos adoptan cambios de los stores compartidos cuando deciden, viendo el impacto: encaja con la trazabilidad de requisitos.
- Hay que almacenar en el anfitrión la copia de las definiciones montadas y la referencia fijada (formato JSON y SQLite).

## Preguntas abiertas
- Nombre definitivo del concepto: "montaje" / `Mount`, `Import`, `Link`, `Dependency`…
- ~~Hito de implementación~~: resuelta el 2026-11-25, M4 paso 8 (ver historial).

## Historial de acuerdos
- 2026-11-02: procedencia estructurada (`Origin`) en lugar de texto libre.
- 2026-11-03: `mount()`/`update_mount()` usan `track=` con el tipo `Track` de las variantes (sustituye a `at=`/`track_head=`).
- 2026-11-23 (inicio de M4): el montaje encaja en el árbol de namespaces de ADR-0020: es un namespace de la raíz; dentro de él, `root` es la raíz del store montado y ninguna referencia sale del montaje; el store montado puede tener namespaces propios.
- 2026-11-25 (paso 8 de M4): implementación. Los detalles:
  - **Estado**: la copia del origen vive entre las tablas del anfitrión, bajo el namespace del montaje y con las expresiones sin reescribir; `StoreState.mounts` guarda por nombre la referencia (`MountRef`: `source`, `store_id`, `track`, `revision`) y los overrides. Lo que se evalúa es la copia con los overrides encima. El anfitrión escribe `root.corp.mat.rho_al` (ADR-0020); dentro del montaje, `root.mat.rho_al`.
  - **API**: `mount(name, source, *, track=None, message="", author=None) -> Mount`, `update_mount(name, *, track=None, source=None, on_conflict="fail", strict=None, message="", author=None) -> CommitReport`, `mounts()` y `reset(ref)`, que suelta un override. `source` es un `Store` o su ruta. No hay `unmount` en M4. Ni `mount` ni `update_mount` se pueden hacer dentro de una transacción.
  - **`track="head"` es solo intención**: un montaje nunca se mueve al leer; `update_mount(name)` sin `track` lleva al head del origen al que lo sigue, y deja como está a uno fijado. Así una revisión del anfitrión sigue determinando todos sus valores. Cambian REQ-STO-003 y REQ-CON-005.
  - **Origen**: el anfitrión guarda la ruta del origen relativa a sí mismo si los dos son ficheros, absoluta en otro caso, y `""` si el origen está en memoria. `update_mount` comprueba el `store_id`; `source=` lee el origen de otra ruta, si se movió.
  - **Overrides**: solo con `set` sobre parámetros montados que existen, incluido un override huérfano. Un parámetro `locked` en el origen da `LockedParameterError`; cambiar `locked=`, borrar, renombrar, bloquear o tocar tablas del montaje da `ModelError`. Un override igual a la copia no es override.
  - **`update_mount`** mezcla a tres bandas cada override (ancestro: la copia anterior; theirs: la nueva; ours: el override). Se conserva el que el origen no cambió y el huérfano. Se suelta el que el origen dejó igual que el override. El resto es conflicto según `on_conflict`. Un parámetro que el origen bloqueó suelta el override con `"theirs"` y da `LockedParameterError` en otro caso. El informe es un `CommitReport` y se aplica `strict`.
  - **Huérfanos**: el aviso es su lista, `Mount.orphans`; su valor tiene `origin.override=True` y conserva su tabla, sin descripción, mientras viva.
  - **Procedencia**: `Origin.at` es el tag al que está fijado o la revisión del origen (`"r42"`). Los tags congelan también `origin`.
  - **Validaciones**: no se monta un store que tiene montajes, uno que es el propio anfitrión (mismo `store_id`), una revisión con otra semántica que la del anfitrión ni un tag de una variante; tampoco con el nombre de una tabla o un namespace de la raíz.
  - **Sesiones y variantes**: pueden sobrescribir parámetros montados. En una variante el override es un override de la variante: no cambia el montaje del anfitrión. `materialize` de una tabla montada reescribe `root.` hacia la ruta absoluta del anfitrión (`root.corp.…`).
  - **Exportación**: en modo `definitions`, sin `tables`, se omiten las tablas montadas (las define su origen); el modo `values` las incluye. Importar una fila de una tabla montada sigue las reglas de `set`.
  - **Historial y persistencia**: ver ADR-0008 (`Entity.MOUNT`) y ADR-0009. `revert` de una revisión que monta o actualiza un montaje da `ModelError`.
- 2026-11-26: un origen `jsonfile` se monta siguiendo su head o anclado a un tag, nunca a un número; sin `track`, sigue el head (ADR-0009).
