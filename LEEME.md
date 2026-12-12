# Informes Marina Vital

Aplicación de escritorio para pedir informes a agentes locales usando un archivo descargado
manualmente del ERP. No requiere un catálogo fijo de informes, no se conecta al ERP y no guarda
los datos del archivo en una base de datos.

## Flujo de trabajo

1. Descarga el archivo desde el ERP.
2. En la aplicación, selecciona el Excel o CSV y describe el informe que necesitas.
3. Comprueba Ollama y selecciona uno de los modelos descargados en este equipo.
4. Revisa el plan propuesto: columnas, filtros, agrupaciones, cálculos y supuestos.
5. Confirma la generación. Los agentes crean el Excel y verifican los resultados antes de guardarlo.

Los informes se guardan por defecto en `Documentos\Informes Marina Vital`. El archivo de origen
se conserva sin cambios.

## Privacidad y cálculos

- Ollama se consulta únicamente en `127.0.0.1`; no se usa un proveedor de IA en la nube.
- El intérprete local recibe los encabezados, el perfil determinista y hasta cinco valores de
  muestra por columna. El planificador posterior recibe solo metadatos y semánticas aprobadas,
  no las filas fuente; el programa valida el plan antes de continuar.
- En columnas numéricas, celdas vacías y marcadores formados solo por guiones o símbolos de moneda
  se interpretan como cero en memoria. El archivo de origen nunca se modifica; otros textos no
  numéricos no se convierten silenciosamente.
- Los resúmenes permiten ordenar por una columna de salida y fijar los decimales de cada agregación.
- Las condiciones que la solicitud vincula solo a un conteo no alteran las otras agregaciones; los
  filtros de grupos, como excluir totales iguales a cero, se aplican después de calcularlos.
- Si la solicitud pide agrupaciones y cálculos, pero no filas de detalle, se genera solo el resumen.
  Los encabezados heredados de la plantilla que no forman parte del informe se limpian y verifican.
- Los cálculos se realizan en el equipo, con operaciones permitidas y sin ejecutar código generado
  por el modelo.
- Si una columna o cálculo no existe o no se puede validar, la aplicación detiene el informe en
  lugar de inventar datos.
- El verificador vuelve a conciliar las filas de detalle y calcula los agregados por separado.
  Si detecta una diferencia o falta el logo, el archivo final no se publica.

## Plantilla

Los libros se generan desde `assets\marina_vital_template.xlsx`, que conserva el diseño y los
logos de Marina Vital, pero no contiene registros de clientes. El archivo admite informes de
detalle, resumen o ambos en una misma hoja.

## Ollama y ejecución

1. Instala Ollama e inicia el servicio local.
2. Descarga un modelo compatible, por ejemplo `ollama pull qwen2.5:7b`.
3. Instala los requisitos y ejecuta:

   ```powershell
   py -3.14 -m pip install -r requirements.txt
   py -3.14 app.py
   ```

Para crear el ejecutable de Windows, ejecuta `crear_exe.bat`; este incluye la plantilla y el logo.

Los Excel `.xls` que son exportaciones HTML del ERP se pueden leer directamente. Si se trata de
un `.xls` binario antiguo que el importador no puede abrir, guárdalo desde Excel como `.xlsx`.

## AI Gateway

La base modular del Gateway está descrita en [docs/AI_GATEWAY.md](docs/AI_GATEWAY.md).
La revisión del archivo utiliza `AIDataInterpreter` con el modelo local seleccionado: interpreta
encabezados y muestras acotadas, y valida las propuestas con el perfilado, las reglas semánticas y
los valores originales. Si una propuesta no está respaldada o contradice esas validaciones,
Orquestador solicita confirmación; si la IA no está disponible, informa que usa reglas deterministas.
El modelo no calcula importes ni modifica filas.

La aplicación registra únicamente Ollama local. No se envían muestras a proveedores externos:
además de requerir autorización explícita por operación en el Gateway, actualmente no hay proveedor
externo registrado ni diálogo de consentimiento externo.

## Pruebas

```powershell
py -3.14 -m unittest discover -s tests
```
