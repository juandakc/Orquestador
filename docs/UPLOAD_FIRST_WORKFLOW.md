# Flujo guiado principal de Orquestador

## Objetivo de experiencia

Orquestador es una herramienta de análisis empresarial, no un gestor de proyectos que obliga al usuario a organizar carpetas antes de trabajar. El primer paso visible siempre es incorporar la información que desea analizar.

El trabajo completo se realiza en una sola ventana principal. El usuario avanza con una única acción primaria contextual («Continuar») y puede regresar a la fase anterior. La barra de progreso explica dónde está; no debe obligarlo a navegar por Inicio, Proyectos, Datos, Análisis o Informes para descubrir qué hacer.

La separación interna en páginas y servicios es una decisión de implementación. No debe trasladarse como complejidad de navegación al usuario.

## Siete etapas visibles

1. **Cargar archivo**
   - Arrastrar o seleccionar CSV, XLSX o XLSM.
   - No pedir nombre ni descripción de proyecto.
   - Crear internamente el espacio persistente y registrar una copia administrada con SHA-256.
   - Nunca modificar el archivo original.

2. **Revisar estructura**
   - Inspeccionar hojas, dimensiones y candidatos de encabezado.
   - Mostrar evidencia y sugerencias, no tomar decisiones ambiguas en silencio.
   - El botón principal genera la vista previa con la hoja y fila confirmadas.

3. **Preparar datos**
   - Mostrar perfilado, hallazgos de calidad y asignaciones semánticas.
   - El usuario confirma los significados de columnas, tipos, roles y moneda cuando aplique.
   - Si cambia una asignación después de confirmarla, exigir nueva confirmación.
   - El botón principal confirma y continúa; no duplicar esta acción dentro del panel.

4. **Definir análisis**
   - El usuario expresa en lenguaje natural qué quiere conocer.
   - La IA propone fuente, campos, dimensiones, indicadores, filtros, períodos, comparaciones, visualizaciones, estructura, supuestos y preguntas.
   - No enviar filas ni contenido financiero a proveedores externos sin autorización específica.
   - Si no hay proveedor IA, mantener el análisis manual disponible sin inventar una propuesta automática.

5. **Revisar plan**
   - Mostrar la propuesta y sus supuestos, limitaciones, preguntas y capacidades.
   - El usuario debe aprobar explícitamente un plan ejecutable.
   - Una propuesta con preguntas sin resolver o capacidades no implementadas no se puede ejecutar.
   - Si cambia la solicitud, invalidar el plan anterior y volver a la etapa de definición.

6. **Resultados y auditoría**
   - Mostrar los resultados calculados por el motor determinista y el estado de auditoría independiente.
   - Diferenciar advertencias y fallos; nunca permitir que resultados fallidos/no auditados se presenten como verificados.
   - Permitir continuar al informe solo cuando el resultado sea reportable.
   - La configuración manual avanzada permanece disponible, pero no domina la pantalla inicial.

7. **Informe**
   - Construir BI desde resultados auditados.
   - Generar y abrir una vista previa de borrador.
   - Exigir aprobación explícita antes de finalizar el entregable.
   - Conservar la relación con la fuente, hash, análisis, auditoría, plantilla y versión de marca.

## Interacción y navegación

- Una ventana principal y un único botón primario global, cuyo texto y acción cambian según la etapa.
- «Atrás» vuelve a la fase anterior sin perder decisiones válidas.
- Los controles específicos de una fase no deben duplicar el botón primario global.
- Opciones manuales y ajustes avanzados se mantienen disponibles, pero colapsados inicialmente.
- Historial y Configuración son herramientas secundarias dentro de «Más»; al volver, se restaura la fase exacta del trabajo.
- No exponer Inicio/Proyectos como destinos alternativos que compitan con el flujo principal.
- El identificador interno de proyecto se conserva para trazabilidad y persistencia, pero no se convierte en una tarea del usuario.

## Límite funcional explícito

La ejecución analítica actual utiliza una fuente seleccionada por análisis. La interfaz no debe combinar archivos automáticamente ni simular relaciones. Si el usuario necesita cruzar libros o archivos distintos, se requiere una definición explícita de relaciones, cardinalidad y validación antes de calcular.

## Criterios de aceptación

- La primera pantalla permite cargar un archivo; nunca solicita nombre o descripción del proyecto.
- La aplicación presenta siete etapas comprensibles dentro de una misma ventana.
- El avance principal se controla con un único botón contextual.
- Inspección y mappings son fases distintas; las confirmaciones no se duplican.
- El prompt de análisis es la entrada principal de la fase de definición; la configuración manual es secundaria.
- El plan de IA debe revisarse y aprobarse antes de ejecutar.
- Los resultados fallidos o no auditados no habilitan el informe final.
- El informe exige vista previa abierta y aprobación explícita.
- Las herramientas secundarias no hacen perder la fase actual.
- Las pruebas automatizadas cubren los cambios de etapa, las acciones habilitadas y los bloqueos por falta de confirmación.
- La revisión visual manual en Windows sigue siendo necesaria antes de aceptar el diseño.
