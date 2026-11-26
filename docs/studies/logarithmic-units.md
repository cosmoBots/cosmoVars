# Estudio: unidades logarítmicas (dB, dBm, mag, dex)

> Estado: **decidido** (2026-11-25, propuesta del autor durante la revisión de la semántica
> antes de 0.1). Entra en 0.1 con el modelo T, el catálogo de la sección 6 y las reglas de la
> sección 7. Respuestas a la sección 10: sí a las cinco.

## 1. Motivación
En electrónica, RF, acústica y astronomía, muchas magnitudes se expresan en escala
logarítmica: ganancias y pérdidas (`dB`), potencias absolutas (`dBm`, `dBW`), tensiones
(`dBV`, `dBuV`), atenuación por longitud (`dB/m`), ruido de fase (`dB/Hz`), magnitudes
astronómicas (`mag`, `ABmag`) y cocientes en astrofísica (`dex`).

Hoy cosmovars no las admite, y hay que escribirlas como `10 * log10(P / 1[mW])` y
`1[mW] * 10**(L / 10)`. Para un presupuesto de enlace eso resulta engorroso y es fácil
equivocarse: ¿10 o 20? ¿Qué referencia?

## 2. Qué son, con precisión
Un **nivel** es el logaritmo de un cociente entre una magnitud y una referencia:

| Tipo | Fórmula | Ejemplos |
|---|---|---|
| Nivel de potencia | `L = 10 · log10(P / P0)` dB | `dBm` (P0 = 1 mW), `dBW` (1 W) |
| Nivel de magnitud de campo (raíz de potencia) | `L = 20 · log10(F / F0)` dB | `dBV` (1 V), `dBuV` (1 µV) |
| Magnitud astronómica | `m = -2.5 · log10(F / F0)` mag | `ABmag` (F0 ≈ 3631 Jy), `STmag` |
| Cociente decimal | `x = log10(r)` dex | metalicidad `[Fe/H]` |

Cada uno puede ser:

- **Absoluto**, con una referencia física (`dBm`, `dBV`, `ABmag`). Convertible a la
  magnitud lineal: `30 dBm = 1 W`.
- **Relativo**, sin referencia (`dB`, `Np`, `mag`, `dex`): una ganancia, una pérdida, una
  diferencia de niveles, un índice de color.

El factor 10/20 **no lo decide la unidad relativa**: según ISO 80000-3 e IEC 60027-3, un
mismo `dB` mide un nivel de potencia con 10 y uno de campo con 20. Lo que fija el factor
es el nivel absoluto (`dBm` es de potencia; `dBV`, de campo). Entre niveles relativos de
la familia ISO (B, dB, Np) la conversión es lineal y sin ambigüedad: 1 Np = 20/ln(10) dB
≈ 8,686 dB.

## 3. La analogía con las temperaturas
El motor ya distingue **puntos** (`degC`, `degF`) y **diferencias** (`delta_degC`,
`delta_degF`, `K` junto a un punto). Los niveles se comportan igual:

| Temperaturas | Niveles |
|---|---|
| punto: `degC` | nivel absoluto: `dBm`, `dBV`, `ABmag` |
| diferencia: `delta_degC` | nivel relativo: `dB`, `mag` |
| punto ± diferencia = punto | `10[dBm] + 3[dB]` = `13 dBm` |
| punto − punto = diferencia | `13[dBm] - 10[dBm]` = `3 dB` |
| punto + punto: error | `10[dBm] + 10[dBm]`: error (las potencias no se suman así) |
| punto × número: error | `10[dBm] * 2`: error |
| diferencia × número = diferencia | `3[dB] * 2` = `6 dB` |
| conversión afín (factor y desplazamiento) | conversión **exponencial** a la magnitud lineal; entre niveles con la misma dimensión de referencia, afín (`dBm` → `dBW`: −30) |
| la desviación de un punto es una diferencia | la tolerancia de un `dBm` es un `dB` |

Por eso buena parte de la maquinaria (reglas de suma y resta, error en productos, puntos
que van solos en una unidad, desviaciones como diferencias) ya existe y se puede
generalizar.

## 4. Dos modelos posibles

### 4.1 Modelo T (como temperaturas)
Lo de la sección 3:
- Los niveles absolutos son puntos.
- Los relativos son unidades normales de una **dimensión nueva**, de modo que se combinan
  con otras: `0.5[dB/m] * 20[m]` = `10 dB` (pérdida de un cable), `-80[dB/Hz]` (ruido de
  fase), y `3[dB] + 50[percent]` es un error de dimensión.
- Sumar dos niveles absolutos es un error con un mensaje que explica cómo hacerlo (pasar a
  lineal declarando la unidad `W` en un parámetro intermedio).

