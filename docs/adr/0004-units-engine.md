# ADR-0004: Motor de unidades

- **Estado**: Accepted (2026-11-04)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-UNI-001…009, REQ-NFR-001, REQ-NFR-005

## Contexto
Los parámetros numéricos tienen unidad y las operaciones convierten implícitamente "al estilo astropy units". El motor elegido condiciona la serialización de unidades, los mensajes de error, el rendimiento y las dependencias del núcleo. La elección no debe hacerse sin estudiarla.

## Decisión
Tomada tras el spike de M1 con pint, motor propio y astropy ([`studies/units.md`](../studies/units.md); acuerdos en su §9.1).

1. **Motor propio, solo stdlib, como único motor del núcleo.** pint se retira; astropy no entra en el núcleo. Se descarta el modelo híbrido: dos motores con semánticas distintas harían que un mismo store diera valores distintos según el backend.
2. **Puerto** `UnitSystem` (Protocol) en `cosmovars.units.base`, que el resto del núcleo usa en exclusiva (REQ-UNI-007), con una sola implementación detrás:
   - `parse_unit(text) -> Unit`, `format_unit(unit) -> str`
   - `quantity(value, unit) -> Quantity`, `to(q, unit) -> Quantity`
   - aritmética (`+ - * / **`, negación) y comparación de `Quantity`, declaradas en el Protocol `Quantity`; `is_compatible(a, b)`, `is_dimensionless(u)`
   - `constant(name)` y `fingerprint()` (huella; desde el 2026-11-26 solo identifica en `Semantics.units` un sistema propio: el nativo se identifica por su edición, ADR-0016).
   - Sin registro de unidades personalizadas en v1 (REQ-UNI-008 en *Futuro*).
3. **Salida E2**: la cantidad del motor nunca sale de cosmovars. `value()` devuelve tipos base, `unit()` el texto de la unidad y `quantity()` una `astropy.units.Quantity` con el extra `astropy`, mediante un único conversor de borde interno.
4. **Semántica**, detallada en el estudio §9.1:
   - sintaxis única en ASCII (`**`, micro como `u`; `μ` solo al visualizar);
   - campo `unit`: unidad declarada o, si no hay, la de la expresión con simplificación mínima;
   - literal sin unidad en un parámetro con unidad declarada: se completa al guardar (REQ-PAR-008);
   - temperaturas con `delta_degC`/`delta_degF`, como pint (REQ-UNI-006);
   - ~~ángulos adimensionales con tres avisos~~ (tercera ronda, sustituida): **ángulos con la regla H** (sexta ronda). El motor lleva el exponente del ángulo como una dimensión más y lo ignora al comparar dimensiones, como el SI, salvo cuando el resto de la dimensión es solo una potencia del tiempo (frecuencia, aceleración angular, adimensional): ahí mezclar un valor con ángulo y otro sin él es `UnitError`, y `* 1[rev]` o `* 1[rad]` dice si el valor son ciclos o radianes.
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
  - quitar el registro `BACKENDS` y dejar `get_unit_system()` (pint ya se retiró el 2026-11-05: backend, extra, `optional-modules` y tests);
  - pasar las constantes de CODATA 2018 a 2022;
  - implementar `delta_degC`/`delta_degF`, la simplificación mínima, la regla H de ángulos (REQ-UNI-009; sustituye a los avisos de la tercera ronda) y la composición de factores con `Fraction` (estudio §10);
  - añadir astropy a `dev` y los tests de oráculo.
