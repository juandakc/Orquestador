# Arquitectura consolidada

**Estilo:** monolito modular de escritorio.  
**Runtime principal:** Python.  
**UI:** PySide6.  
**Persistencia:** SQLite local.  
**Objetivo arquitectónico:** separar interpretación probabilística, cálculo determinista, auditoría independiente y presentación.

## 1. Vista de alto nivel

```mermaid
flowchart TD
    U[Analista] --> UI[Workspace PySide6]
    UI --> APP[ApplicationContext]
    APP --> PM[Gestión de proyectos y fuentes]
    PM --> ING[Ingestión y preparación]
    ING --> CONF[Confirmación de hoja, encabezado y mapping]
    CONF --> ORCH[Orquestación de análisis]
    ORCH --> AI[AI Gateway y agentes]
    ORCH --> ENG[Motor analítico determinista]
    ENG --> AUD[Auditor independiente]
    AUD --> BI[Business Intelligence]
    BI --> REP[Vista previa y generador de informes]
    REP --> OUT[XLSX / PDF / PNG / JPG]
    APP --> DB[(SQLite local)]
    PM --> FS[(Espacio administrado de archivos)]
    ORCH --> HIST[Historial y trazabilidad]
    HIST --> DB
```

La IA puede ayudar a entender preguntas, sugerir mappings y redactar explicaciones. No sustituye el cálculo ni la auditoría. El motor analítico no depende de que un proveedor IA esté disponible.

## 2. Capas y responsabilidades

### 2.1 Presentación — `ui/`
- PySide6.
- Sidebar fijo, área de trabajo, panel contextual.
- Presenta estado, datos, advertencias y solicitudes de confirmación.
- Captura acciones del usuario y llama servicios de aplicación.
- No contiene fórmulas financieras, SQL de negocio ni reglas de auditoría.
- No accede directamente a proveedores IA ni ejecuta cálculos críticos.

### 2.2 Composición de aplicación — `core/platform/application.py`
`ApplicationContext` compone y comparte servicios: rutas, base de datos, proyectos, archivos fuente, configuración, preparación, análisis, auditoría, BI y reportes. Es el punto de composición; evitar crear instancias paralelas de servicios con estado compartido.

