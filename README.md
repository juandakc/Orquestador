# Orquestador

**Asistente inteligente para análisis empresarial y financiero con evidencia, auditoría y entregables corporativos.**

Orquestador ayuda a un analista administrativo/financiero a importar archivos, comprender su estructura, confirmar su significado, analizar datos, verificar resultados y generar informes profesionales.

> **Principio central:** la IA interpreta y coordina; el motor analítico calcula; el auditor verifica; los informes presentan únicamente resultados reportables y trazables.

## Antes de trabajar en este repositorio

Lee primero [AGENTS.md](AGENTS.md). Contiene las reglas obligatorias para cualquier agente humano o de IA.

La documentación de continuidad está en:
- [Especificación del producto](docs/PRODUCT_SPEC.md)
- [Decisiones aprobadas](docs/DECISIONS.md)
- [Arquitectura](docs/ARCHITECTURE.md)
- [Estado y plan de implementación](docs/IMPLEMENTATION_STATUS.md)
- [Guía de continuidad para agentes](docs/AI_HANDOFF.md)
- [Registro de decisiones arquitectónicas](docs/adr/)

## Estado actual

El repositorio está en construcción por fases. Las implementaciones recientes están organizadas en PRs apilados en borrador; **no deben confundirse con código integrado a `main`**. En la cadena abierta hasta el PR #24 existen flujos funcionales de preparación, análisis, informes, historial y gestión de respaldos en PySide6. Esto no significa que las 14 especificaciones estén completas: el Gateway de IA, la orquestación modular, la configuración de usuario y la eliminación controlada siguen pendientes o parciales. Consulta siempre [IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) y los PRs antes de declarar una capacidad terminada.

## Alcance V1

- Aplicación de escritorio PySide6.
- Persistencia local SQLite.
- Importación CSV, XLSX y XLSM.
- Perfilado, calidad y mapeo semántico con confirmación.
- Motor analítico determinista y auditoría independiente.
- BI basado en resultados auditados.
- Informes XLSX, PDF, PNG y JPG con identidad corporativa y aprobación de vista previa.
- Historial, gestión de proyectos, respaldos y recuperación.
- IA opcional, agnóstica de proveedor y con autorización explícita para transferencias externas.

## Stack y ejecución

- Python 3.14 (versión usada por CI actual).
- PySide6 Essentials.
- SQLite.
- openpyxl, Pillow y ReportLab.

Instalación y ejecución (Windows PowerShell):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

Pruebas:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m compileall -q app.py core tests
python -m unittest discover -s tests -v
```

En Linux/macOS, crea y activa un entorno virtual con Python 3.14, instala `requirements.txt`, y ejecuta `python app.py`. En Linux CI se instalan además bibliotecas Qt del sistema; consulta `.github/workflows/tests.yml`.

## Estructura principal

```
core/
  ingestion/              Lectura, datasets, perfilado, mapping y calidad
  platform/                Rutas, SQLite, proyectos, archivos y configuración
  analytics/               Cálculo determinista y flujo de análisis
  audit/                   Verificación independiente
  business_intelligence/   Hechos y limitaciones auditados
  branding/                Identidad corporativa centralizada
  reporting/               Vista previa y generación de informes
  ai/                      Gateway de modelos (en fases de implementación)
  agents/                  Agentes especializados (en fases de implementación)
  orchestration/           Coordinación de tareas (en fases de implementación)
ui/                        Workspace PySide6
tests/                     Pruebas unitarias y de regresión
docs/                      Especificaciones, decisiones y continuidad
```

La estructura muestra los módulos existentes y los previstos; verifica el árbol actual antes de asumir que un módulo está implementado.

## Reglas de negocio que no se deben perder

Para Marina Vital, los estados de pago confirmados son:
- `Pagadas`
- `Por Pagar`
- `Pagos parciales`

`Todo` es un filtro, no un estado. No confundir estado de pago con estado de factura o estado contable. Las variaciones de escritura solo se normalizan si son inequívocas.

## Contribución y seguridad

- Trabajar en ramas y PRs; no modificar `main` directamente.
- Pruebas primero para todo cambio de comportamiento.
- No subir secretos, archivos de clientes ni datos reales sensibles.
- No enviar información externa sin autorización explícita.
- No modificar fuentes originales.
- No declarar CI aprobado sin consultar la ejecución correspondiente.

Consulta [AGENTS.md](AGENTS.md) y [AI_HANDOFF.md](docs/AI_HANDOFF.md) antes de empezar.
