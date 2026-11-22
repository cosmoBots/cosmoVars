# Desarrollo: workflow, git y entornos

> Estado: **vigente** desde M0.

## Herramientas
| Herramienta | Uso |
|---|---|
| [uv](https://docs.astral.sh/uv/) | Versiones de Python, entornos virtuales, dependencias, lockfile (`uv.lock`), build |
| ruff | Lint y formato |
| mypy | Tipado estático `strict` de `src` y `tests` |
| pytest (+ hypothesis) | Tests |
| pre-commit | Hooks locales: ruff, mypy, formato de mensajes de commit, espacios/EOF |
| GitHub Actions | CI (se traduce a GitLab CI si el remoto acaba allí) |
| Docker / compose | Entorno del servicio |

Sin nox/tox: la matriz local se cubre con `uv run --python X`; la completa la ejecuta CI.

## Puesta en marcha
```bash
uv python install 3.12 3.13 3.14
uv sync                      # núcleo + grupo dev
uv sync --all-extras         # + features opcionales
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
uv run pytest
```
Los hooks locales (ruff, mypy) se ejecutan con `uv run`, así que `uv` debe estar en el `PATH` del shell desde el que se hace `git commit` (también en clientes git gráficos).

## Entornos
| Entorno | Descripción |
|---|---|
| **dev** | Local con uv, Python 3.12+ (`.python-version`). |
| **test** | CI: matriz {3.12, 3.13, 3.14} × {ubuntu, windows} × {sin extras, all}. Localmente con `uv run --python …`. |
| **service** | `docker compose up`: imagen con `cosmovars[service]` que sirve los stores `<nombre>.cvstore` del volumen `/data` (`COSMOVARS_STORES`), en `127.0.0.1:8080`; sin autenticación hasta M5. |
| **pyodide** | La suite del núcleo dentro de pyodide 314 (CPython 3.14 sobre WebAssembly), en Node con Docker: `docker compose --profile pyodide run --build --rm pyodide`. Job de CI `pyodide`, que bloquea el merge (REQ-NFR-005); allí la imagen se guarda en la caché de GitHub Actions. |

## Git
- Repositorio propio en `cosmovars/`, rama principal `main` (siempre verde).
- **Trunk-based** con ramas cortas: `feat/…`, `fix/…`, `docs/…`, `chore/…`, `refactor/…`, `test/…`, `spike/…` (exploraciones que pueden no fusionarse).
- **Conventional Commits** (como el resto de repos cosmobots): `feat(expr): …`, `fix(units): …`, `docs(adr): …`. Validado por hook `commit-msg`.
- Fusión a `main` por PR con CI verde; *squash* o *rebase* para historial lineal.
- **SemVer** `0.x` hasta estabilizar la API; tags `vX.Y.Z`; `CHANGELOG.md` en formato Keep a Changelog, actualizado en cada PR (sección *Unreleased*), con una sección separada **"Cambios de semántica"** cuando un cambio puede alterar valores resueltos (ADR-0016).
- Los ADRs se cambian por PR: el paso a *Accepted* queda registrado en el historial.

## Definición de "hecho" para un cambio
1. Tests nuevos/actualizados con marcadores `req`/`milestone`.
2. `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest` en verde.
3. Docs actualizadas (requisitos, ADR, CHANGELOG) si aplica.

## Release
1. Actualizar `CHANGELOG.md` y versión (`src/cosmovars/_version.py`, única fuente; hatch la lee al construir). Si cambia algún valor de la suite golden, subir la versión de semántica y documentarlo.
2. Commit `chore(release): vX.Y.Z`, tag `vX.Y.Z`.
3. `uv build`; publicación en PyPI cuando proceda.
