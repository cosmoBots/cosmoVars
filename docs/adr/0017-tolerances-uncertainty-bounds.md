# ADR-0017: Tolerancias, incertidumbre y límites

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-PAR-009…013, REQ-DEP-011, REQ-IO-014

## Contexto
En ingeniería, un parámetro no es solo un nominal: tiene una **tolerancia** (variación admitida, para planos o simuladores), a veces una **incertidumbre** (conocimiento del valor, para presupuestos de error) y **límites** que no debe superar (a menudo procedentes de requisitos). Se valoró también añadir tipos `Fraction`, `Decimal` y `complex` (ver ADR-0002).

Los **presupuestos** (de error, de masa, ópticos…) tienen lógica propia: un presupuesto óptico suele sumar por RSS y uno de masa de forma lineal con márgenes. No se modelan como tablas de cosmovars, sino como objetos de herramientas construidas encima, que leen esta información.

## Decisión
### Campos del parámetro
`Parameter` incorpora campos opcionales, todos **expresiones** con la misma sintaxis que `expression` y unidad compatible con la del parámetro:

| Campo | Significado | Ejemplo |
|---|---|---|
| `tolerance` | Desviaciones admitidas respecto al nominal | `"0.2[mm]"` (simétrica) o `("+0.2[mm]", "-0.1[mm]")` |
| `uncertainty` | Incertidumbre típica (1σ) | `"0.05[mm]"` |
| `min`, `max` | Límites del valor resuelto | `"0[mm]"`, `"req.ancho_max"` |

- **Tolerancia con desviaciones con signo** (superior, inferior), como ISO 286. Así se representan ajustes con ambas desviaciones del mismo lado (eje g6: `("-0.007[mm]", "-0.020[mm]")`). Una expresión única es la forma abreviada simétrica: `"0.2[mm]"` ≡ `("+0.2[mm]", "-0.2[mm]")`. Se almacena siempre el par.
- **Incertidumbre solo típica** (σ). El factor de cobertura *k*, la distribución y las correlaciones son cosa de las herramientas de encima.
- **Referencia al propio parámetro**: las expresiones de los campos pueden usar el nominal del propio parámetro, lo que da tolerancias y límites relativos sin sintaxis nueva: `tolerance="0.01 * ancho"` dentro de `ancho`. No existe sintaxis para leer un campo desde una expresión: las expresiones solo ven nominales.
- Los campos se evalúan como el valor: errores como valores (ADR-0005) y conversión a la unidad declarada (REQ-PAR-008). Si un campo no se puede evaluar (unidad incompatible, referencia inexistente…), **el parámetro queda en error** indicando el campo: la definición está incompleta. Que un límite esté en error no se confunde con que se viole. El error de un campo no llega a los dependientes, que se evalúan con el nominal (ADR-0005).
- Solo para parámetros numéricos (`float`, `int`); en `str`/`bool` es un error de modelo.

### Sin propagación
Las expresiones calculan solo nominales. Tolerancias e incertidumbres **no se propagan**: cada parámetro relevante declara las suyas. cosmovars guarda y expone la información; la combinación (lineal, RSS, Monte Carlo…) corresponde a quien la usa.

### Avisos (no errores)
`ResolvedValue` incorpora `notices` (`Notice` con `code: NoticeCode` y `message`, ADR-0002): el valor sigue en estado `ok` y es utilizable. Se guardan como valores (igual que los errores) y los muestran `cosmovars check`, la UI y la API.

| Código | Cuándo |
|---|---|
| `out_of_bounds` | El nominal queda fuera de `[min, max]`. |
| `tolerance_out_of_bounds` | El rango nominal + desviaciones (peor caso) se sale de `[min, max]`. |
| `tolerance_tighter_than_inputs` | La tolerancia declarada es más estrecha que la inducida por sus entradas directas (ver abajo). |
| `uncertainty_lower_than_inputs` | Ídem para la incertidumbre. |
| `inverted_tolerance` | La desviación superior es menor que la inferior. |
| `inconsistent_bounds` | `min` es mayor que `max`. |
| `negative_uncertainty` | La incertidumbre es negativa. |

