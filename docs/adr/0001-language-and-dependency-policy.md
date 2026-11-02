# ADR-0001: Lenguaje, versiones de Python y política de dependencias

- **Estado**: Accepted (2026-11-02)
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-NFR-001, REQ-NFR-004, REQ-NFR-005

## Contexto
La spec plantea Python, Go, Rust, Ruby o C++. Factores: capacidad del autor para mantener y auditar el código, entornos donde se usará cosmovars (mayoritariamente Python), madurez de librerías (pint, astropy, sympy) y los design drivers: dependencias mínimas, compatibilidad amplia, ligereza y despliegue sencillo del servicio.

La carga computacional es baja (≤ ~200 parámetros/tabla, expresiones baratas, 10–20 usuarios), así que el rendimiento bruto del lenguaje no es determinante.

## Decisión
1. **Python ≥ 3.12**, puro Python (sin extensiones compiladas en el núcleo). CI sobre 3.12, 3.13 y 3.14. Versiones gestionadas con `uv`.
2. **Política de dependencias por capas**:
   - *Núcleo*: stdlib como objetivo. Se permite un conjunto **mínimo** de dependencias si son puras Python, estables, ligeras (sin dependencias transitivas pesadas), compatibles con pyodide y justificadas en un ADR. Se listan en una **allowlist** (`[tool.cosmovars] core-allowed-deps` en `pyproject.toml`) verificada por test.
   - *Features opcionales*: cualquier dependencia razonable, como extra (ver ADR-0014).
   - *Desarrollo*: sin restricción especial (pytest, hypothesis, ruff, mypy…).
3. **astropy fuera del núcleo**: su principal aporte para el autor es FITS, que no es requisito de cosmovars; arrastra numpy y es pesado.

## Alternativas consideradas
### A. Go / Rust
- Pros: binario único, rendimiento, concurrencia.
- Contras: el autor no puede mantenerlo/auditarlo con soltura; integración con Python vía bindings o servicio; el beneficio de rendimiento no es necesario a esta escala.

### B. C++
- Pros: rendimiento, conocimiento parcial del autor.
- Contras: coste de desarrollo y empaquetado; seguridad de memoria; mismo problema de integración.

### C. Python solo stdlib (estricto)
- Pros: cero dependencias, máxima compatibilidad.
- Contras: obliga a reimplementar unidades (y potencialmente otras piezas) aunque exista una librería ligera y madura. Idealista: se mantiene como objetivo, no como regla.

### D. Python ≥ 3.10
- Pros: más entornos antiguos.
- Contras: con uv la versión del sistema no importa; 3.12 ofrece mejoras de tipado y rendimiento y coincide con pyodide actual.

## Consecuencias
- Toda dependencia nueva del núcleo es un cambio consciente: ADR + allowlist + test.
- Se puede publicar en PyPI como paquete puro (`py3-none-any`).
- El servicio hereda Python; su despliegue se simplifica con una imagen Docker.

## Historial de acuerdos
- 2026-11-02: Python ≥3.12 con uv; stdlib como ideal y dependencias ligeras vía allowlist + ADR; astropy fuera del núcleo.
- 2026-11-02: **pyodide** se decide junto al motor de unidades (ADR-0004), donde es un criterio de peso. Mientras, el núcleo se mantiene en Python puro y sin hilos obligatorios en el camino de evaluación; job de CI pyodide cuando haya caso de uso.