### 4.2 Modelo L (álgebra logarítmica, el de astropy)
Sumar logaritmos equivale a multiplicar las magnitudes físicas, y restarlos a dividirlas.
`dB(mW) + dB(mW)` es un nivel de `mW**2`, y `dB(mW/Hz) + dB(Hz)` es un nivel de `mW`, que
permite escribir el ruido térmico como `-174[dBm/Hz] + 10*log10(B/1[Hz])`. El error de
"sumar potencias en dB" solo aparece al convertir el resultado a la unidad declarada
(`mW**2` frente a `mW`).

### 4.3 Comparación
| | Modelo T | Modelo L |
|---|---|---|
| Reglas | las de temperatura, ya conocidas | homomorfismo log ↔ producto |
| Detecta `dBm + dBm` | al escribirlo | solo si el parámetro declara unidad |
| Densidades absolutas (`dBm/Hz`) | no (se calcula en lineal: `const.k_B * 290[K] * B`, declarado en `dBm`) | sí |
| Resultados extraños sin unidad declarada | no | `dB(mW**2)` |
| Implementación | generaliza lo que hay | representación nueva: un nivel envuelve una unidad física arbitraria, y la gramática necesita `dB(mW/Hz)` |

**Lo importante: el modelo T es un subconjunto estricto del modelo L.** Todo lo que el
modelo T calcula, el modelo L lo calcula igual (punto ± diferencia, punto − punto,
diferencia × número). Lo que el modelo T rechaza (punto + punto, densidades absolutas),
el modelo L lo convertiría en valores. Como convertir un error en valor no cambia ningún valor ya calculado, **pasar de T a L más
adelante sería un cambio compatible**: solo convierte errores en valores.

## 5. Comparación con astropy
Comprobado con astropy 7 (dependencia de desarrollo):

| Caso | astropy | Propuesta (modelo T) |
|---|---|---|
| `30 dB(mW)` en W | `1.0 W` | `1 W` |
| `10 dB(mW) + 10 dB(mW)` | `dB(mW2)` | error |
| `dB` / `mag` en `dex` | `0.1` / `-0.4` | sin conversión entre la familia ISO (dB, Np) y la de cocientes (dex, mag) |
| `1 dB / m` | `dB / m` | `dB/m` |
| **`20 dB(V)` en V** | **`100 V`** | **`10 V`** |

La última fila es la diferencia más relevante: **astropy aplica siempre 10 · log10**, así
que para él `20 dBV` son 100 V, cuando en electrónica son 10 V (nivel de campo, factor 20).
En astropy hay que escribir `dB(V**2)` para obtener la convención habitual. En cosmovars,
`dBV` sería un nivel de campo por definición.

astropy relaciona `dB` y `dex` con la convención de potencia (1 dB = 0,1 dex). Como un `dB`
puede ser de campo, esa conversión es ambigua: la propuesta la rechaza, y se podría añadir
después de forma compatible.

## 6. Propuesta de catálogo
Todos los nombres están libres hoy (comprobado con el analizador). La restricción de
prefijos de `B` (byte), solo desde kilo, los mantiene libres: con prefijos SI completos,
`dB` sería decibyte.

**Relativos** (dimensiones nuevas):
| Unidad | Familia | Definición |
|---|---|---|
| `dB` | nivel ISO | — |
| `Np` | nivel ISO | 20/ln(10) dB |
| `dex` | cociente decimal | — |
| `mag` | cociente decimal | −0,4 dex |

El belio (`B`) se queda fuera: el nombre lo ocupa el byte, y nadie lo usa sin el prefijo
deci. Por la regla de una única forma, el decibelio es `dB`.

**Absolutos**:
| Unidad | Tipo | Referencia |
|---|---|---|
| `dBm` | potencia (10) | 1 mW |
| `dBW` | potencia (10) | 1 W |
| `dBV` | campo (20) | 1 V |
| `dBuV` | campo (20) | 1 µV |
| `ABmag` | magnitud (−2,5) | densidad espectral de flujo por frecuencia, punto cero −48,60 en cgs (≈ 3631 Jy), como astropy |
| `STmag` | magnitud (−2,5) | densidad espectral de flujo por longitud de onda, punto cero −21,10 en cgs (≈ 3,63e-8 W/m²/µm) |

Se quedan fuera, con motivo:
- `dBi`, `dBd` y `dBc`: son `dB` con una etiqueta semántica (referidos a la antena
  isotrópica, al dipolo o a la portadora). Definirlos como alias va contra la regla de una
  única forma, y como unidades distintas impediría escribir `P[dBm] + G[dBi]`. La
  ganancia de antena se escribe en `dB` y la descripción del parámetro dice que es dBi.
- `dBA`: nombre ambiguo (ponderación A en acústica, no amperios). No se define.
- `dBFS`: la referencia (el fondo de escala) depende del sistema, así que no es una unidad.
- Magnitudes Vega: el punto cero depende de la banda, así que no es una unidad.
- Densidades absolutas (`dBm/Hz`): necesitan el modelo L.

## 7. Reglas detalladas (modelo T)
1. **Gramática**: un nivel absoluto va solo en su unidad, como `degC`. `dBm/Hz` da error.
   Los relativos se combinan (`dB/m`, `dB/km`, `dB/Hz`, `mag/arcsec**2`).
