# Ejemplos

Notebooks de Jupyter con casos típicos de ingeniería. Cada uno reparte los parámetros en
varias tablas, como se organizaría un proyecto real, y muestra qué pasa al cambiar algo.

| Notebook | Qué enseña |
|---|---|
| [01 · Primeros pasos](01-primeros-pasos.ipynb) | Tablas, parámetros y unidades; referencias entre tablas; recálculo y snapshots; errores como valores; `update`/`transaction`, renombrar y bloquear; unidades por defecto; astropy |
| [02 · Mecánica y estructuras](02-mecanica-y-estructuras.ipynb) | Viga de soporte: material, perfil, cargas y análisis con límites (flecha, coeficiente de seguridad); cambio de material y de perfil; cadena de tolerancias en un montaje |
| [03 · Mecatrónica](03-mecatronica.ipynb) | Eje lineal con motor, reductora, husillo y encoder: rpm, mm/rev y el 2π automático; par necesario frente al nominal; errores de ángulos; varios ejes con namespaces |
| [04 · Sistemas ópticos](04-sistemas-opticos.ipynb) | Cámara de inspección: aumento, campo y resolución frente a requisitos; elección de sensor; difracción y profundidad de campo; exposición; tolerancia e incertidumbre |

`mostrar.py` es una ayuda de presentación de los notebooks (una tabla legible de
parámetros), no forma parte de cosmovars.

## Cómo abrirlos

Desde la raíz del repositorio, con el entorno de desarrollo (`uv sync --all-extras`):

```bash
uv run --with jupyterlab jupyter lab examples
```

Jupyter no es dependencia del proyecto: `--with` lo añade solo para esa ejecución. VS
Code también abre los `.ipynb` directamente con el intérprete de `.venv`. El ejemplo de
astropy del primer notebook necesita el extra `astropy` (incluido en `--all-extras`).

## Mantenimiento

`tests/examples/test_notebooks.py` ejecuta todos los notebooks en la suite normal, sin
Jupyter, así que un cambio de la API que los rompa hace fallar los tests. Tras editar un
notebook, o si cambian los resultados, se regeneran las salidas guardadas con:

```bash
uv run python -m tests.examples.notebooks
```
