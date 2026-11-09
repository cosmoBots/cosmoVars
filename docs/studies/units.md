# Estudio: motor de unidades (spike de M1, ADR-0004)

> Estado: **cerrado** (2026-11-04): [ADR-0004](../adr/0004-units-engine.md) aceptado con el motor propio. El autor pidió evaluar también astropy (§7) y decidir antes qué tipo de valor recibe el usuario (§8). Los acuerdos están en §9.1; las unidades por defecto (§9.3) pasan a un ADR propio. La revisión del spike está en §10, y las pruebas en Linux y pyodide, en §11.
> Código del spike: [`spikes/units/`](../../spikes/units/) (fuera del paquete, desechable). Banco: `uv run python -m spikes.units.bench`.

## 1. Qué se ha hecho
- **pint** (`spikes/units/pint_backend.py`, 163 líneas): adaptador fino del puerto `UnitSystem` sobre `pint.UnitRegistry`. Envuelve las cantidades para que todo error de pint salga como `UnitError`, y formatea las unidades con el formato compacto de pint (`~C`, que da `m/s**2`).
- **Motor propio** (`spikes/units/native.py`, 482 líneas con tablas, solo stdlib). Cada unidad es un producto ordenado de términos con exponente racional, que conserva los nombres tal como se escribieron (`m*mm`, `kg/m**3`). Las conversiones usan el factor SI y el vector de dimensiones. Tiene 42 unidades (25 con prefijo SI), 12 constantes CODATA 2018, unidades con offset (`degC`, `degF`) y `define()`. La gramática solo acepta una forma de escribir cada cosa: nombres, `*`, `/`, `**`, paréntesis y `1`.
- El motor propio admite una opción `angles_as_dimension`, para comparar las dos maneras de tratar los ángulos (§3.1).
- Los tests del puerto (`tests/unit/test_units.py`) se lanzan contra los dos motores con `uv run pytest -p spikes.units.plugin --runxfail tests/unit/test_units.py`. Ambos pasan los **87 tests del puerto** (79 en la primera ronda; 8 más de conversión con `degF` y `degC` tras la revisión de §10). Los 3 tests que necesitan `Store` esperan a M1.

El spike no está dentro de `src/`. Con `current-milestone = "M0"`, la puerta de hitos convertiría los tests de M1 que pasan en fallos XPASS estrictos.

## 2. Resultados según los criterios del ADR-0004

| Criterio (peso) | pint | Motor propio |
|---|---|---|
| Dependencias y tamaño (alto) | pint 0.26.2 más `flexcache`, `flexparser`, `platformdirs` y `typing_extensions`: unos 1,8 MiB instalados | Ninguna. Un módulo de unos 480 líneas |
| pyodide (alto) | Se instala con `micropip` y pasa los tests del puerto en pyodide (§11) | Solo stdlib. Pasa los tests del puerto en pyodide con la misma huella que en CPython (§11) |
| Corrección: SI, prefijos, derivadas, ángulos, offsets (alto) | Muy completa: 1060 unidades | Cubre lo que piden REQ-UNI-001…008 y los tests. Lo que falte se añade a la tabla |
| Serialización estable y legible (alto) | Round-trip correcto en los tests, pero con salida **no ASCII** (`°C`, `μm`, `Δ°C`). Acepta varias formas de escribir lo mismo (§3.3) | `num*num/den/den**2`, en ASCII, con los nombres del usuario. Una sola forma de escribir cada cosa |
| Rendimiento (medio) | Cadena de 200 parámetros: **20,7 ms** (104 µs/param); `to()` 80 µs | **1,1 ms** (5,6 µs/param); `to()` 11 µs |
| Arranque (no estaba en los criterios) | import +950 ms y registro +400 ms, sobre los 620 ms de `import cosmovars` | Unos 4 ms al crear el sistema |
| Mensajes de error (medio) | Correctos, con nombres largos (`'meter' ([length])`) y enlaces a su documentación | Con los símbolos del usuario: `cannot convert from m ([length]) to s ([time])` |
| Extensibilidad (medio) | Ficheros de definiciones, contextos y sistemas. **Redefinir una unidad solo deja un aviso en el log** | `define("furlong = 201.168 m")`. Redefinir una unidad es un `UnitError` |
| Constantes físicas (medio) | Todas las de CODATA | Las 12 habituales (`g0`, `c`, `h`, `k_B`, `N_A`, `R`…). Se amplía bajo demanda |
| Mantenimiento (alto) | Bajo en código, pero **cada actualización de pint puede cambiar la semántica** (ADR-0016): el registro tiene unas 1000 definiciones que no controlamos | Unas 500 líneas propias. Las definiciones están en el repositorio, versionadas y con huella estable |
| Incertidumbre (bajo) | `uncertainties`, pero no se usa (ADR-0017) | No aplica |
| Unidades de tolerancia, `min` y `max` (alto) | Las mismas conversiones que el nominal | Igual |

**Rendimiento en contexto.** El presupuesto de REQ-NFR-006 es de 50 ms por evaluación completa de 200 parámetros, incluyendo parseo, grafo y evaluación. Solo las operaciones de unidades de pint ya consumen el 40 % de ese presupuesto. Con el motor propio, consumen el 2 %.

