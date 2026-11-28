# cosmovars — guía para asistentes de IA y colaboradores

Gestor de parámetros con nombre, tipo, unidad y expresiones (estilo tablas de un CAD paramétrico), con grafo de dependencias, sesiones/variantes, versionado, modo librería y modo servicio, para integrarse con cosmoSys (Redmine).

Este fichero sigue la convención `AGENTS.md`, que leen varios asistentes de IA. Claude Code lo carga desde `CLAUDE.md`. Sirve igual para quien colabore sin IA.

**Para orientarte**: [`docs/roadmap.md`](docs/roadmap.md) (hito actual y qué falta), [`docs/adr/README.md`](docs/adr/README.md) (decisiones y su estado) y [`CHANGELOG.md`](CHANGELOG.md).

## Idioma
- Documentación de diseño (`docs/`, ADRs, requisitos) y esta guía: **español**.
- Lo que consulta un usuario potencial: **inglés** (`README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `examples/`, incluidos los nombres de tablas y parámetros de los ejemplos). Acordado el 2026-11-09.
- Código, docstrings, identificadores, mensajes de error y commits: **inglés**.

## Cómo se toman las decisiones
- **Las decisiones de diseño se discuten antes de implementarlas.** Plantea alternativas con pros, contras y una recomendación en un issue o en la descripción del PR. Si al implementar surge una decisión menor, tómala y explícala en el PR.
- Lo acordado se registra en el ADR correspondiente (sección de decisión e "Historial de acuerdos" con fecha). Un ADR aceptado no se reescribe en lo sustancial: se amplía o se crea uno nuevo que lo sustituye. Plantilla en [`docs/adr/0000-template.md`](docs/adr/0000-template.md).
- **Una única forma de escribir cada cosa** (sintaxis, nombres, API). Evita alias y atajos salvo acuerdo explícito.
- Preferencia por la stdlib; dependencias ligeras solo con justificación (ADR-0001) y, si son opcionales, como extra (ADR-0014).

## Mapa de la documentación
| Necesitas | Lee |
|---|---|
| Qué se pide | `docs/requirements.md` (IDs `REQ-*`, prioridad, hito, verificación) |
| Por qué es así | `docs/adr/` (índice con estados en `docs/adr/README.md`) |
| Cómo encaja todo | `docs/architecture.md` (capas, modelo, flujos) |
| Qué toca cuándo | `docs/roadmap.md` (M0…M6) |
| Términos | `docs/glossary.md` |
| Tests y trazabilidad | `docs/testing.md` |
| Workflow y entornos | `docs/development.md`, `CONTRIBUTING.md` |
| Web para usuarios (inglés) | `website/` (Sphinx, ADR-0021) |

## Convenciones del código (`src/cosmovars/`)
- **Dependencias entre módulos** (ADR-0019, `docs/architecture.md` §2): grupos base → núcleo → formatos → entradas, cada uno importa del suyo o de uno inferior; sin ciclos dentro del núcleo; `units` y `model` solo importan base, y `expr` solo base y `units.base`. Un paquete nuevo del núcleo no se declara en ninguna tabla; uno de base, formatos o entradas va en `GROUPS` de `tests/architecture/test_layering.py`.
- **Funcionalidad pendiente**: los stubs llaman a `planned("Mx", "qué")` (lanza `NotImplementedError`). No dejes `pass` ni `...` en API pública.
- **Dependencias opcionales**: nunca se importan estáticamente; se cargan con `cosmovars._features.require(módulo, extra=…)`, que lanza `FeatureNotInstalledError`. `import cosmovars` no debe cargar ninguna.
- **Alias de importación** en documentación y ejemplos: `import cosmovars as cvars` (no `cv`, que se usa para OpenCV). Acordado el 2026-11-09.
- **Nombres**: excepciones terminan en `Error`, avisos en `Warning`, bajo `CosmovarsError`/`CosmovarsWarning` (ADR-0002). Referencias cualificadas (`tabla.param`, `ns.tabla.param`) en toda la API; relativas solo dentro de un `TableView` y en expresiones.
- **Errores de evaluación como valores** (`ResolvedValue.error`), avisos (`Notice`) en `ResolvedValue.notices`; solo los accesos de conveniencia (`value()`) lanzan.
- Expresiones: unidades solo con corchetes (`5[mm]`), nunca `eval`/`compile` (ADR-0003). Hojas de cálculo nunca con fórmulas nativas (ADR-0009).
- Unidades: motor propio, solo stdlib, detrás del puerto `UnitSystem` (ADR-0004).
- mypy strict y API pública documentada (`tests/architecture/test_public_api.py`).
- **Docstrings en reST** (ADR-0021): se publican en la web con Sphinx. Referencias con roles (`:class:`~cosmovars.errors.UnitError``, `:meth:`Store.set``) y código con doble comilla invertida; sin referencias ADR/REQ, que van en un comentario `# Design: ADR-…` tras el docstring de módulo o clase. Un nombre público nuevo se añade a una página de `website/api/` (`tests/architecture/test_docs_site.py`).
- **API experimental** (sección "Stability" del README): un párrafo `Experimental:` en el docstring y `experimental` en la ayuda de la CLI. La lista vive en `tests/architecture/test_stability.py`, que también rechaza notas fuera de la lista; al cambiar qué es experimental, se actualizan el test y el README.

## Tests (`tests/`)
- Cada test lleva `@pytest.mark.milestone("Mx")` (obligatorio) y, si valida un requisito, `@pytest.mark.req("REQ-…")`.
- Tests de hitos posteriores a `current-milestone` (en `pyproject.toml`) son `xfail(strict=True, raises=NotImplementedError)`: deben fallar porque la funcionalidad está planificada, no por un error del test. Para fallos que no pueden ser `NotImplementedError` (endpoints HTTP inexistentes): `milestone("Mx", any_failure=True)`.
- `tests/architecture/test_traceability.py` exige ≥1 test por requisito `test` con hito M0–M6. Al añadir un requisito, añade su test.
- Constantes compartidas en `tests/support.py`.

## Comandos
```bash
uv sync --all-extras          # sin --all-extras para probar el núcleo sin extras
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run pytest -m perf         # presupuestos de rendimiento
```
- Si `uv` no está en el `PATH` (Git Bash en Windows): `export PATH="$HOME/.local/bin:$PATH"`. Los hooks de pre-commit también lo necesitan.
- Se usa Python 3.12+ gestionado por uv; el Python del sistema se ignora.
- Finales de línea: siempre LF (`.gitattributes`, `.editorconfig`); git normaliza al añadir. En Windows, un script Python que escribe ficheros debe pasar `newline="\n"` (`Path.write_text(texto, encoding="utf-8", newline="\n")`): el modo texto escribe CRLF.

## Git
- Conventional Commits (`feat(io): …`, `docs(adr): …`), validados por hook. Ramas cortas `feat/`, `fix/`, `docs/`, `chore/`, `refactor/`, `test/`, `spike/`, y cambios por PR (`CONTRIBUTING.md`).
- Un asistente de IA no hace commit ni push salvo que la persona con la que trabaja se lo pida.
