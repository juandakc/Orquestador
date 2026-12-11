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
| Media | La aplicación activa todavía ejecuta `core.agent_runtime.OllamaLocal` directamente y no pasa por `AIGateway`. Esto deja fuera del Gateway límites centrales, selección por configuración y validación estructurada compartida en el flujo real de informes. | Pendiente como integración de fase posterior |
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

La integración del Gateway con `ApplicationContext` existe y la configuración
v1 se migra a v2 con Ollama local seleccionado y modelo vacío. Esa migración
se probó y no elimina ni modifica el resto de políticas runtime.

Los cálculos deterministas, la auditoría independiente y los reportes no fueron
modificados. La IA continúa separada de esos módulos.

El runtime activo de agentes sigue siendo una implementación previa a la
integración Gateway. Esta condición está documentada como deuda de integración,
no como una regresión de analítica ni como un proveedor externo habilitado.

## Límites pendientes

- No existe proveedor externo concreto ni autorización humana de escritorio.
- No existe cancelación de una autorización humana bloqueada; por ahora no hay
  implementada una autorización externa real.
- Ollama HTTP usa un socket timeout de 180 segundos, pero no puede interrumpir
  inmediatamente una llamada que ya está en curso.
- Falta migrar `OllamaLocal` y `AgentePlanificador` del runtime activo al
  `AIGateway` central.
- Falta registrar formalmente consumo y eventos técnicos del Gateway.

## Pruebas verificadas

- Gateway: 21 pruebas pasaron.
- Configuración runtime: 13 pruebas pasaron.
- Runtime de agentes: 21 pruebas pasaron.
- `compileall`: pasó.
- `git diff --check`: pasó.
- Suite completa local: 262 pruebas contabilizadas; 257 pasaron, 4 se omitieron
  por restricciones de privilegios del entorno Windows y 1 terminó con un error
  de entorno (`WinError 1314`) al crear un enlace simbólico para una prueba de
  activo corporativo. El error no debe contabilizarse como prueba aprobada.
- Revisión técnica de seguridad: sin vulnerabilidades explotables adicionales;
  quedó un hallazgo arquitectónico medio por integración pendiente.

## Próximo paso recomendado

Migrar el runtime activo de agentes al Gateway mediante un adaptador probado,
sin tocar `core/legacy.py` ni el motor analítico. Después integrar la
autorización externa mediante UI confirmada por operación.