## 3. Diferencias de semántica que hay que decidir

### 3.1 Ángulos
Ambos motores tratan los ángulos como **adimensionales**, que es el convenio del SI y de pint. La consecuencia es que mezclar un ángulo con un número no da error, y cada motor le da un sentido distinto:

| Expresión | pint | Propio (adimensional) | Propio (`angles_as_dimension`) |
|---|---|---|---|
| `90[deg] + 1` | `2.5708` (en rad) | `147.3 deg` (el 1 cuenta como 1 rad) | `UnitError` |
| `1000[rpm]` → `Hz` | `104.7 Hz` (cuenta rad/s) | `104.7 Hz` | `UnitError` (hay que usar `rad/s`) |
| `N*m*rad` frente a `J` | compatibles | compatibles | incompatibles |

- **A. Adimensionales** (SI y pint). Las fórmulas físicas funcionan tal cual (ω = 2πf, trabajo = par·ángulo). La contrapartida es que `ángulo + número` se acepta en silencio.
- **B. Dimensión propia**. Detecta `ángulo + número`, que es un error típico en tablas de CAD. La contrapartida es que `rpm`↔`Hz` y par·ángulo↔energía necesitan conversiones explícitas. Se sale del SI.
- **C. A con aviso**: adimensionales, pero sumar o restar un ángulo con un número sin unidad genera un `Notice` (no un error). Solo es viable con el motor propio.

**Recomendación: C.** Mantiene la física del SI y avisa del error típico sin bloquearlo. Las funciones trigonométricas aceptan ángulos y adimensionales, como pide REQ-UNI-005.

### 3.2 Diferencias de temperatura
`20[degC] - 10[degC]` da `10 Δ°C` en pint y `UnitError` en el motor propio. Los dos dan error con `20[degC] + 10[degC]` y con `20[degC] * 2`. pint acepta además `degC/min`, que convierte a `Δ°C/min`; el motor propio exige usar `K/min`.
- **Recomendación:** mantener el comportamiento estricto (REQ-UNI-006: "solo conversión absoluta o error explícito"). El mensaje sugiere usar `K`. Si hace falta, se pueden añadir más adelante unidades de diferencia explícitas (`delta_degC`), que sería un cambio de formato.

### 3.3 Sintaxis de unidades
pint acepta `m^2` además de `m**2`, `µm` además de `μm` y `um`, nombres largos (`meter`) y plurales. Al formatear produce `°C`, `μm` y `Δ°C`. Esto choca con la norma de **una única forma de escribir cada cosa**. Para cumplirla con pint habría que validar el texto antes de pasárselo y reescribir el formato, y eso es ya medio motor propio.
- Propuesta para el motor propio: solo `**`; micro se escribe **`u`** (ASCII, se teclea en cualquier sitio); sin nombres largos; la unidad adimensional se escribe vacía (`5` o `5[1]`). La alternativa es aceptar `µ` en lugar de `u`, que se lee mejor pero se teclea peor. Hay que elegir una de las dos.

### 3.4 Redefinir unidades
pint redefine en silencio: `furlong = 2 m` sustituye a la definición anterior y solo deja un aviso en el log. Eso cambia valores sin que la huella de semántica lo explique bien. El motor propio da `UnitError`.
- **Recomendación:** dar error, como el motor propio.

## 4. Recomendación inicial (pint frente a motor propio)

> Escrita antes de evaluar astropy y la exposición de valores. §8 la revisa.

**Alternativa B (motor propio) como único motor del núcleo**, y **retirar el backend pint** del puerto. Motivos, por orden de peso:
1. **Semántica bajo nuestro control** (ADR-0016). Las definiciones viven en el repositorio y la huella cambia solo cuando nosotros las cambiamos. Con pint, cada versión puede alterar valores calculados.
2. **Cero dependencias**, lo que encaja con REQ-NFR-001 y pyodide. Además arranca en unos 4 ms, frente a más de 1,3 s.
3. **Unas 20 veces más rápido** en el caso del presupuesto de rendimiento.
4. **Una única sintaxis**, en ASCII y estable, que pint no ofrece sin un filtro previo.
5. El coste es razonable: unas 500 líneas con tablas, y los tests del puerto ya pasan.

**Sobre el modelo híbrido (pregunta abierta del ADR).** No se recomienda. Dos motores con semánticas distintas (§3.1–3.4) harían que un mismo store diera valores distintos según el backend, y eso choca con la huella de semántica. Si algún usuario ya trabaja con pint, la integración que tiene sentido es un conversor en el borde (`to_pint()`/`from_pint()` como extra), como se planteó para astropy. Puede ir al backlog.

