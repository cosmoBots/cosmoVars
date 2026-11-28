# ADR-0012: Autenticación y control de acceso

- **Estado**: Proposed
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-ACL-001…004

## Contexto
La spec sugiere permisos por tabla (solo lectura, limitaciones por usuario o aplicación). En la integración con cosmoSys, el usuario "real" es un usuario de Redmine, pero el cliente del servicio es el plugin.

## Propuesta
- **Principals**: tokens (API keys) asociados a una aplicación o usuario, almacenados como hash en el backend.
- **Roles por tabla o por namespace** (ADR-0010; con ADR-0020, un namespace cubre su subárbol): `read`, `write`, `admin`; comodín `*` para todas las tablas. Flag de tabla `readonly` que anula `write` para todos.
- **Delegación**: un token de aplicación de confianza (p.ej. el plugin de Redmine) puede actuar en nombre de un usuario enviando `X-Cosmovars-On-Behalf-Of`; los permisos efectivos son la intersección. El plugin traduce permisos de Redmine a roles (fuera del alcance de cosmovars).
- **Lecturas indirectas**: al evaluar con un principal, una referencia a una tabla sin permiso `read` produce error de permiso en ese valor (REQ-ACL-004). Los valores de snapshot ya calculados se filtran igualmente.
- En modo librería no hay control de acceso (un solo usuario), pero la API admite un `principal` opcional para pruebas.

## Alternativas consideradas
### A. Delegar todo en Redmine
- Pros: un único sistema de permisos.
- Contras: el servicio deja de ser utilizable fuera de cosmoSys.

### B. OAuth2/OIDC
- Pros: estándar, SSO.
- Contras: complejidad excesiva para la escala; posible evolución.

## Consecuencias
- Hay que diseñar el almacén de tokens y una CLI para gestionarlos.

## Preguntas abiertas
- ¿Permisos a nivel de parámetro? Propuesta: no.
- ¿Auditoría de lecturas? Propuesta: solo de escrituras (historial).
