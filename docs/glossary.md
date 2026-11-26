# Glosario

> Nomenclatura acordada en [ADR-0002](adr/0002-nomenclature.md). Estado: **Accepted** (2026-11-02). Los nombres en inglés son los que se usarán en código y API.

| Término (código) | Español | Definición |
|---|---|---|
| **Parameter** | Parámetro | Elemento base: nombre + tipo + unidad + expresión + metadatos. Es la *fuente*, lo que el usuario edita. |
| **Constant** | Constante | No es un tipo distinto: un `Parameter` cuya expresión es un literal y con `locked=True`. Las constantes físicas universales no van en tablas del usuario: las aporta la librería en la tabla reservada `const` (`const.g0`, `const.c`…). |
| **Expression** (definición) | Expresión | Lo que fija el valor de un parámetro. Siempre es un texto en el lenguaje de expresiones (ADR-0003). |
| **Literal** | Literal | No es una sintaxis aparte: una expresión sin referencias (`1200[mm]`, `0.3`, `"acero"`, `True`). |
| **Reference** | Referencia | Mención a otro parámetro dentro de una expresión: `largo` (misma tabla), `chasis.largo` (otra tabla del mismo namespace) o `root.ligero.chasis.largo` (absoluta). Ver ADR-0020. |
| **Resolved value** | Valor resuelto | Resultado de evaluar la definición: valor, unidad, estado (`ok`/`error`) y error. No se edita. |
| **Lock** | Bloqueo | `lock()`/`unlock()` explícitos y registrados en el historial; un parámetro bloqueado (`locked=True`) rechaza `set`, `delete` y `rename` (`LockedParameterError`). |
| **Origin** | Procedencia | Dato estructurado (`mount`, `at`, `override`) de un valor que viene de un montaje: `ResolvedValue.origin`, textualmente `corp@v1` o `corp@v1+local` (ADR-0015). |
| **Quantity** | Cantidad | Número + unidad, manipulado por el `UnitSystem`. |
| **UnitSystem** | Sistema de unidades | Interfaz (puerto) que parsea, opera y convierte unidades. Implementación intercambiable (pint, propia…). |
| **Table** | Tabla | Conjunto con nombre de parámetros. Unidad de organización, permisos y export. |
| **Tolerance** | Tolerancia | Desviaciones admitidas (superior, inferior, con signo) respecto al nominal. Se guarda, no se propaga (ADR-0017). |
| **Uncertainty** | Incertidumbre | Incertidumbre típica (1σ) del valor. Se guarda, no se propaga. |
| **Bounds** | Límites | `min`/`max` del valor resuelto; violarlos produce un aviso (`Notice`). |
| **Notice** | Aviso | Hallazgo no bloqueante sobre un valor resuelto (`ResolvedValue.notices`, con un `NoticeCode`): fuera de límites, tolerancia más estrecha que la inducida… Es un dato del valor, no un warning de Python (ADR-0002). |
| **Reserved name** | Nombre reservado | Nombre que no puede usarse para parámetros, tablas ni namespaces: palabras clave, `True`/`False`/`None`, `pi`/`e`/`tau`, funciones incorporadas, `const` y `root` (ADR-0003, ADR-0020). |
| **TableView** | Vista de tabla | Acceso vivo a una tabla con nombres de parámetro relativos (`chasis.value("largo")`); delega en el store, sesión o variante. |
| **Namespace** | Espacio de nombres | Agrupación de tablas y de otros namespaces, en árbol (`aero.alas`, `ligero.aero.alas`). Dentro de un namespace, `tabla.param` se resuelve solo en él; lo demás se escribe en absoluto con `root.` (ADR-0020). |
| **ParameterSpace** | Espacio de parámetros | Operaciones de lectura y escritura comunes al store, las sesiones y las variantes, con nombres cualificados. |
| **Store** | Almacén | Conjunto de tablas que comparten un grafo de dependencias y un historial. Equivale a una "base de datos" de cosmovars. Típicamente uno por proyecto raíz; puede haber varios. |
| **Mount** (provisional) | Montaje | Otro store incorporado como namespace de solo lectura, fijado a una revisión o tag (`corp@v3`) o siguiendo su head (`track="head"`), con posibles overrides locales (es un overlay). Ver ADR-0015. |
| **Dependency graph** | Grafo de dependencias | DAG de referencias entre parámetros (de todo el store). |
| **Snapshot** | Instantánea | Conjunto inmutable de valores resueltos de un store en una revisión. Las lecturas se sirven desde aquí. |
| **Revision** | Revisión | Estado confirmado del store tras un commit. Identificada por un entero incremental por store (`42` en Python, `r42` en CLI/REST). |
| **Changeset** | Conjunto de cambios | Diferencia de estado entre una revisión y su padre: antes y después de cada parámetro, tabla o ajuste tocado (ADR-0008). |
| **Overlay** | Superposición | Mecanismo interno común a sesiones y variantes: capa copy-on-write sobre una revisión base que solo guarda lo que cambia y hereda el resto. |
| **Session** | Sesión | Overlay efímero donde un usuario edita y evalúa cambios aislados hasta hacer `commit` o `discard`. |
| **Variant** | Variante | Overlay persistente y con nombre (escenario de exploración) que puede abarcar varias tablas. Puede seguir la base o anclarse a una revisión. Se consolida con `promote` (a la línea principal); para congelarla, se etiqueta y se archiva. |
| **Commit** | Confirmación | Publicar los cambios de una sesión como nueva revisión del store (o de la variante sobre la que se abrió). |
| **Conflict** | Conflicto | Un commit cuya revisión base ya no es la última y en la que otro commit tocó los mismos parámetros. |
| **Tag** | Etiqueta | Nombre fijo e inmutable asociado a una revisión (p.ej. `v1.0-PDR`); no puede tener la forma `r<n>`. |
| **Branch** | Rama | No es un concepto propio en v1: el papel de rama lo cumple la `Variant`. |
| **Semantics** | Semántica | Todo lo que puede cambiar un valor resuelto además de las definiciones: edición del motor, edición del catálogo de constantes y edición del catálogo de unidades (o la huella de un sistema de unidades propio). Cada store queda fijado a la suya; las ediciones compatibles solo añaden nombres (ADR-0016). |
| **StoreHeader** | Cabecera del store | `format_version`, `semantics`, `store_id` y `written_by`, escrita por todos los backends (ADR-0016). |
| **Backend** | Backend | Implementación de persistencia del store (memoria, JSON, SQLite). |
| **Format** | Formato | Codificador/decodificador de import/export (CSV, JSON, ODS; XLSX y YAML como extras). ODS es el formato de hoja de cálculo de referencia (ADR-0009). |
| **Extra / Feature opcional** | Extra | Funcionalidad que requiere una dependencia opcional; se instala con `pip install cosmovars[<extra>]`. |
