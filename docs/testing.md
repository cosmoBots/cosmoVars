# Estrategia de tests

> Estado: **vigente** desde M0. El hito actual es `current-milestone` en `pyproject.toml` (hoy `M3`): sus tests y los de hitos anteriores pasan; los de hitos posteriores están en `xfail` estricto.

## Objetivos
1. **Validar requisitos**: cada requisito verificable de [`requirements.md`](requirements.md) tiene al menos un test marcado con su ID.
2. **Proteger la arquitectura**: reglas de capas, política de dependencias y features opcionales se comprueban automáticamente.
3. **Guiar la implementación por hitos**: los tests de hitos futuros existen desde M0 y están en `xfail(strict=True)`; al implementar un hito, deben pasar.

## Convenciones
```python
@pytest.mark.req("REQ-DEP-001")
@pytest.mark.milestone("M1")
def test_self_reference_is_reported_as_cycle(): ...
```
- `req(*ids)`: trazabilidad. Un test puede cubrir varios requisitos.
- `milestone("Mx")`: obligatorio (directo o vía `pytestmark`). `conftest.py` lee `current-milestone` de `[tool.cosmovars]` en `pyproject.toml`; los tests de hitos posteriores se marcan `xfail(strict=True, raises=NotImplementedError)`: deben fallar **porque la funcionalidad está planificada** (los stubs llaman a `planned("Mx", …)`), no por un error del propio test. Si uno pasa antes de tiempo, falla (avisa de que hay que actualizar el marcador).
  - Muchos tests de hitos futuros fallan con `NotImplementedError` en cuanto llaman a la API del hito, así que el resto de su cuerpo no se ejecuta hasta entonces. Por eso mypy revisa también `tests/` (`[tool.mypy] files`), para que errores de tipos o de API en esos cuerpos no esperen al hito.
- `milestone("Mx", step=n)`: para hitos que se hacen por pasos (M2 y M3, roadmap). Los tests del hito siguiente al actual con `n` ≤ `current-step` (`[tool.cosmovars]`) se ejecutan normalmente; los demás siguen en `xfail`. En un test parametrizado, el paso se pone en el caso concreto: `pytest.param("jsonfile", marks=pytest.mark.milestone("M2", step=1))`. Al cerrar el hito se sube `current-milestone` y `current-step` vuelve a 0.
- `milestone("Mx", any_failure=True)`: para tests que no pueden fallar con `NotImplementedError` (p.ej. endpoints HTTP que aún no existen, M5).
- Al cerrar un hito se sube `current-milestone`; sus tests dejan de ser `xfail` y deben pasar.
- Constantes compartidas (`ROOT`, `PYPROJECT`, `MILESTONES`) en `tests/support.py`.
- `perf`: tests de rendimiento, excluidos por defecto (`-m perf` para ejecutarlos).
- `timing`: presupuestos de `perf` medidos en tiempo de reloj; dependen de la máquina y no se ejecutan en CI.
- Features opcionales: `pytest.importorskip("openpyxl")`.

## Niveles
| Directorio | Qué valida | Hito |
|---|---|---|
| `tests/architecture/` | Dependencias del núcleo (allowlist), capas, `import cosmovars` sin extras, `FeatureNotInstalledError`, API pública documentada, packaging, **trazabilidad REQ→tests**, notas `Experimental:` de la API y la CLI experimentales (`test_stability.py`) | M0 |
| `tests/unit/` | Modelo, unidades (motor propio, con astropy como oráculo), parser y evaluador de expresiones, seguridad de expresiones, grafo, engine, formatos, backends | M1–M2 |
| `tests/property/` | Hypothesis: round-trip de unidades y serialización; *incremental ≡ completa* sobre grafos aleatorios y sobre secuencias aleatorias de escrituras (tablas y namespaces anidados, referencias a tablas que se crean y se borran, ciclos, renombrados, borrados, unidades, campos, transacciones fallidas), comparando todo lo que ve un lector; el parser nunca ejecuta código ni lanza excepciones no controladas (fuzzing) | M1–M2 |
| `tests/concurrency/` | Lectores concurrentes con escritor nunca ven snapshots parciales; aislamiento de sesiones; conflictos de commit | M3 |
| `tests/versioning/` | Historial, lectura por revisión, tags, variantes | M4 |
| `tests/service/` | API con cliente de test; contrato OpenAPI; auth y ACL | M5 |
| `tests/golden/` | Valores de referencia por versión de semántica: stores de ejemplo con valores esperados; cualquier cambio no intencionado falla (ADR-0016). Incluye tests de migración desde ficheros de formatos anteriores y, en `test_editions.py`, la copia de cada edición de unidades y constantes (`semantics/`): un catálogo distinto del de su edición, o una edición compatible que lee otro significado, falla (REQ-SEM-010) | M1–M2 |
| `tests/examples/` | Los notebooks de [`examples/`](../examples/README.md) se ejecutan sin errores (sin Jupyter; `python -m tests.examples.notebooks` regenera sus salidas) | M1 |
| `tests/pyodide/` | Arnés que ejecuta en pyodide (Docker, Node) `unit`, `golden`, `property`, `versioning` y `examples`; quedan fuera hilos (`concurrency`), subprocesos (`architecture`), el servicio y el rendimiento, y los extras se saltan; los tests de propiedades usan la quinta parte de sus ejemplos (`COSMOVARS_EXAMPLES_SCALE`). `run_tests.py` dice qué corre (REQ-NFR-005) | M2 |
| `tests/performance/` | Presupuestos de [tradeoffs](tradeoffs.md) (cadena de 200 y store denso), huella de `import`; validación de los generadores sintéticos (suite por defecto) | M0–M1 (`perf`) |

