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
- [ ] Suite completa en CI aprobada para el SHA final del PR.
