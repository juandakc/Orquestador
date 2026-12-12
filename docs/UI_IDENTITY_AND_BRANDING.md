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

La identidad del producto es sobria, clara, accesible y consistente. El dashboard de Ollama es una referencia exclusivamente estética: superficies blancas, navegación lateral sencilla, selección gris clara, iconos lineales monocromáticos y jerarquía tipográfica discreta. Orquestador conserva su nombre y contenido, no incorpora marcas ni textos de Ollama, y adapta esa composición al análisis empresarial. Las acciones principales son negras, las secundarias blancas con borde gris y los estados reservan colores discretos para significado semántico.

La tipografía de interfaz prefiere SF Pro Text cuando está instalada; en Windows usa Segoe UI y, si no está disponible, la fuente general de Qt. La aplicación no empaqueta fuentes propietarias de Apple. Esta selección sigue la recomendación de priorizar la fuente del sistema y mantiene el fallback multiplataforma.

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

## Flujo de trabajo guiado

La ventana principal presenta un único recorrido secuencial, en lugar de exponer todas las áreas como navegación primaria:

1. Comenzar: seleccionar un trabajo existente o crear uno.
2. Archivos: agregar y seleccionar los datos del trabajo.
3. Revisar: inspeccionar el archivo, preparar el dataset y confirmar sus mappings.
4. Análisis: describir la solicitud y ejecutar el análisis.
5. Resultados: revisar la salida y el estado de auditoría antes de avanzar.
6. Informe: previsualizar y aprobar el entregable.
7. Finalizar: confirmar que el informe quedó registrado.

El encabezado muestra etapa, instrucción breve y progreso no interactivo. Las acciones «Atrás» y «Continuar» permanecen en el pie; «Continuar» solo se habilita cuando se cumplen las condiciones de la etapa, incluyendo la preparación confirmada, un resultado reportable y un informe disponible. Historial y Configuración permanecen accesibles en «Más» y se abren dentro de la misma ventana. No existe una barra lateral con todas las etapas.

El contenido del trabajo se guarda automáticamente en la base local, con un borrador activo versionado y un máximo de 512 KiB. Al reiniciar, se recuperan el proyecto, archivo, etapa y estado disponible de preparación/análisis/informe. El sistema no reconstruye una ejecución auditada guardada desde el borrador: si el progreso estaba en Resultados o Informe, vuelve a Análisis con la solicitud guardada, y la ejecución previa sigue disponible en Historial. Los fallos al leer o guardar el borrador muestran un mensaje seguro; no reemplazan los registros históricos ni los archivos administrados. «Iniciar otro trabajo» limpia solo el borrador activo.

El workspace central es desplazable y usa tokens compartidos de color, tipografía, márgenes y espaciado desde `ui/theme.py`. La ventana tiene un tamaño mínimo de 820 × 600 px; la preparación embebida comparte el área de trabajo y sus acciones usan el pie común. Esto es comportamiento responsive básico, no certificación para cada escala DPI o tamaño. Deben probarse las pantallas, tablas, formularios y estados vacíos con contenido largo y ventanas pequeñas.

## Consistencia de tablas y navegación

El recorrido principal no depende de iconos ni de una barra lateral; el progreso es informativo y no permite saltar etapas incompletas. Historial y Configuración se agrupan en el menú «Más». Los accesos de navegación de páginas secundarias conservan nombres accesibles.

Las tablas de análisis, BI, historial, respaldos y preparación comparten un comportamiento de lectura: filas alternadas, sin cuadrícula decorativa, encabezado vertical oculto y desplazamiento suave en ambos ejes. En ventanas estrechas, las columnas pueden desplazarse horizontalmente en lugar de comprimir el texto hasta volverlo ilegible.

## Mensajes y privacidad de la interfaz

La interfaz no muestra rutas absolutas ni detalles de excepciones operativas o internas. Los errores de validación conservan instrucciones útiles; los errores del sistema de archivos, persistencia y fallos inesperados se convierten en mensajes seguros y accionables. Los registros locales pueden conservar el tipo de error sin incluir el contenido de la excepción. Las pantallas de informes muestran el nombre del archivo, no su ruta administrada completa.