## Casos clave por área (resumen)
- **Expresiones / seguridad** (REQ-EXP-006/007): rechazo de `__import__('os')`, `().__class__`, `x.__dict__`, `lambda`, comprehensions, `f"{...}"`, llamadas a funciones no permitidas, kwargs, `2**10**10`, expresiones muy largas o profundas.
- **Ciclos** (REQ-DEP-001/002): `a = a`; `a = b, b = a`; ciclo de 3 entre dos tablas; el resto de la tabla se evalúa.
- **Errores** (REQ-DEP-006/007): referencia inexistente; división por cero; incompatibilidad de unidades; propagación con causa.
- **Unidades** (REQ-UNI-*): `1[m] + 1[mm] == 1.001[m]`; `1[m] + 1[s]` error; `sin(90[deg]) == 1`; `°C` en suma → error; round-trip texto.
- **Sesiones y variantes** (REQ-OVL-*): edición aislada; lectura heredada; diff; commit; conflicto; rebase sin solapamiento; variante que sigue la base vs anclada.
- **IO** (REQ-IO-*): round-trip definiciones; export valores; feature xlsx ausente → `FeatureNotInstalledError`.
- **Tolerancias, incertidumbre y límites** (REQ-PAR-009…013, REQ-DEP-011): desviaciones con signo (ajustes ISO), conversión de unidad, autorreferencia al nominal sin ciclo, sin propagación, campo roto → parámetro en error, avisos de límites y de tolerancia/incertidumbre más estrecha que la inducida (peor caso lineal / RSS), renombrado dentro de los campos.
- **Hojas ODS/XLSX** (REQ-IO-011…013): mismo layout en ambos formatos; sin fórmulas; manifiesto y hoja base; ficheros guardados con LibreOffice en `tests/fixtures/` (celdas repetidas, `text:s`, saltos de línea, una fórmula introducida a mano); import a tres bandas: solo filas cambiadas, conflicto con `fail`/`ours`/`theirs`, `store_id` distinto rechazado.

## Rendimiento y profiling
Dos piezas en `tests/performance/`, solo con stdlib:

- **Presupuestos** (`-m perf`): fallan si se supera un objetivo de [tradeoffs](tradeoffs.md). `test_budgets.py` (cadena de 200, REQ-NFR-006/007/008), `test_dense.py` (store denso: tiempos por parámetro y memoria) y `test_footprint.py` (huella de `import cosmovars` en un intérprete limpio: coste propio y módulos de la stdlib en todas las plataformas, en frío solo en Linux; y módulos de un uso típico, con lo que se importa de forma diferida). `tests/architecture/test_packaging.py` comprueba además, en la suite por defecto, que el import no carga `importlib.metadata`.
- **Informe** (`python -m tests.performance.report`): mide sin juzgar, para seguir la evolución mientras se implementan features. Por escenario: construir y evaluar, cambio del literal con más dependientes y de una hoja, lecturas, memoria retenida (`tracemalloc`) y por snapshot extra, RSS; además la huella de `import cosmovars` (tiempo, módulos que añade, memoria), los módulos de un uso típico y el tamaño del paquete. Las operaciones aún no implementadas salen como `planned`.

