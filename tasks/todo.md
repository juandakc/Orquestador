# Work History — Task List

- [x] Task 1 — Migración SQLite para ejecuciones de análisis y artefactos finales.
- [x] Task 2 — Contratos y WorkHistoryService.
- [x] Task 3 — Pruebas de persistencia, integridad, rutas e idempotencia.
- [x] Checkpoint — CI completo y revisión de seguridad.
- [x] Integración UI de análisis/informes e implementación de Historial.

La UI de historial no forma parte de este primer slice de persistencia.


## Phase 2: Integración de interfaz

- [x] Registrar análisis completados y no reportables.
- [x] Registrar informes después de aprobación explícita.
- [x] Consultar historial por proyecto.
- [x] Verificar SHA-256 antes de abrir entregables.
- [x] CI completo: 219 pruebas aprobadas.

## Phase 3: Respaldos y recuperación

- [x] Corregir el cierre de conexiones SQLite de staging.
- [x] Mostrar respaldos íntegros y dañados con sus datos de integridad.
- [x] Crear y verificar respaldos manuales desde Configuración.
- [x] Restaurar solo tras confirmación explícita y mostrar la copia de seguridad previa.
- [x] Ejecutar el respaldo automático debido sin bloquear la interfaz.
- [x] Verificar rollback ante fallo durante el intercambio.
- [x] CI aprobado en PR #24 para `e12a872ee38e419076de9eee8465ab0dcca3f84d` (2 checks; 235 pruebas).

## Phase 4: Configuración runtime visible

- [x] Mostrar estado de privacidad local y autorización externa sin exponer controles para habilitar transferencias.
- [x] Editar y persistir intervalo automático y retención con límites del dominio.
- [x] Bloquear cambios durante operaciones de respaldo y reportar errores de persistencia.
- [ ] Publicar el PR de configuración y verificar CI en su SHA final.

## Phase 6: AI Gateway foundation

- [x] Añadir contratos tipados, selección por configuración y adaptador local Ollama.
- [x] Requerir autorización externa por operación y validar respuestas estructuradas.
- [x] Integrar el Gateway en `ApplicationContext` sin acoplar analytics.
- [x] Probar límites, errores, timeout, cancelación y ausencia de datos sensibles en logs.
- [x] Publicar rama y PR borrador #28; GitHub Actions aprobó el SHA `efd0f25d734011d1ee49aec219a833ea0292c63b`.
- [x] Completar revisión final de seguridad; ninguna vulnerabilidad encontrada.
- [x] Ejecutar suite local completa; 1 prueba de symlink no pudo ejecutarse por `WinError 1314` y 4 pruebas se omitieron por permisos del entorno.

## Auditoría profunda del AI Gateway

- [x] Auditar PR #28, #29 y #30, sus ramas apiladas y los checks remotos.
- [x] Añadir pruebas TDD para parsing profundo/configuración, JSON estructurado y respuestas del runtime de agentes.
- [x] Normalizar errores de parsing JSON y rechazar claves duplicadas y valores no finitos.
- [ ] Migrar el runtime activo de agentes al `AIGateway`.
- [ ] Integrar autorización externa humana y cancelable en una fase posterior.

## Planificación analítica asistida por IA

- [x] Añadir catálogo central de capacidades, contratos, operaciones, validaciones y estado de auditoría.
- [x] Componer `AIAnalysisPlanner` con el Gateway compartido en `ApplicationContext`.
- [x] Enviar solicitud y metadatos de mappings confirmados; excluir filas, valores de ejemplo, ruta y hash de origen.
- [x] Validar referencias, operaciones, filtros tipados, fechas ISO, períodos comparativos y esquema estructurado.
- [x] Mostrar propuesta en la UI moderna y requerir aprobación explícita para ejecutar el flujo determinista.
- [x] Bloquear propuestas futuras y mantener análisis manual independiente de la disponibilidad de IA.
- [x] Probar descarte de una respuesta tardía cuando cambia la solicitud.
- [x] Aclarar que el renderizado del informe fijo no tiene auditoría independiente propia.
- [x] Pruebas focalizadas: planificador 8/8, UI análisis 12/12, ApplicationContext 4/4 y UI shell 9/9.
- [x] `compileall` para `app.py`, `core`, `tests` y `ui`; `git diff --check` limpio.
- [ ] Suite completa: 278 tests; 273 aprobados, 4 omitidos por falta de privilegio para crear symlinks y 1 error de entorno en `test_symlinked_brand_asset_is_rejected` (`WinError 1314`, `tests/test_report_generation.py:120`). No es un fallo funcional del cambio; la suite no queda aprobada en este Windows.
- [x] Revisar acoplamientos; la UI moderna usa el planificador compuesto con el Gateway y las llamadas a motores deterministas permanecen separadas.
- [x] Publicar `phase6/ai-analysis-planning` y abrir PR borrador #33 sobre PR #32.
- [x] GitHub Actions `Python tests` aprobó `push` y `pull_request` para SHA `28dbdb7911c0447d64cbbcf93dd47bd939ebf155` (runs 48830838777 y 48830900506).
