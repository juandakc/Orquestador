# Protocolo de continuidad para cualquier IA

Este documento permite que otra IA continúe el proyecto sin depender de conversaciones previas. Complementa, no reemplaza, `AGENTS.md`.

## 1. Arranque obligatorio

1. Leer `AGENTS.md`.
2. Leer `README.md`.
3. Leer `docs/PRODUCT_SPEC.md` y `docs/DECISIONS.md`.
4. Leer `docs/ARCHITECTURE.md`.
5. Leer `docs/IMPLEMENTATION_STATUS.md`.
6. Inspeccionar en GitHub:
   - rama actual y SHA;
   - PR abierto y su base;
   - ramas apiladas dependientes;
   - último CI y logs de fallo si aplica;
   - archivos fuente y pruebas del área.
7. Verificar que el estado documentado coincide con GitHub. Si no coincide, corregir el estado antes de avanzar.

No empezar por una implementación nueva solo porque el usuario diga “continúa”. Primero identifica la tarea pendiente real y las decisiones vigentes.

## 2. Selección de tarea

- Escoge el siguiente trabajo no terminado en `IMPLEMENTATION_STATUS.md`.
- Comprueba dependencias y módulos existentes.
- Busca pruebas y contratos existentes para no duplicarlos.
- Si el requisito es ambiguo y cambia semántica financiera, privacidad, persistencia o UX crítica, pregunta antes de codificar.
- Para una tarea amplia, presenta un plan breve y divide en incrementos comprobables.

## 3. Ciclo de implementación

Para cada incremento:
1. Definir comportamiento y criterios de aceptación.
2. Crear/modificar pruebas primero (TDD).
3. Ejecutar prueba y confirmar que falla por la razón esperada.
4. Implementar el mínimo cambio.
5. Ejecutar pruebas enfocadas.
6. Ejecutar suite completa y compilación cuando sea posible.
7. Revisar diff, secretos, compatibilidad, migraciones y documentación.
8. Crear commit/PR atómico en rama correcta.
9. Verificar GitHub Actions en el SHA exacto.
10. Actualizar `IMPLEMENTATION_STATUS.md` y el cuerpo del PR.

No afirmar “aprobado” por haber enviado el cambio; esperar resultado de CI.

## 4. Coordinación de múltiples IAs (ChatGPT, Antigravity, Claude, Copilot, etc.)

GitHub es el punto de sincronización. No hay que asumir que una IA ve el contexto, terminal, archivos locales o sesión de otra.

- Antes de asignar trabajo, especificar rama, alcance, archivos permitidos, criterios y archivos que no debe tocar.
- Un solo agente debe ser responsable de una rama a la vez.
- Si trabajan en paralelo, usar ramas separadas y evitar solapamiento de archivos.
- Cada agente entrega PR, SHA, pruebas, limitaciones y decisiones pendientes.
- Revisar y comparar cambios antes de integrar.
- No pedir a dos agentes que editen simultáneamente `app.py`, contratos compartidos o el mismo módulo.
- No compartir credenciales, tokens ni datos sensibles en prompts o archivos del repo.
- El usuario es quien autoriza decisiones de negocio y merge a `main`.

### Plantilla de tarea para otro agente

```text
Proyecto: Orquestador
Lee primero AGENTS.md y los documentos enlazados en README.md.

Rama de trabajo: <branch>
Base: <base branch>
Objetivo: <resultado concreto>
Alcance permitido: <paths>
No tocar: <paths>
Decisiones aplicables: <D-IDs y SPEC-IDs>
Criterios de aceptación:
- <criterio observable>
- <prueba requerida>
Verificación:
- python -m compileall -q app.py core tests
- python -m unittest discover -s tests -v
Entrega:
- cambios en la rama indicada
- PR draft
- SHA y resultado de CI
- resumen de archivos modificados
- limitaciones y preguntas pendientes
No hacer merge ni modificar main.
```

## 5. Manejo de conflictos

Si código, documentación y decisiones difieren:
- El código indica lo que hoy ocurre, no necesariamente lo aprobado.
- Las decisiones aprobadas indican lo que debe ocurrir.
- Los tests son evidencia de comportamiento implementado, no sustituyen requisitos.
- Un PR abierto es propuesta, no integración.
- No arreglar una contradicción cambiando silenciosamente el requisito o test.
- Registrar el conflicto y pedir aprobación cuando afecta negocio o arquitectura.

## 6. Handoff al terminar una sesión

Actualizar:
- tarea completada y pendiente;
- rama, PR, base y SHA;
- archivos creados/modificados;
- pruebas exactas y resultado real;
- CI del SHA exacto;
- decisiones nuevas o dudas;
- riesgos conocidos.
La siguiente IA debe poder continuar desde esos datos sin reconstruir el historial conversacional.

### Último estado verificado

- PR #24 sigue abierto como borrador en `phase5/backup-restore`, basado en `phase5/history-workspace`.
- Head verificado: `e12a872ee38e419076de9eee8465ab0dcca3f84d`; sus dos checks de GitHub Actions finalizaron exitosamente.
- Incluye la página de respaldos, operaciones en segundo plano, verificación, restauración con confirmación y rollback del servicio.
- PRs #22 y #23 también siguen abiertos como borradores; sus checks actuales reportan éxito.
- No integrar ni modificar `main`. La auditoría de SPEC-01–SPEC-14 está en `IMPLEMENTATION_STATUS.md`; Gateway/orquestación modular y eliminación controlada siguen pendientes.
- El checkout Windows de esta sesión no encuentra Python en PATH, por lo que las validaciones locales deben repetirse en un entorno con Python; los checks CI del SHA arriba sí están verificados.

## 7. Definición de “terminado”

Una tarea no está terminada hasta que:
- satisface criterios de aceptación;
- pruebas apropiadas pasan;
- no introduce regresiones conocidas;
- documentación afectada está actualizada;
- PR describe alcance y limitaciones;
- CI se verifica cuando está configurado;
- estado real queda registrado.
