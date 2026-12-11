# Identidad visual de Orquestador y branding de clientes

## Decisión

Orquestador mantiene una identidad visual propia, independiente de las empresas cuyos datos analiza. El branding corporativo de un cliente solo se aplica a los entregables que se generan para ese cliente.

Esta separación es una regla arquitectónica, no una preferencia de presentación.

## Identidad del producto

La aplicación de escritorio PySide6 utiliza su propio sistema de diseño centralizado en `ui/theme.py`. Este sistema define la paleta, tipografía de interfaz, jerarquía, superficies, navegación, estados y componentes visuales de Orquestador.

En esta cadena de implementación, el arranque registra tanto el nombre de aplicación como el nombre de organización de Qt como `Orquestador`. Ningún perfil de cliente debe cambiar esa identidad ni los espacios de configuración del producto.

El antiguo formulario de escritorio específico de Marina Vital fue retirado de `app.py`; el punto de entrada ya no define una segunda ventana ni un worker de informes paralelo. La marca del cliente se mantiene únicamente en los servicios de generación de entregables.

La ventana principal y sus elementos de navegación no deben:
- Cargar el logo, los colores, las tipografías o las plantillas de un cliente.
- Depender de `BrandProfile`, `BrandStyle` o de la configuración de branding de un proyecto.
- Cambiar su apariencia al cambiar la empresa o el perfil corporativo seleccionado.

La identidad del producto debe ser sobria, clara, accesible y consistente. La inspiración Apple Design se interpreta como principios de claridad, respuesta inmediata, control del usuario, consistencia espacial y simplicidad; no como copia literal de componentes ni como adopción de tecnologías web.

## Branding de clientes

El módulo `core.branding` administra perfiles corporativos y activos utilizados por los generadores de informes. Cada perfil puede definir logo, plantilla, colores, tipografías y ajustes autorizados por tipo de entregable.

El perfil inicial de Marina Vital es un caso de cliente, no la identidad de Orquestador. Sus activos y estilos solo deben aparecer en los informes y documentos generados bajo ese perfil.

Cambiar de perfil corporativo puede cambiar:
- Logo y encabezados del entregable.
- Tipografías, colores y estilos del documento.
- Plantillas y formatos de salida.
- Personalizaciones permitidas por tipo de informe.

Cambiar de perfil corporativo no puede cambiar:
- Tema, logo o navegación de la aplicación.
- Tipografía y componentes de la interfaz.
- Distribución de ventanas o comportamiento de los controles.

## Criterios de diseño de interfaz

La interfaz se implementa en PySide6 y debe:
- Adaptarse al redimensionamiento de la ventana y al escalado DPI.
- Mantener jerarquía visual clara y consistencia entre pantallas.
- Aplicar proximidad, similitud, continuidad, figura-fondo y agrupación Gestalt para reducir esfuerzo cognitivo.
- Priorizar contenido y acciones relevantes, evitando textos decorativos o redundantes.
- Dar respuesta inmediata y estados visibles de carga, éxito, advertencia y error.
- Mantener navegación predecible, controles accesibles y tamaños de interacción adecuados.
- Usar movimiento solo cuando explique una transición o ayude a orientar; respetar la preferencia de movimiento reducido cuando esté disponible.
- Resistir datos largos, vacíos, extremos y tablas con muchas filas sin perder legibilidad ni acceso a acciones.

## Comportamiento responsive implementado en el shell

La ventana principal aplica estos puntos de adaptación en función del ancho disponible:

- Desde 1240 px: muestra navegación completa, workspace y panel contextual.
- Entre 980 px y 1239 px: oculta el panel contextual para priorizar el área de trabajo.
- Por debajo de 980 px: reduce la barra lateral a navegación con iconos, oculta el pie y sustituye el nombre de producto por un monograma; conserva tooltips y nombres accesibles. También oculta el resumen de proyecto de la barra superior.
- El tamaño mínimo inicial de la ventana es 860 × 600 px.
- El workspace está contenido en un área desplazable, con desplazamiento vertical y horizontal cuando el contenido lo requiere.
- El diálogo de preparación permite desplazamiento del contenido, mantiene las acciones principales fuera del área desplazable y admite un tamaño mínimo de 760 × 560 px.

Estos puntos son el primer nivel de adaptación del shell, no una certificación de que todas las pantallas estén terminadas para cualquier tamaño o densidad DPI. Cada pantalla y sus tablas, formularios y estados vacíos deben seguir pasando pruebas con contenido largo y ventanas pequeñas.

## Consistencia de tablas y navegación

Los accesos de navegación conservan etiquetas e iconos en el modo amplio. En modo compacto, muestran iconos reconocibles, tooltips y nombres accesibles para tecnologías de asistencia; no se sustituyen por abreviaturas ambiguas.

