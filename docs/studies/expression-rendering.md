# Estudio: representación legible de expresiones (LaTeX y otros)

> Estado: **idea registrada** (2026-11-02, propuesta del autor). Pendiente de discutir alternativas; no asignada a hito. Requisito: REQ-EXP-012.

## Idea
Que cosmovars pueda devolver una representación "bonita" de la expresión de un parámetro, por ejemplo en LaTeX, para documentación, informes, requisitos de cosmoSys o la UI.

```text
largo_total = largo + 2 * margen
→  L_{total} = L + 2\,m_{arg}
→  L_{total} = 1200\,\mathrm{mm} + 2 \cdot 15\,\mathrm{mm} = 1230\,\mathrm{mm}
```

## Preguntas a discutir
- **Modos de salida**: solo simbólico; con valores sustituidos; con resultado final; combinaciones.
- **Símbolos**: ¿cómo se pasa de `largo_total` a `L_{total}`? Opciones: heurística automática a partir del nombre (`largo_total` → `largo_{total}`), campo opcional `symbol` en el `Parameter` (LaTeX explícito), o ambos.
- **Formatos**: LaTeX, MathML, texto Unicode (`L_total = L + 2·margen`), HTML.
- **Unidades**: formato LaTeX de unidades (`\mathrm{m/s^2}`, siunitx `\SI{9.81}{m/s^2}`).
- **Precisión y formato numérico** en el modo sustituido.
- **Dónde se usa**: API librería (`param.to_latex()`), servicio (`GET …/params/{p}?render=latex`), plugin cosmoSys (el ecosistema ya tiene `redmine_cbots_latex` para renderizar LaTeX).

## Alternativas iniciales
| Opción | Descripción | Pros | Contras |
|---|---|---|---|
| A. Visitor propio AST → LaTeX | Recorrer el mismo AST validado de ADR-0003 y emitir LaTeX | stdlib, control total, coherente con el lenguaje, ligero | Hay que cuidar precedencias, paréntesis, fracciones, potencias |
| B. sympy (`sympy.latex`) | Convertir el AST a expresión sympy y usar su impresora | Salida de calidad, simplificación | Dependencia pesada (como extra); traducción AST → sympy; sympy reordena términos |
| C. Formato de unidades del motor elegido | pint tiene formato LaTeX de unidades (`{:L}`) | Gratis para la parte de unidades | Solo cubre unidades; depende de ADR-0004 |
| D. Librerías de "pretty printing" de código Python (`latexify`, `handcalcs`) | Convierten funciones/expresiones Python a LaTeX; `handcalcs` hace justo el modo "simbólico = sustituido = resultado" | Inspiración clara para los modos | Pensadas para código Python/Jupyter, no para nuestro AST; dependencia |

Propuesta preliminar a discutir: **A** en el núcleo (encaja con el AST que ya tenemos), con **C** para unidades si se elige pint, y **D** como referencia de diseño de los modos de salida.
