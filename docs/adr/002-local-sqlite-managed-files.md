# ADR-002: SQLite local y archivos administrados

## Estado
Aceptada por el propietario del producto.

## Contexto
V1 se ejecuta localmente, con una base de datos centralizada en modo single. Los archivos de trabajo pueden ser financieros y deben conservarse íntegros, identificables y recuperables.

## Decisión
Usar SQLite local con migraciones versionadas, foreign keys y transacciones. Copiar archivos fuente a un espacio administrado por proyecto, registrar metadatos, versión y SHA-256. Mantener el original intacto.

## Alternativas consideradas
- **Servidor SQL remoto:** no requerido para V1 y añadiría dependencia de red/operación.
- **Editar archivos originales:** rechazado por riesgo de corrupción y pérdida de evidencia.
- **Guardar solo rutas externas:** insuficiente para reproducibilidad si el usuario mueve o modifica archivos.

## Consecuencias
- La ruta administrada es la referencia operativa.
- El hash permite detectar cambios y verificar integridad.
- La base de datos y los archivos necesitan backup/restauración coordinados.
- El modo single no autoriza asumir concurrencia multiusuario.
