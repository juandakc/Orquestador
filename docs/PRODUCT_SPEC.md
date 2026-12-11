# Especificación del producto — Orquestador

**Estado:** baseline aprobado por el propietario del producto.  
**Versión documental:** 1.0 (consolidación de decisiones aprobadas).  
**Idioma de trabajo y UI:** español, salvo identificadores técnicos.  
**Audiencia principal:** analista administrativo/financiero.

## 1. Visión

Orquestador es un asistente inteligente profesional que permite analizar información empresarial y financiera a partir de archivos estructurados, incluso cuando sus formatos y nombres de columnas varían. Debe ayudar a comprender datos, preparar análisis, ejecutar cálculos confiables, detectar inconsistencias y producir informes listos para revisión y uso empresarial.

No es un ERP rígido, ni un chatbot que calcula por intuición, ni una aplicación que prometa entender automáticamente cualquier archivo.

## 2. Problema y usuario

El usuario principal es un analista administrativo/financiero que trabaja con información operativa, comercial, financiera, cartera y gestión. Puede recibir libros con varias hojas, encabezados irregulares, celdas vacías, tipos mixtos, duplicados, fórmulas, distintas convenciones y semántica propia de la empresa.

El sistema debe adaptarse al archivo y a la pregunta del analista sin asumir significados que no estén respaldados por evidencia.

## 3. Resultados esperados

1. Incorporar fuentes sin alterar originales.
2. Mostrar estructura, calidad, ambigüedades y limitaciones.
3. Acordar con el usuario hoja, encabezado, tipos, roles, significados y equivalencias.
4. Definir y ejecutar métricas reproducibles.
5. Verificar de forma independiente cálculos y linaje.
6. Producir hechos, interpretaciones, hipótesis y recomendaciones claramente diferenciados.
7. Entregar informes corporativos con vista previa y aprobación.
8. Permitir repetir, revisar y auditar cada ejecución.

## 4. Principios no negociables

- No inventar cifras, relaciones, campos, moneda, fechas, estados o explicaciones.
- No convertir faltantes, errores o datos inválidos en cero sin regla explícita.
- No eliminar filas silenciosamente; cada inclusión/exclusión debe ser explicable.
- Preservar el origen y linaje hasta las filas fuente.
- Separar interpretación probabilística de cálculo determinista.
- Separar motor de análisis y auditoría independiente.
- No reportar resultados fallidos o no auditados como verificados.
- Toda advertencia relevante debe ser visible.
- Reproducibilidad: mismas fuentes, mappings, filtros, definiciones y versiones deben producir el mismo resultado.
- Seguridad y privacidad por defecto local.

## 5. Alcance de V1

### Incluido
- Workspace de escritorio PySide6.
- Gestión de proyectos y archivos fuente.
- Entrada: CSV, XLSX, XLSM y tablas estructuradas derivadas de esos formatos.
- Inspección de libros, hojas, filas, columnas, encabezados, fórmulas y calidad.
- Mapeo semántico confirmado por usuario.
- Análisis descriptivo, financiero y multidimensional.
- Auditoría y conciliación independiente.
- BI: administración, finanzas, comercial, cartera y operaciones según los datos disponibles.
- Proyecciones con método, supuestos, horizonte y limitaciones explícitos.
- Informes XLSX, PDF, PNG y JPG.
- Identidad corporativa centralizada y vista previa obligatoria.
- Persistencia local, historial, respaldos, restauración y eliminación controlada.
- IA opcional para interpretación, planificación, explicación y redacción bajo contratos estructurados.

### Fuera de V1 o preparado para después
- Facturación funcional: solo preparar arquitectura.
- Multiusuario, operación distribuida y despliegue cloud como modo principal.
- Dependencia obligatoria de modelos pagos.
- Telemetría automática o envío remoto de datos.
- Ejecución de código arbitrario generado por IA.
- Promesa de compatibilidad universal con cualquier Excel.
- Soporte de entrada PDF e imágenes; son formatos de salida en V1.

## 6. Entradas y salidas

**Entradas V1:** CSV, XLSX, XLSM. XLS binario no está soportado por el lector nuevo salvo que una implementación posterior lo apruebe y pruebe. La aceptación de una extensión no garantiza que todo archivo sea legible: errores, cifrado, macros, fórmulas, formatos dañados y límites deben comunicarse.

**Salidas:** XLSX, PDF, PNG y JPG.

## 7. Experiencia de usuario

Interacción híbrida:
- Conversación libre para expresar preguntas y objetivos.
- Flujos guiados para decisiones que necesitan estructura o confirmación.
- El usuario puede revisar fuentes, mappings, filtros, métricas, advertencias y vista previa.
- La UI usa sidebar fijo, área principal y panel contextual.
- La interfaz se desacopla de lógica de negocio y servicios.

Autonomía: modo approval. El sistema puede planear y ejecutar pasos reversibles y autorizados; pide aprobación ante ambigüedad, operaciones sensibles, eliminación, cambios de datos o transferencia externa.

## 8. Seguridad y privacidad