**Consecuencias si se acepta:**
- Hay que mover `spikes/units/native.py` a `src/cosmovars/units/native.py` al implementar M1, con mypy strict, y borrar `spikes/`.
- Hay que quitar `pint_backend.py`, el extra `pint` de `pyproject.toml`, `cosmovars.units.pint_backend` de `optional-modules`, y el parámetro `pint` del fixture `units` y de `test_unit_system_is_a_port`. Queda pendiente decidir si se mantiene `BACKENDS` o se simplifica a una sola implementación detrás del puerto (REQ-UNI-007 sigue exigiendo el puerto).
- La sintaxis provisional de los tests (`m/s**2`, `degC`, `kg/m**3`, `const.g0`) funciona sin cambios.
- `Semantics.units` guarda la huella del motor propio (`native:<sha256[:16]>`).

## 5. Hallazgo colateral
`import cosmovars` tarda unos **620 ms** en Windows. De ellos, unos 470 ms son de `importlib.metadata`, que usa `cosmovars._version`. Se puede resolver leyendo la versión de forma perezosa o generándola en el build. No es parte del spike; queda como pendiente.

## 6. Limitaciones del spike
- En la primera ronda no se ejecutó nada en pyodide; las conclusiones salían de que los dos motores son Python puro. Se verificó después (§11).
- El rendimiento se ha medido con operaciones de unidades aisladas, sin evaluador ni grafo, en Windows y con CPython 3.12.
- En el motor propio se añadieron atajos de rendimiento al multiplicar por un número y al sumar cantidades con la misma unidad. Sin ellos, la cadena tardaba 14 ms. pint tiene optimizaciones internas equivalentes.

## 7. astropy (añadido el 2026-11-04)

El ADR-0004 descartó astropy para el núcleo por su peso. El autor lo reabre por dos motivos: astropy es una dependencia habitual en otros proyectos suyos, y usarlo aquí también daría uniformidad. Además, en modo librería el usuario va a calcular con los valores que devuelve cosmovars (§8).

**Adaptador** (`spikes/units/astropy_backend.py`). Pasa los 43 tests del puerto (39 en la primera ronda). Se lanza con `SPIKE_THIRD_BACKEND=astropy uv run --with astropy pytest -p spikes.units.plugin --runxfail tests/unit/test_units.py -k "pint and not store"`; astropy no se añade a `pyproject.toml`. Para pasarlos, el adaptador tiene que corregir tres cosas de astropy:
- **Offsets**: astropy acepta `20[degC] + 10[degC]` (da `30 deg_C`) y `20[degC] * 2` (da `40 deg_C`) sin avisar, lo que incumple REQ-UNI-006. El adaptador bloquea toda aritmética con `deg_C` y `deg_F`. Convertir a `K` o comparar con `K` solo funciona pasando la equivalencia `u.temperature()`.
- **Nombres**: astropy no tiene `degC` (usa `deg_C`), `rpm` ni `ppm`. El adaptador los traduce o los define.
- **Formato**: astropy escribe `m / s2` y `m2 kg`. El adaptador genera `m/s**2` a partir de las bases, pero en el orden de astropy: `kg*m**2` sale como `m**2*kg`. El resultado es estable, pero no respeta el orden en que escribió el usuario.

**Resultados**

| Criterio | astropy 8.0.2 |
|---|---|
| Dependencias y tamaño | numpy 2.5 (41 MiB), astropy (23 MiB), `astropy-iers-data` (8,7 MiB), `pyerfa`, PyYAML y packaging: **unos 75 MiB** |
| Arranque | `import astropy.units` tarda **3,2 s** (numpy solo, 1 s). pint tardaba 1,3 s y el motor propio 4 ms |
| Rendimiento, cadena de 200 parámetros | **12 ms** con astropy directo (50 µs por operación escalar: cada cantidad es un `ndarray`). Con el adaptador del spike, 129 ms, porque activa las equivalencias en cada operación; un adaptador cuidadoso se quedaría cerca de 12 ms |
| pyodide | astropy y numpy vienen en la distribución de pyodide, pero la descarga en el navegador es de decenas de MiB. Verificado en §11: unos 11 MiB de wheels y pasa los tests del puerto |
| Ángulos | **Dimensión propia** por defecto: `90[deg] + 1` da error, y `rpm`→`Hz` o `rad/s`→`Hz` no convierten. Con `u.dimensionless_angles()` se comporta como pint |
| Sintaxis | Acepta `m^2` y `m**2`, así que hay más de una forma de escribir lo mismo |
| Redefinir una unidad | Error (bien) |
| Constantes | CODATA 2022 completo, con incertidumbre y referencia |
| Semántica y versiones | Igual que con pint: el registro y las constantes cambian con las versiones de astropy. Por ejemplo, el cambio de CODATA 2018 a 2022 modifica valores |

### 7.1 `astropy.uncertainty`
No es propagación lineal como la de `uncertainties`. Es **Monte Carlo**: una `QuantityDistribution` guarda N muestras y cada operación se aplica muestra a muestra. Lo probado:
- Área de 120 ± 0,05 mm × 80 ± 0,05 mm con 10 000 muestras: σ = 7,18 mm². El valor analítico es 7,21 mm².
- Las correlaciones salen bien si se reutilizan las mismas muestras: `L + L` da σ = 0,100, no 0,071.
- Coste: 80 KB por parámetro con 10 000 muestras, y unos 120 µs por operación.
- También hay distribuciones uniformes, que servirían para modelar una tolerancia como un intervalo.

