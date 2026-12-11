# Implementation Plan: Historial de trabajo y respaldos

## Overview
Persistir ejecuciones de análisis y entregables finales en SQLite local, vinculados al proyecto y al archivo fuente. La interfaz de historial consume el servicio persistente; la fase de respaldos añade recuperación local verificable.

## Architecture Decisions
- SQLite continúa siendo la fuente local de verdad; no se incorpora telemetría ni almacenamiento externo.
- Cada ejecución conserva snapshot JSON de solicitud, métricas, filtros, resultado, linaje, advertencias y auditoría. Los valores Decimal se serializan como cadenas tipadas para evitar pérdida de precisión.
- Las ejecuciones se vinculan a project_id y source_file_id; se valida que el SHA-256 del resultado coincida con el archivo registrado.
- Los informes finales se vinculan a una ejecución de análisis y conservan ruta relativa administrada, SHA-256, formato y versión de identidad corporativa.
- Las relaciones usan ON DELETE RESTRICT; la eliminación futura deberá pasar por el flujo autorizado y comprobar dependencias.
- Registrar el mismo artefacto final más de una vez es idempotente solo si el identificador y el contenido coinciden; reutilizar el ID con datos diferentes produce conflicto.
- Esta etapa no implementa todavía la UI de historial ni el borrado de proyectos.

## Task List

### Phase 1: Persistencia y contratos
- [x] Task 1: Añadir migración SQLite para ejecuciones y artefactos.
- [x] Task 2: Implementar WorkHistoryService con validación de relaciones, hashes, serialización exacta y consultas.
- [x] Task 3: Probar persistencia, reinicio, integridad referencial, rutas inseguras e idempotencia de artefactos.

### Checkpoint: Persistencia
- [x] Migraciones anteriores siguen funcionando.
- [x] La suite completa pasa.
- [x] Ningún archivo fuente se modifica.
- [x] Los artefactos no pueden registrarse fuera del directorio administrado.

### Phase 2: Integración de interfaz
- [x] Registrar ejecuciones desde el workspace de Análisis.
- [x] Registrar entregables después de la aprobación explícita.
- [x] Construir la pantalla Historial por proyecto.
- [x] Permitir abrir artefactos finales existentes sin confundir borradores con entregables.

### Phase 3: Respaldos y recuperación
- [x] Corregir el cierre de conexiones SQLite de staging durante verificación y restauración.
- [x] Exponer respaldos válidos e inválidos con fecha, motivo, tamaño e integridad.
- [x] Integrar creación, verificación y restauración confirmada en Configuración.
- [x] Ejecutar el respaldo automático debido al iniciar la aplicación, sin bloquear la interfaz.
- [x] Probar rollback ante un fallo durante el intercambio de archivos administrados.
- [x] CI aprobado en PR #24 para `e12a872ee38e419076de9eee8465ab0dcca3f84d` (2 checks; 235 pruebas).

## Risks and Mitigations
| Riesgo | Impacto | Mitigación |
|---|---|---|
| Pérdida de precisión en snapshots | Alto | Decimal serializado como cadena tipada; tests de ida y vuelta |
| Archivo reemplazado o de otro proyecto | Alto | Verificar FK, project_id y SHA-256 contra el archivo fuente |
| Ruta manipulada o enlace simbólico | Alto | Guardar rutas relativas; resolver y validar dentro de AppPaths.root |
| Reintento de registro de artefacto | Medio | ID estable del artefacto y verificación de igualdad antes de devolver el registro existente |
| Eliminación con historial dependiente | Alto | FK RESTRICT y eliminación autorizada futura |
| Respaldo dañado o manipulado | Alto | Verificación de manifiesto, contenido, hashes y rutas antes de restaurar |
| Fallo al reemplazar estado durante restauración | Alto | Copia de seguridad previa y rollback comprobado ante fallo de instalación |

## Phase 4: Configuración runtime visible
- Mostrar políticas de privacidad y seguridad como información de solo lectura.
- Permitir editar únicamente el intervalo y la retención de respaldos, dentro de los límites de `RuntimeConfig`.
- Persistir los cambios a través de `RuntimeConfigStore`; no permitir desactivar respaldos ni habilitar proveedores externos desde esta pantalla.
- Evitar guardar configuración mientras una operación de respaldo está activa.
- Probar persistencia, límites visibles y presentación de errores.

## Phase 6: AI Gateway foundation
- Definir contratos tipados, proveedores intercambiables, límites, cancelación cooperativa y errores controlados.
- Integrar Ollama local mediante `ApplicationContext`; mantener análisis y auditoría desacoplados.
- Exigir autorización no reutilizable por operación antes de cualquier transferencia externa.
- Validar respuestas JSON estructuradas y mantener prompts, respuestas y detalles de proveedor fuera de los logs.
- Dejar agentes especializados, proveedores externos concretos y controles de configuración en UI para fases posteriores.

## Phase 7: Planificación analítica asistida por IA
- Componer `AIAnalysisPlanner` con la instancia de `AIGateway` compartida por `ApplicationContext`.
- Enviar solo la solicitud empresarial y metadatos de origen/mappings confirmados, nunca filas ni ejemplos de datos.
- Validar propuestas tipadas contra el catálogo central de capacidades y contratos deterministas.
- Mostrar el catálogo disponible, las capacidades futuras no ejecutables y las funciones no soportadas.
- Exigir revisión y aprobación explícita antes de ejecutar el flujo analítico determinista y su auditoría.
- Mantener la ejecución manual disponible ante falta de modelo o indisponibilidad de IA.
- Dejar períodos, comparaciones temporales, gráficos y estructuras personalizadas como propuestas bloqueadas; no afirmar que están implementadas.
- Documentar el estado exacto de pruebas locales, compilación y CI al preparar la rama y el PR.

## Open Questions
- Ninguna para la persistencia local inicial. La UI de historial y la política de eliminación se abordarán en su propia fase.
