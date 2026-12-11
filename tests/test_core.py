import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

import openpyxl

from core import importer, reports
from core.agent_runtime import (
    AgenteLector,
    AgentePlanificador,
    ErrorAgentes as ErrorAgentesFlexible,
    Filtro,
    Fuente,
    OllamaLocal,
    OrquestadorInformes as OrquestadorFlexible,
    TrabajoPreparado,
    validar_plan,
)
from core.agents import (
    CatalogoInformes,
    DefinicionInforme,
    INFORMES_BASE,
    OrquestadorInformes,
    SolicitudNoSoportada,
    validar_archivos,
)
from core.storage import Almacen
from core.util import parse_date, parse_money


def exportar_xlsx(ruta: Path, filas, titulo_filas=3):
    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(titulo_filas):
        ws.cell(i + 1, 1, "REPORTE DE VENTAS" if i == 0 else None)
    enc = ["N° Documento", "Tipo Documento", "Fecha Emisión", "Razón Social", "Comuna", "Vendedor", "Monto Total",
           "Abonado", "Saldo Pendiente", "Estado"]
    for j, h in enumerate(enc, 1):
        ws.cell(titulo_filas + 1, j, h)
    for i, f in enumerate(filas, titulo_filas + 2):
        for j, v in enumerate(f, 1):
            ws.cell(i, j, v)
    wb.save(ruta)


FILAS_A = [
    (100, "Factura", "01-11-2026", "PELUQUERIA UNO SPA", "Providencia", "ANA", "$ 1.000.000", "$ 400.000", "$ 600.000", "Emitida"),
    (101, "Factura", "15-11-2026", "SALON DOS LTDA", "Maipu", "ANA", "500.000", "0", "500.000", "Emitida"),
    (102, "Factura", "20-10-2026", "BARBERIA TRES", "Santiago", "LUIS", "300.000", "300.000", "0", "Emitida"),
    (103, "Factura", "02-09-2026", "SALON DOS LTDA", "Maipu", "LUIS", "250.000", "0", "250.000", "Emitida"),
    (104, "Factura", "03-11-2026", "NO VALE", "Maipu", "LUIS", "999.999", "0", "999.999", "Anulada"),
    (106, "Factura", "15-11-2026", "CLIENTE PAGADO", "Buin", "CARLA", "100.000", "100.000", "0", "Emitida"),
    (None, None, None, "TOTALES", None, None, "2.050.000", None, "1.350.000", None),
]
FILAS_B = [  # un mes después: 100 abonó más, 101 pagada (sale), 103 sigue, 105 nueva
    (100, "Factura", "01-11-2026", "PELUQUERIA UNO SPA", "Providencia", "ANA", "$ 1.000.000", "$ 700.000", "$ 300.000", "Emitida"),
    (103, "Factura", "02-09-2026", "SALON DOS LTDA", "Maipu", "LUIS", "250.000", "0", "250.000", "Emitida"),
    (105, "Factura", "05-12-2026", "NUEVO CLIENTE", "Pudahuel", "LUIS", "800.000", "100.000", "700.000", "Emitida"),
    (106, "Factura", "15-11-2026", "CLIENTE PAGADO", "Buin", "CARLA", "100.000", "100.000", "0", "Emitida"),
]