### 2.3 Plataforma y persistencia — `core/platform/`
- `paths.py`: directorios administrados y rutas seguras.
- `database.py`: SQLite, migraciones, foreign keys, transacciones.
- `projects.py`: proyectos.
- `source_files.py`: registro, copia administrada, hash, versiones y metadatos.
- `runtime_config.py`: configuración local y controles.
- `work_history.py`: historial persistente de análisis y entregables aprobados.
- `backups.py`: snapshots locales, hashes, verificación, retención y restauración protegida (PR #24, aún abierto).
- Pendiente: eliminación controlada de proyectos/fuentes con confirmación y comprobación de dependencias.

SQLite es local y centralizada en modo single. No introducir un servidor de base de datos ni multiusuario en V1 sin aprobación.

### 2.4 Ingestión — `core/ingestion/`
Flujo:
1. Verificar archivo y calcular SHA-256.
2. Leer CSV/XLSX/XLSM preservando hojas, filas, valores, fórmulas y metadatos.
3. Detectar encabezados con evidencia/confianza; no asumir automáticamente si hay ambigüedad.
4. El usuario confirma hoja y fila de encabezado.
5. Construir dataset con identificadores estables de columnas y números de fila originales.
6. Perfilado: nulos, valores únicos, tipos observados, mezcla de tipos, rangos seguros.
7. Calidad: duplicados, filas vacías/irregulares, columnas vacías, fórmulas no evaluadas y dataset vacío.
8. Mapping semántico: nombre lógico, tipo, rol, moneda y confirmación humana.
9. Entregar estado de preparación y advertencias antes de habilitar análisis.

Módulos actuales:
- `reader.py`
- `headers.py`
- `dataset.py`
- `profiling.py`
- `quality.py`
- `semantic_mapping.py`
- `preparation.py`

No eliminar filas ni coercionar tipos semánticos silenciosamente. El lector nuevo no ofrece soporte a XLS binario.

### 2.5 Gateway y agentes IA — `core/ai/`, `core/agents/`, `core/orchestration/`
Contratos previstos:
- Gateway agnóstico con adaptador local (Ollama) y adaptadores externos intercambiables.
- Límites de tamaño, timeout, errores, validación estructurada y autorización por operación.
- No se transfieren datos al proveedor externo hasta mostrar y aprobar qué información se enviará.
- Orquestador gestiona dependencias, estados, aclaraciones, aprobaciones, cancelación, fallos y recuperación idempotente.
- Agentes especializados: analyst, planner, data, financial, management y report-writer.
- Los agentes producen propuestas y narrativas estructuradas con referencias a evidencia.
- No calculan totales financieros por su cuenta, no ejecutan herramientas arbitrarias ni escriben en la base de datos sin servicios autorizados.

Estos módulos están definidos en la arquitectura aprobada, pero su estado de implementación debe verificarse en el árbol y el plan; no asumir que están terminados.

### 2.6 Motor analítico — `core/analytics/`
- Cálculo determinista independiente de IA.
- Dinero con `Decimal`.
- Métricas explícitas (operación, columna, filtros, dimensiones).
- Filtros tipados y visibles.
- Conteos de filas totales/incluidas/excluidas conciliables.
- Totales generales identificados de forma distinta.
- Valores nulos/invalidos contabilizados; no se convierten silenciosamente en cero.
- Linaje a filas originales y hash de fuente.
- Versionar reglas de redondeo y semántica de métricas.

### 2.7 Auditoría independiente — `core/audit/`
- Componente separado del motor.
- Comprueba fuente/hash, conteos, métricas, dimensiones, filtros, linaje, moneda y invariantes.
- Recalcula o valida por una ruta independiente, evitando copiar ciegamente la misma lógica.
- Estados: `passed`, `passed_with_warnings`, `failed`, `not_audited`.
- Severidades: bloqueante, warning e info.
- Solo `passed` y `passed_with_warnings` pueden ser reportables, sujeto a advertencias visibles.
- Una salida modificada, incompleta o de otra fuente debe rechazarse.

### 2.8 BI — `core/business_intelligence/`
Consume exclusivamente resultados reportables con auditoría verificada que corresponde a la misma fuente, hash y cobertura. Conserva Decimal, moneda, dimensiones, conteos, filtros, advertencias y filas fuente.
Tipos de salida: hecho, interpretación, hipótesis, recomendación y limitación. No rellenar categorías con contenido inventado.

### 2.9 Marca y reportes — `core/branding/`, `core/reporting/`
- Perfil corporativo `marina_vital`.
- Logo y plantilla empresarial definidos centralmente.
- Plantillas/versiones/estilos administrados por branding.
- XLSX parte de copia de plantilla; no modifica el original.
- PDF, PNG y JPG conservan el mismo estilo.
- Moneda visible cuando fue confirmada.
- Preview siempre marcada como borrador.
- Aprobación explícita para finalizar.
- Hash de fuente, contenido, plantilla/marca y preview impide aprobar un preview obsoleto o manipulado.
- Los informes no se generan desde análisis no auditados.

## 3. Flujo funcional de extremo a extremo

```mermaid
sequenceDiagram
    actor A as Analista
    participant UI as PySide6
    participant P as Project/Source Service
    participant I as Ingestion
    participant M as Mapping
    participant O as Orchestrator
    participant E as Analytics Engine
    participant V as Independent Auditor
    participant B as BI
    participant R as Report Generator

    A->>UI: Crear proyecto e importar archivo
    UI->>P: Registrar copia administrada
    P-->>UI: source_id + SHA-256
    UI->>I: Leer y preparar fuente
    I-->>UI: Perfil, calidad, hojas y encabezados candidatos
    A->>UI: Confirmar hoja y encabezado
    UI->>I: Construir dataset
    I-->>UI: Dataset + linaje
    UI->>M: Proponer/confirmar mapping
    A->>UI: Confirmar significados y moneda
    UI->>O: Solicitar análisis
    O->>E: Calcular métricas deterministas
    E-->>O: Resultado + evidencia
    O->>V: Auditar de forma independiente
    V-->>O: Estado y hallazgos
    O->>B: Construir hechos/limitaciones auditados
    B-->>UI: BI reportable
    A->>UI: Solicitar vista previa
    UI->>R: Generar preview
    R-->>UI: Preview marcada como borrador
    A->>UI: Aprobar explícitamente
    UI->>R: Finalizar preview verificada
    R-->>A: Entregable final
```

## 4. Contratos entre módulos

- Los módulos se comunican mediante dataclasses/enum/contratos de dominio y servicios explícitos.
- Evitar importar la UI desde `core/`.
- Evitar que el motor analítico importe agentes o proveedor IA.
- Auditoría puede consumir contratos analíticos, pero no delega verificación al propio motor.
- BI consume resultado de workflow y auditoría verificada.
- Reporting consume BI reportable y perfil de marca versionado.
- Persistencia no debe aceptar instrucciones de negocio generadas por un LLM sin validación.
- Errores de dominio específicos; no convertir excepciones en resultados vacíos.

## 5. Persistencia y linaje

Cada fuente debe poder identificarse por:
- Proyecto.
- Nombre original y versión.
- Ruta relativa administrada.
- Tamaño, formato y fecha de registro.
- SHA-256.
- Estado de integridad.

Cada ejecución debe poder reconstruirse con:
- Identificador y hash de fuente.
- Hoja/fila de encabezado confirmadas.
- Dataset y mapping confirmados.
- Filtros y definiciones de métricas.
- Versión de cálculo y política decimal.
- Resultado y auditoría.
- Salida BI y advertencias.
- Versión de plantilla/marca, preview y aprobación.

No usar rutas absolutas del equipo del usuario como identidad persistente.

## 6. Seguridad

- Validar rutas y defenderse de symlinks/path traversal.
- Tratar archivos importados y respuestas externas como datos no confiables.
- Limitar tamaño/formatos y manejar archivos dañados.
- No ejecutar macros, fórmulas o código arbitrario importado.
- Proteger secretos; no guardarlos en Git ni logs.
- Redactar logs para no exponer contenido financiero sensible.
- Toda transferencia externa requiere autorización específica.
- Acciones destructivas requieren confirmación y revisión de dependencias.

## 7. Decisiones técnicas no autorizadas

No introducir sin aprobación:
- Microservicios, nube obligatoria, sincronización remota o multiusuario.
- Otra base de datos como reemplazo de SQLite.
- Envío de datos automático a proveedores.
- Reglas contables implícitas o una moneda por defecto.
- Eliminación automática de filas/duplicados.
- Ejecución de código escrito por un modelo.
- Cambios a identidad corporativa.
