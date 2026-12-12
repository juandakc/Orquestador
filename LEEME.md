# Orquestador

Aplicación de escritorio PySide6 para analizar archivos empresariales y financieros desde una
conversación. Los proyectos, archivos administrados, mensajes, ejecuciones e informes se conservan
localmente para mantener el historial y la trazabilidad.

## Usar Orquestador

1. Abre la aplicación y adjunta un archivo Excel o CSV desde el chat.
2. Escribe qué necesitas analizar. Orquestador inspecciona el archivo y prepara una propuesta.
3. Resuelve solo las dudas sobre los datos que no se puedan validar automáticamente.
4. Revisa y aprueba el plan antes de ejecutar los cálculos deterministas y la auditoría.
5. Revisa los resultados. Si solicitas un informe, abre la vista previa y aprueba explícitamente
   su finalización.
6. Recupera trabajos anteriores desde **Más → Conversaciones recientes**. El historial de análisis
   y la configuración también están en **Más**.

La IA interpreta archivos y propone planes; no calcula indicadores. Los cálculos se realizan con el
motor determinista, y los informes verificados requieren una auditoría aprobada. Las capacidades no
implementadas no se ejecutan como si estuvieran disponibles. Los informes se guardan en la carpeta
administrada `~/.orquestador/reports` y utilizan la plantilla y el branding de la empresa
correspondiente; el branding de una empresa cliente no se aplica a la interfaz de Orquestador.

## IA y privacidad

- La aplicación registra actualmente solo el adaptador local Ollama. No hay proveedores externos
  conectados al arranque principal.
- Ollama se consulta en el equipo local. La interpretación puede recibir encabezados, perfiles
  deterministas y muestras acotadas; el planificador recibe metadatos y semánticas aprobadas, no las
  filas fuente.
- El Gateway conserva controles de autorización por operación para proveedores externos, pero no
  hay actualmente adaptadores externos ni una interfaz de consentimiento externo conectados.
- No hay streaming de respuestas. La experiencia conversacional guía las etapas reales de
  preparación, planificación, análisis auditado e informes; no pretende ser un chat general.
- Los cálculos se realizan en el equipo y el programa valida el plan antes de ejecutar operaciones.
  Los archivos originales no se modifican.

## Instalar y ejecutar

Instala los requisitos y ejecuta:

```powershell
py -3.14 -m pip install -r requirements.txt
py -3.14 app.py
```

Para habilitar planificación e interpretación con IA, instala Ollama, inicia el servicio local,
descarga un modelo compatible (por ejemplo, `ollama pull qwen2.5:7b`) y selecciónalo en
**Más → Configuración**. La preparación determinista y las herramientas disponibles siguen sujetas
a la configuración y capacidades del proyecto.

Para crear el ejecutable de Windows, ejecuta `crear_exe.bat`.

Los Excel `.xls` que son exportaciones HTML del ERP se pueden leer directamente. Si se trata de un
`.xls` binario antiguo que el importador no puede abrir, guárdalo desde Excel como `.xlsx`.

## AI Gateway

La arquitectura y sus límites están descritos en [docs/AI_GATEWAY.md](docs/AI_GATEWAY.md).
`AIDataInterpreter` propone significados para columnas y el sistema los valida con perfiles,
reglas semánticas y valores originales. Si la IA no está disponible, los resultados y decisiones
siguen limitados por las reglas deterministas; las interpretaciones ambiguas requieren revisión.

## Pruebas

```powershell
py -3.14 -m unittest discover -s tests
```
