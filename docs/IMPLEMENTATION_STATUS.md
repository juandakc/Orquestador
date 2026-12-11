# Estado de implementación y plan de continuidad

**Actualización:** 2026-12-11; estado contrastado con el árbol de `phase5/backup-restore` y GitHub.
**Estado global:** desarrollo en curso, no listo para producción.  
**Rama principal de referencia:** `main` no se ha modificado por los PRs de desarrollo descritos aquí.  
**Regla:** verificar siempre los refs y CI en GitHub; esta página es un snapshot y debe actualizarse con cada PR.

## 1. Arquitectura aprobada

Documento consolidado: [ARCHITECTURE.md](ARCHITECTURE.md).  
Especificaciones y decisiones: [PRODUCT_SPEC.md](PRODUCT_SPEC.md), [DECISIONS.md](DECISIONS.md).

## 2. Pull requests y capacidades

Todos los PRs de la cadena descrita a continuación se han manejado como borradores apilados. Ninguno de los siguientes estados debe interpretarse como integrado a `main`.

| PR | Rama | Base | Alcance reportado | Estado conocido |
|---|---|---|---|---|
| #2 | `phase1/project-persistence` | `main` | Rutas, SQLite, migraciones, proyectos y archivos fuente administrados | Draft; 33 pruebas en checkpoint |
| #3 | `phase1/runtime-config` | #2 | Configuración runtime, privacidad, ApplicationContext y defensas de rutas | Draft; 48 pruebas en checkpoint |
| #4 | `phase2/data-ingestion` | #3 | Reader CSV/XLSX/XLSM, hojas y valores preservados | Draft; 67 pruebas en checkpoint |
| #5 | `phase2/data-profiling` | #4 | Perfilado de datasets | Draft; 73 pruebas en checkpoint |
| #6 | `phase2/semantic-mapping` | #5 | Catálogo de estados y mappings confirmados | Draft; CI reportado exitoso |
| #7 | `phase2/data-quality` | #6 | Hallazgos de calidad sin descartar registros | Draft; CI reportado exitoso |
| #8 | `phase2/preparation-service` | #7 | Servicio coordinador de preparación, confirmaciones y validación de integridad | Draft; 101 pruebas reportadas |
| #9 | `phase3/analytics-engine` | #8 | Motor determinista SUM/COUNT/AVERAGE/MIN/MAX, Decimal y linaje | Draft; 115 pruebas reportadas |
| #10 | `phase3/independent-audit` | #9 | Auditoría independiente, recomputación, conciliación y linaje | Draft; 143 pruebas reportadas |
| #11 | `refactor/audit-engine-components` | #10 | Separación interna del auditor sin cambio de comportamiento | Draft; 143 pruebas reportadas |
| #12 | `phase3/analytics-filters` | #11 | Filtros tipados y auditoría independiente de inclusiones/exclusiones | Draft; 155 pruebas reportadas |
| #13 | `phase3/analysis-workflow` | #12 | Flujo preparación → análisis → auditoría y reportabilidad | Draft; 163 pruebas reportadas |
| #14 | `phase4/business-intelligence` | #13 | BI con hechos/limitaciones desde análisis auditado | Draft; 172 pruebas reportadas |
| #15 | `phase4/report-generation` | #14 | Branding, preview, aprobación y XLSX/PDF/PNG/JPG | Draft; 185 pruebas reportadas |
| #16 | `phase4/desktop-shell` | #15 | Workspace PySide6, proyectos y archivos fuente | Draft; 190 pruebas reportadas |
| #22 | `phase5/work-history` | #21 | Persistencia de ejecuciones e informes aprobados | Draft; SHA `3a14af3`; 214 pruebas; 3 checks exitosos |
| #23 | `phase5/history-workspace` | #22 | Historial conectado a análisis e informes | Draft; SHA `bf0e2b7`; 219 pruebas; 3 checks exitosos |
| #24 | `phase5/backup-restore` | #23 | Respaldos verificados, retención y restauración protegida; UI de respaldos | Draft; SHA `e12a872`; 235 pruebas; 2 checks exitosos |

La cadena intermedia #8–#13 está documentada en la tabla con su alcance reportado. Consultar siempre los PRs originales para detalles completos, diffs, comentarios y estado de CI antes de reordenar o integrar.

