# ADR-0003: Lenguaje de expresiones

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-EXP-001…013, REQ-PAR-004

## Contexto
Los parámetros pueden definirse con expresiones que referencian otros parámetros, con aritmética, funciones matemáticas y unidades. En modo servicio las expresiones las escriben usuarios: la evaluación **debe ser segura**. Además hay que extraer referencias sin evaluar para construir el grafo, y las expresiones deben ser baratas.

## Decisión
**Subconjunto de Python parseado con `ast` y validado con whitelist**, evaluado por un intérprete propio.

### Sintaxis
- `ast.parse(text, mode="eval")` y recorrido del árbol aceptando solo nodos permitidos:
  `Expression, BinOp, UnaryOp, BoolOp, Compare, Call, Name, Attribute, Constant, Subscript` (este último solo para unidades), con los operadores aritméticos, lógicos y de comparación.
- **Referencias**: `param` (misma tabla), `tabla.param` (otra tabla, resolución relativa) o `ns.tabla.param` (namespace, ADR-0010). `Attribute` solo como cadena de nombres de hasta tres segmentos (`Name.attr` o `Name.attr.attr`) y siempre se interpreta como referencia; nunca acceso a atributos reales de objetos.
- **Unidades**: una única forma, con corchetes: `5[mm]`, `9.81[m/s**2]`. El contenido del corchete es una expresión de unidad (nombres de unidad, `*`, `/`, `**`). Se descartan `5mm`, `5 mm` y `5*mm`.
- **Literales**: no hay una sintaxis aparte. Un literal es una expresión sin referencias: `1200[mm]`, `0.3`, `"acero"`, `True`. Misma sintaxis en UI, ficheros y API. Los importadores que reciban valor y unidad en columnas separadas (`1200` | `mm`) construyen `1200[mm]`.
- **Constantes matemáticas**: `pi`, `e`, `tau`.
- **Constantes físicas**: tabla reservada **`const`** de la raíz, de solo lectura y aportada por la librería: `const.g0`, `const.c`, `const.h`… (sintácticamente `tabla.param`). `const` no puede usarse como nombre de tabla en ningún ámbito ni como namespace, de modo que ninguna tabla `ns.const` puede taparla por la resolución relativa (ADR-0010). El catálogo concreto depende del motor de unidades (ADR-0004). Conceptualmente es un montaje integrado y no editable (ADR-0015).
- **Strings**: concatenación (`+`) y comparación (`==`, `!=`, `<`…). Sin formato ni slicing.
- **Lógica**: comparaciones y `and`/`or`/`not`, con resultado `bool` (p.ej. `cumple = masa < 2[kg]`). `and`/`or` **no hacen cortocircuito** (acordado 2026-11-17): se evalúan todos los operandos, y si uno está en error el resultado es error, como `OR()` en una hoja de cálculo. Así un parámetro en error contagia a todo lo que lo usa (ADR-0005), el orden de los operandos no cambia el resultado y `depends_on` lista todas las referencias. Se pierde el patrón de guarda de Python (`y == 0 or x / y > 1`), que sin condicional solo serviría para dar un booleano.
- **Funciones**: solo las de la lista blanca incorporada por cosmovars (`sin, cos, tan, asin, acos, atan, atan2, sqrt, exp, log, log10, abs, min, max, round, floor, ceil, hypot`…; `radians` y `degrees` se quitaron el 2026-11-26), sin kwargs, `*args` ni `**kwargs`. **No habrá funciones definidas por el usuario.**
- **Excluido en v1**: condicional `a if c else b` (`IfExp`), por falta de caso de uso. Técnicamente no complicaría el DAG (sus dependencias serían la unión de ambas ramas) y se puede añadir más adelante sin romper nada.

### Nombres reservados (acordado 2026-11-03)
Ningún parámetro, tabla ni namespace puede llamarse como algo que el lenguaje ya da significado (`ModelError`):
- palabras clave de Python (`and`, `if`, `lambda`…) y `True`, `False`, `None`;
- constantes matemáticas `pi`, `e`, `tau`;
- funciones de la lista blanca (`sin`, `min`, `max`…);
- `const`.

Las *soft keywords* (`match`, `case`, `type`, `_`) no se reservan: son identificadores válidos en una expresión. La lista vive en un único sitio (`cosmovars._names`) que usan el modelo y el parser.

