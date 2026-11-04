# ADR-0004: Motor de unidades

- **Estado**: Accepted (2026-11-04)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-UNI-001…008, REQ-NFR-001, REQ-NFR-005

## Contexto
Los parámetros numéricos tienen unidad y las operaciones convierten implícitamente "al estilo astropy units". El motor elegido condiciona la serialización de unidades, los mensajes de error, el rendimiento y las dependencias del núcleo. La elección no debe hacerse sin estudiarla.

## Decisión
Tomada tras el spike de M1 con pint, motor propio y astropy ([`studies/units.md`](../studies/units.md); acuerdos en su §9.1).

1. **Motor propio, solo stdlib, como único motor del núcleo.** pint se retira; astropy no entra en el núcleo. Se descarta el modelo híbrido: dos motores con semánticas distintas harían que un mismo store diera valores distintos según el backend.
2. **Puerto** `UnitSystem` (Protocol) en `cosmovars.units.base`, que el resto del núcleo usa en exclusiva (REQ-UNI-007), con una sola implementación detrás:
   - `parse_unit(text) -> Unit`, `format_unit(unit) -> str`
   - `quantity(value, unit) -> Quantity`, `to(q, unit) -> Quantity`
   - aritmética (`+ - * / **`, negación) y comparación de `Quantity`, declaradas en el Protocol `Quantity`; `is_compatible(a, b)`, `is_dimensionless(u)`
   - `constant(name)` y `fingerprint()` (huella para `Semantics.units`, ADR-0016).
   - Sin registro de unidades personalizadas en v1 (REQ-UNI-008 en *Futuro*).
3. **Salida E2**: la cantidad del motor nunca sale de cosmovars. `value()` devuelve tipos base, `unit()` el texto de la unidad y `quantity()` una `astropy.units.Quantity` con el extra `astropy`, mediante un único conversor de borde interno.
4. **Semántica**, detallada en el estudio §9.1:
   - sintaxis única en ASCII (`**`, micro como `u`; `μ` solo al visualizar);
   - campo `unit`: unidad declarada o, si no hay, la de la expresión con simplificación mínima;
   - literal sin unidad en un parámetro con unidad declarada: se completa al guardar (REQ-PAR-008);
   - temperaturas con `delta_degC`/`delta_degF`, como pint (REQ-UNI-006);
   - ángulos adimensionales con tres avisos (`Notice`): ángulo mezclado con un valor sin unidad, `Hz` frente a unidades basadas en vueltas y valor sin unidad convertido a una unidad angular.
5. **Constantes físicas de CODATA 2022**, la misma edición que astropy, para que `const.<nombre>` coincida en el borde.
6. **astropy como oráculo** de los tests (dependencia de `dev`).

El alcance de las **unidades por defecto** (estudio §9.3) queda fuera de este ADR: es funcionalidad nueva y tendrá su propio ADR.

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
- Ningún módulo fuera de `cosmovars.units` conoce la implementación.
- Al implementar M1:
  - mover `spikes/units/native.py` a `src/cosmovars/units/native.py` con mypy strict, sin `define()`, y borrar `spikes/` (el estudio conserva las mediciones);
  - quitar `pint_backend.py`, el extra `pint`, `cosmovars.units.pint_backend` de `optional-modules` y el parámetro `pint` de los tests; quitar el registro `BACKENDS` y dejar `get_unit_system()`;
  - pasar las constantes de CODATA 2018 a 2022;
  - implementar `delta_degC`/`delta_degF`, la simplificación mínima, los avisos de ángulos (con requisito propio y valores en `NoticeCode`) y la composición de factores con `Fraction` (estudio §10);
  - añadir astropy a `dev` y los tests de oráculo.
- Mantenimiento: unas 500 líneas propias con tablas. Añadir unidades o cambiar constantes cambia la huella (ADR-0016).
- Integración con pint, si algún usuario la pide: conversor de borde `to_pint()` como extra, en el backlog.

## Historial de acuerdos
- 2026-11-04: spike con pint, motor propio y astropy (reabierto a petición del autor); resultados en [`studies/units.md`](../studies/units.md). Acordado (estudio §9.1):
  - **salida E2**: el motor es interno y su cantidad no sale de cosmovars. Por defecto se devuelven tipos base con la unidad como texto en el campo del parámetro; `astropy.units.Quantity` solo con el extra `astropy`, a través de un único conversor de borde compartido por el modo librería y el cliente del servicio;
  - **diferencias de temperatura como en pint**: `delta_degC`/`delta_degF`; temperatura − temperatura = salto; sumar o multiplicar temperaturas es un error.
  - Pendiente: el motor interno (recomendado el propio), los ángulos, la sintaxis de micro, la redefinición de unidades y el alcance de las unidades por defecto (estudio §9.2–§9.3). El ADR sigue en *Proposed*.
- 2026-11-04 (segunda ronda): acordado (estudio §9.1, puntos 4–7):
  - **campo `unit`**: la unidad declarada si existe (conversión, o estado `error` si la dimensión no es compatible); si no, la que resulta de la expresión, con una simplificación mínima (`2[m] * 3[mm]` da `0.006 m**2`, sin nombres derivados);
  - **accesos separados** `value()`, `unit()` y `quantity()` en `ParameterSpace`, `TableView` y el cliente del servicio; el conversor de borde es interno;
  - **micro como `u`** al escribir; la representación para visualización muestra `μ`;
  - **astropy como oráculo** de los tests, en `dev`.
  - **sin unidades personalizadas en v1** (estudio §9.1, punto 8): vivían en el sistema de unidades del proceso, fuera del store y sin versionar. Una constante con unidad se escribe como parámetro. Si vuelven, serán contenido versionado del store. REQ-UNI-008 pasa a *Futuro* y `define()` sale del puerto. Con esto desaparece la cuestión de redefinir unidades.
- 2026-11-04 (tercera ronda): **ángulos adimensionales con avisos** (estudio §9.1, punto 9): avisos al mezclar un ángulo con un valor sin unidad, al convertir entre `Hz` y unidades basadas en vueltas (`rpm`, `rev`, `cycle`) y al convertir un valor sin unidad a una unidad angular declarada. Los literales (incluidos los argumentos de las funciones trigonométricas) los completan las unidades por defecto. Se descarta el ángulo como dimensión propia.
- 2026-11-04 (cuarta ronda): **un literal numérico sin unidad en un parámetro con unidad declarada se completa al guardar** (`"120"` con `unit="mm"` → `120[mm]`) en todos los caminos de escritura; otras expresiones sin unidad siguen siendo error (estudio §9.1, punto 10; REQ-PAR-008 ampliado).
- 2026-11-04 (quinta ronda): **motor propio como único motor**; pint fuera, sin modelo híbrido; constantes de CODATA 2022. Se acepta el ADR. El alcance de las unidades por defecto (estudio §9.3) pasa a un ADR propio.

## Preguntas abiertas
- ~~¿Modelo híbrido (motor propio por defecto, pint como backend opcional)?~~ Descartado (Decisión, punto 1).
- ~~Tratamiento de ángulos (¿radianes adimensionales?)~~: resuelto el 2026-11-04 (historial, tercera ronda).
- ¿Se necesitan unidades no SI o de dominio (px, bits, dB)? Se añaden a la tabla del motor cuando aparezca el caso; `rpm` ya está.
