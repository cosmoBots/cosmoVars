# ADR-0011: API del servicio

- **Estado**: Proposed
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-SVC-001…006

## Contexto
El servicio da funcionalidad cosmovars a aplicaciones no Python (principalmente Redmine/Ruby). Debe desplegarse en local, contenedor o servidor, ser ligero, y atender ~10–20 usuarios concurrentes.

## Propuesta
- **REST/JSON sobre HTTP**, contrato **OpenAPI** mantenido en `docs/api/openapi.yaml` y validado por tests.
- Recursos (borrador):
  - `GET /health`
  - `GET/POST /tables`, `GET/PATCH/DELETE /tables/{t}` (`{t}` cualificado: `tabla` o `ns.tabla`)
  - `GET /tables/{t}/params` (definiciones de la tabla), `GET/PUT/DELETE /tables/{t}/params/{p}`
  - `GET /tables/{t}/snapshot` (valores), `GET /snapshot?refs=a.b,c.d` (lectura masiva)
  - `POST /sessions`, `GET/DELETE /sessions/{s}`, `PUT /sessions/{s}/tables/{t}/params/{p}`, `GET /sessions/{s}/diff`, `POST /sessions/{s}/commit`
  - `GET/POST /variants`, `GET/DELETE /variants/{v}`, `GET /variants/{v}/snapshot`, `POST /variants/{v}/sessions`, `POST /variants/{v}/promote`, `POST /variants/{v}/materialize`
  - `GET /revisions`, `GET /revisions/{r}`, `GET/POST /tags`
  - `POST /evaluate` (evaluar una expresión ad-hoc contra el snapshot, útil para cosmoSys)
- Implementación: **Starlette + uvicorn** en el extra `service`. El núcleo no lo importa.
- Concurrencia: un proceso; el núcleo es thread-safe; llamadas al núcleo en threadpool.
- Notificaciones (SSE `GET /events`) en un hito posterior.

## Alternativas consideradas
### A. stdlib `http.server` / `wsgiref`
- Pros: cero dependencias.
- Contras: routing, validación, CORS, TLS a mano; `http.server` no se recomienda en producción.

### B. FastAPI
- Pros: OpenAPI automático, validación.
- Contras: arrastra pydantic (con núcleo compilado en Rust); más pesado; el contrato manual es suficiente.

### C. Flask (WSGI)
- Pros: conocido, ligero.
- Contras: similar a Starlette; sin ventaja clara. Alternativa válida si se prefiere WSGI.

### D. gRPC
- Pros: contrato fuerte, streaming.
- Contras: mal encaje con Ruby/Redmine y navegador; tooling más pesado.

### E. Protocolo tipo Redis (RESP) / JSON-RPC
- Pros: ligero.
- Contras: menos tooling y menos idiomático para clientes web.

## Consecuencias
- Cliente Ruby trivial (`Net::HTTP` + JSON).
- El contrato OpenAPI es un artefacto a mantener manualmente.

## Preguntas abiertas
- ¿Un solo store por instancia o multi-store (un store por proyecto Redmine)?
- ¿Versionado de la API (`/v1`)? Propuesta: sí desde el principio.

## Historial de acuerdos
- 2026-11-21 (M2, paso 2: corte vertical hacia cosmoSys). Se fija solo lo que pide una lectura mínima; el resto del ADR sigue *Proposed* hasta M5:
  - **Una instancia, varios stores**: `cosmovars serve <directorio>` sirve cada `<nombre>.cvstore` del directorio. Un proyecto nuevo solo necesita su directorio, sin tocar el despliegue; ADR-0006 pide un único escritor por store, no un store por proceso. Los stores se abren la primera vez que se piden y se recargan si sus ficheros cambian (CLI, `git pull`). Nombre de store: letras, dígitos, `_` y `-`.
  - **Versionado de la API**: prefijo `/v1` desde el principio.
  - **Primer recurso**: `GET /v1/stores/{store}/snapshot?refs=a.b,ns.c.d` (REQ-SVC-007): `{"revision", "values": {ref: {value, unit, status, expression, error?}}, "missing": [...]}`. Un valor en error lleva `value: null`; una referencia inexistente o mal escrita va a `missing` y no hace fallar la petición. Sin avisos ni tolerancias hasta que el plugin los use.
  - **Sin autenticación** hasta M5 (ADR-0012): escucha en `127.0.0.1` por defecto y, desplegado, solo en la red interna.
