# Estudio: representación legible de expresiones (LaTeX y otros)

> Estado: **idea registrada** (2026-11-02, propuesta del autor); **fases acordadas** el 2026-11-28 (ver abajo), la primera dentro de [ADR-0022](../adr/0022-rich-display.md). No asignada a hito. Requisito: REQ-EXP-012.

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
| C. Formato de unidades del motor elegido | pint tiene formato LaTeX de unidades (`{:L}`) | Gratis para la parte de unidades | Solo cubre unidades; **descartada**: ADR-0004 eligió un motor propio, que guarda cada unidad como términos (nombre y exponente) fáciles de traducir |
| D. Librerías de "pretty printing" de código Python (`latexify`, `handcalcs`) | Convierten funciones/expresiones Python a LaTeX; `handcalcs` hace justo el modo "simbólico = sustituido = resultado" | Inspiración clara para los modos | Pensadas para código Python/Jupyter, no para nuestro AST; dependencia |

Propuesta preliminar a discutir: **A** en el núcleo (encaja con el AST que ya tenemos), con **C** para unidades si se elige pint, y **D** como referencia de diseño de los modos de salida.

## Fases (2026-11-28)
Tres problemas de dificultad distinta, en este orden:

1. **Unidades** (dentro de ADR-0022): desde los términos del motor, sin decisiones de modelo. Unicode/HTML (`kg/m³`, `N·m`, `µm`, `Ω`, `°C`) para la tabla de Jupyter, que es lo único que se ve igual en Jupyter, VS Code, GitHub, la web y la consola; LaTeX (`\mathrm{kg/m^{3}}`) cuando lo pida un consumidor.
2. **Expresiones con los nombres tal cual**: opción A, un visitante del AST que emite LaTeX y Unicode/HTML (precedencias, paréntesis, fracciones, potencias; `pi` → π, funciones en redonda). `pi * (d / 2)**2` → π·(d/2)². Cuando exista, la tabla de Jupyter puede usarlo (su formato no es API), con la misma regla de referencias cortas de ADR-0022 (punto 5): el nombre del parámetro y la referencia completa como *tooltip*.
3. **Símbolos de los parámetros** (`largo_total` → L<sub>total</sub>) y modos sustituido y resultado (estilo handcalcs): un campo `symbol` en `Parameter` es un dato guardado (formatos, migraciones, promesa fuerte de estabilidad), así que necesita su propio ADR. Más para informes y cosmoSys que para tablas.

Dónde se ve cada formato: Unicode/HTML en todas partes; LaTeX necesita MathJax o KaTeX (JupyterLab y la web, previsiblemente no VS Code ni GitHub dentro de una tabla HTML: sin comprobar); MathML lo dibujan los navegadores actuales sin JavaScript, pero es verboso y no consta que GitHub lo conserve.