class Pruebas(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.alm = Almacen(self.tmp / "datos")

    def tearDown(self):
        self.alm.db.close()

    def cargar(self, filas, fecha, nombre, vendedores=None):
        ruta = self.tmp / nombre
        exportar_xlsx(ruta, filas)
        enc, datos = importer.leer_tabla(ruta)
        mapa = importer.detectar(enc)
        lineas, avisos = importer.convertir(datos, mapa)
        return self.alm.guardar_corte(fecha, nombre, lineas, vendedores), lineas, avisos, mapa

    def test_formatos_numericos_y_fechas(self):
        self.assertEqual(parse_money("$ 1.234.567"), 1234567)
        self.assertEqual(parse_money("(1.000)"), -1000)
        self.assertEqual(parse_money("1.234,50"), 1235)
        self.assertEqual(parse_money(953047.0), 953047)
        self.assertEqual(parse_date("07-12-2026"), date(2026, 12, 7))
        self.assertEqual(parse_date(46363), date(2026, 12, 7))

    def test_detecta_columnas_y_excluye_anuladas_y_totales(self):
        _, lineas, avisos, mapa = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        self.assertEqual({"folio", "fecha", "cliente", "total", "vendedor", "comuna", "saldo", "pagado", "tipo", "estado"},
                         set(mapa))
        self.assertEqual(len(lineas), 5)                        # sin la anulada ni la fila de totales
        self.assertTrue(any("anulados" in a for a in avisos))
        self.assertEqual(sum(l["saldo"] for l in lineas), 1_350_000)

    def test_csv_y_html_disfrazado_de_xls(self):
        csvp = self.tmp / "x.csv"
        with open(csvp, "w", newline="", encoding="latin-1") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Folio", "Fecha", "Cliente", "Total", "Saldo"])
            w.writerow([1, "01/12/2026", "Peluquería Ñandú", "1.000", "400"])
        enc, filas = importer.leer_tabla(csvp)
        lineas, _ = importer.convertir(filas, importer.detectar(enc))
        self.assertEqual((lineas[0]["total"], lineas[0]["saldo"]), (1000, 400))
        htmlp = self.tmp / "y.xls"
        htmlp.write_text("<html><table><tr><td>Folio</td><td>Fecha</td><td>Cliente</td><td>Total</td></tr>"
                         "<tr><td>7</td><td>2026-12-01</td><td>ACME</td><td>5.000</td></tr></table></html>")
        enc, filas = importer.leer_tabla(htmlp)
        lineas, avisos = importer.convertir(filas, importer.detectar(enc))
        self.assertEqual(lineas[0]["saldo"], 5000)
        self.assertTrue(any("pendientes" in a for a in avisos))

    def test_exportacion_obuma_de_facturas_pendientes(self):
        xls = self.tmp / "dte33-emitidos.xls"
        encabezados = [
            "Documento", "Folio", "Fecha", "Cliente RUT", "Cliente Razon Social",
            "Comuna", "Total", "Pagado", "Por Pagar", "Estado", "Estado SII", "Vendedor",
        ]
        valores = [
            "Factura", "123", "10-12-2026", "11111111-1", "CLIENTE DE PRUEBA",
            "Santiago", "100.000", "0", "100.000", "ACEPTADO SII", "ACEPTADO SII", "ANA",
        ]
        celdas_encabezado = "".join(f"<td>{valor}</td>" for valor in encabezados)
        celdas_datos = "".join(f"<td>{valor}</td>" for valor in valores)
        xls.write_text(
            f"<html><table><tr>{celdas_encabezado}</tr><tr>{celdas_datos}</tr></table></html>",
            encoding="utf-8",
        )

        enc, filas = importer.leer_tabla(xls)
        mapa = importer.detectar(enc)
        lineas, avisos = importer.convertir(filas, mapa)

        self.assertEqual(len(lineas), 1)
        self.assertEqual((lineas[0]["folio"], lineas[0]["vendedor"], lineas[0]["saldo"]),
                         (123, "ANA", 100_000))
        self.assertEqual(avisos, [])

    def test_informes_y_comparativo_cuadran(self):
        ida, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        idb, *_ = self.cargar(FILAS_B, date(2026, 12, 7), "b.xlsx", {"SIN VENTAS"})
        salida = self.tmp / "salida"
        rutas, avisos = reports.generar(self.alm, idb, {"vendedores", "consolidado", "comparativo", "ventas"}, salida, "EMPRESA X")
        self.assertEqual(avisos, [])
        self.assertEqual(len(rutas), 7)                         # 4 vendedores + consolidado + comparativo + ventas
        self.assertEqual(self.alm.vendedores(idb), ["ANA", "CARLA", "LUIS", "SIN VENTAS"])
        fecha, ant, filas = reports.preparar(self.alm, idb)
        self.assertEqual(ant, date(2026, 11, 30))
        f100 = next(f for f in filas if f["folio"] == 100)
        self.assertEqual((f100["previo"], f100["cobrado"], f100["saldo"]), (400_000, 300_000, 300_000))
        f105 = next(f for f in filas if f["folio"] == 105)       # factura nueva ya abonada
        self.assertEqual((f105["previo"], f105["cobrado"], f105["saldo"]), (0, 100_000, 700_000))
        self.assertNotIn(101, [f["folio"] for f in filas])      # salió de cartera: solo aparece en el comparativo
        wb = openpyxl.load_workbook(next(r for r in rutas if "COMPARATIVO" in r.name))
        self.assertIn("MOVIMIENTOS", wb.sheetnames)
        por_vendedor = next(r for r in rutas if "COBRANZA_ANA_" in r.name)
        ws = openpyxl.load_workbook(por_vendedor, data_only=False).active
        self.assertEqual(ws["C3"].value, "COBRANZA EMPRESA X CIERRE DICIEMBRE")
        self.assertEqual(ws["C5"].value, "Folio")
        self.assertEqual(ws["I5"].value, "Cobrado desde 30/11")
        self.assertEqual(ws["M5"].value, "Por Pagar")
        self.assertIn("C3:M3", {str(r) for r in ws.merged_cells.ranges})
        self.assertEqual(ws["M7"].value, "=G7-H7-I7")
        self.assertTrue(any(c.value == "NOVIEMBRE" for row in ws.iter_rows() for c in row))
        carla = next(r for r in rutas if "COBRANZA_CARLA_" in r.name)
        ws_vacia = openpyxl.load_workbook(carla, data_only=False).active
        self.assertEqual(ws_vacia["C4"].value, "CARLA")
        self.assertEqual(ws_vacia["G6"].value, "=0")
        sin_ventas = next(r for r in rutas if "COBRANZA_SIN_VENTAS_" in r.name)
        ws_sin_ventas = openpyxl.load_workbook(sin_ventas, data_only=False).active
        self.assertEqual(ws_sin_ventas["C4"].value, "SIN VENTAS")

    def test_recargar_misma_fecha_reemplaza(self):
        self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        self.cargar(FILAS_B, date(2026, 11, 30), "b.xlsx")
        self.assertEqual(len(self.alm.cortes()), 1)
        self.assertEqual(self.alm.cortes()[0]["n"], 4)

    def test_orquestador_planifica_generacion_y_validacion(self):
        cid, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")

        class Planificador:
            def planificar(self, solicitud, informes):
                self.solicitud = solicitud
                self.informes = informes
                return {"no_cubiertas": [], "observaciones": []}

        planificador = Planificador()
        progreso = []
        destino, rutas, avisos = OrquestadorInformes(planificador).ejecutar(
            self.alm, cid, {"consolidado"}, self.tmp / "salida", "EMPRESA X", None,
            "Necesito la cartera por vendedor.", progreso.append,
        )

        self.assertEqual(len(rutas), 1)
        self.assertEqual(rutas[0].parent, destino)
        self.assertTrue(rutas[0].is_file())
        self.assertEqual(avisos, [])
        self.assertEqual(planificador.solicitud, "Necesito la cartera por vendedor.")
        self.assertEqual([i.clave for i in planificador.informes], ["consolidado"])
        self.assertTrue(any("planificador IA" in paso for paso in progreso))
        self.assertTrue(any("validador" in paso for paso in progreso))
        validar_archivos(rutas)

    def test_orquestador_detiene_requisitos_no_cubiertos(self):
        cid, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")

        class Planificador:
            def planificar(self, solicitud, informes):
                return {"no_cubiertas": ["detalle semanal de pagos"], "observaciones": []}

        salida = self.tmp / "sin_generar"
        with self.assertRaisesRegex(SolicitudNoSoportada, "detalle semanal"):
            OrquestadorInformes(Planificador()).ejecutar(
                self.alm, cid, {"vendedores"}, salida, "EMPRESA X", None,
                "Necesito el detalle semanal de pagos.",
            )
        self.assertFalse(salida.exists())

    def test_catalogo_permite_registro_de_informes_con_generador(self):
        catalogo = CatalogoInformes()
        nuevo = DefinicionInforme(
            "cuentas_por_pagar", "Finanzas", "Cuentas por pagar",
            "Vencimientos y montos por pagar.",
            generar=lambda *args: ([], []),
        )
        catalogo.registrar(nuevo)
        self.assertIs(catalogo.obtener("cuentas_por_pagar"), nuevo)
        with self.assertRaisesRegex(ValueError, "Ya existe"):
            catalogo.registrar(nuevo)

    def test_informes_personalizados_persisten_en_el_catalogo_local(self):
        informe = {
            "clave": "personalizado_clientes",
            "categoria": "Personalizados",
            "nombre": "Clientes",
            "descripcion": "Clientes y saldos.",
            "campos": ["cliente", "saldo"],
            "agrupar_por": "cliente",
            "incluir_totales": True,
        }
        self.alm.guardar_informe_personalizado(informe)
        self.assertEqual(self.alm.informes_personalizados(), [informe])
        self.alm.eliminar_informe_personalizado(informe["clave"])
        self.assertEqual(self.alm.informes_personalizados(), [])

    def test_nomina_maestra_incluye_vendedor_sin_facturas_pendientes(self):
        cid, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        self.alm.guardar_nomina_vendedores({"ANA", "PAUL YOSHUA"})
        self.assertEqual(self.alm.vendedores(cid), ["ANA", "PAUL YOSHUA"])

        fecha, fecha_ant, filas = reports.preparar(self.alm, cid)
        rutas = reports.cobranza_vendedores(
            filas, fecha, fecha_ant, "EMPRESA X", self.tmp / "salida",
            self.alm.vendedores(cid),
        )
        paul = next(ruta for ruta in rutas if "PAUL_YOSHUA" in ruta.name)
        hoja = openpyxl.load_workbook(paul, data_only=False).active
        self.assertEqual(hoja["C4"].value, "PAUL YOSHUA")
        self.assertEqual(hoja["G6"].value, "=0")

    def test_vendedor_dado_de_baja_no_se_reactiva_al_importar_otro_corte(self):
        primera, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        self.alm.guardar_nomina_vendedores({"ANA"})
        segunda, *_ = self.cargar(FILAS_B, date(2026, 12, 7), "b.xlsx")

        self.assertEqual(self.alm.vendedores(primera), ["ANA"])
        self.assertEqual(self.alm.vendedores(segunda), ["ANA"])

    def test_informe_personalizado_agrupa_y_calcula_totales(self):
        cid, *_ = self.cargar(FILAS_A, date(2026, 11, 30), "a.xlsx")
        informe = DefinicionInforme(
            "personalizado_cartera_vendedor", "Personalizados", "Cartera por vendedor",
            "Saldo pendiente por vendedor.", campos=("vendedor", "saldo"), agrupar_por="vendedor",
        )
        catalogo = CatalogoInformes([*INFORMES_BASE, informe])

        class Planificador:
            def planificar(self, solicitud, informes):
                return {"no_cubiertas": [], "observaciones": []}

        destino, rutas, _ = OrquestadorInformes(Planificador(), catalogo).ejecutar(
            self.alm, cid, {informe.clave}, self.tmp / "salida", "EMPRESA X", None,
            "Necesito el saldo por vendedor.",
        )
        self.assertEqual(len(rutas), 1)
        libro = openpyxl.load_workbook(rutas[0], data_only=True)
        resumen = libro["RESUMEN"]
        self.assertEqual(resumen["A3"].value, "Vendedor")
        self.assertEqual(resumen["B3"].value, "Cantidad")
        self.assertEqual(resumen["C7"].value, 1_350_000)
        self.assertEqual(rutas[0].parent, destino)

    def test_agentes_generan_informe_libre_y_verifican_calculos(self):
        archivo = self.tmp / "erp.xls"
        archivo.write_text(
            "<html><table>"
            "<tr><td>Folio</td><td>Fecha</td><td>Cliente Razon Social</td>"
            "<td>Total</td><td>Por Pagar</td><td>Vendedor</td></tr>"
            "<tr><td>1001</td><td>01-12-2026</td><td>CLIENTE UNO</td>"
            "<td>1.000</td><td>800</td><td>ANA</td></tr>"
            "<tr><td>1002</td><td>02-12-2026</td><td>CLIENTE DOS</td>"
            "<td>2.000</td><td>0</td><td>ANA</td></tr>"
            "<tr><td>2001</td><td>03-12-2026</td><td>CLIENTE TRES</td>"
            "<td>3.000</td><td>501</td><td>LUIS</td></tr>"
            "</table></html>",
            encoding="utf-8",
        )
        fuente = AgenteLector().leer(archivo)
        plan = validar_plan({
            "titulo": "Saldo por vendedor",
            "modo": "both",
            "columnas": [
                {"origen": "Vendedor", "nombre": "Vendedor"},
                {"origen": "Cliente Razon Social", "nombre": "Cliente"},
                {"origen": "Por Pagar", "nombre": "Saldo pendiente"},
            ],
            "filtros": [
                {"columna": "Por Pagar", "operador": ">", "valor": 0}
            ],
            "agrupar_por": ["Vendedor"],
            "agregaciones": [
                {"columna": "Por Pagar", "operacion": "sum", "nombre": "Saldo total"},
                {"columna": "*", "operacion": "count", "nombre": "Documentos"},
                {"columna": "Por Pagar", "operacion": "average", "nombre": "Saldo promedio"},
            ],
            "incluir_total_general": True,
            "no_soportado": [],
            "supuestos": [],
        }, fuente, "Saldo por vendedor con detalle y total general.")

        resultado = OrquestadorFlexible().ejecutar(
            TrabajoPreparado(fuente, "Saldo por vendedor con detalle y total general.", plan),
            self.tmp / "informes",
        )

        self.assertEqual((resultado.filas_origen, resultado.filas_incluidas), (3, 2))
        self.assertGreater(resultado.validaciones, 1)
        libro = openpyxl.load_workbook(resultado.archivo, data_only=True)
        hoja = libro["INFORME"]
        self.assertEqual([hoja.cell(7, col).value for col in (3, 4, 5)],
                         ["Vendedor", "Saldo total", "Documentos"])
        self.assertEqual([hoja.cell(7, col).value for col in (6,)], ["Saldo promedio"])
        self.assertEqual([hoja.cell(8, col).value for col in (3, 4, 5, 6)],
                         ["ANA", 800, 1, 800])
        self.assertEqual([hoja.cell(9, col).value for col in (3, 4, 5, 6)],
                         ["LUIS", 501, 1, 501])
        self.assertEqual([hoja.cell(10, col).value for col in (3, 4, 5, 6)],
                         ["TOTAL GENERAL", 1301, 2, 650.5])
        self.assertEqual(hoja["C13"].value, "Vendedor")
        self.assertEqual(hoja["D13"].value, "Cliente")
        self.assertEqual(hoja["E13"].value, "Saldo pendiente")
        self.assertEqual(hoja["D14"].value, "CLIENTE UNO")
        self.assertEqual(hoja["E15"].value, 501)
        self.assertEqual(len(hoja._images), 2)
        self.assertFalse(any(
            isinstance(celda.value, str) and celda.value.startswith("=")
            for fila in hoja.iter_rows() for celda in fila
        ))
        libro.close()

    def test_plan_de_agentes_no_acepta_columnas_ni_requisitos_inventados(self):
        archivo = self.tmp / "erp.xls"
        archivo.write_text(
            "<html><table><tr><td>Cliente</td><td>Por Pagar</td></tr>"
            "<tr><td>CLIENTE DE PRUEBA</td><td>1.000</td></tr></table></html>",
            encoding="utf-8",
        )
        fuente = AgenteLector().leer(archivo)
        with self.assertRaisesRegex(ErrorAgentesFlexible, "no existe"):
            validar_plan({
                "titulo": "Informe",
                "modo": "detail",
                "columnas": [{"origen": "Pago semanal", "nombre": "Pago"}],
                "filtros": [],
                "agrupar_por": [],
                "agregaciones": [],
                "no_soportado": [],
                "supuestos": [],
            }, fuente)
        with self.assertRaisesRegex(ValueError, "sin inventar datos"):
            validar_plan({
                "titulo": "Informe",
                "modo": "detail",
                "columnas": [{"origen": "Cliente", "nombre": "Cliente"}],
                "filtros": [],
                "agrupar_por": [],
                "agregaciones": [],
                "no_soportado": ["El archivo no contiene el desglose semanal."],
                "supuestos": [],
            }, fuente)

    def test_informe_de_525_filas_ignora_encabezados_mal_clasificados_y_verifica_totales(self):
        encabezados = (
            "Folio", "Fecha", "Cliente", "Por Pagar", "Vendedor",
            "Acuse Recibo Dcto", "Acuse Recibo Mercadería", "Canal", "Sucursal",
            "Usuario", "Referencias", "Ref. OC Folio", "Ref. OC Fecha",
            "Ref. HES Folio", "Ref. HES Fecha", "Observación",
            *(f"Campo ERP {indice}" for indice in range(1, 19)),
        )
        vendedores = ("ANA", "LUIS", "CERO", "PAUL YOSHUA")
        esperados = {vendedor: {"total": 0, "cantidad": 0} for vendedor in vendedores}
        no_soportado_falso = [
            "Acuse Recibo Dcto", "Acuse Recibo Mercadera", "Canal", "Sucursal",
            "Vendedor", "Usuario", "Referencias", "Ref. OC Folio", "Ref. OC Fecha",
            "Ref. HES Folio", "Ref. HES Fecha", "Observacion",
        ]
        solicitud = (
            'Genera un informe de "Cobranza Pendiente por Vendedor". '
            "Reemplaza marcadores y celdas vacías en Por Pagar por 0. Agrupa por Vendedor. "
            "Suma todos los saldos como Total Cobrar. Cantidad de Facturas solo cuenta "
            "documentos donde Por Pagar > 0. "
            "Excluye vendedores cuyo Total Cobrar sea 0. Ordena de mayor a menor por Total Cobrar "
            "y muestra Total Cobrar con separador de miles y dos decimales."
        )
        archivo = self.tmp / "erp_525.xlsx"
        libro_origen = openpyxl.Workbook()
        hoja_origen = libro_origen.active
        hoja_origen.append(encabezados)
        filas_originales = []
        for indice in range(525):
            vendedor = vendedores[indice % len(vendedores)]
            valor = (
                0 if vendedor == "CERO" else
                "--" if indice % 10 == 0 else
                None if indice % 17 == 0 else
                "$ ()" if indice % 23 == 0 else
                -(indice + 1) if indice % 47 == 0 else
                indice + 1
            )
            fila = [None] * len(encabezados)
            fila[encabezados.index("Folio")] = indice + 1
            fila[encabezados.index("Vendedor")] = vendedor
            fila[encabezados.index("Por Pagar")] = valor
            hoja_origen.append(fila)
            filas_originales.append((vendedor, valor))
            if isinstance(valor, int):
                esperados[vendedor]["total"] += valor
                esperados[vendedor]["cantidad"] += valor > 0
        libro_origen.save(archivo)
        libro_origen.close()

        fuente = AgenteLector().leer(archivo)
        archivo_leido = archivo.with_name("erp_525_leido.xlsx")
        archivo.rename(archivo_leido)
        archivo_leido.rename(archivo)
        self.assertEqual((len(fuente.filas), len(fuente.encabezados)), (525, 34))
        self.assertIn("Por Pagar", fuente.columnas_numericas)
        self.assertEqual(fuente.filas[0]["Por Pagar"], 0)
        self.assertEqual(fuente.filas[17]["Por Pagar"], 0)
        self.assertEqual(fuente.filas[23]["Por Pagar"], 0)
        plan = validar_plan({
            "titulo": "Cobranza pendiente por vendedor",
            "modo": "both",
            "columnas": [{"origen": "Vendedor", "nombre": "Vendedor"}],
            "filtros": [
                {"columna": "Vendedor", "operador": "not_equals", "valor": ""},
                {"columna": "Por Pagar", "operador": ">", "valor": "0"},
            ],
            "agrupar_por": ["Vendedor"],
            "agregaciones": [
                {"columna": "Por Pagar", "operacion": "sum", "nombre": "Total Cobrar"},
                {"columna": "*", "operacion": "count", "nombre": "Cantidad de Facturas"},
            ],
            "incluir_total_general": True,
            "no_soportado": no_soportado_falso,
            "supuestos": [],
        }, fuente, solicitud)

        self.assertEqual(plan.no_soportado, ())
        self.assertTrue(any("encabezados existentes" in supuesto for supuesto in plan.supuestos))
        self.assertEqual(plan.modo, "summary")
        self.assertEqual(plan.columnas, ())
        self.assertEqual(plan.filtros, ())
        conteo = next(item for item in plan.agregaciones if item.operacion == "count")
        self.assertEqual(conteo.filtros, (Filtro("Por Pagar", "greater_than", "0"),))
        self.assertEqual(plan.filtros_resumen, (Filtro("Total Cobrar", "not_equals", "0"),))
        self.assertEqual(plan.agregaciones[0].decimales, 2)
        self.assertEqual(plan.ordenar_por.columna, "Total Cobrar")
        self.assertEqual(plan.ordenar_por.direccion, "desc")
        self.assertFalse(plan.incluir_total_general)
        self.assertTrue(any("filtros de valores vacíos" in supuesto for supuesto in plan.supuestos))
        self.assertTrue(any("solo al conteo" in supuesto for supuesto in plan.supuestos))
        self.assertTrue(any("grupos cuyo total" in supuesto for supuesto in plan.supuestos))
        self.assertTrue(any("total general" in supuesto for supuesto in plan.supuestos))
        resultado = OrquestadorFlexible().ejecutar(
            TrabajoPreparado(fuente, solicitud, plan),
            self.tmp / "salida_525",
        )

        self.assertEqual(resultado.filas_origen, 525)
        self.assertEqual(resultado.filas_incluidas, 525)
        self.assertGreater(resultado.validaciones, 0)
        libro = openpyxl.load_workbook(resultado.archivo, data_only=True)
        hoja = libro["INFORME"]
        ordenados = sorted(
            (vendedor for vendedor in vendedores if esperados[vendedor]["total"] != 0),
            key=lambda vendedor: esperados[vendedor]["total"],
            reverse=True,
        )
        for indice, vendedor in enumerate(ordenados, 8):
            self.assertEqual(hoja.cell(indice, 3).value, vendedor)
            self.assertEqual(hoja.cell(indice, 4).value, esperados[vendedor]["total"])
            self.assertEqual(hoja.cell(indice, 5).value, esperados[vendedor]["cantidad"])
        self.assertNotIn("CERO", [hoja.cell(indice, 3).value for indice in range(8, 8 + len(ordenados))])
        self.assertIn(".00", hoja.cell(8, 4).number_format)
        self.assertIn("#,##0", hoja.cell(8, 4).number_format)
        self.assertIsNone(hoja["F7"].value)
        self.assertIsNone(hoja["G7"].value)
        self.assertEqual(len(hoja._images), 2)
        libro.close()
        origen_sin_modificar = openpyxl.load_workbook(archivo, data_only=True, read_only=True)
        columna_saldo = encabezados.index("Por Pagar") + 1
        self.assertEqual(origen_sin_modificar.active.cell(2, columna_saldo).value, "--")
        self.assertIsNone(origen_sin_modificar.active.cell(19, columna_saldo).value)
        self.assertEqual(origen_sin_modificar.active.cell(25, columna_saldo).value, "$ ()")
        origen_sin_modificar.close()

    def test_lector_no_interpreta_identificadores_numericos_como_fechas(self):
        archivo = self.tmp / "erp.xlsx"
        exportar_xlsx(
            archivo,
            [(46363, "01-12-2026", "CLIENTE", "100.000", "0", "ANA",
              "100.000", "0", "100.000", "Emitida")],
            titulo_filas=0,
        )
        fuente = AgenteLector().leer(archivo)
        self.assertNotIn("N° Documento", fuente.columnas_fecha)
        self.assertNotIn("N° Documento", fuente.columnas_numericas)
        self.assertIn("Monto Total", fuente.columnas_numericas)

    def test_ollama_reintenta_en_cpu_si_falla_la_memoria_acelerada(self):
        class OllamaDePrueba(OllamaLocal):
            def __init__(self):
                super().__init__()
                self.llamadas = []

            def _request_json(self, endpoint, payload=None):
                self.llamadas.append(payload)
                if len(self.llamadas) == 1:
                    raise ErrorAgentesFlexible(
                        "llama-server startup failed: failed to allocate CUDA_Host buffer"
                    )
                return {"message": {"content": "{}"}}

        cliente = OllamaDePrueba()
        fuente = Fuente(
            self.tmp / "erp.xlsx",
            ("Cliente",),
            ({"Cliente": "CLIENTE DE PRUEBA"},),
            frozenset(),
            frozenset(),
        )

        self.assertEqual(cliente.planificar("qwen2.5:7b", "Detalle por cliente.", fuente), {})
        self.assertEqual(len(cliente.llamadas), 2)
        self.assertEqual(cliente.llamadas[1]["options"]["num_gpu"], 0)
        self.assertEqual(cliente.llamadas[1]["options"]["num_ctx"], 2048)
        self.assertEqual(cliente.llamadas[1]["keep_alive"], 0)

    def test_ollama_exige_titulo_y_campos_del_plan_en_el_esquema(self):
        class OllamaDePrueba(OllamaLocal):
            def _request_json(self, endpoint, payload=None):
                self.endpoint = endpoint
                self.payload = payload
                return {"message": {"content": "{}"}}

        cliente = OllamaDePrueba()
        fuente = Fuente(
            self.tmp / "erp.xlsx",
            ("Cliente",),
            ({"Cliente": "CLIENTE DE PRUEBA"},),
            frozenset(),
            frozenset(),
        )

        self.assertEqual(cliente.planificar("qwen2.5:7b", "Detalle por cliente.", fuente), {})
        self.assertEqual(cliente.endpoint, "/api/chat")
        self.assertIn("titulo", cliente.payload["format"]["required"])
        self.assertEqual(
            set(cliente.payload["format"]["required"]),
            {
                "titulo", "modo", "columnas", "filtros", "agrupar_por", "agregaciones",
                "incluir_total_general", "no_soportado", "supuestos",
            },
        )
        cliente.planificar(
            "qwen2.5:7b",
            "Detalle por cliente.",
            fuente,
            correccion="Corrige el título.",
            plan_anterior={"titulo": ""},
        )
        self.assertEqual(cliente.payload["messages"][-2]["role"], "assistant")
        self.assertIn("Corrige el título.", cliente.payload["messages"][-1]["content"])

    def test_ollama_rechaza_respuestas_json_duplicadas_o_no_finitas(self):
        fuente = Fuente(
            self.tmp / "erp.xlsx",
            ("Cliente",),
            ({"Cliente": "CLIENTE DE PRUEBA"},),
            frozenset(),
            frozenset(),
        )

        class OllamaDuplicado(OllamaLocal):
            def _request_json(self, endpoint, payload=None):
                return {"message": {"content": '{"titulo":"A","titulo":"B","modo":"detail"}'}}

        class OllamaNoFinito(OllamaLocal):
            def _request_json(self, endpoint, payload=None):
                return {"message": {"content": '{"titulo":"A","modo":"detail","valor":NaN}'}}

        with self.assertRaises(ErrorAgentesFlexible):
            OllamaDuplicado().planificar("qwen2.5:7b", "Detalle por cliente.", fuente)
        with self.assertRaises(ErrorAgentesFlexible):
            OllamaNoFinito().planificar("qwen2.5:7b", "Detalle por cliente.", fuente)

    def test_planificador_reintenta_si_omite_calculos_o_devuelve_filtros_invalidos(self):
        fuente = Fuente(
            self.tmp / "erp.xlsx",
            ("Vendedor", "Por Pagar"),
            (
                {"Vendedor": "ANA", "Por Pagar": 1200},
                {"Vendedor": "LUIS", "Por Pagar": 0},
            ),
            frozenset({"Por Pagar"}),
            frozenset(),
        )
        solicitud = (
            "Cantidad de Facturas donde Por Pagar > 0 y Total Cobrar por vendedor; "
            "ordena de mayor a menor y muestra dos decimales."
        )
        plan_incompleto = {
            "titulo": "Cobranza pendiente por vendedor",
            "modo": "summary",
            "columnas": [],
            "filtros": [{"columna": "Por Pagar", "operador": ">", "valor": ""}],
            "agrupar_por": ["Vendedor"],
            "agregaciones": [
                {"columna": "Por Pagar", "operacion": "sum", "nombre": "Cobranza Pendiente"}
            ],
            "ordenar_por": {"columna": "Cobranza Pendiente", "direccion": "desc"},
            "incluir_total_general": True,
            "no_soportado": [],
            "supuestos": [],
        }
        plan_corregido = {
            "titulo": "Cobranza pendiente por vendedor",
            "modo": "summary",
            "columnas": [],
            "filtros": [{"columna": "Por Pagar", "operador": ">", "valor": "0"}],
            "agrupar_por": ["Vendedor"],
            "agregaciones": [
                {
                    "columna": "Por Pagar", "operacion": "sum",
                    "nombre": "Total Cobrar", "decimales": 2,
                },
                {
                    "columna": "*", "operacion": "count",
                    "nombre": "Cantidad de Facturas",
                },
            ],
            "ordenar_por": {"columna": "Total Cobrar", "direccion": "desc"},
            "incluir_total_general": False,
            "no_soportado": [],
            "supuestos": [],
        }

        class OllamaDePrueba:
            def __init__(self):
                self.respuestas = [plan_incompleto, plan_corregido]
                self.llamadas = []

            def planificar(self, modelo, solicitud_usuario, fuente_usuario, **kwargs):
                self.llamadas.append(kwargs)
                return self.respuestas.pop(0)

        ollama = OllamaDePrueba()
        plan = AgentePlanificador(ollama).preparar("qwen2.5:7b", solicitud, fuente)

        self.assertEqual(len(ollama.llamadas), 2)
        self.assertIn("valor vacío o inválido", ollama.llamadas[1]["correccion"])
        self.assertEqual(ollama.llamadas[1]["plan_anterior"], plan_incompleto)
        self.assertEqual(plan.ordenar_por.direccion, "desc")
        self.assertEqual(plan.columnas, ())
        self.assertEqual(
            {agregacion.nombre: agregacion.decimales for agregacion in plan.agregaciones},
            {"Total Cobrar": 2, "Cantidad de Facturas": None},
        )


if __name__ == "__main__":
    unittest.main()
