# Estudio: sitio de documentación generada

> Estado: **decidido** (2026-11-27): Sphinx con MyST, myst-nb y el tema PyData, en [ADR-0021](../adr/0021-documentation-site.md). Antes se probó MkDocs Material (2026-11-26) y se descartó por lo que cuenta §3.2. Texto original (2026-11-22): El autor quiere, en algún momento, documentación generada "tipo Sphinx, MkDocs o similar". Este estudio compara las opciones y termina con una recomendación (§7) y unas preguntas abiertas (§8). No se implementa nada ni se añaden dependencias hasta decidir.

## 1. Punto de partida

**Qué hay hoy**
- **Docstrings** (`src/cosmovars/`): todo lo público está documentado (lo exige `tests/architecture/test_public_api.py`) y tipado (mypy strict, `py.typed`). El estilo **no es Google ni NumPy**: es prosa en inglés, sin secciones `Args:`/`Returns:`/`Raises:` (ninguna en el paquete), con **marcado reST de Sphinx**: unas 410 apariciones de ``` ``literal`` ```, 113 roles de referencia cruzada (`:class:` 57, `:meth:` 30, `:data:` 10, `:func:` 8, `:mod:` 5, `:attr:` 3, con la forma `:class:`~cosmovars.errors.UnitError``) y 7 bloques literales con `::`. No hay doctests (`>>>`) ni directivas (`.. note::`). Las firmas tipadas ya dicen lo que diría una sección `Args:`.
- **Referencias internas en los docstrings**: unas 200 menciones a `ADR-xxxx` y `REQ-…`, que remiten a documentación de diseño en español.
- **Documentación de usuario, en inglés** (AGENTS.md, "Idioma"): `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md` y `examples/`, con cuatro notebooks (`examples/*.ipynb`) que `tests/examples` ejecuta sin Jupyter y que **guardan sus salidas** (`stream` y `execute_result` con `text/plain` y `text/html`). Un generador puede mostrarlos sin ejecutarlos.
- **Documentación de diseño, en español**: `docs/` (requisitos, arquitectura, glosario, roadmap, tradeoffs, testing, development), 19 ADRs y `docs/studies/`. Son unas 2800 líneas de Markdown. Lo que `.gitignore` excluye de `docs/` no forma parte del repositorio y nunca entra en el sitio.
- **Contrato REST**: `docs/api/openapi.yaml` (OpenAPI 3.1), borrador de ADR-0011/0012 (aún *Proposed*), con descripciones en español. Se revisa en M5.
- **CLI**: `cosmovars.cli` con `argparse` (`build_parser()`).
- **CI**: GitHub Actions (`.github/workflows/ci.yml`): lint, tests en matriz, perf y pyodide. No hay job de documentación.

**Restricciones**
- ADR-0001 y ADR-0014: el núcleo es solo stdlib y las dependencias opcionales son extras. Las herramientas de documentación son de **desarrollo**: irían en un grupo `docs` de `[dependency-groups]` (PEP 735, como `dev`), nunca en `dependencies` ni en un extra. Así no tocan `core-allowed-deps` ni el test de capas, y `uv sync` sin `--group docs` no las instala.
- El repositorio de GitHub ya es público, pero el proyecto **no se anuncia ni se publica en PyPI antes de M4**. Un sitio en GitHub Pages de un repo público es público (Pages privado requiere GitHub Enterprise).
- Una única forma de escribir cada cosa: no conviene mezclar dos sintaxis de marcado en los docstrings.

## 2. Qué debería tener el sitio

Propuesta de contenido, en inglés (es para usuarios):

| Sección | Fuente | Notas |
|---|---|---|
| Inicio | `README.md` (incluido, no copiado) | Lo que ya se lee en GitHub |
| Guía de usuario | Páginas nuevas en `docs/guide/` o similar (en inglés) | Conceptos (tablas, parámetros, unidades, expresiones, errores como valores, snapshots), formatos y CLI. Hoy no existe: es el contenido más caro de escribir y el que más aporta |
| Ejemplos | `examples/*.ipynb` | Renderizados con sus salidas guardadas, sin ejecutar en el build |
| Referencia de la API | Docstrings de `cosmovars`, `cosmovars.expr`, `cosmovars.units`, `cosmovars.io` (los `PUBLIC_MODULES` del test) | Generada. La CLI, a partir de `build_parser()` |
| API REST | `docs/api/openapi.yaml` | Mejor a partir de M5 (§6.3) |
| Changelog | `CHANGELOG.md` (incluido) | |
| Contribuir | `CONTRIBUTING.md` (incluido) | |

