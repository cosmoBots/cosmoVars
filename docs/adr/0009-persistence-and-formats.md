# ADR-0009: Persistencia e import/export

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-IO-001…010

## Contexto
La spec menciona CSV, YAML, JSON, quizá SQLite para persistencia, y CSV/Excel para import/export, distinguiendo si se exporta el snapshot evaluado o también las expresiones.

## Decisión
Separar **persistencia** (backend del store, con fidelidad completa) de **import/export** (intercambio, posiblemente con pérdida):

### Backends de persistencia (`cosmovars.store`)
| Backend | Uso | Dependencia |
|---|---|---|
| `memory` | Tests, scripts efímeros | stdlib |
| `jsonfile` | **Formato canónico** en modo librería: un directorio por store con **un fichero por tabla** (ver estructura abajo); claves ordenadas, indentación estable, una línea por campo → diff-friendly en git | stdlib |
| `sqlite` | **Backend por defecto del servicio**; también en librería si se quiere historial sin git. Modo WAL, transacciones, historial (ADR-0008) | stdlib (`sqlite3`) |
| `postgres` *(futuro, extra)* | Opcional, para unificar operación (backups, monitorización) con el PostgreSQL que ya despliega `cosmoSys_deploy` | extra `postgres` (psycopg) |

Estructura de `jsonfile` (acordado 2026-11-02):
```text
proyA.cvstore/
├── store.json              # cabecera: format_version, semantics, written_by (ADR-0016)
├── tables/
│   ├── chasis.json         # un fichero por tabla de la raíz
│   └── ligero/             # un subdirectorio por namespace (ADR-0010)
│       └── chasis.json
├── mounts/corp.json        # referencia fijada + copia de definiciones + overrides (ADR-0015)
├── variants/ligero.json    # overlay de la variante (ADR-0007)
└── tags/v1.0-PDR.json      # revisión + valores congelados + semántica (ADR-0008)
```
Diffs y conflictos de git quedan localizados por tabla. Un fichero JSON único sigue disponible como **formato de export/intercambio**.

#### Papel de la base de datos (acordado 2026-11-02)
- La BD es el **registro persistente**, no el coordinador de concurrencia. El aislamiento multiusuario (sesiones/variantes) y la serialización de escrituras los hace el core (ADR-0006, ADR-0007); las lecturas se sirven del snapshot en memoria.
- **Contrato compare-and-swap**: `append_revision(expected_head, changeset)` escribe la revisión y avanza el head **solo si** el head persistido sigue siendo `expected_head`; si no, no escribe nada y lanza `HeadMoved(actual=…)`. Todo en una operación atómica.
  - *Por qué, si el core ya tiene lock*: el lock solo protege dentro de un proceso. CAS protege frente a la CLI escribiendo mientras corre el servicio, dos instancias apuntando por error a la misma BD, cambios externos en ficheros JSON (`git pull`, edición manual) y un futuro PostgreSQL multi-proceso. Sin CAS, un commit podría pisar a otro en silencio.
  - *Si falla*: el core no publica nada (memoria intacta), recarga el head real y repite el rebase (ADR-0007): sin solapamiento reintenta; con solapamiento aplica `on_conflict`.
  - *Implementación*: SQLite con `BEGIN IMMEDIATE` → leer head → comparar → insertar → actualizar head → `COMMIT`. PostgreSQL con transacción y `SELECT … FOR UPDATE` (o `UPDATE … WHERE head = :expected`). `jsonfile`: el head es una huella del contenido cargado; se toma un fichero de bloqueo, se comprueba que la huella no cambió y se escribe mediante fichero temporal + renombrado atómico.
  - Añadir un backend SQL servidor no cambia el core.
- **SQLite es suficiente** para la escala comprometida (un proceso, 10–20 usuarios, commits humanos de pocos por minuto, datos de megas). Requisito operativo: fichero en volumen local, nunca sobre NFS/SMB.
- **PostgreSQL** se añadiría como extra en un hito posterior si se prefiere unificar operación con cosmoSys; seguiría con un solo proceso de servicio. Multi-proceso / alta disponibilidad (coordinación en BD, `LISTEN/NOTIFY` para refrescar snapshots) solo si aparece la necesidad. MariaDB no aporta ventajas frente a PostgreSQL en este contexto.

### Formatos de import/export (`cosmovars.io`)
Dos modos:
- `definitions`: nombre, tipo, unidad, expresión (los literales usan la misma sintaxis, `1200[mm]`), descripción, tags, locked. Al importar con valor y unidad en columnas separadas se construye `valor[unidad]`.
- `values`: nombre, valor resuelto, unidad, estado (snapshot).

| Formato | definitions | values | Dependencia |
|---|---|---|---|
| CSV | import/export | export | stdlib |
| JSON | import/export | export | stdlib |
| XLSX | import/export (expresión como texto) | export | extra `xlsx` (openpyxl) |
| YAML | import/export | export | extra `yaml` (PyYAML) |
| TOML | import (stdlib `tomllib`) | — | stdlib; export requeriría `tomli-w` (extra) |

Registro enchufable de formatos (ADR-0014).

## Alternativas consideradas
### A. YAML como formato canónico
- Pros: muy legible, comentarios.
- Contras: no está en la stdlib; ambigüedades de tipos (`no` → false).

### B. SQLite también en modo librería
- Pros: un único backend.
- Contras: binario, no diff-friendly, peor para versionar con git.

### C. TOML canónico
- Pros: legible, `tomllib` en stdlib (lectura).
- Contras: escritura no está en la stdlib.

## Consecuencias
- El fichero JSON es la forma recomendada de guardar tablas en repositorios.
- **Excel nunca con fórmulas nativas** (decisión de principio, no solo de v1): abrirían una evaluación paralela no trazable. Se exportan los valores evaluados y la expresión como texto de referencia.

## Historial de acuerdos
- 2026-11-02: SQLite por defecto en servicio; PostgreSQL como extra futuro; BD como registro persistente con contrato compare-and-swap.
- 2026-11-02: `jsonfile` con un fichero por tabla en un directorio por store.
- 2026-11-02: Excel sin fórmulas nativas, nunca; solo valores + expresión como texto.
