# ADR-005: Identidad corporativa centralizada y aprobación de informes

## Estado
Aceptada por el propietario del producto.

## Contexto
La empresa usa una plantilla y logo definidos. Los informes deben mantener un estilo uniforme, independientemente del agente o formato que los genere.

## Decisión
Centralizar perfiles, logo, colores, tipografías, encabezados, pies, plantillas y versiones en branding. El perfil inicial es Marina Vital. Los generadores XLSX/PDF/PNG/JPG consumen ese perfil. Todo documento se produce primero como vista previa marcada como borrador y exige aprobación explícita para finalizar.

## Alternativas consideradas
- **Cada agente diseña su propio formato:** rechazado por inconsistencia.
- **Generar directamente informe final:** rechazado por falta de revisión humana.
- **Modificar plantilla original:** rechazado; se trabaja sobre copia.

## Consecuencias
- La marca se versiona y se incluye en la huella de la vista previa.
- Un cambio de marca, contenido o fuente invalida previews anteriores.
- La aprobación es un paso explícito; no debe inferirse de una llamada a generar.
- Overrides por tipo de informe requieren administración central autorizada.