**Documentación de diseño (español)**: recomiendo que **no forme parte del sitio**, al menos al principio. Razones: el sitio es para usuarios y está en inglés; los ADRs cambian a menudo y su público son quienes desarrollan, que ya los leen bien en GitHub; y publicarlos obliga a cuidar que ningún enlace apunte a ficheros privados. El sitio enlazaría a `docs/` en GitHub con una línea ("Design documentation (Spanish)"), como hace hoy el README. Alternativa (§8, pregunta 2): publicarlos como sección aparte y marcada como española; todas las herramientas lo permiten, pero el buscador indexa un solo idioma por sitio.

**Las referencias `ADR-xxxx`/`REQ-…` de los docstrings** saldrían en la referencia de la API como texto. Opciones: dejarlas (útiles para quien contribuye, opacas para el usuario), convertirlas en enlaces a GitHub (un rol o un patrón de autolink) o moverlas a comentarios. Es una decisión aparte; no bloquea elegir herramienta.

## 3. Opciones

### 3.1 Sphinx (autodoc + MyST)

Generador clásico del ecosistema Python (la documentación de CPython, NumPy, astropy…). Por defecto usa reST, pero con **MyST-Parser** las páginas se escriben en Markdown.

- **Docstrings**: autodoc entiende **de forma nativa el marcado que ya usamos**: ``` ``literal`` ```, `:class:`, `:meth:`, `~` para acortar, `::`. Las 113 referencias cruzadas se convierten en enlaces sin tocar el código. napoleon no hace falta (sirve para secciones Google/NumPy, que no tenemos); si algún día se añaden, se activa. Los tipos de las firmas se muestran con `autodoc_typehints` (en la firma o en la descripción). Con `intersphinx`, los tipos de la stdlib enlazan a docs.python.org. `nitpicky = True` convierte en aviso cada referencia rota, y con `-W` falla el build: una comprobación más para CI.
- **Páginas de usuario y diseño**: MyST permite escribir las guías en Markdown e **incluir** `README.md`, `CHANGELOG.md` y `CONTRIBUTING.md` sin copiarlos (`{include}`). Mezclar español e inglés es posible (es contenido), pero `language` y el buscador son de todo el sitio.
- **Notebooks**: **myst-nb** (sin pandoc; `nb_execution_mode = "off"` usa las salidas guardadas) o nbsphinx (necesita pandoc instalado en el sistema, lo que complica CI y Windows). Las salidas HTML de `show.py` se muestran tal cual.
- **OpenAPI**: no hay solución integrada estable. Opciones: `sphinxcontrib-openapi` (mantenimiento irregular), `sphinxcontrib-redoc`, o una página HTML estática con Redoc/Swagger UI que cargue el YAML (copiado con `html_extra_path`). La última no añade dependencias Python.
- **CLI**: `sphinx-argparse` documenta un parser de argparse; o una página escrita a mano.
- **Versiones**: `sphinx-multiversion` (construye ramas y tags), o Read the Docs, que lo da hecho. En GitHub Pages hay que montar el selector de versión.
- **Temas**: Furo, PyData, Book. Furo es sobrio, con modo oscuro y buen buscador local.
- **Coste**: dependencias `sphinx`, `myst-parser`, `myst-nb`, `furo` (con sus dependencias: docutils, jinja2, pygments, jupyter-cache/nbformat para myst-nb…). Build de un proyecto de este tamaño: segundos. Un job de CI más en Ubuntu.
- **Contras**: configuración en `conf.py` y más piezas que las otras opciones; la sintaxis de directivas de MyST (```` ```{autoclass} ```` ) se aprende; el aspecto por defecto es menos vistoso que Material.

### 3.2 MkDocs + mkdocstrings (tema Material)

Generador de sitios en Markdown, muy extendido en proyectos Python recientes (FastAPI, Pydantic, uv…), con mkdocstrings (handler Python basado en griffe) para la API.

- **Docstrings**: mkdocstrings interpreta el texto de los docstrings como **Markdown**. Reconoce secciones Google, NumPy y Sphinx (`:param:`), pero **no los roles reST**: `:class:`~cosmovars.errors.UnitError`` saldría como el texto `:class:` seguido de código, y `Typical use::` mantendría los `::`. ``` ``literal`` ``` sí se ve bien (en Markdown también es código). Para enlazar habría que reescribir los 113 roles con la sintaxis de autorefs (`[UnitError][cosmovars.errors.UnitError]`) o escribir una extensión de griffe que los convierta. Es decir: **cambiar la sintaxis de los docstrings** a la de la herramienta. Los tipos de las firmas se muestran bien (griffe lee las anotaciones sin importar el módulo).
- **Páginas**: todo es Markdown; `README.md` y demás se incluyen con `mkdocs-include-markdown-plugin` o snippets de pymdown-extensions. Mezcla de idiomas igual que Sphinx.
- **Notebooks**: `mkdocs-jupyter` (`execute: false`) los muestra con sus salidas.
- **OpenAPI**: plugins como `mkdocs-swagger-ui-tag` o `neoteroi-mkdocs`, o la misma página estática con Redoc.
- **CLI**: `mkdocs-click` es para click, no argparse; habría que escribirla a mano o con un plugin menos conocido.
- **Versiones**: `mike` publica cada versión en un directorio de la rama `gh-pages`, y Material trae el selector. Es la solución más cómoda de las cuatro para GitHub Pages.
- **Coste**: parecido a Sphinx en dependencias y tiempo.
- **Riesgo del ecosistema (importante)**: en noviembre de 2025 Material for MkDocs entró en modo mantenimiento, con correcciones hasta el 5 de noviembre de 2026 (ya pasado); sus autores, y el de mkdocstrings, trabajan ahora en **Zensical**, un generador nuevo que lee `mkdocs.yml`. En febrero de 2026 se anunció un **MkDocs 2.0** que elimina el sistema de plugins y cambia la configuración a TOML, y la comunidad se ha dividido (hay un fork compatible, ProperDocs). Zensical tiene soporte **preliminar** de mkdocstrings y anuncia que va a rehacer la referencia de API. Empezar hoy con MkDocs es apostar por una pila en transición; conviene verificar el estado real en sus páginas antes de decidir.

### 3.3 pdoc

Generador de referencia de API sin configuración: `pdoc cosmovars -o site/`.

- **Docstrings**: por defecto, Markdown; con `--docformat restructuredtext` traduce parte del reST (campos `:param:`, directivas comunes). Cuánto de los roles `:class:`/`:meth:` convierte en enlaces **habría que comprobarlo en una prueba**; pdoc enlaza automáticamente los identificadores entre comillas invertidas que reconoce, así que es probable que funcione razonablemente con ajustes menores. Muestra bien los tipos.
- **Páginas**: no tiene guía de usuario. Se puede incluir Markdown en el docstring de un módulo (`.. include:: ../../README.md`), pero no sustituye a un sitio con navegación.
- **Notebooks, OpenAPI, versiones**: no los soporta. Habría que convertir los notebooks a HTML aparte (`nbconvert`) y enlazarlos.
- **Coste**: mínimo (pdoc, jinja2, pygments, markupsafe). Build en un segundo.
- **Útil como**: complemento rápido para ver cómo queda la API, o como primer paso si solo se quiere la referencia.

### 3.4 Seguir con Markdown en GitHub

No añadir nada: GitHub ya renderiza Markdown, ADRs con enlaces, y **notebooks** con salidas (aunque el HTML de `show.py` se muestra con limitaciones: GitHub sanea el HTML de las salidas).

- **API**: no hay referencia generada; el usuario lee el código o `help()`. Es la carencia principal.
- **OpenAPI**: se ve como YAML.
- **Versiones**: los tags de git sirven para ver la documentación de una versión, sin selector.
- **Coste**: cero. Es lo que funciona hoy y es suficiente mientras no haya usuarios.

## 4. Comparación

| Criterio | Sphinx + MyST | MkDocs + mkdocstrings | pdoc | Markdown en GitHub |
|---|---|---|---|---|
| Docstrings actuales (reST con roles) | **Nativo**, sin cambios; enlaces y comprobación de referencias rotas | Hay que reescribir 113 roles o escribir una extensión | Parcial; a verificar | No hay referencia |
| Tipos de las firmas | Sí (`autodoc_typehints`) | Sí (griffe, estático) | Sí | — |
| Guía de usuario en Markdown | Sí (MyST) | Sí (nativo) | No | Sí |
| Incluir README/CHANGELOG/CONTRIBUTING | Sí | Sí (plugin) | Solo en docstrings | Ya están |
| Notebooks con salidas guardadas | myst-nb | mkdocs-jupyter | No | Sí (HTML saneado) |
| OpenAPI | Página Redoc o extensión | Plugin o página Redoc | No | YAML en crudo |
| CLI (argparse) | sphinx-argparse | A mano | No | A mano |
| Versiones en GitHub Pages | sphinx-multiversion (más trabajo) o Read the Docs | `mike` (cómodo) | No | Tags de git |
| Madurez y futuro | Estable, décadas, ecosistema científico | **En transición** (Material en mantenimiento, MkDocs 2.0, Zensical) | Estable, alcance pequeño | — |
| Configuración | Media (`conf.py`) | Baja-media (`mkdocs.yml`) | Ninguna | Ninguna |
| Coste en CI | Un job, segundos | Un job, segundos | Un job, un segundo | Ninguno |

## 5. Dependencias y CI

En cualquier opción con herramienta:
- Grupo `docs` en `[dependency-groups]` de `pyproject.toml`, fijado en `uv.lock`. Instalación con `uv sync --group docs`; no forma parte de `dev` para que los tests no lo instalen. La herramienta importa el paquete (Sphinx autodoc, pdoc) o lo analiza sin importarlo (griffe); con autodoc, los módulos opcionales (`xlsx_io`, `service.app`…) se importan sin cargar sus dependencias gracias a ADR-0014, así que el build no necesita `--all-extras`.
- Job `docs` en `ci.yml` (solo Ubuntu, una versión de Python): build con avisos como errores. Detecta docstrings con marcado roto, referencias que ya no existen y enlaces internos rotos, que hoy no comprueba nadie.
- Despliegue en GitHub Pages con `actions/upload-pages-artifact` + `actions/deploy-pages` (sin rama `gh-pages`), o con rama `gh-pages` si se usa `mike`/`sphinx-multiversion`.

## 6. Decisiones de detalle

### 6.1 Cuándo publicar
El repo es público, así que un sitio en Pages también lo sería, aunque nadie lo anuncie. Propuesta:
- **Hasta M4**: el job de CI construye la documentación y la sube como *artifact* descargable, sin desplegar. Se gana la comprobación de docstrings y se puede revisar el resultado sin publicarlo.
- **En M4** (primera versión anunciada): activar el despliegue a Pages desde `main` y, si hace falta, las versiones.

Read the Docs es la alternativa a Pages: versiones y builds de PR gratis, pero es un servicio externo más y muestra publicidad en el plan gratuito. Para este proyecto, Pages basta.

### 6.2 Versiones
No hacen falta hasta que haya varias versiones publicadas (después de M4). Al principio basta con "latest" desde `main`. Con Sphinx, sphinx-multiversion o Read the Docs; con MkDocs, `mike`.

### 6.3 OpenAPI
El contrato está en borrador y en español. Publicarlo antes de M5 enseñaría endpoints que no existen. Propuesta: no incluirlo hasta M5; entonces, traducir las descripciones al inglés (es documentación de usuario) y añadir una página con Redoc que cargue el YAML, sin dependencias Python. Esto vale para cualquier herramienta.

### 6.4 Idioma
El sitio en inglés, coherente con AGENTS.md. Las guías nuevas se escriben en inglés. El diseño queda en español en GitHub (§2).

## 7. Recomendación

**Sphinx con MyST-Parser, myst-nb y el tema Furo**, empezando sin publicar (artifact de CI) y desplegando en GitHub Pages en M4. Motivos, por orden de peso:

1. **Encaja con los docstrings que ya existen.** Están escritos con el marcado de Sphinx (113 roles, ``` ``literal`` ```, `::`). Sphinx los convierte en enlaces y avisa de los rotos sin tocar una línea; MkDocs obliga a reescribirlos y pdoc los entiende solo en parte. Mantiene "una única forma de escribir cada cosa".
2. **Estabilidad.** Sphinx es la herramienta estándar del ecosistema científico (astropy, NumPy), con un futuro claro. La pila MkDocs/Material está en plena transición (§3.2); elegirla hoy probablemente supondría migrar a Zensical u otra cosa en uno o dos años.
3. **Las guías siguen siendo Markdown** (MyST), así que no se pierde la comodidad de MkDocs para escribir páginas, y `README`/`CHANGELOG` se incluyen sin duplicar.
4. **Cubre todo lo pedido**: notebooks con sus salidas sin ejecutar (myst-nb, sin pandoc), CLI de argparse, OpenAPI con una página Redoc, versiones cuando hagan falta.
5. Coste acotado: un grupo de dependencias de desarrollo y un job de CI de segundos.

Lo que se cede: MkDocs + Material da un sitio más vistoso con menos configuración y un selector de versiones más cómodo (`mike`). Si el autor prefiere ese estilo, la opción a considerar sería Zensical con mkdocstrings, pero esperaría a que su soporte de API deje de ser preliminar.

**Alternativa mínima**: si por ahora solo interesa la referencia de la API, `pdoc` en un job de CI da una vista en minutos con coste casi nulo, y no impide pasar a Sphinx después. Y seguir solo con Markdown en GitHub es razonable hasta M4: no hay usuarios todavía.

**Primer paso propuesto** (pequeño, en una rama `docs/`, tras decidir):
1. Grupo `docs` (`sphinx`, `myst-parser`, `furo`) y `docs/site/` (o `site/`, ver pregunta 4) con `conf.py` e `index.md` que incluya el README.
2. Una página de referencia de la API para `cosmovars` (autodoc de `__all__`) con `nitpicky` activo, y corregir los avisos que salgan.
3. Comando de build documentado en `docs/development.md` y job `docs` en CI que construya con `-W` y suba el artifact, sin desplegar.
4. Después, en pasos separados: notebooks (myst-nb), resto de módulos públicos, CLI, la guía de usuario, y el despliegue en M4.

## 8. Preguntas para el autor

1. ¿Sphinx (recomendado), MkDocs/Zensical, pdoc como paso mínimo, o esperar a M4?
2. ¿La documentación de diseño (ADRs, requisitos) queda solo en GitHub (recomendado) o se publica en el sitio como sección en español?
3. ¿Qué hacer con las ~200 referencias `ADR-xxxx`/`REQ-…` de los docstrings: dejarlas, enlazarlas a GitHub o moverlas a comentarios?
4. ¿Dónde viven las fuentes del sitio? `docs/` hoy es diseño en español; propongo un directorio aparte (p. ej. `docs/site/` o `site-docs/`) para no mezclar públicos ni idiomas.
5. ¿Publicar en GitHub Pages solo a partir de M4 (recomendado) o antes, aunque sea sin anunciar?
6. ¿La guía de usuario se escribe ya o se deja para M4, cuando la API esté más estable (sesiones en M3 y versionado en M4 cambiarán bastante)?

## Fuentes (estado del ecosistema MkDocs, consultado el 2026-11-22)
- [Zensical, anuncio de Material for MkDocs](https://squidfunk.github.io/mkdocs-material/blog/2025/11/05/zensical/) y [Insiders gratuito](https://squidfunk.github.io/mkdocs-material/blog/2025/11/11/insiders-now-free-for-everyone/)
- [MkDocs 2.0, análisis de Material for MkDocs](https://squidfunk.github.io/mkdocs-material/blog/2026/02/18/mkdocs-2.0)
- [Soporte de mkdocstrings en Zensical](https://zensical.org/docs/setup/extensions/mkdocstrings/)
- [MkDocs en Wikipedia](https://en.wikipedia.org/wiki/MkDocs) (cambios de mantenedores en 2026)