Encaje con el ADR-0017: cosmovars **no propaga** incertidumbres. Lo que sí puede hacer es **entregar** al código del usuario un parámetro como distribución, una normal(nominal, σ) a partir de `uncertainty` o una uniforme a partir de `tolerance`. Después, el usuario propaga en su cálculo. Esto es la "herramienta por encima" que preveía el ADR-0017, no un cambio en el núcleo.

## 8. Qué recibe el usuario: la cuestión de fondo

En modo librería (scripts, Jupyter), el usuario carga parámetros y **calcula con ellos en su código**. Las unidades no son solo un detalle interno: forman parte de la API pública. El ADR-0002 dice que `store.value(ref)` devuelve "el valor/cantidad", pero no dice de qué tipo. Esto pesa más que el rendimiento o el tamaño, porque decide qué puede hacer el usuario con el resultado.

### 8.1 Opciones

| | Motor interno | Lo que recibe el usuario | Pros | Contras |
|---|---|---|---|---|
| **E1** | Propio | Cantidad propia de cosmovars | Cero dependencias, rápido, semántica controlada | **Callejón sin salida**: no funciona con numpy, scipy ni astropy. El usuario tendría que convertir a mano |
| **E2** | Propio | `astropy.units.Quantity`, si está el extra `astropy`, mediante un conversor en el borde. Sin el extra, la cantidad propia | Núcleo ligero y determinista (servicio, pyodide, cosmoSys). El usuario trabaja con astropy y su ecosistema | Hay dos semánticas: la de las expresiones de cosmovars y la de astropy en el código del usuario (§8.2). Hay que mantener la tabla de correspondencia de unidades |
| **E3** | astropy | `astropy.units.Quantity` | **Misma semántica dentro y fuera**, uniformidad con los otros proyectos, constantes con incertidumbre | 75 MiB y 3,2 s de arranque también en el servicio y en pyodide. Hay que corregir offsets, nombres y formato. La semántica depende de la versión de astropy, aunque la huella (ADR-0016) lo detecta |
| **E4** | Propio | `float` en la unidad declarada del parámetro, más `unit` como texto | Lo más simple y universal | El usuario pierde las unidades en su cálculo. Sirve como acceso adicional, no como principal |

pint como tipo de salida entra en E2 de la misma forma (`to_pint()`), pero no aporta nada sobre astropy si astropy es la librería habitual del autor.

### 8.2 Las diferencias de semántica en el borde (E2)
Si el motor es propio y la salida es astropy, conviene que las dos semánticas **coincidan en lo observable**. Así, un cálculo da lo mismo escrito en una expresión de cosmovars que escrito en el código del usuario:
- **Ángulos**: astropy los trata como dimensión propia. Si el motor propio elige la opción B de §3.1, coincidiría con astropy. Esto **cambia mi recomendación de §3.1** (era C) si se elige E2 o E3.
- **Offsets**: la regla estricta de cosmovars es más restrictiva que astropy. Solo afecta a lo que se rechaza, no a los resultados, así que es aceptable.
- **Constantes**: hay que usar las de la misma edición de CODATA (2022) para que `const.g0` y `astropy.constants.g0` coincidan. g0 es exacta, pero G o `k_B` dependen de la edición.
- **Conversión**: cada unidad propia se traduce a astropy por nombre (`degC`→`deg_C`, `rpm`→`cycle/min`…) o, si no hay nombre, por factor SI y dimensiones. Es sin pérdidas, y un test de propiedad puede comprobarlo con astropy como oráculo.

### 8.3 Recomendación provisional
**E2**: motor propio en el núcleo y `astropy.units.Quantity` como tipo de salida en modo librería a través del extra `astropy`, con la opción B de ángulos para alinear las semánticas. Motivos:
1. El usuario calcula con astropy en su código: se cumple el objetivo de uniformidad.
2. El servicio, la integración con cosmoSys y pyodide no cargan con 75 MiB ni con 3 s de arranque.
3. La semántica de las expresiones queda fijada por la huella propia, sin depender de las versiones de astropy.
4. Un oráculo astropy en los tests (dependencia de `dev`) cubre el riesgo de errores sutiles del motor propio y, además, verifica la conversión en el borde.

**E3** es la alternativa razonable si la uniformidad total de semántica pesa más que el arranque y el tamaño, es decir, si cosmovars se va a usar casi siempre como librería en entornos que ya tienen astropy.

### 8.4 Preguntas para el autor
1. ¿El modo librería es el uso principal, o el servicio y cosmoSys pesan igual? Esto decide entre E2 y E3.
2. ¿`store.value()` devuelve siempre una cantidad, o un `float` cuando el parámetro no tiene unidad?
3. Sin el extra `astropy`, ¿qué se devuelve: la cantidad propia (E1) o un `float` con la unidad aparte (E4)?
4. ¿Interesa ya entregar parámetros como distribución (`astropy.uncertainty`), o va al backlog?

## 9. Acuerdos y temas abiertos (2026-11-04)