Escenarios deterministas (`workloads.py`, semilla fija; `test_workloads.py` comprueba que son válidos, acíclicos y densos):

| Escenario | Forma |
|---|---|
| `chain-200` | Cadena de 200 en una tabla (forma de REQ-NFR-006/007) |
| `dense-small` | 6×50 + hub (310 parámetros) |
| `dense-design` | 20×150 + hub en 4 namespaces (3020), límite de diseño |
| `dense-stress` | 50×200 + hub (10 040), fuera de diseño, para ver la curva de escalado |

```bash
uv run python -m tests.performance.report                     # todos los escenarios
uv run python -m tests.performance.report dense-design -r 10  # uno, con 10 repeticiones
uv run python -m tests.performance.report --save m1-inicio    # guardar como referencia
uv run python -m tests.performance.report --compare m1-inicio # diferencias (marca ! si empeora)
uv run python -m tests.performance.report dense-design --cprofile 25  # funciones más costosas
```
**En Linux** (plataforma de referencia de los tiempos), con Docker y **cualquier versión de Python soportada** (`PYTHON_VERSION`, 3.12 por defecto; una imagen `cosmovars-perf:pyX.Y` por versión). La imagen copia el código (un bind mount en Docker Desktop añadiría latencia al import) y se reconstruye sola, desde caché, en cada `run` (`pull_policy: build`); solo `.perf/` se monta para recoger resultados:
```bash
docker compose run --rm perf                                                  # informe completo, 3.12
PYTHON_VERSION=3.14 docker compose run --rm perf                              # otra versión
docker compose run --rm perf python -m tests.performance.report --save m1-inicio
docker compose run --rm perf pytest -m perf                                   # presupuestos
```
Para que el informe registre la revisión (el contenedor no tiene `.git`): `COSMOVARS_GIT_REV=$(git describe --always --dirty) docker compose run …`.

Los presupuestos se aplican a todas las versiones soportadas: la mínima (3.12) es la que más importa cumplir. Comparar versiones sirve para ver la tendencia, no para ajustar límites. En CI, el job `perf` recorre 3.12, 3.13 y 3.14 en Ubuntu y **bloquea** el merge, pero solo con los presupuestos deterministas (`-m "perf and not timing"`: módulos de la stdlib que arrastran el import y un uso típico, y memoria medida con `tracemalloc`). Los de tiempo (`timing`) no se ejecutan allí: los runners de GitHub cambian de hardware y comparten máquina, así que un fallo no diría nada fiable (acordado el 2026-11-09). Los tiempos se miden en Docker en la máquina de desarrollo, que es la referencia, y se guardan en `.perf/`.

Los resultados van a `.perf/<plataforma>-py<X.Y>/` (`win32-py3.12`, `linux-py3.14`…; ignorado por git), porque los tiempos y la memoria de plataformas o versiones distintas no son comparables: `latest.json`, `<nombre>.json` con `--save`, una línea por ejecución en `history.jsonl` y `<escenario>.prof` con `--cprofile` (abrible con `pstats` o snakeviz). Al comparar se marca con `!` un empeoramiento de más del 20 % en tiempo, del 10 % en memoria o cualquier aumento en contadores (p. ej. módulos importados). Los tiempos dependen de la máquina: compara ejecuciones del mismo equipo; la memoria de `tracemalloc` es estable entre máquinas con la misma versión de Python.

Práctica recomendada: guardar una referencia al empezar cada hito o feature relevante y comparar antes del PR.

## Matriz de trazabilidad
`tests/architecture/test_traceability.py` cruza `requirements.md` con los marcadores `req` (vía AST): falla si un requisito con verificación `test` y hito M0–M6 no tiene ningún test, o si un test cita un requisito inexistente. Los requisitos con hito *Futuro* o *Por definir* están exentos hasta que se planifiquen. Publicar la matriz como artefacto de CI queda como mejora.

## Ejecución
```bash
uv run pytest                         # suite por defecto
uv run pytest -m perf                 # rendimiento
uv run --all-extras pytest            # con todas las features opcionales
uv run --python 3.13 pytest           # otra versión de Python
```
CI ejecuta la matriz {3.12, 3.13, 3.14} × {ubuntu, windows} × {sin extras, todos los extras}.
