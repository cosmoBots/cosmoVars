# ADR-0016: Versionado del formato y de la semántica de evaluación

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-SEM-001…008, REQ-VER-*, REQ-STO-*

## Contexto
La reproducibilidad de valores (ADR-0008: snapshots congelados en tags) depende no solo de las definiciones, sino también de la versión de cosmovars que las evalúa: definiciones de unidades, catálogo de constantes, implementación de funciones. Una actualización de cosmovars no debe cambiar valores por sorpresa, ni en modo librería ni en servicio.

## Decisión
### Tres versiones distintas
| Versión | Qué cubre | Ejemplo |
|---|---|---|
| **Formato** (`format_version`) | Estructura del JSON / esquema SQLite | Nuevo campo en `Parameter` |
| **Semántica** (`semantics`) | Todo lo que puede alterar un valor resuelto: motor de evaluación, unidades, catálogo de constantes, funciones | `const.g0` CODATA-2018 → CODATA-2022 |
| **Paquete** | El software publicado | `cosmovars 0.4.2` |

Regla: **una versión de paquete no cambia valores**. Si un cambio puede alterarlos, sube la versión de semántica.

La regla empieza a contar con la **primera versión pública** de cosmovars, que no llegará antes de cubrir M4. Hasta entonces no hay usuarios ni stores de terceros que puedan quedar desfasados: los cambios que alteran valores se anotan en el CHANGELOG, `ENGINE_SEMANTICS` se queda en 1, y el formato persistido puede cambiar sin migración (`FORMAT_VERSION` también se queda en 1). Los stores que se guarden durante el desarrollo pueden tener que regenerarse.

### Explícito en el backend (JSON y SQLite)
- **Cabecera del store**, idéntica en ambos backends:
  ```json
  {
    "format_version": 1,
    "semantics": {"engine": 1, "constants": "cosmovars-1", "units": 1},
    "store_id": "<UUID generado al crear el store>",
    "written_by": "cosmovars 0.4.2"
  }
  ```
  `store_id` identifica el store al importar hojas de cálculo (ADR-0009). Un store nuevo se fija a la semántica actual del motor (`current_semantics()`).
- **Cada revisión** registra la semántica con la que se hizo commit.
- **Cada tag** congela valores resueltos + semántica + versión del paquete (ADR-0008).

### Reglas de carga
- **Formato antiguo**: migración explícita (`cosmovars migrate`, con copia de seguridad; en SQLite puede ser automática pero siempre con aviso). Nunca en silencio.
- **Formato más nuevo** que el soportado: se rechaza o se abre en solo lectura. No hay downgrade.
- **Semántica fijada por el store**: el store sigue evaluando con la semántica de su cabecera aunque se actualice cosmovars; la librería mantiene disponibles las ediciones anteriores del catálogo de constantes y de la semántica soportada.
- **Semántica no disponible** (p.ej. se retiró `engine: 1`): el store se abre con aviso (`SemanticsUnavailableWarning`, ADR-0002), se reevalúa con la semántica actual y se comparan los tags con sus valores congelados, mostrando diferencias.

### Adopción de una semántica nueva
- Es un **commit explícito** ("actualizar semántica a engine 2 / CODATA-2022") con informe de los valores que cambian. Mismo patrón que actualizar un montaje (ADR-0015): `const` es un montaje integrado, y fijar su edición equivale a fijar `const@CODATA-2018`.

### Proceso de desarrollo de cosmovars
- **Suite de valores de referencia** (golden values) en CI: stores de ejemplo con valores esperados por versión de semántica. Un cambio de valor no intencionado hace fallar la CI.
- CHANGELOG con sección **"Cambios de semántica"** separada; cada subida de `semantics` documenta qué valores pueden cambiar y por qué.
- Cada versión de formato tiene su migración y tests de migración desde ficheros de ejemplo de versiones anteriores.

## Alternativas consideradas
### A. Una única versión (la del paquete)
- Contras: cualquier release obliga a sospechar de todos los valores; no distingue un cambio de CLI de un cambio de CODATA.

### B. Sin fijar semántica (siempre la última)
- Contras: actualizar cosmovars cambia valores de requisitos ya aprobados sin decisión explícita.

### C. Guardar valores en todas las revisiones
- Pros: reproducibilidad total en cualquier revisión.
- Contras: más almacenamiento; no resuelve qué semántica se usó salvo que también se registre. Se prefiere congelar en tags y registrar la semántica por revisión.

## Consecuencias
- Mantener ediciones antiguas de constantes y semánticas soportadas tiene un coste; se definirá una política de soporte (p.ej. N versiones de semántica) cuando haya más de una.
- El motor de unidades (ADR-0004) debe permitir calcular una huella estable de su registro.