- Mantenimiento: unas 500 líneas propias con tablas. Añadir unidades o cambiar constantes cambia la huella; desde el 2026-11-26, añadir unidades es una edición nueva del catálogo y cambiar el valor de una constante, una edición nueva de constantes (ADR-0016).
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
- 2026-11-08 (sexta ronda): **ángulos con la regla H; sustituye a los tres avisos de la tercera ronda** (estudio §9.1, punto 9, actualizado).
  - *Problema*: con el ángulo adimensional, una cantidad en `1/s` puede ser ciclos/s (contar: `Hz`, `1/min`, `1/T`) o rad/s (fórmulas: `v/r`, `sqrt(k/m)`, `2*pi*f`), y el motor no puede saberlo. Al implementar los avisos se vio que `1000[rpm]` → `Hz` da 104,7, que `1[rpm] + 1[Hz]` y `1000[rpm] == 1000[1/min]` (`False`) no avisaban, y que un deslizamiento `(n_sinc - n)/n_sinc` con `n_sinc` en `1/min` y `n` en rpm daba −5,07 en vez de 0,033, sin aviso.
  - *Regla*: el motor lleva el exponente del ángulo como dimensión. Si dos unidades solo difieren en él, son compatibles (el ángulo se borra, como en el SI: `omega*r` → `m/s`, `T*omega` → `W`, `omega**2*r` → `m/s**2`, par·ángulo → `J`), **salvo** cuando el resto de la dimensión es solo una potencia del tiempo, incluido el adimensional. Ahí convertir, sumar, restar o comparar es `UnitError`, con un mensaje que sugiere `* 1[rev]` (ciclos), `* 1[rad]` (radianes) o `/ 1[rev]` (frecuencia pura). Un valor sin unidad en un parámetro con unidad angular declarada también es error (los literales sueltos se completan al guardar, cuarta ronda).
  - *Consecuencias*: `rpm` sigue siendo revoluciones por minuto. `1000[rpm]` → `rad/s`, `deg/s` y `Hz` → `1/min` convierten; `1000[rpm]` → `Hz`, `Hz` → `rpm`, `rad/s` → `Hz`, `90[deg] + k` y `1[rpm] == 1[1/min]` son errores. Se escribe `f * 1[rev]` (ω = 2πf), `f / polos * 1[rev]` (velocidad síncrona en rpm), `v / r * 1[rad]`, `s / r * 1[rad]`, `n / 1[rev]` (frecuencia en Hz). El límite de la tercera ronda desaparece: `50[Hz]` → `rad/s` sin el 2π ya no pasa en silencio. Sin unidad declarada, `omega*r` queda en `rad*m/s`, igual que en astropy. En los casos de solo tiempo el motor coincide con astropy sin `dimensionless_angles()`.
  - *Alternativas descartadas*: mantener los avisos (no cubrían sumas ni comparaciones); error solo en `Hz` ↔ unidades de vueltas (para cerrar el caso `1/min` había que ampliarlo hasta parecerse a B); `rpm` → `Hz` = 16,67 como caso especial (incoherente con `Hz` → `rad/s`); el ángulo como dimensión completa (opción B, astropy), que también exige `/1[rad]` en `omega*r`, `T*omega` y `omega**2*r`; la variante de H que solo comprueba frecuencias y deja avisos en el caso adimensional (dos mecanismos en vez de una regla).
  - *Implementación*: `angle` como octava dimensión base del motor nativo; `is_angle` por exponente; `is_revolution`, `is_frequency` y las etiquetas de unidad salen del puerto y del motor; los tres valores de `NoticeCode` de ángulos desaparecen. Cambia la huella del motor (ADR-0016).
- 2026-11-22: **unidades resultantes legibles** (M2, paso 3; REQ-UNI-011). Amplía la simplificación mínima del campo `unit` cuando el parámetro no declara unidad; solo se aplica a productos y cocientes, y el valor se reescala para que la cantidad no cambie:
  - Un término cuya dimensión es potencia entera de la de otro se funde en la potencia menor (`L` en `m`, como `m**3`): `1000[kg/m**3] * 2[L]` da `2 kg` en cualquier orden, y `6[L] / 2[m**2]` da `0.003 m`. Con la misma dimensión, en el primero que aparece, como antes.
  - Si las dimensiones se cancelan del todo (ángulo incluido), no queda unidad: `50[Hz] * 2[s]` da `100`, `10[N*m] / 2[J]` da `5`. Las unidades adimensionales con nombre (`percent`) se quedan.
  - Una unidad compuesta no prefijable (hoy solo `rpm = rev/min`) se expande solo si eso deja menos términos: `1000[rpm] * 2[min]` da `2000 rev`, `1000[rpm] * 3[s]` da `50 rev` y `1000[rpm] / 50[Hz]` da `0.333 rev`; `rpm*N*m` se queda. Las derivadas SI son prefijables y nunca se expanden: `kW*h`, `N*mm` y `V*A` se quedan (sigue sin haber nombres derivados nuevos).
  - Se mantiene `rad*m/s` para `omega*r` (sexta ronda). Las unidades escritas en un literal o declaradas no se simplifican: el autor preguntó por la precisión de un nivel de burbuja en `mm/m`; `0.02[mm/m]` y `unit="mm/m"` se conservan, y por ser convertible `nivel * 1500[mm]` da `mm`, así que no hace falta una unidad fija.
  - *Implementación*: `NativeUnitSystem._simplify` y `_fold` en `units/native.py`; `_UnitDef.expansion` guarda los términos de las compuestas no prefijables.
