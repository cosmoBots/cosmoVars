# Estrategia de tests

> Estado: **vigente** desde M0. Con `current-milestone = "M0"`: tests de arquitectura, `/health` y registro de formatos pasan; el resto está en `xfail` estricto.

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
  - Mientras M1 no implemente `create_table`, casi todos los tests de M1+ hacen *XFAIL at setup* (el fixture `store` ya llama a `create_table`): su cuerpo no se ejecuta hasta entonces. Por eso mypy revisa también `tests/` (`[tool.mypy] files`), para que errores de tipos o de API en esos cuerpos no esperen al hito.
- `milestone("Mx", any_failure=True)`: para tests que no pueden fallar con `NotImplementedError` (p.ej. endpoints HTTP que aún no existen, M5).
- Al cerrar un hito se sube `current-milestone`; sus tests dejan de ser `xfail` y deben pasar.
- Constantes compartidas (`ROOT`, `PYPROJECT`, `MILESTONES`) en `tests/support.py`.
- `perf`: tests de rendimiento, excluidos por defecto (`-m perf` para ejecutarlos).
- Features opcionales: `pytest.importorskip("openpyxl")`.

## Niveles
| Directorio | Qué valida | Hito |
|---|---|---|
| `tests/architecture/` | Dependencias del núcleo (allowlist), capas, `import cosmovars` sin extras, `FeatureNotInstalledError`, API pública documentada, packaging, **trazabilidad REQ→tests** | M0 |
| `tests/unit/` | Modelo, unidades (parametrizado por backend `UnitSystem`), parser y evaluador de expresiones, seguridad de expresiones, grafo, engine, formatos, backends | M1–M2 |
| `tests/property/` | Hypothesis: round-trip de unidades y serialización; *incremental ≡ completa* sobre grafos aleatorios; el parser nunca ejecuta código ni lanza excepciones no controladas (fuzzing) | M1–M2 |
| `tests/concurrency/` | Lectores concurrentes con escritor nunca ven snapshots parciales; aislamiento de sesiones; conflictos de commit | M3 |
| `tests/versioning/` | Historial, lectura por revisión, tags, variantes | M4 |
| `tests/service/` | API con cliente de test; contrato OpenAPI; auth y ACL | M5 |
| `tests/golden/` | Valores de referencia por versión de semántica: stores de ejemplo con valores esperados; cualquier cambio no intencionado falla (ADR-0016). Incluye tests de migración desde ficheros de formatos anteriores | M1–M2 |
| `tests/performance/` | Presupuestos de [tradeoffs](tradeoffs.md) | M1 (`perf`) |

## Casos clave por área (resumen)
- **Expresiones / seguridad** (REQ-EXP-006/007): rechazo de `__import__('os')`, `().__class__`, `x.__dict__`, `lambda`, comprehensions, `f"{...}"`, llamadas a funciones no permitidas, kwargs, `2**10**10`, expresiones muy largas o profundas.
- **Ciclos** (REQ-DEP-001/002): `a = a`; `a = b, b = a`; ciclo de 3 entre dos tablas; el resto de la tabla se evalúa.
- **Errores** (REQ-DEP-006/007): referencia inexistente; división por cero; incompatibilidad de unidades; propagación con causa.
- **Unidades** (REQ-UNI-*): `1[m] + 1[mm] == 1.001[m]`; `1[m] + 1[s]` error; `sin(90[deg]) == 1`; `°C` en suma → error; round-trip texto.
- **Sesiones y variantes** (REQ-OVL-*): edición aislada; lectura heredada; diff; commit; conflicto; rebase sin solapamiento; variante que sigue la base vs anclada.
- **IO** (REQ-IO-*): round-trip definiciones; export valores; feature xlsx ausente → `FeatureNotInstalledError`.
- **Tolerancias, incertidumbre y límites** (REQ-PAR-009…013, REQ-DEP-011): desviaciones con signo (ajustes ISO), conversión de unidad, autorreferencia al nominal sin ciclo, sin propagación, campo roto → parámetro en error, avisos de límites y de tolerancia/incertidumbre más estrecha que la inducida (peor caso lineal / RSS), renombrado dentro de los campos.
- **Hojas ODS/XLSX** (REQ-IO-011…013): mismo layout en ambos formatos; sin fórmulas; manifiesto y hoja base; ficheros guardados con LibreOffice en `tests/fixtures/` (celdas repetidas, `text:s`, saltos de línea, una fórmula introducida a mano); import a tres bandas: solo filas cambiadas, conflicto con `fail`/`ours`/`theirs`, `store_id` distinto rechazado.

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
