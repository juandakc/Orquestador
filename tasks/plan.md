# Implementation Plan: Persistencia del historial de trabajo

## Overview
Persistir ejecuciones de análisis y entregables finales en SQLite local, vinculados al proyecto y al archivo fuente. La pantalla de historial se implementará en una fase posterior, consumiendo un contrato estable de servicio.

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

### Phase 2: Integración de interfaz (siguiente PR)
- [x] Registrar ejecuciones desde el workspace de Análisis.
- [x] Registrar entregables después de la aprobación explícita.
- [x] Construir la pantalla Historial por proyecto.
- [x] Permitir abrir artefactos finales existentes sin confundir borradores con entregables.

## Risks and Mitigations
| Riesgo | Impacto | Mitigación |
|---|---|---|
| Pérdida de precisión en snapshots | Alto | Decimal serializado como cadena tipada; tests de ida y vuelta |
| Archivo reemplazado o de otro proyecto | Alto | Verificar FK, project_id y SHA-256 contra el archivo fuente |
| Ruta manipulada o enlace simbólico | Alto | Guardar rutas relativas; resolver y validar dentro de AppPaths.root |
| Reintento de registro de artefacto | Medio | ID estable del artefacto y verificación de igualdad antes de devolver el registro existente |
| Eliminación con historial dependiente | Alto | FK RESTRICT y eliminación autorizada futura |

## Open Questions
- Ninguna para la persistencia local inicial. La UI de historial y la política de eliminación se abordarán en su propia fase.