Los tres últimos son campos que se contradicen. Son avisos y no errores porque los campos son expresiones que pueden venir de otra tabla (`min="req.ancho_min"`), así que la contradicción puede aparecer por un cambio lejano, igual que un valor fuera de límites. Cuando se dan, las demás comprobaciones no usan el campo afectado: un valor no se compara con unos límites cruzados.

**Comprobación de lo inducido** (aproximada, un solo nivel):
- Para un parámetro con tolerancia/incertidumbre declarada, se estima la inducida por sus **entradas directas** con las tolerancias/incertidumbres que **ellas declaran** (sin encadenar), usando sensibilidades por derivada numérica.
- Tolerancia: peor caso lineal, Σ|∂f/∂xᵢ|·Δxᵢ. Incertidumbre: RSS sin correlaciones, √Σ(∂f/∂xᵢ·σᵢ)² (GUM).
- Es una ayuda, no un presupuesto: ignora correlaciones y no linealidades, y así se documenta.
- Si el parámetro no declara tolerancia pero sus entradas sí, no se avisa (puede ser intencionado).

Bloquear un commit por límites (`strict` con `"bounds"`) queda como evolución futura.

### Grafo
Cada campo es un nodo propio del grafo (`ancho`, `ancho#tolerance`, `ancho#max`…; internamente un `FieldRef`, ADR-0005), que depende de las referencias de su expresión y, si se usa, del nominal del propio parámetro. El nominal nunca depende de sus campos, así que la autorreferencia de un campo no es un ciclo (ADR-0005).

### Formatos
JSON, CSV, ODS/XLSX y la API incluyen `tol_upper`, `tol_lower`, `uncertainty`, `min`, `max` (definiciones como expresión; en modo valores, resueltos) y los avisos (columna `notices`).

## Alternativas consideradas
### A. Tolerancia/incertidumbre en la expresión (`tol(5[mm], 0.1[mm])`, `5[mm] +- 0.1[mm]`)
- Pros: los dependientes heredarían la tolerancia.
- Contras: impone un modelo de propagación único (y los presupuestos combinan distinto); `a > b` entre valores inciertos es ambiguo; `+-` es una trampa porque Python lo lee como `a + (-b)`.

### B. Propagación con `uncertainties` (vía pint)
- Pros: propagación lineal correcta con correlaciones.
- Contras: mismo problema de modelo único; ata la decisión de unidades (ADR-0004) a esta feature; coste por dependencia.

### C. Campos literales (no expresiones)
- Pros: más simple.
- Contras: los límites no pueden venir de otra tabla (p.ej. de requisitos) y las tolerancias relativas se desincronizan al cambiar el nominal.

### D. Tolerancias relativas con unidad `%` implícita (`tolerance="1[%]"`)
- Contras: regla implícita; ambigua en parámetros adimensionales. Se prefiere la referencia explícita al nominal.

### E. Límites como error
- Contras: un valor fuera de límites sigue siendo útil para analizar; bloquearía tablas en exploración.

## Consecuencias
- Las herramientas de presupuestos, planos o simulación leen tolerancias, incertidumbres y límites de cosmovars sin que cosmovars imponga cómo se combinan.
- En el spike de unidades (ADR-0004), la integración de pint con `uncertainties` deja de ser decisiva.
- Las expresiones de campos amplían el grafo, pero con el mismo mecanismo que los valores.

## Preguntas abiertas
- Ninguna.

## Historial de acuerdos
- 2026-11-02: campos de tolerancia, incertidumbre y límites en el parámetro, como expresiones; sin propagación; autorreferencia al nominal para valores relativos; incertidumbre solo típica; límites como aviso por defecto; aviso si lo declarado es más estrecho que lo inducido por las entradas.
- 2026-11-02: tolerancia como desviaciones con signo (superior, inferior), estilo ISO 286, con forma abreviada simétrica; descartadas las magnitudes positivas +/−. Un campo que no se puede evaluar deja el parámetro en error.
- 2026-11-03: los avisos se llaman `Notice`/`NoticeCode` y viven en `ResolvedValue.notices` (ADR-0002); el error de un campo no se propaga a los dependientes (ADR-0005).
- 2026-11-11: campos que se contradicen (tolerancia invertida, `min > max`, incertidumbre negativa) como avisos con código propio; se descartó dejar el parámetro en error.
