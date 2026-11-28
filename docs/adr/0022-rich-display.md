# ADR-0022: Representación de tablas en Jupyter

- **Estado**: Accepted
- **Fecha**: 2026-11-28
- **Requisitos relacionados**: —

## Contexto
La tabla de parámetros es la forma natural de mirar un store, y los notebooks son donde más se mira. Hoy los ejemplos usan `show()` (`examples/show.py`), un ayudante que no es parte de cosmovars: quien usa la librería no lo tiene, y en JupyterLite hay que descargarlo aparte. Su HTML es una `<table>` sin estilo, que en la web queda apretada (1 px de relleno, expresiones partidas en varias líneas, valor y unidad pegados).

Jupyter, VS Code, JupyterLite, myst-nb y GitHub muestran un objeto con los métodos del protocolo de IPython: `_repr_html_()` (también `_repr_markdown_()`, `_repr_mimebundle_()`) y `_repr_pretty_()` para la consola de IPython. Son métodos con nombres fijos: no hace falta importar IPython, así que cumplen ADR-0001. Es lo que hace pandas.

## Propuesta
**cosmovars implementa el protocolo de IPython** en las tablas y en los espacios de parámetros:

1. **Objetos**: `TableView` (una tabla) y los espacios de parámetros (`Store`, sesiones, variantes, `RevisionView`, a través de `ParameterSpace`). Dejar `beam` o `store` como última línea de una celda muestra la tabla; `display(beam, loads)` muestra varias. `Snapshot` no: no conoce las expresiones. `Diff`, `CommitReport` y `Conflict` quedan para más adelante.
2. **Dos formatos, unas mismas filas**: `_repr_html_` para los entornos ricos y `_repr_pretty_` para la consola de IPython, como texto alineado. Un módulo privado construye las filas una vez y las da en los dos formatos. `__repr__` sigue corto (`<TableView beam>`): sale en errores y en depuración, y un store grande no debe imprimirse entero.
3. **Un espacio completo** es una sola tabla HTML con una fila de cabecera por tabla (su nombre y su descripción), y los parámetros con su nombre relativo dentro de cada grupo.
4. **Columnas**: parámetro, expresión, valor, unidad, tolerancia, incertidumbre, límites y avisos o error, como `show()`; las que están vacías en todas las filas no se muestran. La descripción de un parámetro va como *tooltip* (`title`). Los valores van alineados a la derecha y no se parten. Las expresiones se muestran como se escriben, salvo las referencias a otras tablas.
5. **Referencias cortas** (2026-11-28): en HTML, una referencia a un parámetro de otra tabla, namespace o mount (`root.aero.wing.mass`, `material.density`, `root.catalogue.bearings.d`) se muestra con su nombre (`mass`), y su referencia cualificada ya resuelta (`aero.wing.mass`) va como *tooltip*, marcada con un subrayado punteado. Si el nombre choca con otro de la misma expresión (un parámetro local u otra referencia acortada), se conserva la parte final que la distingue: `density * root.material.density` se muestra como `density * material.density`. Las constantes (`const.g0`) no se acortan. Se reescriben solo los tramos de las referencias, con sus posiciones en el AST, y el resto de la expresión queda como se escribió. En texto (`_repr_pretty_`) no hay *tooltip*, así que las expresiones salen completas. Es el comportamiento por defecto, sin opción; si hace falta la forma completa en HTML, se añade una opción después sin romper nada.
6. **Unidades tipografiadas** (2026-11-28): `kg/m³`, `N·m`, `µm`, `Ω`, `°C`, `Δ°C`, con la forma escrita (`kg/m**3`) como *tooltip*, para copiarla. Un módulo privado del núcleo traduce una unidad desde sus términos (nombre y exponente, como los guarda el motor de ADR-0004): exponentes en superíndice, `·` entre factores, `u` → `µ` en el prefijo y una tabla de símbolos para los nombres que no son su símbolo (`ohm`, `deg`, `arcmin`, `degC`, `degF`, `delta_degC`, `delta_degF`, `percent`, `angstrom`). En HTML los exponentes van en `<sup>`; en texto, con los superíndices de Unicode, y si un exponente no se puede escribir así (fraccionario), la unidad se muestra como se escribe. Es el primer paso de REQ-EXP-012; las expresiones y los símbolos de los parámetros vienen después (estudio de representación de expresiones).
7. **Estilo**: clases CSS con prefijo `cv-` y estilos *inline* mínimos (relleno, alineación, `white-space`), sin bloque `<style>`, que GitHub y los notebooks no confiables eliminan. Sin colores fijos: se heredan del entorno, así que funciona en tema claro y oscuro. La web añade su CSS para esas clases.
8. **Tamaño**: a partir de un número de filas fijo se trunca, con una nota de cuántos parámetros faltan y cómo verlos (una tabla cada vez). Sin opciones configurables por ahora.
9. **Nunca lanza**: los errores de evaluación ya son valores y se muestran en su columna. Todo el texto pasa por `html.escape`.
10. **No es API**: el contenido y el formato de la representación pueden cambiar en cualquier versión; la sección "Stability" del README lo dice. Los métodos `_repr_*` no se documentan en la referencia.
11. **Los ejemplos pasan a usarlo** y `examples/show.py` desaparece, junto con la parte de la celda de JupyterLite que lo descargaba (ADR-0021, punto 12).

## Alternativas consideradas
### A. Mejorar `show()` y el CSS de la web
- Pros: barato, sin tocar la librería.
- Contras: `show()` es de los ejemplos; quien usa cosmovars no lo tiene.

### B. Una API explícita de formato (`to_html(columns=…, max_rows=…)`, al estilo de `DataFrame.style`)
- Pros: control fino de columnas y filas.
- Contras: más superficie pública sin un caso de uso todavía. Se puede añadir sobre esta propuesta sin romperla.

### C. `to_dataframe()` y la representación de pandas
- Pros: pandas ya resuelve la presentación y el análisis.
- Contras: una dependencia (aunque sea un extra) para algo básico; pierde lo propio de cosmovars: errores como valores, avisos y expresiones. Tendría sentido como extra para analizar, no para mostrar.

## Consecuencias
- Mirar un store en un notebook no necesita nada fuera de cosmovars, también en JupyterLite.
- El formato de la representación queda fuera de la promesa de estabilidad: se puede mejorar sin aviso.
- Representar un espacio resuelve todos sus parámetros (`snapshot()`), con su coste; el truncado limita lo que se dibuja, no lo que se evalúa.

## Preguntas abiertas
- El número de filas a partir del que se trunca: 60, como pandas (2026-11-28, al implementarlo).
- Si `Diff`, `CommitReport` y `Conflict` merecen su propia representación: en el roadmap de M5 (2026-11-28).
