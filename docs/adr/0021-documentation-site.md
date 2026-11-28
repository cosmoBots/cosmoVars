# ADR-0021: Sitio de documentación

- **Estado**: Accepted
- **Fecha**: 2026-11-27
- **Requisitos relacionados**: —

## Contexto
Antes de publicar 0.1.0, quien use cosmovars necesita algo más que el README: la referencia de la API, los ejemplos y la ayuda de la CLI, en una web (GitHub Pages). La documentación de diseño (`docs/`) es en español y para quien desarrolla; lo que lee un usuario es en inglés (AGENTS.md, "Idioma"). Las opciones se compararon en el [estudio del sitio de documentación](../studies/documentation-site.md).

Los docstrings son prosa con el marcado de Sphinx (``` ``literal`` ```, 214 roles `:class:`/`:meth:`…, bloques `::`), sin secciones `Args:`/`Returns:`, y tenían 315 referencias a ADRs y requisitos.

El 2026-11-26 se acordó primero MkDocs Material (M1–M10) y se montó. Al construir, MkDocs y Material avisan de su futuro: MkDocs no tiene mantenimiento, y Material deja de tenerlo el 5 de mayo de 2027 y propone Zensical, que aún no soporta gen-files ni notebooks. El 2026-11-27 se cambió a Sphinx, como recomendaba el estudio, buscando la herramienta con más continuidad.

## Propuesta
**Sphinx** con autodoc, MyST (páginas en Markdown), myst-nb (notebooks) y el tema PyData:

1. Fuentes en `website/` (`docs/` sigue siendo el diseño), con `conf.py`; se construye en `site/`, que git ignora. El README y el CHANGELOG entran con `{include}` de MyST: el README marca sus secciones con comentarios `<!-- docs:intro:start -->`. `conf.py` escribe antes de leer las fuentes las páginas que salen del repositorio, también ignoradas: `examples/` (los notebooks y su README) y `cli.md` (la ayuda de argparse de cada comando).
2. Menú en inglés: Tutorials, Concepts y Expressions (añadidas el 2026-11-27), Units and constants, Stability, Examples, Command line, API reference y Changelog. `docs/` no entra; la portada enlaza al repositorio.
3. Referencia de la API por áreas (`website/api/*.rst`, directivas de autodoc), solo con los `__all__` de los módulos públicos (`cosmovars`, `cosmovars.expr`, `cosmovars.io`, `cosmovars.units`). `tests/architecture/test_docs_site.py` exige que cada nombre público tenga página y que cada página esté en el índice; el propio build (`_check_published` en `conf.py`) avisa de cada nombre público que autodoc no llegó a publicar, y con `-W` falla.
4. **Los docstrings siguen en reST con roles de Sphinx**, que autodoc convierte en enlaces.
5. **Sin referencias ADR/REQ en los docstrings**: los de módulo y clase las dejan en un comentario `# Design: ADR-…` tras el docstring; los de función y atributo, ninguna (los tests trazan los requisitos con `req`). Los comentarios `#:` no se publican y las conservan.
6. El párrafo `Experimental:` se queda en el docstring (lo comprueba `test_stability.py`); `conf.py` lo muestra como un aviso (`autodoc-process-docstring`).
7. Los notebooks se muestran con las salidas guardadas (`nb_execution_mode = "off"`). Los tutoriales (`website/tutorials/`, 2026-11-27) son páginas MyST con celdas `{code-cell}` que se ejecutan en cada build (`mystnb: execution_mode: force` en su cabecera), en un directorio temporal; una celda que falla rompe el build, salvo las marcadas `raises-exception`, y una celda oculta pone `%xmode Minimal` para que un error muestre solo su última línea.
8. Dependencias en el grupo `docs` (`sphinx`, `pydata-sphinx-theme`, `myst-parser`, `myst-nb`, `ipykernel` para ejecutar los tutoriales, y `jupyterlite-sphinx`, `jupyterlite-core` y `jupyterlite-pyodide-kernel` para JupyterLite), fuera de `dev`.
9. CI: job `docs` con `sphinx-build -W`; `.github/workflows/docs.yml` publica en GitHub Pages en cada push a `main`.
10. Una sola versión de la web, la última; `sphinx-multiversion` o Read the Docs si hacen falta varias.
11. **Toda referencia resuelve** (`nitpicky = True`, 2026-11-27): con `-W`, una referencia rota hace fallar el build. Los tipos de la stdlib enlazan a la documentación de Python con intersphinx, cuyo inventario se descarga en cada build (sin red, el build falla). `ParameterSpace` y `Backend`, internos pero presentes en firmas públicas, están en `nitpick_ignore`; las bases internas (`Overlay`, `ParameterSpace`) no se muestran (`autodoc-process-bases`), y el `<factory>` de los campos con `default_factory` se escribe `...`, que Sphinx sí puede analizar.