2. **Suma y resta**:
   - absoluto ± relativo de su familia = absoluto;
   - absoluto − absoluto con la misma dimensión de referencia = relativo (`13[dBm] - 10[dBW]`
     convierte primero: = −27 dB);
   - absoluto + absoluto = error;
   - relativo ± relativo de la misma familia = relativo.
3. **Productos**: absoluto × o ÷ cualquier cosa = error; relativo × número = relativo;
   relativo ÷ relativo = número.
4. **Conversión** (`to`, y por tanto la unidad declarada de un parámetro):
   - lineal → nivel: `L = k · log10(x / ref)`, error si `x ≤ 0`;
   - nivel → lineal: `x = ref · 10^(L / k)`;
   - nivel → nivel con la misma dimensión de referencia: desplazamiento `k · log10(ref1/ref2)`;
   - entre familias, o entre potencia y campo con referencias de dimensión distinta: error.
5. **Comparaciones**: entre niveles de la misma dimensión de referencia, convertidos al
   mismo nivel. Entre un nivel y una magnitud lineal, error: con `mag`, un número mayor es
   un flujo menor, y comparar en lineal invertiría el sentido sin que se note.
6. **Campos**:
   - tolerancia e incertidumbre de un nivel absoluto en su relativo (`dBm` → `dB`), igual
     que las de una temperatura en su diferencia;
   - `min` y `max` son niveles absolutos.
7. **Funciones**:
   - `abs`, `min` y `max` funcionan con relativos;
   - `sqrt` y `**` con un absoluto dan error (como con los puntos);
   - `floor`, `ceil` y `round` con paso explícito: con relativos sí (`round(G, 0.1[dB])`); con
     absolutos, ver la sección 8.
8. **Pasar entre lineal y logarítmico dentro de una expresión**: el lenguaje no tiene
   función de conversión (convertir es declarar la unidad). Sumar dos potencias en dBm
   exige un parámetro intermedio en `W`. Si resulta incómodo, una función futura podría
   cubrirlo; `db10` y `db20` ya están reservadas para pasar de un cociente lineal a dB.

## 8. Redondear puntos
Al aplicar el redondeo con paso explícito (`floor(x, 1[mm])`) a niveles absolutos salió un caso que también afecta a
las temperaturas: **redondear un punto depende del origen de su escala**.
`floor(20.55[degC], 0.1[delta_degC])` da 20.5 °C en grados Celsius, pero el mismo punto en
kelvin (293.70 K) redondeado a 0.1 K y convertido de vuelta da 20.55 °C, porque 273.15 no es
múltiplo de 0.1. Con `dBm` frente a `dBW` pasa lo mismo.

**Propuesta**: `floor`, `ceil` y `round` con un punto (temperatura o nivel absoluto) dan
error en 0.1. Si hace falta, se puede definir después "en la escala de su propia unidad",
y sería un cambio compatible.

## 9. Implementación (estimación)
En `units/native.py`:
- **Dimensiones**: dos dimensiones nuevas (nivel ISO y cociente decimal) además de la de
  información, todas **antes del ángulo** (el código asume que el ángulo es la última,
  líneas 57, 59 y 692).
- **`_UnitDef` y `NativeUnit`**: un campo de nivel (factor k y unidad de referencia).
  `is_point` se generaliza a "temperatura o nivel absoluto", y `DELTA_UNIT` a "unidad
  diferencia de cada punto" (`dBm` → `dB`, `ABmag` → `mag`).
- **`to()`**: las conversiones de la regla 4.
- **`_additive`, `_combine` y comparaciones**: las reglas 2, 3 y 5, sobre la estructura de
  los puntos que ya existe.

En el motor, `_finish` y los campos funcionan sin cambios una vez que las tolerancias se conviertan como diferencias.

Tests: tabla de conversiones con astropy como oráculo (salvo `dBV`, donde la convención
difiere), tabla de reglas aritméticas, errores y formato. Calculo unas 300–500 líneas de
producción y otras tantas de tests.

Compatibilidad: son nombres nuevos y libres, así que entran en cualquier edición sin
obligar a adoptar una semántica nueva. Las dimensiones nuevas se añaden a la vez que la de
información.

## 10. Preguntas para el autor
1. ¿Modelo T ahora, dejando abierta la ampliación compatible al modelo L?
2. ¿Te vale el catálogo de la sección 6, incluido dejar fuera `dBi`, `dBc` y `dBA`?
3. ¿Comparar un nivel con una magnitud lineal da error (regla 5)?
4. ¿Redondear un punto (temperatura o nivel absoluto) da error en 0.1 (sección 8)?
5. ¿Entran en 0.1 o después? Como son compatibles, pueden ir después sin coste.
   Entrar en 0.1 tiene la ventaja de que las dimensiones nuevas se añaden junto con la de
   información, en un solo cambio del motor.