## Historial de acuerdos
- 2026-11-02: separar formato, semántica y paquete; cabecera explícita en JSON y SQLite; semántica fijada por store y adopción explícita con informe; suite de valores de referencia en CI.
- 2026-11-03: el aviso de semántica no disponible es `SemanticsUnavailableWarning`.
- 2026-11-03: la cabecera incluye `store_id` (ADR-0009); los stores nuevos se fijan con `current_semantics()`, leído en cada llamada.
- 2026-11-11: la versión de semántica no se sube antes de la primera versión con persistencia; los arreglos del 2026-11-10 que cambian valores (límite de enteros, diferencias de temperatura, unidad de los campos, enteros con ruido de conversión) quedan en `ENGINE_SEMANTICS = 1`.
- 2026-11-17: la regla de semántica y la compatibilidad del formato cuentan desde la primera versión pública (no antes de M4), no desde M2: el proyecto no tiene usuarios hasta entonces.
- 2026-11-23 (inicio de M4): `adopt_semantics` mínimo. La cabecera de un store guarda la semántica completa, como las revisiones (deja de tener `constants`/`units` en `"unset"`). Adoptar una semántica crea una revisión con el cambio de ajuste y un informe de los valores que cambian; si la pedida no está disponible, avisa (`SemanticsUnavailableWarning`), reevalúa con la actual y compara los tags con sus valores congelados. Mantener ediciones antiguas del catálogo de constantes queda para cuando exista una segunda.
- 2026-11-24 (paso 3 de M4): **una sola semántica disponible**, la actual (`current_semantics()`: `ENGINE_SEMANTICS`, `CONSTANTS_EDITION` y la huella del registro de unidades); `Semantics` ya no tiene valores por defecto ni `"unset"`, y `semantics` pasa de la capa base al núcleo (calcula la huella). La cabecera se fija al crear el store con la semántica completa y solo la cambia `adopt_semantics`, con un cambio de ajuste `semantics` (`Change(Entity.SETTING, "semantics", antes, después)`); el estado de cada revisión lleva la suya (checkpoints y definiciones de los tags de jsonfile guardan `"semantics"`). Un store fijado a una semántica no disponible (también los de desarrollo con `"unset"`) se abre con `SemanticsUnavailableWarning`, evalúa con la actual y **no admite escrituras** que creen revisión hasta adoptarla; leer y crear tags, sí. `adopt_semantics(semantics, *, message, author) -> SemanticsReport` (`revision`, `previous`, `semantics`, `changed_values` del head y `tags`: los tags de otra semántica cuyos valores congelados difieren de su revisión reevaluada); adoptar la fijada no crea revisión y dentro de una `transaction()` lanza `ModelError`. Esto precisa la entrada anterior: **adoptar una semántica no disponible lanza `ModelError`** (no se puede evaluar con ella); el aviso y la comparación de tags de REQ-SEM-007 se dan al abrir un store fijado a una semántica no disponible y al adoptar la actual. `at(n)` evalúa con la semántica de la revisión si está disponible; si no, con la actual y con aviso (`at("v1")` nunca avisa: sus valores están congelados). Un tag registra la semántica que calculó sus valores: la actual. Consecuencia en desarrollo: cambiar las unidades o las constantes cambia la huella, y los stores guardados piden `adopt_semantics`.
- 2026-11-25 (paso 9 de M4): **`cosmovars adopt-semantics <store>`** adopta la semántica actual (la única disponible) con el informe de `SemanticsReport`; `set` e `import` sobre un store fijado a una semántica no disponible remiten a él. **`cosmovars migrate` se aplaza** hasta que haya un formato que migrar (primera versión pública): adoptar una semántica crea una revisión y cambia valores; migrar el formato no, así que no comparten comando.
- 2026-11-26 (revisión de semántica, antes de la primera versión pública): **ediciones y compatibilidad**; sustituye a "una sola semántica disponible" del 2026-11-24. `Semantics(engine: int, constants: str, units: int | str)`: el motor y el catálogo de unidades se identifican por su edición (`ENGINE_EDITION`, `UNITS_EDITION`) y las constantes por su nombre (`CONSTANTS_EDITION = "cosmovars-1"`); la huella queda solo para un `UnitSystem` propio, que se compara por igualdad. Cada edición declara las compatibles (`ENGINE_COMPATIBLE`, `UNITS_COMPATIBLE`): una compatible solo añade nombres, y los que ya leía leen igual. Un store fijado a una semántica compatible (`compatible(fijada, actual)`: mismas constantes, motor y unidades compatibles) se abre sin aviso, evalúa con la actual y admite escrituras; la primera escritura de la línea principal sube la cabecera con `upgraded()` (motor y unidades actuales, mismas constantes) y un cambio de ajuste `semantics` en la misma revisión, que se deshace si la escritura falla. Una revisión de variante registra la semántica actual sin tocar la cabecera. Un montaje exige las mismas constantes que el anfitrión y una semántica compatible. Las constantes no se fijan aún por store (YAGNI): hay una sola edición, y cambiar un valor obliga a una nueva y a `adopt_semantics`. La CI guarda una copia de cada edición en `tests/golden/semantics/` y comprueba que el catálogo actual es la copia de su edición, que una compatible lee igual todos sus nombres (también con prefijo) y que ningún nombre nuevo se leía antes (REQ-SEM-010). Los nombres de funciones previstas quedan reservados (`FUTURE_FUNCTIONS`), para que añadirlas no cambie el significado de un parámetro.