- Pros: un nombre en una expresión significa siempre lo mismo; nada que leer de más (`max` es siempre la función).
- Contras: nombres habituales como `e` (espesor) o `min` no se pueden usar. Y **añadir una función a la lista blanca es un cambio incompatible** para los stores que tengan un parámetro con ese nombre: exige subir la versión de formato con una migración que lo detecte (ADR-0016).
- Alternativa descartada: reservar solo palabras clave y constantes, permitiendo nombres de función (`min(…)` y `min` son sintácticamente distintos). Más flexible y sin coste al añadir funciones, pero un mismo nombre tendría dos significados según el contexto.

### Evaluación
- **Intérprete propio** que recorre el AST; no se usan `eval()` ni `compile()` de Python. Control total de la semántica (unidades, errores) y de los límites.
- Límites (constantes en `expr/parser.py`): longitud máxima del texto (`MAX_LENGTH`), profundidad del AST (`MAX_DEPTH`) y número de nodos (`MAX_NODES`) al parsear; magnitud de exponentes (`MAX_EXPONENT`), longitud de strings resultantes (`MAX_STRING_LENGTH`) y tamaño de los enteros (`MAX_INT_BITS`) al evaluar. Superarlos es `ExpressionTooComplexError`.
- Errores de sintaxis con `lineno/col_offset` y mensaje propio.
- Cache del AST validado por texto de expresión.

## Verificación de la sintaxis de unidades
Comprobado con Python 3.10.6 y 3.12.16 (2026-11-02):

| Texto | `ast.parse` |
|---|---|
| `largo + 5[mm]` | OK → `Subscript(Constant(5), Name('mm'))` |
| `9.81[m/s**2] * masa` | OK → la unidad llega como `BinOp` |
| `5mm` | Error: *invalid decimal literal* |
| `5 mm`, `5 m/s` | Error: *invalid syntax* |

Como el AST nunca se ejecuta con `eval`, el `TypeError` que daría Python al ejecutar `5[mm]` no aplica.

## Alternativas consideradas
### A. `eval()` con `__builtins__` vacío
- Pros: trivial y rápido.
- Contras: **inseguro** (escapes conocidos vía atributos dunder); imposible garantizarlo en un servicio.

### B. AST validado + `compile()` + `eval()` con namespace controlado
- Pros: rendimiento nativo de CPython.
- Contras: la seguridad depende de que la whitelist sea perfecta; menos control sobre semántica de unidades y errores. Opción válida como optimización futura si el intérprete fuera lento.

### C. sympy
- Pros: álgebra simbólica, simplificación, derivadas, `sympify`.
- Contras: dependencia pesada; `sympify` usa `eval` internamente (no seguro con entrada no confiable); semántica más rica de lo necesario.

### D. Parser propio (Pratt / recursive descent)
- Pros: gramática a medida (p.ej. `5 mm` con yuxtaposición), sin rarezas de Python.
- Contras: más código que mantener y testear; reinventa lo que `ast` ya hace bien.

### E. Librerías existentes (`simpleeval`, `asteval`, `numexpr`)
- Pros: ya resuelven parte del problema.
- Contras: dependencia adicional; `asteval` es amplio (más superficie); `numexpr` requiere numpy; ninguno integra unidades. `simpleeval` es pequeño y podría estudiarse como referencia.

### F. Sintaxis de unidades alternativas
- `5 mm` / `5mm` mediante preprocesado del tokenizador: viable para unidades simples, pero ambiguo con compuestas (`5 m/s`: ¿unidad o división por un parámetro `s`?).
- Híbrido (`5 mm` simples + corchetes compuestas): descartado para tener una única forma de escribir.
- `5*mm`: colisiona con parámetros llamados `m`, `s`, `g`…
- `q("5 mm")`: verboso.

### G. Constantes físicas como nombres sueltos (`g0`, `c`)
- Contras: colisionan con nombres de parámetro del usuario.

## Consecuencias
- Sintaxis familiar para usuarios de Python; tooling existente (resaltado, etc.).
- Una sola sintaxis para literales y expresiones simplifica modelo, UI y formatos: la definición de un parámetro es siempre un texto de expresión.
- `const` es un nombre reservado de tabla (ADR-0010).
- Un único módulo concentra el riesgo de seguridad: se cubrirá con tests específicos y de fuzzing.

