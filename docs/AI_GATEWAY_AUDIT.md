# Auditoría profunda del AI Gateway

## Alcance revisado

Se revisaron el código actual de `core/ai/`, `core/platform/application.py`,
`core/platform/runtime_config.py`, el runtime de agentes existente y las ramas
corretivas `fix/ai-gateway-error-boundaries` y
`fix/ai-gateway-settings-boundary`. También se verificaron PR #28, #29 y #30,
sus commits y sus checks.

## Hallazgos confirmados

| Severidad | Hallazgo | Estado |
|---|---|---|
| Media | El código legado `Ventana`/`AgenteRuntime` y el módulo anterior `core/agents.py` conservan adaptadores Ollama directos. | Pendiente de migración o retiro controlado; no están conectados al arranque principal actual |
| Media | Ciertas excepciones no controladas de JSON de configuración podían escapar como `RecursionError`, `MemoryError` u otra excepción de parsing. | Corregido |
| Media | Las respuestas del Gateway podían permitir que un JSON parser inesperadamente fallara fuera del contrato `AIResponseValidationError`. | Corregido |
| Media | El runtime directo de agentes aceptaba JSON con claves duplicadas o constantes no finitas (`NaN`, `Infinity`) hasta que las validaciones posteriores intentaran interpretar el objeto ya perdido. | Corregido |

## Correcciones aplicadas

- `RuntimeConfigStore.load()` ahora normaliza errores inesperados de parsing,
  rechaza claves JSON duplicadas y rechaza constantes no finitas como
  `ConfigCorruptionError`.
- `AIGateway._parse_structured()` normaliza errores inesperados del parser como
  `AIResponseValidationError`.
- El transporte HTTP del adaptador Ollama deshabilita proxies y rechaza
  redirecciones; así evita reenviar solicitudes con mensajes a otro host.
- El adaptador Ollama de `core/ai/` rechaza respuestas con claves duplicadas,
  constantes no finitas y errores de parsing incontrolados.
- El runtime directo existente de agentes usa el mismo principio para las
  respuestas JSON: rechaza claves duplicadas y constantes no finitas.
- Se agregaron pruebas TDD para cada corrección.

## Estado de integración

En esta cadena de implementación (PR #35–#37, todavía sin fusionar en `main`), la ruta de arranque principal está integrada con el Gateway:

1. `app.main()` inicializa `ApplicationContext`.
2. `ApplicationContext` crea una instancia de `OllamaProvider`, la registra en
   `AIGateway` y construye `AIAnalysisPlanner`.
3. `MainWindow` entrega el planificador a `AnalysisPage`.
4. La planificación de análisis de la interfaz utiliza el Gateway y no
   `core.agent_runtime.OllamaLocal`.

La interfaz antigua `Ventana` y su worker `TrabajoAgente` fueron
retirados del punto de entrada `app.py`. El archivo ahora solo inicializa
`ApplicationContext` y abre `MainWindow(context)`; no importa ni instancia
el runtime Ollama antiguo.

Los módulos `core/agent_runtime.py` y `core/agents.py` siguen en el repositorio
por compatibilidad con las pruebas históricas de `tests/test_core.py`. Conservan
clientes Ollama directos y no forman parte del arranque moderno ni de la ruta
actual de planificación IA. No se eliminan en este cambio: su retirada exige
una migración separada de pruebas y confirmar que no hay consumidores externos.

La integración del Gateway con `ApplicationContext` existe y la configuración
v1 se migra a v2 con Ollama local seleccionado y modelo vacío. Esa migración
se probó y no elimina ni modifica el resto de políticas runtime.

Los cálculos deterministas, la auditoría independiente y los reportes no fueron
modificados. La IA continúa separada de esos módulos.

## Límites pendientes

- No existe proveedor externo concreto ni autorización humana de escritorio.
- No existe cancelación de una autorización humana bloqueada; por ahora no hay
  implementada una autorización externa real.
- Ollama HTTP usa un socket timeout de 180 segundos, pero no puede interrumpir
  inmediatamente una llamada que ya está en curso.
- Falta decidir y ejecutar la migración o eliminación controlada de `OllamaLocal`
  y `AgentePlanificador` en los módulos legacy `core/agent_runtime.py` y
  `core/agents.py`; primero se debe confirmar si existe algún consumidor fuera
  del arranque principal.
- Falta registrar formalmente consumo y eventos técnicos del Gateway.

## Pruebas verificadas

- En el checkpoint de identidad, UI y catálogo Ollama de PR #37, GitHub Actions ejecutó
  **323 pruebas**, todas aprobadas.
- Los workflows de `push` y `pull_request` pasaron.
- La compilación de la aplicación y los módulos de prueba pasó.
- Se verificaron contratos del Gateway, configuración, transporte Ollama,
  descubrimiento local, selección de modelo, errores seguros y comportamiento
  de interfaz.
- El antiguo error de entorno Windows `WinError 1314` no aparece en el
  checkpoint de CI actual; no se cuenta como prueba aprobada ni como fallo
  vigente de esa ejecución.

La revisión técnica no encontró vulnerabilidades explotables adicionales en
el alcance verificado. Permanece una deuda arquitectónica de código legacy que
no forma parte de la ruta de arranque principal.

## Próximo paso recomendado

1. Completar el inventario de consumidores de `core/agent_runtime.py` y
   `core/agents.py`, incluidos posibles consumidores externos no visibles en
   este repositorio.
2. Con esa evidencia, decidir si el código legacy se migra a través del Gateway
   o se retira de forma controlada. No asumir que está activo ni borrarlo sin
   comprobar consumidores.
3. Mantener intactos `core/legacy.py`, el motor analítico y la auditoría.
4. Implementar autorización externa por operación solo cuando exista un
   proveedor externo concreto y su flujo de consentimiento esté probado.
