# Estado de implementación y plan de continuidad

**Actualización:** 2026-12-10 (según el estado reportado durante esta sesión; GitHub registra timestamps UTC).  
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

Los conteos de pruebas son resultados históricos comunicados en cada checkpoint, no un conteo garantizado del estado actual. Ejecutar la suite del head actual para validar.

## 3. Capacidades construidas reportadas

### Plataforma
- SQLite local, migraciones y contexto de aplicación.
- Proyectos.
- Registro de archivos fuente con copia administrada, hash, versiones y rutas seguras.
- Configuración local y privacidad externa por operación.

### Ingestión
- Lector CSV, XLSX y XLSM.
- Preservación de hojas, filas, fórmulas y valores.
- Detección explicable de encabezados.
- Dataset con linaje de filas.
- Perfilado de tipos/nulos/únicos.
- Hallazgos de calidad.
- Mapping semántico con confirmación.

### Análisis y verificación
- Motor analítico determinista con Decimal.
- Flujo de análisis y auditoría independiente (PRs intermedios; verificar árbol y PRs #8–#13).
- BI solo desde resultados auditados, con hechos y limitaciones.

### Reportes
- Generadores XLSX/PDF/PNG/JPG.
- Branding Marina Vital y plantilla.
- Preview de borrador y aprobación explícita.
- Verificación de hashes y auditoría antes de finalizar.

### Workspace
- PySide6.
- Navegación Inicio/Proyectos/Datos/Análisis/Informes/Historial/Configuración.
- Sidebar fijo, barra superior y panel contextual.
- Creación/selección de proyectos e importación/listado de archivos.
- Las páginas de análisis, informes, historial y configuración todavía son placeholders en el shell inicial. No presentarlas como workflows completos.

## 4. Próximas fases y orden de trabajo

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

1. Auditar PR #16 y completar la UI con integración real de preparación de datasets (no solo registro del archivo).
2. Conectar selección de fuente → lector → confirmación de hoja/encabezado → dataset → perfil/calidad → mapping → resultado de preparación.
3. Crear pantallas de análisis que configuren dimensiones, filtros y métricas mediante contratos existentes; evitar lógica financiera en UI.
4. Mostrar auditoría, advertencias y linaje antes de exponer BI.
5. Integrar vista previa y aprobación de reportes con controles claros.
6. Completar historial, backups/restauración y eliminación controlada.
7. Implementar Gateway IA, agentes y orquestador con autorización externa explícita, según contratos aprobados.
8. End-to-end, accesibilidad, pruebas de interfaz, manejo de errores, instalador y checklist de producción.

No asumir que este orden sustituye revisar dependencias; actualizar el plan al comenzar cada fase.

## 5. Riesgos/pendientes a vigilar

- La cadena de PRs apilados necesita estrategia de integración deliberada; no hacer merge fuera de orden.
- Confirmar el estado actual de CI en cada head.
- El shell de escritorio debe probarse en entorno real además de tests offscreen.
- Los módulos heredados `app.py`, `core/agent_runtime.py`, `core/agents.py`, `core/importer.py`, `core/reports.py`, `core/storage.py`, `core/legacy.py` aún requieren migración/refactor gradual, no eliminación apresurada.
- Backup/restore, historial completo y eliminación controlada no deben considerarse terminados solo por existir configuración.
- Gateway/agentes y algunos workflows UI no deben declararse terminados hasta tener implementación, pruebas y autorización.
- No hay aprobación para integrar PRs a main.

## 6. Cómo actualizar este documento

Cada PR debe actualizar:
- Estado de capacidad y limitaciones.
- Enlace al PR y rama/base.
- Último SHA/CI verificado si es útil.
- Pruebas reales ejecutadas.
- Próxima tarea concreta.
No registrar conteos de pruebas estimados ni resultados no verificados.

## 7. Documentación de continuidad

- [PR #18 — contexto y guía para IAs, basado directamente en main](https://github.com/juandakc/Orquestador/pull/18)
- Rama: `docs/ai-context-main`; base: `main`.
- Estado: draft, abierto; no integrado a `main`.
- El PR #17 ([versión apilada sobre PR #16](https://github.com/juandakc/Orquestador/pull/17)) fue un intento anterior. El PR #18 es la vía independiente preferida para que la documentación pueda integrarse sin esperar a la cadena funcional.
- Incluye `AGENTS.md`, README, requisitos, decisiones, arquitectura, estado, handoff multiagente, ADRs e instrucciones para Claude, Gemini/Antigravity y Copilot.
- Verificar CI del head actual en GitHub antes de considerar validada la rama.