- SQLite local, modo single.
- Archivos en carpeta administrada por proyecto.
- No modificar archivos originales.
- Logs locales estructurados; no telemetría externa automática.
- Proveedores IA externos opcionales e intercambiables.
- Cada operación que transfiera datos a un proveedor externo requiere autorización explícita.
- Los modelos no acceden libremente al sistema operativo ni ejecutan código arbitrario.
- Archivos y contenido externo son datos no confiables.
- Backups automáticos/manuales con retención configurable, verificación y restauración.
- Eliminación con confirmación y comprobación de dependencias.

## 9. Precisión financiera

- `Decimal` obligatorio para dinero.
- Prohibido usar `float` en cálculo o presentación financiera.
- Política central de redondeo versionada.
- Moneda explícita, nunca inferida solo por símbolo.
- Conversiones entre monedas requieren tasa, fecha, fuente y aprobación/regla documentada.
- No inferir fórmulas de saldo, abonos, impuestos, anulaciones o estados si la regla no fue confirmada.
- Los valores inválidos se reportan como tales; no se descartan ni convierten a cero silenciosamente.

## 10. BI y narrativa

Los resultados distinguen:
- **Hecho:** valor calculado y auditado con linaje.
- **Interpretación:** lectura contextual derivada de hechos, con razonamiento y límites.
- **Hipótesis:** explicación posible que requiere validación.
- **Recomendación:** acción sugerida con evidencia, supuestos y riesgos.
- **Limitación:** advertencia, faltante, exclusión, incertidumbre o alcance no cubierto.

La capa BI no debe inventar recomendaciones ni interpretaciones. Si faltan datos, debe explicitarlo y pedir aclaración.

## 11. Informes e identidad corporativa

Perfil inicial: Marina Vital. La empresa dispone de plantilla, logo y formato definidos. Todos los entregables deben mantener una identidad única y coherente:
- logo, colores, tipografía, encabezados, pies y estructura.
- plantillas y estilos centralizados y versionados.
- personalizaciones solo por administrador central y por tipo de informe, sin romper consistencia.
- agentes redactores no inventan diseños.
- vista previa marcada como borrador.
- aprobación obligatoria antes de emitir el artefacto final.
- conservar fuente, hash, auditoría, versión de marca, contenido y hash de vista previa.

## 12. Reglas de estados de pago de Marina Vital

Catálogo confirmado:
- `Pagadas`
- `Por Pagar`
- `Pagos parciales`

`Todo` es un filtro de consulta, no un estado persistido. No confundir estado de pago con estado de factura ni estado contable. Normalizar diferencias triviales de espacios/mayúsculas; no inferir equivalencias ambiguas.

No se ha aprobado como regla universal una fórmula como `Por Pagar = Total - Abono`, ni una exclusión universal de anuladas. No codificar ninguna de ellas como regla general sin especificación de negocio.

## 13. Criterios de aceptación globales

- Ningún resultado financiero se presenta sin definición, fuente y linaje.
- Cualquier exclusión o advertencia puede explicarse y rastrearse.
- La auditoría puede rechazar un resultado manipulado, incompleto o inconsistente.
- Un cambio en fuente, mapping, filtro, métrica, cálculo, auditoría o marca invalida una vista previa previa.
- Un proveedor externo nunca recibe datos sin autorización explícita.
- Las funciones locales básicas siguen disponibles sin proveedor IA.
- Los errores no provocan pérdida silenciosa de información.
- El historial y la configuración pueden respaldarse y restaurarse.
- La UI no contiene reglas financieras duplicadas.

## 14. Especificaciones modulares aprobadas

El producto se descompuso en 14 contratos:

| ID | Especificación | Responsabilidad |
|---|---|---|
| SPEC-01 | security-config | Seguridad, privacidad, configuración segura |
| SPEC-02 | data-ingestion | Lectura y preservación de fuentes |
| SPEC-03 | data-intelligence | Perfilado, calidad, detección de estructura y semántica |
| SPEC-04 | ai-gateway | Proveedores locales/externos, autorización y contratos |
| SPEC-05 | agent-orchestrator | Planificación, dependencias, aprobaciones, errores y recuperación |
| SPEC-06 | specialized-agents | Analyst, planner, data, financial, management y report-writer |
| SPEC-07 | analytics-engine | Cálculo determinista, Decimal, métricas, filtros y linaje |
| SPEC-08 | audit-engine | Verificación independiente, conciliaciones e invariantes |
| SPEC-09 | business-intelligence | Hechos, interpretaciones, hipótesis, recomendaciones y limitaciones |
| SPEC-10 | report-generator | XLSX/PDF/PNG/JPG, plantilla, preview y aprobación |
| SPEC-11 | workspace | UI PySide6 desacoplada |
| SPEC-12 | work-management | Proyectos, historial, backups, recuperación y eliminación |
| SPEC-13 | runtime-config | Configuración, proveedores, privacidad y actualización |
| SPEC-14 | system-integration | Composición, ciclo de vida, errores y flujos end-to-end |

Las especificaciones detalladas pueden ampliarse en documentos por módulo. Este índice no autoriza a saltarse las reglas ni a inventar contratos ausentes.

## 15. Regla para cambios de alcance

Cualquier requisito nuevo debe registrarse con motivación, impacto, riesgos, módulos afectados, criterios de aceptación y aprobación del propietario antes de implementarse. Actualizar primero esta especificación/decisión y después el código.