### 9.1 Acordado con el autor
1. **Salida E2.** El motor de unidades es interno y su cantidad **nunca sale** de cosmovars. El usuario recibe:
   - **Por defecto**, tipos base de Python (`float`, `int`, `bool`, `str`). La unidad se consulta en el campo del parámetro, que es texto (`ResolvedValue.unit`; vacío si no tiene unidad). `astropy` no es necesario.
   - **Si el usuario lo quiere**, `astropy.units.Quantity` a través del extra `astropy` (ADR-0014).
   - Un **único conversor de borde** (valor + texto de la unidad → `astropy.units.Quantity`) que comparten el modo librería y el cliente Python del servicio. El servicio devuelve valor y unidad en texto, y el cliente reconstruye la cantidad con ese mismo conversor.
2. **Diferencias de temperatura: opción B** (como pint), sustituyendo la regla estricta de §3.2:
   - `degC` y `degF` son temperaturas (puntos de la escala). `delta_degC` y `delta_degF` son saltos.
   - temperatura − temperatura = salto; temperatura ± salto = temperatura; un salto se opera libremente (`L0 * alpha * (T - T0)` con `alpha` en `1/K` funciona escribiendo las temperaturas en °C).
   - Sumar dos temperaturas, multiplicarlas o elevarlas a una potencia da `UnitError`.
   - En el borde con astropy, `degC` se convierte a `deg_C` y `delta_degC` a `K`, sin pérdidas.
   - Hay que ampliar REQ-UNI-006 con esta regla y su test.
3. **pyodide.** Según la lista oficial de paquetes de pyodide, consultada el 2026-11-04, astropy 7.2.0 viene incluido junto con numpy 2.4.6, pyerfa 2.0.1.5, `astropy_iers_data` y `uncertainties` 3.2.3. Las partes en C, incluida la `cfitsio` que astropy lleva dentro, vienen compiladas a WebAssembly. pint **no está** en la lista, aunque al ser Python puro se instalaría con `micropip`. Con E2 el núcleo no depende de astropy; en pyodide solo se carga si el usuario pide cantidades.

Acordado en una segunda ronda (2026-11-04):

4. **Regla del campo `unit`**: `ResolvedValue.unit` es siempre la unidad en la que está expresado el número.
   - Si el parámetro declara unidad (`unit=`), el resultado se convierte a ella (REQ-PAR-008): `1[m]` con `unit="mm"` da `1000 mm`. Si la dimensión no es compatible (`1[s]` con `unit="mm"`), el parámetro queda en estado `error` con `UnitError`; es un error como valor, no una excepción, y sus dependientes se evalúan en error (ADR-0005).
   - Si no la declara, es la unidad que resulta de la expresión: en una suma, la del primer operando (`1[m] + 1[mm]` da `m`).
   - **Simplificación mínima** de la unidad resultante: las unidades de la misma dimensión se funden en la que aparece primero (`2[m] * 3[mm]` da `0.006 m**2`). No se sustituyen por nombres derivados: `N*m` sigue siendo `N*m`, nunca `J`.
5. **Accesos separados**, en lugar de una opción de configuración que cambie el tipo devuelto. Si el tipo dependiera de la configuración, mypy no podría tiparlo y un mismo script se comportaría distinto según el entorno:
   ```python
   store.value("t.largo")  # 120.0, siempre un tipo base
   store.unit("t.largo")  # "mm"
   store.quantity("t.largo")  # <Quantity 120. mm>; requiere el extra astropy
   ```
   - Los tres están en `ParameterSpace`, en `TableView` (con nombre relativo) y en el cliente del servicio.
   - El conversor de borde es interno: no hay una segunda forma pública de obtener la cantidad.
   - Un parámetro sin unidad da `float`/`int` en `value()`, `""` en `unit()` y una `Quantity` adimensional en `quantity()`. `quantity()` sobre un parámetro `str` o `bool` lanza `UnitError`.
6. **Micro se escribe `u`** (`5[um]`), solo en ASCII; `µm` da `UnitError`, con un mensaje que sugiere `um`. El texto almacenado y el formato canónico usan `u`. La **representación para visualización** (LaTeX, REQ-EXP-012, y la salida "bonita" de la UI) sí muestra `μ`. Decisión menor, a validar: el carácter mostrado es U+03BC (letra griega mu), que es la forma a la que NFKC normaliza el signo micro U+00B5.
7. **astropy como oráculo en los tests**: dependencia de `dev`, con tests que comparan las conversiones del motor propio con las de astropy y un test de ida y vuelta del conversor de borde. Sin astropy instalado se saltan, para que el núcleo siga probándose sin extras.
8. **Sin unidades personalizadas en v1** (sustituye a la propuesta de §3.4). El puerto las registraba en el sistema de unidades del proceso (`define()`), fuera del store: sin revisión, sin historial y fuera del grafo, así que redefinir una cambiaba valores sin que nada lo explicara. Una constante con unidad se escribe como parámetro (`medidas.furlong = 201.168[m]` y `3 * medidas.furlong`; `const` es la tabla reservada de las constantes físicas y no se escribe), que sí está versionado; solo se pierde poder escribir `3[furlong]` o `unit="furlong"`. Las unidades predefinidas no se pueden redefinir porque no hay API para ello. Si más adelante hacen falta, serán **contenido del store**, versionado como los parámetros, y su ámbito se decide junto con el de las unidades por defecto (§9.3). REQ-UNI-008 pasa a *Futuro* y `define()` sale del puerto.

