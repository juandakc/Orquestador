# ADR-001: Monolito modular de escritorio

## Estado
Aceptada por el propietario del producto.

## Contexto
Orquestador es una aplicación V1 local para un analista administrativo/financiero. Requiere UI de escritorio, procesamiento de archivos, cálculos deterministas, auditoría, reportes y uso opcional de IA. Microservicios, despliegue distribuido y operación multiusuario aumentarían complejidad sin responder a una necesidad aprobada.

## Decisión
Usar un monolito modular Python con PySide6 y un `ApplicationContext` que compone servicios desacoplados. Mantener límites entre UI, dominio, ingestión, IA, orquestación, análisis, auditoría, BI, reportes y persistencia.

## Alternativas consideradas
- **Microservicios:** rechazados para V1 por complejidad operativa y falta de necesidad multiusuario/distribuida.
- **Aplicación web:** no seleccionada; la decisión aprobada es escritorio local.
- **Lógica concentrada en UI:** rechazada porque duplica reglas y dificulta pruebas.

## Consecuencias
- Puede probarse lógica de dominio sin iniciar UI.
- Los módulos comparten proceso, pero no deben compartir responsabilidades.
- `core/` no debe depender de `ui/`.
- La separación debe mantenerse mediante contratos y pruebas.