12. **Los notebooks de ejemplo se ejecutan en el navegador** con JupyterLite (2026-11-27): cada página de ejemplo lleva bajo el título un botón *Run in the browser* que abre el notebook en `site/lite/` (Python sobre WebAssembly, Pyodide). `conf.py` prepara `website/_lite/`, que git ignora: la rueda de cosmovars (`uv build`; cosmovars no está en PyPI) en `pypi/`, donde `%pip install` la encuentra, y copias de los notebooks sin salidas con una primera celda que instala cosmovars y, si el kernel no ve la carpeta del notebook (sin *service worker*: ventana privada, algunos navegadores), descarga `show.py` de la web (retirado el 2026-11-28: ADR-0022 hace innecesario `show.py`). Los notebooks de `examples/` no cambian: esa celda fallaría en local mientras cosmovars no esté en PyPI. Pyodide se descarga de un CDN al abrir un notebook, no viaja con la web; sin *source maps*, JupyterLite añade unos 21 MB al sitio. Los tutoriales no se ofrecen: son páginas MyST, no notebooks.

## Alternativas consideradas
### A. MkDocs Material (montado el 2026-11-26 y descartado)
- Pros: páginas en Markdown, buen aspecto de serie.
- Contras: obligaba a reescribir los roles de los docstrings; MkDocs sin mantenimiento y Material con fin de soporte en mayo de 2027.

### B. Zensical (sucesor de Material)
- Pros: mismo equipo que Material, lee `mkdocs.yml`, rápido.
- Contras: versiones 0.0.x; sin gen-files ni notebooks; los enlaces cruzados de mkdocstrings llegaron tarde.

### C. Un fork de MkDocs 1.x (ProperDocs, MkDocs NG)
- Contras: solo mantienen el núcleo; Material llega igual a su fin.

### D. Quarto con quartodoc o Great Docs (Posit)
- Pros: respaldo de una empresa, notebooks de primera clase.
- Contras: un binario fuera del ecosistema Python; quartodoc sin versiones desde junio de 2025 y Great Docs muy nuevo.

## Consecuencias
- Un docstring nuevo se escribe en reST con roles de Sphinx y sin ADR/REQ (AGENTS.md).
- Un nombre público nuevo necesita su línea en una página de `website/api/`.
- Los ejemplos de las páginas de `website/` van en bloques `pycon` y se ejecutan como doctests (`tests/examples/test_website_pages.py`), en orden y compartiendo nombres; la tabla de funciones de `expressions.md` debe listar `ALLOWED_FUNCTIONS` (2026-11-27).
- Una constante que un módulo público reexporta de uno privado (`cosmovars.expr.ALLOWED_FUNCTIONS`, `cosmovars.io.FORMATS`) va en una directiva `autodata` con su descripción como contenido: autodoc no lee el comentario `#:` del módulo donde se define y, sin descripción, la omite sin avisar (2026-11-27).
- Tema PyData en lugar de Furo (el del estudio): lo usan NumPy y pandas y tiene más comunidad detrás; Furo depende sobre todo de una persona.

- JupyterLite tiene sus trampas (2026-11-27): ignora todo contenido cuya ruta contenga el nombre de su carpeta de salida (`lite`); vacía `website/_contents/` al leer la configuración, así que las copias se escriben en `_lite/examples/` y él las lleva allí; y su base de tareas (`website/.jupyterlite.doit.db`) se salta la copia en un `site/` nuevo, así que `conf.py` la borra en cada build. `%pip install cosmovars[astropy]` no instala el extra si cosmovars ya está instalado: se instala `astropy` por su nombre.
- JupyterLite guarda en el navegador (IndexedDB, por sitio) los notebooks que se abren y se autoguardan, y esa copia tapa la del servidor: tras cambiar un ejemplo, quien ya lo abrió sigue viendo el antiguo hasta borrar su copia o los datos del sitio (2026-11-28; pasó al retirar `show.py`). Sin usuarios no importa; antes de publicar habrá que decidir si se avisa en la página de ejemplos o se cambia la ruta de los notebooks en cada versión.

## Preguntas abiertas
- La API REST (`docs/api/openapi.yaml`) entra en M5, con una página Redoc (estudio, §6.3).