9. **Ángulos: regla H** (2026-11-08, ADR-0004 sexta ronda; sustituye a la opción C corregida que sigue, que se conserva como historia). El motor lleva el exponente del ángulo como una dimensión más. Dos unidades que solo difieren en él son compatibles (el ángulo se borra, como en el SI), **salvo** cuando el resto de la dimensión es solo una potencia del tiempo (frecuencia, aceleración angular, adimensional): ahí una cantidad sin ángulo puede ser ciclos o radianes, así que mezclarla con una unidad angular es `UnitError`, y el usuario lo aclara con `* 1[rev]` (ciclos) o `* 1[rad]` (radianes).

   | Caso | Resultado |
   |---|---|
   | `omega * r` → `m/s`, `T * omega` → `W`, `omega**2 * r` → `m/s**2`, `8[N*m] * 1[rev]` → `J` | Correcto, sin factor |
   | `1000[rpm]` → `rad/s` / → `deg/s`; `50[Hz]` → `1/min` | 104,72 rad/s / 6000 deg/s; 3000 1/min |
   | `1000[rpm]` → `Hz`, `10[Hz]` → `rpm`, `314[rad/s]` → `Hz`, `1[rpm] + 1[Hz]`, `1000[rpm] == 1000[1/min]` | `UnitError` |
   | `2*pi*f` → `rad/s`, `v / r` → `rad/s` | `UnitError`; se escribe `f * 1[rev]` y `v / r * 1[rad]` |
   | `f / polos` → `rpm` | `UnitError`; `f / polos * 1[rev]` (o declarar `1/min`) |
   | `1000[rpm] / 1[rev]` → `Hz`; `1500[rpm] * 2[min]` → `rev` | 16,67 Hz; 3000 rev |
   | `angulo + k`, con `k` sin unidad; `0.3[m] / 0.15[m]` → `rad`; `unit="deg"` con `2 * 3` | `UnitError`; `* 1[rad]` |
   | `unit="deg"` con el literal `5`; `sin(30[deg])`, `sin(pi/6)`, `sin(500[mm]/1[m])` | Se completa a `5[deg]`; trigonometría sin cambios |

   Se analizó con un ejemplo de reductora y red eléctrica (`angles-drivetrain-example.py`). En los casos de solo tiempo el motor coincide con astropy sin `dimensionless_angles()` (test de oráculo).

   *Texto original (2026-11-04), sustituido:* **Ángulos: opción C corregida** (sustituye a §3.1 y a la opción B de §8.2). Los ángulos son adimensionales, como en el SI y pint, y hay avisos (`Notice`, no errores) solo donde el error es típico. El SI hace 1 Hz = 1 rad/s aunque físicamente 1 Hz es una vuelta por segundo (2π rad/s); ningún motor distingue solo "f en ciclos" de "ω en radianes", así que se elige dónde poner la fricción:

   | Caso | Resultado |
   |---|---|
   | `90[deg] + 1` | Al guardar se completa a `90[deg] + 1[deg]` (unidades por defecto, §9.3) |
   | `angulo + p`, con `p` sin unidad | Aviso **(a)** |
   | `1000[rpm]` → `Hz` | 104,7 Hz con aviso **(b)** |
   | `omega * r` → `m/s`, `T * n` → `W`, `2*pi*f` → `rad/s` | Correcto, sin aviso |
   | `sin(30)` | Al guardar se completa a `sin(30[deg])` (unidades por defecto, §9.3) |
   | `unit="deg"` con una expresión sin unidad | Aviso **(c)** |

   - **(a)** sumar, restar o comparar un ángulo con un valor sin unidad que no es un literal (los literales ya los completan las unidades por defecto);
   - **(b)** convertir entre `Hz` y una unidad basada en vueltas (`rpm`, `rev`, `cycle`), en cualquier sentido. No salta con `rad/s`;
   - **(c)** convertir un valor sin unidad a una unidad angular declarada (el número se leería como radianes).
   - Límite aceptado: asignar un valor en `Hz` directamente a un parámetro en `rad/s`, olvidando el 2π, no se detecta, porque es indistinguible de `2*pi*f`.
   - Se descarta la opción B (dimensión propia): obligaría a escribir `/1[rad]` o `*1[rad]` en fórmulas mecánicas habituales (velocidad tangencial, potencia a partir del par). En el borde con astropy no se pierde nada: cada valor viaja con su unidad, y `rpm` se traduce a `cycle/min`; en su propio código el usuario usará `dimensionless_angles()` cuando lo necesite.
   - Para M1: requisito propio para los tres avisos y sus valores en `NoticeCode`.