## Uso de las skills del repositorio

Las guías de `ui/skills/` son referencias de diseño y revisión, no una autorización para cambiar la arquitectura aprobada. Deben adaptarse a una aplicación de escritorio PySide6. No se incorporan React, CSS, frameworks web, Swift ni dependencias móviles por seguir ejemplos de esas guías.

En el repositorio, esas guías están actualmente en la rama `chore/ui-skills`, bajo `ui/skills/`; todavía no forman parte de esta rama de implementación. Se consultan como material de referencia sin asumir que ya están integradas en el código que se entrega. La integración de sus archivos al historial principal requiere una decisión separada y debe conservar sus avisos de licencia.

Las skills `apple-design`, `emil-design-eng`, `break-ui` y `prototype` orientan, respectivamente, los principios de interacción y claridad, el pulido visual, las pruebas con datos extremos y la exploración aislada de variantes. Los prototipos no se promueven a producción sin revisión.

## Matriz de revisión por pantalla

Estado de la revisión automatizada en la cadena de implementación PR #35–#42. Esta matriz registra cobertura y pendientes; no sustituye la validación manual de la aplicación ejecutándose en Windows.

| Etapa o sección | Cobertura automatizada disponible | Revisión manual pendiente |
|---|---|---|
| Comenzar | Creación/selección de trabajo, habilitación de avance y retención de selección al volver. | Revisar legibilidad con nombres largos y navegación por teclado. |
| Archivos | Importación, selección de archivo y gating de avance. | Probar CSV/XLSX/XLSM reales, listas largas y nombres extensos. |
| Revisar | Preparación embebida, confirmación de mappings y desbloqueo condicional de Análisis. | Probar hojas múltiples, encabezados extensos, tablas grandes y ventanas pequeñas. |
| Análisis y Resultados | Solicitud recuperable, opciones avanzadas plegadas, ejecución, auditoría y gating del informe. | Revisar tablas estrechas, solicitudes extensas, advertencias largas y repetición tras reanudar. |
| Informe y Finalizar | Datos de informe recuperables, aprobación, registro histórico y confirmación de salida. | Revisar informes con muchos indicadores, títulos largos y cada formato de salida. |
| Historial | Detalle de ejecución, SHA-256 y verificación de integridad antes de abrir un informe; disponible desde «Más». | Probar proyectos con muchos registros, nombres largos, informes ausentes y fallos del visor. |
| Configuración | Descubrimiento local de Ollama, validación de modelo, IA local desactivada y operaciones de respaldo/restauración; disponible desde «Más». | Probar ausencia de Ollama, catálogo grande, respaldos grandes, restauración real y cierre durante operaciones. |

### Pruebas manuales obligatorias antes de declarar terminada la interfaz

1. Ejecutar la aplicación en Windows con escalado DPI del 100 %, 125 % y 150 %.
2. Revisar tamaños de ventana de 820 × 600, 980 px de ancho y 1440 px; comprobar que las acciones del pie y el contenido desplazable sigan disponibles.
3. Recorrer con teclado todas las pantallas, formularios, tablas, diálogos, botones y estados de foco.
4. Confirmar con un lector de pantalla que los controles editables tienen nombres y contexto comprensibles.
5. Probar contenido vacío, una fila, muchas filas, nombres de archivo/proyecto largos, títulos largos y textos de advertencia extensos.
6. Completar el flujo de extremo a extremo: comenzar → importar → preparar → confirmar mappings → analizar → auditar → construir BI → previsualizar → aprobar → finalizar → consultar historial → respaldar y restaurar.
7. Confirmar que los originales no cambian y que las advertencias o errores no muestran rutas absolutas ni detalles internos.

**Criterio de cierre:** las pruebas automatizadas actuales respaldan los contratos y estados principales, pero la UI no debe declararse finalizada hasta completar esta revisión manual y registrar cualquier incidencia con su prueba de regresión.

## Regla de aceptación

Una prueba de separación debe demostrar que la interfaz conserva su tema e identidad de Orquestador independientemente del perfil corporativo, mientras que el generador de informes sigue recibiendo el perfil de cliente configurado.
