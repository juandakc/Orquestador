# ADR-003: IA opcional, agnóstica de proveedor y con frontera de privacidad

## Estado
Aceptada por el propietario del producto.

## Contexto
La IA aporta interpretación, planificación y redacción; sin embargo, la información empresarial puede ser sensible y no se debe depender de un proveedor específico ni de conectividad externa para funciones deterministas.

## Decisión
Implementar un AI Gateway con adaptadores intercambiables, modelos locales (Ollama) y proveedores externos opcionales. Cada operación que envíe datos fuera del entorno local requiere autorización explícita y contextual. Los agentes usan contratos estructurados y herramientas limitadas.

## Alternativas consideradas
- **Proveedor único obligatorio:** rechazado por dependencia y falta de control.
- **Envío automático a proveedor externo:** rechazado por privacidad.
- **LLM como motor de cálculo:** rechazado por no determinismo y riesgo de alucinación.
- **Ejecución de código arbitrario generado por modelo:** prohibida.

## Consecuencias
- Las funciones de ingestión, análisis, auditoría y reportes deben funcionar sin proveedor IA cuando no dependan de generación.
- La autorización debe ser por operación, no solo por configuración global.
- La UI explica el alcance de la transferencia antes de solicitar aprobación.
- Respuestas externas se tratan como datos no confiables y se validan.
