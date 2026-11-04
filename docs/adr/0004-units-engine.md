# ADR-0004: Motor de unidades

- **Estado**: Proposed — **abierto, se decide tras un spike al inicio de M1**
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-UNI-001…008, REQ-NFR-001, REQ-NFR-005

## Contexto
Los parámetros numéricos tienen unidad y las operaciones convierten implícitamente "al estilo astropy units". El motor elegido condiciona la serialización de unidades, los mensajes de error, el rendimiento y las dependencias del núcleo. La elección no debe hacerse sin estudiarla.

## Propuesta (provisional)
1. Definir un **puerto** `UnitSystem` (Protocol) en `cosmovars.units.base` que el resto del núcleo usa en exclusiva:
   - `parse_unit(text) -> Unit`, `format_unit(unit) -> str`
   - `quantity(value, unit) -> Quantity`, `to(q, unit) -> Quantity`
   - aritmética (`+ - * / **`, negación) y comparación de `Quantity`, declaradas en el Protocol `Quantity`; `is_compatible(a, b)`, `is_dimensionless(u)`
   - registro de unidades personalizadas.
2. Escribir los tests de unidades contra el puerto, **parametrizados por backend**, para que sirvan de banco de pruebas del spike.
3. **Spike** (M1): implementar el puerto con pint y con un motor propio mínimo, medir según los criterios y documentar en `docs/studies/units.md`. Cerrar este ADR con la decisión.

### Criterios de evaluación
| Criterio | Peso |
|---|---|
| Dependencias (propias y transitivas), tamaño instalado | Alto |
| Compatibilidad pyodide (condicionante: ADR-0001 delega aquí la decisión sobre pyodide) | Alto |
| Corrección: SI, prefijos, derivadas, ángulos, offsets (°C) | Alto |
| Serialización texto ↔ unidad estable y legible | Alto |
| Rendimiento: eval de 200 params con unidades | Medio |
| Mensajes de error comprensibles | Medio |
| Extensibilidad (unidades propias, sistemas) | Medio |
| Constantes físicas incluidas (g₀, c, h…), ya que no se definen en tablas (ADR-0002) | Medio |
| Coste de mantenimiento | Alto |
| Soporte de incertidumbre (p.ej. pint + `uncertainties`) — no decisivo: cosmovars no propaga tolerancias ni incertidumbres (ADR-0017) | Bajo |
| Unidades de los campos `tolerance`/`uncertainty`/`min`/`max`: mismas conversiones que el nominal | Alto |

## Alternativas consideradas
### A. pint
- Pros: puro Python, maduro, muy usado; registro extensible por fichero de definiciones; maneja offsets y contextos; sin numpy obligatorio; funciona en pyodide.
- Contras: dependencia (con algunas transitivas ligeras: `flexcache`, `flexparser`, `platformdirs`, `typing_extensions` — a verificar en el spike); tiempo de import y creación del registro apreciable; quantities de distintos registros no interoperan.

### B. Motor propio stdlib
- Pros: cero dependencias; control total sobre semántica y formato; muy ligero.
- Contras: código a mantener (estimado 500–1000 líneas + tablas); riesgo de errores sutiles (offsets, ángulos); reinventar.

### C. astropy.units
- Pros: muy completo y preciso; familiar para el autor.
- Contras: requiere numpy y astropy (pesado); su valor diferencial (FITS) no es requisito. **Descartado para el núcleo**; podría ofrecerse conversión `to_astropy()` como extra.
- **Reabierto el 2026-11-04** a petición del autor: uniformidad con otros proyectos y tipo de valor expuesto al usuario en modo librería. Evaluación en [`studies/units.md`](../studies/units.md) §7–§8.

### D. Otras (`unyt`, `quantities`, `forallpeople`)
- Pros/contras a revisar en el spike; `unyt` y `quantities` dependen de numpy.

## Consecuencias
- Hasta cerrar el ADR, ningún módulo fuera de `cosmovars.units` conoce la implementación.
- Si se elige pint, entra en la allowlist del núcleo (ADR-0001) o se plantea como backend opcional con el motor propio como base.

## Historial de acuerdos
- 2026-11-04: spike con pint, motor propio y astropy (reabierto a petición del autor); resultados en [`studies/units.md`](../studies/units.md). Acordado (estudio §9.1):
  - **salida E2**: el motor es interno y su cantidad no sale de cosmovars. Por defecto se devuelven tipos base con la unidad como texto en el campo del parámetro; `astropy.units.Quantity` solo con el extra `astropy`, a través de un único conversor de borde compartido por el modo librería y el cliente del servicio;
  - **diferencias de temperatura como en pint**: `delta_degC`/`delta_degF`; temperatura − temperatura = salto; sumar o multiplicar temperaturas es un error.
  - Pendiente: el motor interno (recomendado el propio), los ángulos, la sintaxis de micro, la redefinición de unidades y el alcance de las unidades por defecto (estudio §9.2–§9.3). El ADR sigue en *Proposed*.

## Preguntas abiertas
- ¿Modelo híbrido (motor propio por defecto, pint como backend opcional para quien ya lo use)?
- Tratamiento de ángulos (¿radianes adimensionales?).
- ¿Se necesitan unidades no SI o de dominio (px, bits, rpm, dB)?