10. **Literal sin unidad en un parámetro con unidad declarada: se completa al guardar.** `set("t.largo", "120", unit="mm")` guarda la expresión `120[mm]`.
    - Solo cuando toda la expresión es un único literal numérico, con o sin signo (`120`, `-5`, `0.5`), y el parámetro declara unidad. Cualquier otra expresión sin unidad (`2 * 60`, `n * 2` con `n` sin unidad) sigue siendo un error de REQ-PAR-008, con un mensaje que sugiere escribir la unidad; salvo con una unidad angular declarada, donde se aplica el aviso (c) del punto 9.
    - Con `unit="deg"`, `"5"` se guarda como `5[deg]`: la trampa (c) queda resuelta para los literales.
    - Se aplica en todos los caminos de escritura (API, CLI, importación de hojas). Al importar, el texto de la hoja se completa **antes** de compararlo con la base y con el store, para que `120` en la hoja frente a `120[mm]` en el store no cuente como cambio.
    - Sin unidad declarada no cambia nada: `"120"` sigue siendo un número sin unidad.
    - Se descarta interpretar el literal al evaluar sin reescribirlo: cambiar después `unit="mm"` por `unit="m"` convertiría 120 mm en 120 m sin aviso. Con el texto completado, el mismo cambio da `0.12 m`.
    - No depende del alcance de las unidades por defecto (§9.3): la unidad es la declarada por el propio parámetro.

11. **Motor propio como único motor del núcleo** (recomendación de §4, reforzada por los puntos 4–10, que son semántica propia que pint no trae). pint se retira y se descarta el modelo híbrido. Las constantes pasan de CODATA 2018 a **CODATA 2022**, la edición que usa astropy, para que coincidan en el borde (§8.2). Consecuencias de implementación en el ADR-0004.

### 9.2 Propuesto, pendiente de validar
- Nada. El motor propio se acordó el 2026-11-04 (§9.1, punto 11) y el ADR-0004 está aceptado. Queda abierto el alcance de las unidades por defecto (§9.3), que irá en su propio ADR.

### 9.3 Unidades por defecto (resuelto el 2026-11-08 en ADR-0018)
**Resuelto**: ámbito store (el store ya es el proyecto, ADR-0013/0015), completado al guardar con la unidad por defecto de la dimensión, vacías por defecto o con un preset en el constructor; requisito REQ-UNI-010. Lo que sigue es el planteamiento original.

Idea del autor: cada dimensión tiene una unidad por defecto (`ángulo: deg`, `longitud: mm`). Al guardar una expresión, los literales sin unidad que se suman, se restan o se comparan con una cantidad que sí la tiene se completan con la unidad por defecto de su dimensión. Lo guardado queda explícito y el usuario ve qué unidades se van a usar. Los factores puros (`2 * radio`) no se tocan. También se completan los argumentos literales de las funciones trigonométricas (`sin(30)` → `sin(30[deg])`), acordado con los ángulos (§9.1, punto 9). Se aplicaría en todos los caminos de escritura: API, importación de hojas y CLI.

**El alcance está por decidir.** El autor piensa en un concepto de **proyecto**, que hoy no existe en cosmovars. Por tabla le parece válido, pero quizá demasiado granular. Opciones para la discusión:

| Ámbito | Encaje en cosmovars | Observación |
|---|---|---|
| Store | Lo más parecido a "proyecto" hoy | Un store puede contener varios proyectos a través de namespaces |
| Namespace | ADR-0010 | Podría corresponder a un proyecto de cosmoSys |
| Tabla | Lo más granular | Posiblemente demasiado |
| Herencia store → namespace → tabla | Combinación | Más flexible, pero hay que explicar de dónde sale cada unidad |

Hay que decidir qué es un "proyecto" en cosmovars y cómo se relaciona con cosmoSys (ADR-0013). Es funcionalidad nueva: llevará su propio requisito (REQ-UNI-010; el 009 acabó siendo el de los ángulos) y probablemente un ADR aparte, porque toca el parser y el guardado.

## 10. Revisión del spike (2026-11-04)

Se repitieron el banco y los tests del puerto. Las cifras de §2 se reproducen: cadena de 200 parámetros en 1,13 ms con el motor propio y 19,6 ms con pint; `to()` en 9,8 µs y 73 µs. Los "4 ms" de arranque del motor propio son solo de crear el sistema: importar el módulo tarda unos 720 ms, casi todo por `import cosmovars` (§5).

**Corregido en el spike:**
- **Conversión de `degF`**: `212 degF → degC` daba 304,3. El offset se dividía entre el factor al cargar la definición, y `_to_si` ya lo espera en la escala de la unidad. Con `degC` no se notaba porque su factor es 1. Se añade `test_offset_unit_conversion` (REQ-UNI-006) al puerto, que pasan los tres motores. El bug refuerza la propuesta de usar astropy como oráculo en los tests (§9.2).
- **Banco en Windows con la salida redirigida**: fallaba con `UnicodeEncodeError` al imprimir `Δ°C` de pint. Cuando la salida va a una tubería o a un fichero (Git Bash, `| tee`, `> fichero`, CI), Python 3.12 usa la codificación ANSI del sistema, que es `cp1252` en `es-ES`, sea cmd o PowerShell. El caso observado fue Git Bash con la salida por tubería. En una consola interactiva (cmd, PowerShell o Windows Terminal) Python escribe con la API Unicode de la consola y no falla. Tampoco falla si están definidas `PYTHONIOENCODING` o `PYTHONUTF8=1`. Ahora el banco fuerza UTF-8 en la salida.