Enlaces:
- [PR #2](https://github.com/juandakc/Orquestador/pull/2)
- [PR #3](https://github.com/juandakc/Orquestador/pull/3)
- [PR #4](https://github.com/juandakc/Orquestador/pull/4)
- [PR #5](https://github.com/juandakc/Orquestador/pull/5)
- [PR #6](https://github.com/juandakc/Orquestador/pull/6)
- [PR #7](https://github.com/juandakc/Orquestador/pull/7)
- [PR #8](https://github.com/juandakc/Orquestador/pull/8)
- [PR #9](https://github.com/juandakc/Orquestador/pull/9)
- [PR #10](https://github.com/juandakc/Orquestador/pull/10)
- [PR #11](https://github.com/juandakc/Orquestador/pull/11)
- [PR #12](https://github.com/juandakc/Orquestador/pull/12)
- [PR #13](https://github.com/juandakc/Orquestador/pull/13)
- [PR #14](https://github.com/juandakc/Orquestador/pull/14)
- [PR #15](https://github.com/juandakc/Orquestador/pull/15)
- [PR #16](https://github.com/juandakc/Orquestador/pull/16)
- [PR #22](https://github.com/juandakc/Orquestador/pull/22)
- [PR #23](https://github.com/juandakc/Orquestador/pull/23)
- [PR #24](https://github.com/juandakc/Orquestador/pull/24)

Los PRs #22–#24 siguen abiertos como borradores y no están integrados a `main`. Los estados de CI anotados corresponden a los SHA indicados; volver a consultarlos antes de integrar. En el entorno Windows de esta sesión no hay un intérprete Python disponible; la última validación local reportada para #24 tuvo una falla por permisos de symlink y 4 omisiones. CI Linux sí terminó exitosamente en el SHA indicado.

## 3. Capacidades construidas reportadas

### Plataforma
- SQLite local, migraciones y `ApplicationContext`.
- Proyectos y archivos fuente administrados con hash y rutas seguras.
- Configuración runtime validada: almacenamiento local, proveedores externos deshabilitados por defecto y restricciones V1; el acceso a configurarla desde la UI es limitado.
- Historial de ejecuciones e informes aprobados (PRs #22–#23).
- Respaldos automáticos/manuales, verificación de integridad, retención y restauración protegida (PR #24). Los ZIP no están cifrados.
- No existe todavía un flujo de eliminación controlada de proyectos/fuentes.

### Ingestión
- Implementada para CSV, XLSX y XLSM, con preservación de hojas/filas y linaje; no se soporta XLS binario.
- Detección de encabezados, dataset, perfilado, hallazgos de calidad y mapping semántico confirmado.
- La UI contiene el flujo de preparación; los archivos originales no se modifican.

### Análisis y verificación
- Implementados motor determinista, filtros tipados, workflow y linaje; dinero en `Decimal`.
- Implementados recomputación y conciliación mediante auditor independiente.
- BI consume resultados auditados y presenta hechos/limitaciones; las interpretaciones, hipótesis y recomendaciones trazables aún no cubren todo el contrato aprobado.

### Reportes
- Generación XLSX/PDF/PNG/JPG, branding Marina Vital, vista previa y aprobación explícita antes de finalizar.
- El historial registra entregables aprobados y comprueba la integridad del archivo.

### Workspace
- PySide6.
- Navegación Inicio/Proyectos/Datos/Análisis/Informes/Historial/Configuración.
- Sidebar fijo, barra superior y panel contextual.
- Flujos de proyectos, archivos, preparación, análisis, informes, historial y respaldos.
- La sección Configuración de la cadena actual se centra en respaldos; no es todavía una consola completa de seguridad/proveedores. `placeholder_page.py` no equivale por sí mismo a una ruta funcional.

## 4. Auditoría contra las 14 especificaciones

Evaluación del código disponible en la cadena abierta hasta `phase5/backup-restore`, no del código integrado a `main`.

| Especificación | Estado | Evidencia y límite actual |
|---|---|---|
| SPEC-01 Seguridad y configuración | Parcial | Rutas seguras, SQLite local y validación de configuración; falta una superficie completa de configuración y eliminación controlada. |
| SPEC-02 Ingestión de datos | Implementada | Lector CSV/XLSX/XLSM, hashes, preservación y linaje; XLS binario está fuera de V1. |
| SPEC-03 Inteligencia de datos | Implementada | Detección de encabezados, perfilado, calidad y mapping con confirmación. |
| SPEC-04 AI Gateway | No implementada como arquitectura aprobada | Existen clientes Ollama legacy, pero no un paquete Gateway/adaptadores intercambiables ni flujo de autorización por transferencia. No hay proveedor externo conectado. |
| SPEC-05 Orquestador de agentes | Parcial/legacy | Hay un flujo legacy de lectura/planificación; falta orquestador modular con dependencias, aprobaciones, cancelación y recuperación. |
| SPEC-06 Agentes especializados | Parcial/legacy | No está implementado el conjunto modular de seis roles aprobado; la lógica actual depende de agentes legacy. |
| SPEC-07 Motor analítico | Implementada | Cálculo determinista, filtros, `Decimal` y linaje con pruebas dedicadas. |
| SPEC-08 Auditoría independiente | Implementada | Recomputación, validación y conciliación separadas del motor. |
| SPEC-09 Business Intelligence | Parcial | Hechos y limitaciones derivados de resultados auditados; falta cobertura completa y trazable de interpretaciones, hipótesis y recomendaciones. |
| SPEC-10 Generación de informes | Implementada | XLSX/PDF/PNG/JPG, identidad corporativa, preview y aprobación; historial valida la integridad del artefacto. |
| SPEC-11 Workspace | Parcial | Shell y flujos PySide6 principales existentes; falta completar la superficie de configuración y validar UX en escritorio real. |
| SPEC-12 Gestión del trabajo | Parcial | Proyectos, fuentes, historial y backups/restauración; falta eliminación controlada con comprobación de dependencias. Los respaldos no están cifrados. |
| SPEC-13 Configuración runtime | Parcial | Configuración persistida y límites de privacidad/backup; no hay UI completa ni selección de proveedor mediante Gateway. |
| SPEC-14 Integración del sistema | Parcial | `ApplicationContext` conecta servicios y hay pruebas unitarias/UI; falta flujo end-to-end completo y conexión del nuevo flujo analítico con agentes/Gateway. |

## 5. Próximas fases y orden de trabajo

La secuencia aprobada es:
0. Preparación y estándares.
1. Fundamentos y persistencia.
2. Importación e inteligencia de datos.
3. Motor analítico y auditoría.
4. Gateway IA y agentes.
5. BI y entregables.
6. Workspace y gestión.
7. Integración, calidad y entrega.

El orden puede tener dependencias técnicas ya adelantadas en PRs; no rehacer lo existente. Próximos trabajos sugeridos, después de revisar el estado real:

1. Completar seguridad/configuración visible sin habilitar transferencias externas: exponer controles permitidos y mantener autorización por operación.
2. Implementar Gateway local agnóstico y autorización de datos por operación, sin conectar proveedores externos sin consentimiento.
3. Implementar orquestación modular y los seis agentes especializados, consumiendo contratos de ingestión/analítica/auditoría.
4. Completar BI explicable con evidencia para interpretaciones, hipótesis y recomendaciones.
5. Implementar eliminación controlada con confirmación y validación de dependencias; no ejecutar borrados sobre datos reales sin aprobación.
6. Completar integración end-to-end, pruebas de escritorio/accesibilidad, instalador y checklist de producción.

No asumir que este orden sustituye revisar dependencias; actualizar el plan al comenzar cada fase.

## 6. Riesgos/pendientes a vigilar

- La cadena de PRs apilados necesita estrategia de integración deliberada; no hacer merge fuera de orden.
- Confirmar el estado actual de CI en cada head.
- El shell de escritorio debe probarse en entorno real además de tests offscreen.
- Los módulos heredados `app.py`, `core/agent_runtime.py`, `core/agents.py`, `core/importer.py`, `core/reports.py`, `core/storage.py`, `core/legacy.py` aún requieren migración/refactor gradual, no eliminación apresurada.
- El respaldo local no está cifrado; la protección depende de permisos del usuario y cifrado del disco.
- Gateway/agentes no forman parte del flujo moderno y no deben declararse terminados por la existencia de clientes legacy.
- No ejecutar restauraciones reales ni eliminar información persistente sin confirmación explícita del usuario.
- No hay aprobación para integrar PRs a main.

## 7. Cómo actualizar este documento

Cada PR debe actualizar:
- Estado de capacidad y limitaciones.
- Enlace al PR y rama/base.
- Último SHA/CI verificado si es útil.
- Pruebas reales ejecutadas.
- Próxima tarea concreta.
No registrar conteos de pruebas estimados ni resultados no verificados.

## 8. Documentación de continuidad

- [PR #18 — contexto y guía para IAs, basado directamente en main](https://github.com/juandakc/Orquestador/pull/18)
- Rama: `docs/ai-context-main`; base: `main`.
- Estado: draft, abierto; no integrado a `main`.
- El PR #17 ([versión apilada sobre PR #16](https://github.com/juandakc/Orquestador/pull/17)) fue un intento anterior. El PR #18 es la vía independiente preferida para que la documentación pueda integrarse sin esperar a la cadena funcional.
- Incluye `AGENTS.md`, README, requisitos, decisiones, arquitectura, estado, handoff multiagente, ADRs e instrucciones para Claude, Gemini/Antigravity y Copilot.
- Verificar CI del head actual en GitHub antes de considerar validada la rama.
