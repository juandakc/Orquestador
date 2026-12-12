# Flujo inicial de Orquestador: carga primero

## Objetivo de experiencia

El usuario abre Orquestador para analizar información, no para administrar proyectos. Por eso, la primera acción visible es cargar una fuente; la aplicación crea el contenedor persistente interno automáticamente.

## Recorrido principal actual

1. **Cargar información:** seleccionar un archivo CSV, XLSX o XLSM desde el explorador o arrastrarlo a la zona de carga.
2. **Revisar información:** al continuar, la revisión se despliega dentro de la misma ventana principal (no abre una ventana modal). Se inspecciona el archivo, se presentan las hojas y candidatos de encabezado y se solicita confirmar las decisiones semánticas que no pueden inferirse con seguridad mediante una sola confirmación explícita de las asignaciones revisadas. Cuando existe una sola hoja, se preselecciona; también se propone la fila de encabezado mejor puntuada, sin construir la vista previa ni confirmar decisiones automáticamente.
3. **Definir análisis:** una vez validada la preparación, se abre el espacio de solicitud de análisis.
4. **Resultados e informe:** se muestran resultados auditados y se permite generar y aprobar el entregable.

El pie de la ventana contiene la navegación Atrás/Continuar y marca cuatro momentos: Cargar información, Revisar información, Definir análisis y Resultados e informe. Historial y Configuración son accesos secundarios dentro de «Más».

## Persistencia interna

Al importar el primer archivo, `FilesPage` utiliza `ProjectService` para crear un espacio de trabajo con un nombre derivado del archivo. El nombre y la descripción no se solicitan al usuario. `SourceFileService` registra una copia administrada y conserva el original externo sin modificarlo.

El identificador interno de proyecto continúa siendo necesario para asociar fuentes, análisis e informes en SQLite y mantener la trazabilidad. Este detalle no forma parte del flujo visible.

## Límite funcional explícito

La ejecución analítica actual utiliza una fuente seleccionada por análisis. La interfaz permite seleccionar un archivo por vez y no combina varias fuentes automáticamente. Si el usuario necesita relacionar libros o archivos distintos, eso requiere un flujo explícito de relaciones y validación de cardinalidad; no se debe simular una unión.

## Verificación

Las pruebas de `tests/test_upload_first_workflow.py` cubren el inicio en la carga, la creación interna del espacio de trabajo, la validación de extensión, la importación por arrastre y la habilitación de Continuar. Las pruebas del shell cubren la navegación entre etapas. La revisión visual manual debe realizarse en Windows con archivos reales antes de aceptar el cambio.