## Historial de acuerdos
- 2026-11-02: referencias entre tablas con `tabla.param`; implica grafo global en el store (ADR-0005) y revisar permisos en lecturas indirectas (ADR-0012).
- 2026-11-02: una única forma de unidades, con corchetes.
- 2026-11-02: sin funciones definidas por el usuario, nunca.
- 2026-11-02: strings con concatenación y comparación.
- 2026-11-02: condicionales fuera de v1.
- 2026-11-02: literales con la misma sintaxis que las expresiones (`1200[mm]`).
- 2026-11-02: constantes físicas en el espacio de nombres reservado `const`.
- 2026-11-02: referencias con namespace `ns.tabla.param` (ADR-0010).
- 2026-11-03: nombres reservados para parámetros, tablas y namespaces: palabras clave, `True`/`False`/`None`, `pi`/`e`/`tau`, funciones de la lista blanca y `const`. Añadir una función es un cambio de formato.
- 2026-11-03: `const` es una tabla reservada de la raíz (no un namespace), prohibida como nombre de tabla en cualquier ámbito y como namespace.
- 2026-11-23: referencias según ADR-0020, que sustituye a ADR-0010: `tabla.param` es del mismo namespace y las absolutas son una cadena de atributos de cualquier longitud con cabeza `root` (`root.aero.alas.masa`). `root` pasa a ser nombre reservado. `const.x` sigue valiendo desde cualquier sitio.
- 2026-11-03: los límites tienen constante con nombre en `expr/parser.py` (`MAX_EXPONENT = 64`, `MAX_STRING_LENGTH = 256` añadidos): exponentes y strings de ingeniería son pequeños; el límite corta el abuso (enteros gigantes, cadenas que se duplican por referencias).
- 2026-11-10: `MAX_INT_BITS = 1024` (decisión tomada al corregir un fallo, confirmada el 2026-11-11): `MAX_EXPONENT` limita cada `**`, pero encadenados (`((2**64)**64)**64`, o `a * a` por referencias) el entero crecía sin límite. 1024 bits es aproximadamente el rango de un `float`.
- 2026-11-17: `and`/`or` sin cortocircuito: se evalúan todos los operandos y uno en error hace error el resultado. Antes `True or bad` daba `True` y `bad or True` daba error.
- 2026-11-26 (revisión de semántica, antes de 0.1): **una sola regla de comparación**: `==`, `!=`, `<`, `<=`, `>`, `>=`, con cantidades y sin ellas, toman como iguales dos valores con diferencia relativa de hasta 1e-12 (`close()` en `units/base.py`); `<` es "menor y no igual" y `<=` "menor o igual". Dos enteros se comparan exactos. El evaluador pasa el operando derecho a la unidad del izquierdo y compara magnitudes, así que la regla no depende del sistema de unidades; los avisos de límites del motor usan la misma. **`round`, `floor` y `ceil` con paso**: una cantidad necesita un paso con unidad (`floor(x, 5[mm])`, resultado en la unidad de `x`); un número sin unidad toma decimales (`round(x, 2)`, también `floor` y `ceil`) o un paso adimensional. Un cociente `x / paso` a menos de la regla de un entero cuenta como ese entero (`floor(0.3[m], 0.1[m])` = 0,3 m). Redondear un punto de una escala (°C) da error, porque el resultado dependería del origen. Los empates de `round` van al par, como en Python (`round(2.5)` = 2).
- 2026-11-26 (revisión de semántica, ajustes de 0.1): **`//` y `%` con cantidades** de la misma dimensión (el derecho en la unidad del izquierdo): `//` da un número sin unidad y `%` va en la unidad del primero, con el signo del divisor; un cociente a menos de la regla de comparación de un entero cuenta como ese entero, también entre floats sin unidad (`0.3 // 0.1` = 3, `0.3 % 0.1` = 0; Python da 2 y casi 0,1); dos enteros, exactos; con un punto de una escala, error. **Trigonometría**: un número escrito directamente como argumento de `sin`, `cos` o `tan` (`sin(30)`, `sin(-30)`, también `sin(0)`) da error de unidad ("escribe `30[deg]` o `30[rad]`"); un valor calculado sin unidad sigue siendo radianes (`sin(arco/radio)`). Se quitan **`radians()` y `degrees()`**, que duplicaban las unidades (`radians(30)` leía grados, al contrario que la convención); sus nombres quedan reservados en `RETIRED_FUNCTIONS`, y el parser responde con una pista. **Un valor en error conserva la unidad declarada** en `ResolvedValue.unit` (también en ciclos); `Store.unit()` sigue lanzando el error.

## Relacionado
- Representación legible de expresiones (LaTeX): idea registrada, fuera del alcance de este ADR; ver [estudio](../studies/expression-rendering.md).
