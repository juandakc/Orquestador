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
- [x] Corregir el informe local de pruebas: 257 aprobadas, 4 omitidas y 1 fallida por `WinError 1314`; los 3 checks de CI de PR #31 aprobaron el SHA `e994d8d070e40b8694736315d07ec5a5f23cc095`.
- [ ] Migrar el runtime activo de agentes al `AIGateway`.
- [ ] Integrar autorización externa humana y cancelable en una fase posterior.