- 2026-11-26 (revisión de semántica, antes de 0.1): **las desviaciones de un punto son diferencias**: la tolerancia y la incertidumbre de un parámetro en °C se evalúan en `delta_degC` (`difference_unit()` en `units/base.py`: la unidad de `q - q`, sin ampliar el puerto), `2[K]` es 2 °C de desviación (antes, −271,15 °C), un número sin unidad se completa como `2[delta_degC]` y `2[degC]` da error; `min` y `max` siguen siendo puntos. **Diferencia + punto conmutativa**: `5[K] + 20[degC]` = 25 °C, como `20[degC] + 5[K]` (el resultado va en la unidad del punto); diferencia − punto sigue dando error. Las comparaciones de `NativeQuantity` siguen la regla única de ADR-0003.
- 2026-11-26 (revisión de semántica, ajustes de 0.1): **`percent` y `ppm` pasan a su factor** al simplificar un producto o cociente (`NativeUnitSystem._reduce_ratios`): `10[m]*50[percent]` = `5 m`, `23[ppm/K]*100[K]*1[m]` = `0.0023 m`; solo se conservan si el resultado es una de ellas con exponente 1 (`5[percent/K]*10[K]` = `50 percent`), y `50[percent]*50[percent]` = 0,25 sin unidad. Las unidades escritas no se tocan y los ángulos, que tienen dimensión, tampoco. **La unidad de un resultado sin unidad declarada sigue la del primer operando** (`2[m]*3[mm]` → `m**2`), regla fija; la documentación recomienda declarar la unidad.
- 2026-11-26 (revisión de semántica, catálogo de 0.1): **edición 2 del catálogo de unidades**, compatible con la 1 (solo añade nombres; `UNITS_COMPATIBLE = {1, 2}`). **Grupos de prefijos**: `_UnitDef.prefixes` sustituye a `prefixable`; `+` da los SI y `+i` los de información (SI desde kilo, para que `dB` nunca sea un decibyte, y los binarios `Ki`…`Yi`, solo para información). **Dimensión base `information`** (`bit`, `B = 8 bit`), antes del ángulo, que sigue el último por la regla H. Unidades nuevas: `yd`, `mi`, `nmi`, `mil`, `angstrom`, `ha`, `week`, `yr` (juliano), `lb` (0,45359237 kg), `oz`, `kn`, `mph`, `atm`, `Torr` (101325/760 Pa), `mmHg` (133,322387415 Pa, convencional), `ksi`, `kgf`, `Wh`, `cal` (termoquímica) y `Ah` (prefijables), `BTU` (IT), `hp` (mecánico, 550 ft·lbf/s), `lm` y `lx` (prefijables; `lm = cd*sr` lleva ángulo², coherente con la regla H), `dpt`, `gauss`, `Oe`, `AU`, `ly` (c × año juliano), `pc` (648000/π AU) y `Jy` (prefijables) y `mas`. `mi` y `yr` no son prefijables. Fuera: `PS` (se lee como petasiemens), el galón, poise, stokes, `Gy`, `Sv`, `Bq`, `kat` y `permille`. **Constantes IAU 2015** (nominales): `GM_earth`, `GM_sun`, `R_earth` (ecuatorial), `R_sun`, `L_sun`; `M_earth` y `M_sun` derivadas de GM/G. Solo añaden nombres: la edición de constantes sigue siendo `cosmovars-1`. **Conversor a astropy**: usa la unidad de astropy (también `u.imperial`) solo si es la misma que la nuestra; si no la conoce o difiere (`BTU`, `kgf`, `mmHg`), construye el factor SI por las unidades base de sus dimensiones, así que cruza todo el catálogo. El README lista unidades y constantes; un test lo compara con el catálogo.
- 2026-11-26 (revisión de semántica, L1–L12): **unidades logarítmicas, modelo T** ([estudio](../studies/logarithmic-units.md), REQ-UNI-012). **Edición 3** del catálogo, compatible (`UNITS_COMPATIBLE = {1, 2, 3}`). Dimensiones base nuevas `level` (`dB`, `Np` = 20/ln 10 dB) y `decimal_ratio` (`dex`, `mag` = −0,4 dex), antes del ángulo. Niveles absolutos con la línea `~` del catálogo (`dBm ~ 10 dB 1 mW`): `Level(k, reference, dims)` en `_UnitDef`/`NativeUnit`, son puntos (`is_point`) y `DELTA_UNIT` da su unidad relativa. `dBV` y `dBuV` son de campo (k = 20); `ABmag` y `STmag` con referencias de 3631 Jy y su equivalente por longitud de onda. Aritmética: nivel ± relativo, nivel − nivel (en la escala del primero, convirtiendo el segundo), nivel + nivel error con pista; productos, potencias y funciones de un punto, error. `to()`: nivel↔nivel con la misma dimensión de referencia, nivel↔lineal, error para x ≤ 0. Un nivel va solo en una unidad. Comparaciones: con un operando cantidad se usan los operadores del sistema de unidades, que rechazan nivel frente a lineal y `mag` frente a `dex` (factor de signo opuesto). `abs` y `hypot` de un punto son error (también °C). Las unidades por defecto rechazan puntos. **Conversor a astropy**: `dB`, `dex`, `mag`, `dBm`, `dBW`, `ABmag`, `STmag` como unidades de función; `dBV`, `dBuV` y `Np` cruzan como su lineal o como `dB` (`_CROSSES_AS`), porque astropy usa 10·log10 para todo `dB(X)`.

## Preguntas abiertas
- ~~¿Modelo híbrido (motor propio por defecto, pint como backend opcional)?~~ Descartado (Decisión, punto 1).
- ~~Tratamiento de ángulos (¿radianes adimensionales?)~~: resuelto el 2026-11-04 (historial, tercera ronda) y revisado el 2026-11-08 (sexta ronda, regla H).
- ¿Se necesitan unidades no SI o de dominio (px, bits, dB)? Se añaden a la tabla del motor cuando aparezca el caso; `rpm` ya está, y la información (`bit`, `B`) desde la edición 2 (2026-11-26); y las logarítmicas desde la edición 3 (modelo T del [estudio](../studies/logarithmic-units.md)).
