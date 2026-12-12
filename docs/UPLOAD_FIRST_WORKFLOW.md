# Flujo principal: carga primero

El recorrido principal de Orquestador comienza con la carga de un archivo Excel o CSV.
La creación y selección de proyectos quedan como detalles internos de persistencia.

## Etapas

1. Cargar archivo: seleccionar o arrastrar un archivo admitido.
2. Revisar archivo: comprobar la hoja recomendada y una vista previa real. La fila de encabezado
   y los mappings se proponen automáticamente; se pide confirmación solo cuando la detección es
   ambigua. El rango de filas se detecta hasta el último registro con contenido; las filas vacías
   intermedias se conservan y las vacías finales se señalan, sin modificar el archivo fuente.
   Las opciones de perfilado, calidad y mappings quedan disponibles en «Opciones avanzadas».
3. Preparar datos: validar los mappings confirmados y revisar el estado de calidad antes del análisis.
4. Definir análisis: describir la necesidad en lenguaje natural o usar el análisis manual avanzado.
5. Revisar plan: revisar indicadores, dimensiones, filtros, comparaciones, visualizaciones y supuestos.
6. Resultados y auditoría: distinguir resultados verificados, advertencias y fallos de auditoría.
7. Informe: construir hechos auditados, revisar una vista previa y aprobar el informe final.

La ventana conserva un botón principal contextual «Continuar» y «Atrás» cuando corresponde.
Historial y Configuración están disponibles desde «Más» y no compiten como punto de entrada.

## Gating

No se puede preparar datos sin una fuente seleccionada.
No se puede continuar con mappings no validados.
No se ejecuta un plan que incluya capacidades futuras o aclaraciones pendientes.
No se construyen informes desde resultados no reportables.
El informe final requiere una vista previa abierta y aprobación explícita.