**Para M1 o para decidir:**
- **`delta_degC` (§9.1.2) no está en el spike**: `L0 * alpha * (T - T0)` con temperaturas en °C sigue dando `UnitError` en el motor propio (pint da 0,72 mm). Hay que implementarlo en M1 junto con la ampliación de REQ-UNI-006.
- **Redondeo de factores**: `1[um] → nm` da `999.9999999999999` y `7850[kg/m**3] * 1[L]` da `7.8500000000000005 kg` (pint, igual). Componer los factores con `Fraction` y convertir a `float` solo al final lo evitaría. Encaja con la suite de valores de referencia (ADR-0016).
- **Unidad resultante sin simplificar**: `2[m] * 3[mm]` da `6 m*mm`. Con la regla del campo `unit` de §9.2, ese texto llegaría al usuario cuando el parámetro no declara unidad. Falta una regla de simplificación.
- **Más de una forma de escribir al leer**: el parser acepta espacios (`m / s`) y exponentes negativos (`s**-1` además de `1/s`). Al formatear queda una sola forma. Hay que decidir si se rechazan.

## 11. Linux (Docker) y pyodide (2026-11-04)

Pedido por el autor para comprobar el comportamiento en un contenedor con kernel Linux y en pyodide. El arnés de pyodide está en `spikes/units/pyodide/` y se lanza con `sh spikes/units/pyodide/run.sh` desde la raíz (en Git Bash para Windows, con `MSYS_NO_PATHCONV=1`). Ejecuta pyodide en Node dentro de Docker, así que no hace falta instalar Node.

### 11.1 Contenedor Linux
Imagen `ghcr.io/astral-sh/uv:python3.12-bookworm-slim` (CPython 3.12.12, kernel 6.18 de WSL2), con el repositorio copiado con `git archive`.
- Tests del puerto: **87 pasan** con el motor propio y pint, y **43** con astropy. Suite completa: 66 passed y 307 xfailed. Igual que en Windows.
- Banco: cadena de 200 parámetros en **1,36 ms** con el motor propio y **30,8 ms** con pint. Arranque de pint: import 491 ms y registro 549 ms. Importar el motor propio (con `import cosmovars`) tarda 223 ms, y crear el sistema 9 ms.
- `importlib.metadata` cuesta unos 107 ms en Linux, frente a unos 470 ms en Windows (§5).
- **Codificación**: la salida redirigida es UTF-8 incluso con `LANG=C`, porque Python convierte la locale C en UTF-8 (PEP 538 y 540). El fallo de §10 es solo de Windows.

### 11.2 pyodide
pyodide **314.0.7** (CPython 3.14.2 sobre wasm32/Emscripten) en Node 22. El repositorio se monta en el sistema de ficheros virtual. La distribución trae astropy 7.2.0, no la 8.0.2 usada en CPython.

| | Motor propio | pint | astropy |
|---|---|---|---|
| Instalación | Ninguna (código fuente) | `micropip`: 1,6–2,1 s (pint, `flexcache`, `flexparser`, `platformdirs`, `typing_extensions`) | `loadPackage`: 2,3–5 s; unos 11 MiB de wheels (astropy 5,8 MiB, numpy 2,9 MiB, `astropy_iers_data` 1,9 MiB, `pyerfa`…) |
| Tests del puerto | **43 pasan** | **43 pasan** | **43 pasan** |
| Import y creación | 0,39 s | import 1,3 s + registro 0,8 s | numpy 1,1 s + `astropy.units` 1,7 s |
| Cadena de 200 parámetros | **3,1 ms** (15 µs/param) | 45 ms | 177 ms (con el adaptador del spike; §7) |
| `to(1 km, "mm")` | 27 µs | 159 µs | 71–99 µs |

- **Huella**: el motor propio da `native:fc51c8e5e2fa5019` en pyodide, igual que en CPython en Windows y Linux. La semántica es la misma en las tres plataformas.
- Las sondas del banco dan los mismos resultados que en CPython, incluida la conversión de `degF` corregida en §10.
- **Arranque**: el runtime de pyodide tarda unos 4,5 s en cargarse, haga lo que haga cosmovars. Sobre eso, el motor propio añade 0,4 s; pint, unos 4 s (instalación, import y registro); y astropy, unos 5–8 s.
- `import cosmovars` tarda 1,4–1,7 s en pyodide, porque lee del repositorio montado y pasa por `importlib.metadata`. Refuerza el pendiente de §5. En el navegador se cargaría desde un wheel, así que la cifra puede cambiar.
- La salida estándar es UTF-8.

**Conclusión**: se confirma lo supuesto en §2 y §9.1.3. Los tres motores funcionan en pyodide. El motor propio es el único que no añade descargas y el que menos arranque cuesta. Con E2, astropy solo se carga si el usuario pide cantidades, y entonces cuesta unos 11 MiB y unos segundos.

**Limitaciones**: pyodide se ha probado en Node, no en un navegador. Los tiempos son de un único proceso, sin repetir las mediciones.
