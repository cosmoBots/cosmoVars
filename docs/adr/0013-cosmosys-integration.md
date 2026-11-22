# ADR-0013: Integración con cosmoSys / cosmoSys_Req

- **Estado**: Proposed
- **Fecha**: 2026-11-02
- **Requisitos relacionados**: REQ-INT-001, REQ-INT-002, REQ-SVC-006

## Contexto
En cosmoSys existen los items `csDatum` (clave `csid`, valor de texto libre `csys_value`) y la sustitución `${KEY}` / `${KEY.value}` (`cosmoSys/lib/cosmosys/project_data_dictionary.rb`), con resolución por proyecto y subproyectos y registro de uso en baselines. No se evalúan expresiones ni hay unidades.

Patrón existente para servicios externos: kroki (`cosmoSys_deploy/compose.kroki.yml`, `plugins.conf` con `OPTION_<x>_*`, URL en settings del plugin).

## Propuesta
- **Plugin Redmine `cosmosys_vars`** (repositorio aparte, M6) que:
  - Configura URL y token del servicio en settings (mismo patrón que kroki).
  - Amplía el resolvedor de referencias con una sintaxis nueva, p.ej. `${cv:tabla.param}` (valor con unidad) y `${cv:tabla.param|fmt}` (formato), sin colisionar con `${KEY}`/`${KEY.value}`.
  - Opcionalmente, permite que un `csDatum` tenga su valor **ligado** a un parámetro de cosmovars (`csys_value` calculado), manteniendo compatibilidad con los existentes.
  - Añade una pestaña de proyecto con la UI de tablas.
- **Mapeo proyecto ↔ store**: un store por proyecto raíz de Redmine, más stores compartidos (constantes, materiales, normativa) montados donde haga falta (ADR-0015).
- **UI**: servida por cosmovars (HTML + JS sin build, en el extra `service`) y embebida por iframe con token de sesión; así es reutilizable fuera de Redmine.
- **Despliegue**: `compose.cosmovars.yml` + `OPTION_COSMOVARS_*` en `cosmoSys_deploy`, servicio privado en la red interna.

## Alternativas consideradas
### A. Reimplementar en Ruby dentro del plugin
- Pros: sin servicio extra.
- Contras: duplica la lógica; pierde el uso como librería Python.

### B. Llamar a cosmovars como proceso (CLI) desde Redmine
- Pros: sin servicio persistente (patrón de latex/notebook preview).
- Contras: coste de arranque por petición; sin sesiones ni multiusuario.

### C. UI nativa Redmine
- Pros: integración visual perfecta.
- Contras: duplica UI; no reutilizable.

## Consecuencias
- El servicio pasa a ser dependencia opcional de cosmoSys.
- Hay que definir caché y comportamiento si el servicio no está disponible (mostrar referencia sin resolver, como hoy).

## Preguntas abiertas
- Sintaxis final de referencia en textos.
- ¿Migrar `csDatum` existentes a una tabla cosmovars?
- ¿Las baselines de cosmoSys deben registrar la revisión de cosmovars usada? (probablemente sí, para trazabilidad).

## Historial de acuerdos
- 2026-11-21 (M2, paso 2: corte vertical). Se fija solo lo necesario para una primera versión del plugin; el resto sigue *Proposed* hasta M6:
  - Sintaxis `${cv:tabla.param}` y `${cv:ns.tabla.param}`: muestra `valor unidad` con 6 cifras significativas y el valor completo y la expresión en el tooltip; los formatos (`|fmt`) más adelante.
  - Si el servicio no responde, la referencia no existe o el valor está en error, el texto `${cv:…}` se deja tal cual con el motivo en el tooltip; la página nunca falla.
  - El plugin registra un resolvedor en `Cosmosys::PresentationTextRegistry` (como `:project_data`), sin parches al núcleo de cosmoSys, y hace una sola petición por store y petición de Redmine.
  - Settings: URL global del servicio y, por proyecto, el nombre del store (por defecto, el identificador del proyecto raíz).
  - Fuera de este paso: registrar la revisión de cosmovars en las baselines y migrar los `csDatum`.
