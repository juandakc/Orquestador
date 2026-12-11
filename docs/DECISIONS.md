# Registro de decisiones aprobadas

Este documento consolida decisiones confirmadas por el propietario del producto. Una IA no puede cambiarlas por conveniencia técnica. Si aparece una contradicción o una decisión que requiera revisión, debe proponerla y esperar aprobación.

## D-001 — Usuario y producto
**Estado:** Aprobada.  
Usuario principal: analista administrativo/financiero. Producto: asistente inteligente profesional para análisis empresarial/financiero, no ERP rígido ni demo académica.

## D-002 — Arquitectura de aplicación
**Estado:** Aprobada.  
Monolito modular, PySide6 y SQLite local. No microservicios en V1. UI desacoplada de lógica y servicios.

## D-003 — Persistencia y operación
**Estado:** Aprobada.  
SQLite centralizada en modo single. Archivos bajo carpeta administrada por proyecto. Registros locales estructurados. Sin telemetría automática. Actualizaciones manuales. Proveedores externos opcionales.

## D-004 — Privacidad externa
**Estado:** Aprobada.  
Autorización por cada operación que transfiera datos a un proveedor externo. No basta con que el proveedor esté configurado o conectado. El sistema debe explicar qué datos saldrán y por qué.

## D-005 — IA y autonomía
**Estado:** Aprobada.  
Arquitectura agnóstica de proveedor. Modelos locales y adaptadores externos gratuitos al inicio; compatibilidad futura con pagos. Modo approval. Los modelos interpretan, planifican y redactan con contratos; no ejecutan código arbitrario ni realizan cálculos financieros autoritativos.

## D-006 — Formatos
**Estado:** Aprobada.  
Entrada V1 CSV, XLSX, XLSM y tablas estructuradas derivadas. PDF e imágenes son salidas. Salidas: Excel, PDF, PNG y JPG. No prometer compatibilidad con cualquier Excel ni entrada XLS binario.

## D-007 — Finanzas y exactitud
**Estado:** Aprobada.  
Dinero usa Decimal. Redondeo centralizado/versionado. No usar float, no inventar reglas contables y no convertir inválidos en cero. No omitir filas sin evidencia y registro.

## D-008 — Calidad y confirmación semántica
**Estado:** Aprobada.  
La detección de hojas, encabezados, tipos, roles, mappings, relaciones y métricas presenta evidencia y confianza; las decisiones semánticas ambiguas requieren confirmación humana.

## D-009 — Auditoría
**Estado:** Aprobada.  
Auditoría separada del motor de cálculo, con recomputación/invariantes y linaje. Estados: `passed`, `passed_with_warnings`, `failed`, `not_audited`. Severidades: bloqueante, advertencia e informativa. Estados no reportables bloquean el informe final.

## D-010 — BI
**Estado:** Aprobada.  
Separar hecho, interpretación, hipótesis, recomendación y limitación. La evidencia es obligatoria. No convertir hipótesis en hechos ni generar recomendaciones sin soporte.

## D-011 — Identidad corporativa
**Estado:** Aprobada.  
Perfil inicial Marina Vital. Existe plantilla y logo definidos por la empresa. Estilo centralizado y consistente para todos los entregables. Personalizaciones autorizadas centralmente por tipo de informe. Vista previa obligatoria.

## D-012 — Estados de pago Marina Vital
**Estado:** Aprobada.  
Estados exactos: `Pagadas`, `Por Pagar`, `Pagos parciales`. `Todo` es filtro, no estado. No confundir con estado de factura o contable. Normalización limitada a variaciones triviales. No inventar equivalencias ambiguas.

## D-013 — Facturación
**Estado:** Aprobada.  
Preparar arquitectura para facturación; no construir funcionalidad de facturación en V1.

## D-014 — Backups, historial y eliminación
**Estado:** Aprobada.  
Backups automáticos periódicos y manuales, retención configurable, verificación y restauración. Historial permanente salvo eliminación autorizada. Eliminación exige confirmación y verificación de dependencias.

## D-015 — Workspace
**Estado:** Aprobada.  
Sidebar fijo, área principal y panel contextual. Navegación inicial: Inicio, Proyectos, Datos, Análisis, Informes, Historial y Configuración.

## D-016 — Entregables
**Estado:** Aprobada.  
XLSX, PDF, PNG y JPG; plantillas y estilo centralizados. Aprobación explícita para finalizar y entregar.

## D-017 — No integrar sin autorización
**Estado:** Aprobada como regla de trabajo.  
Trabajar con ramas y PRs en borrador. No modificar ni integrar a `main` sin autorización expresa.

## Decisiones aún no confirmadas

Los siguientes puntos no deben asumirse como reglas universales:
- Fórmula exacta de saldo pendiente para cualquier archivo/empresa.
- Tratamiento de anuladas, notas crédito, reversos y devoluciones.
- Moneda por defecto o conversiones.
- Reglas tributarias, contables y de reconocimiento de ingresos.
- Equivalencias no triviales entre estados.
- Políticas concretas de retención y calendario de backups.
- Umbrales de confianza para automatizar mappings.
- Proveedor/modelo externo definitivo.
- Despliegue, instalador y distribución final.

Cuando cualquiera de estos puntos afecte un resultado, pedir confirmación o mostrarlo como no resuelto.
