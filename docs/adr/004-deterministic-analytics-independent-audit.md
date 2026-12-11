# ADR-004: Cálculo determinista y auditoría independiente

## Estado
Aceptada por el propietario del producto.

## Contexto
Los informes financieros deben ser exactos, reproducibles y defendibles. Un modelo de lenguaje puede interpretar mal números o producir cifras plausibles pero incorrectas.

## Decisión
Separar tres responsabilidades:
1. IA: interpreta preguntas, sugiere planes/mappings y redacta con evidencia.
2. Motor analítico: calcula mediante reglas deterministas, Decimal y definiciones explícitas.
3. Auditor: verifica resultados mediante controles/recomputación independientes, conciliaciones e invariantes.

Solo resultados con auditoría reportable pueden pasar a BI/reportes finales.

## Alternativas consideradas
- **IA calcula y presenta:** rechazada.
- **Auditoría que solo repite el resultado del motor:** rechazada por falta de independencia.
- **Ocultar warnings:** rechazado; deben ser visibles.

## Consecuencias
- Los contratos llevan hashes, conteos, definiciones, filtros, moneda y linaje.
- Estados `failed` y `not_audited` bloquean entrega final.
- `passed_with_warnings` puede ser reportable con advertencias visibles.
- Los cambios de fuente o mapping invalidan resultados y previews derivados.