Las tablas de análisis, BI, historial, respaldos y preparación comparten un comportamiento de lectura: filas alternadas, sin cuadrícula decorativa, encabezado vertical oculto y desplazamiento suave en ambos ejes. En ventanas estrechas, las columnas pueden desplazarse horizontalmente en lugar de comprimir el texto hasta volverlo ilegible.

## Mensajes y privacidad de la interfaz

La interfaz no muestra rutas absolutas ni detalles de excepciones operativas o internas. Los errores de validación conservan instrucciones útiles; los errores del sistema de archivos, persistencia y fallos inesperados se convierten en mensajes seguros y accionables. Los registros locales pueden conservar el tipo de error sin incluir el contenido de la excepción. Las pantallas de informes muestran el nombre del archivo, no su ruta administrada completa.



## Uso de las skills del repositorio

Las guías de `ui/skills/` son referencias de diseño y revisión, no una autorización para cambiar la arquitectura aprobada. Deben adaptarse a una aplicación de escritorio PySide6. No se incorporan React, CSS, frameworks web, Swift ni dependencias móviles por seguir ejemplos de esas guías.

En el repositorio, esas guías están actualmente en la rama `chore/ui-skills`, bajo `ui/skills/`; todavía no forman parte de esta rama de implementación. Se consultan como material de referencia sin asumir que ya están integradas en el código que se entrega. La integración de sus archivos al historial principal requiere una decisión separada y debe conservar sus avisos de licencia.

Las skills `apple-design`, `emil-design-eng`, `break-ui` y `prototype` orientan, respectivamente, los principios de interacción y claridad, el pulido visual, las pruebas con datos extremos y la exploración aislada de variantes. Los prototipos no se promueven a producción sin revisión.

## Matriz de revisión por pantalla

Estado de la revisión automatizada en la cadena de implementación PR #35–#42. Esta matriz registra cobertura y pendientes; no sustituye la validación manual de la aplicación ejecutándose en Windows.

| Pantalla | Cobertura automatizada disponible | Revisión manual pendiente |
|---|---|---|
| Inicio | Navegación, métricas y estado de proyecto desde el shell. | Verificar jerarquía visual y tarjetas con nombres/datos extensos. |
| Proyectos | Etiquetas persistentes, nombres accesibles, creación y estado vacío. | Revisar distribución en 860 × 600 px, navegación por teclado y nombres muy largos. |
| Datos | Estado sin proyecto, lista de fuentes, importación protegida, tooltips de nombres largos y diálogo de preparación desplazable. | Probar CSV/XLSX/XLSM reales, hojas múltiples, encabezados extensos y tablas grandes. |
| Análisis | Bloqueo sin dataset preparado, planificación IA revisable, etiqueta accesible de solicitud, filtros, métricas, cálculo y auditoría. | Revisar tablas dinámicas estrechas, muchas métricas/filtros, solicitudes extensas y advertencias largas. |
| Informes | Bloqueo sin análisis auditado, hechos/limitaciones, vista previa, apertura y aprobación explícita; cambiar formato invalida la vista previa. | Revisar informes con muchos indicadores, títulos largos y cada formato de salida en escritorio. |
| Historial | Estado sin proyecto y sin actividad, detalle de ejecución, SHA-256 y verificación de integridad antes de abrir un informe. | Probar proyectos con muchos registros, nombres largos, informes ausentes y fallos del visor del sistema. |
| Configuración | Descubrimiento local de Ollama, validación de modelo, IA local desactivada, estados de error y operaciones de respaldo/restauración. | Probar ausencia de Ollama, catálogo grande, respaldos grandes, restauración real y cierre durante operaciones. |

### Pruebas manuales obligatorias antes de declarar terminada la interfaz

1. Ejecutar la aplicación en Windows con escalado DPI del 100 %, 125 % y 150 %.
2. Revisar tamaños de ventana de 860 × 600, 980 px de ancho, 1239 px, 1240 px y 1440 px.
3. Recorrer con teclado todas las pantallas, formularios, tablas, diálogos, botones y estados de foco.
4. Confirmar con un lector de pantalla que los controles editables tienen nombres y contexto comprensibles.
5. Probar contenido vacío, una fila, muchas filas, nombres de archivo/proyecto largos, títulos largos y textos de advertencia extensos.
6. Completar el flujo de extremo a extremo: importar → preparar → confirmar mappings → analizar → auditar → construir BI → previsualizar → aprobar → consultar historial → respaldar y restaurar.
7. Confirmar que los originales no cambian y que las advertencias o errores no muestran rutas absolutas ni detalles internos.

**Criterio de cierre:** las pruebas automatizadas actuales respaldan los contratos y estados principales, pero la UI no debe declararse finalizada hasta completar esta revisión manual y registrar cualquier incidencia con su prueba de regresión.

## Regla de aceptación

Una prueba de separación debe demostrar que la interfaz conserva su tema e identidad de Orquestador independientemente del perfil corporativo, mientras que el generador de informes sigue recibiendo el perfil de cliente configurado.
