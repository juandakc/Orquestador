"""Informes en Excel con fórmulas vivas (ella puede revisarlos y retocarlos)."""
import re
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

from .util import MESES

TRAMOS = ["0-30", "31-60", "61-90", "91+"]
HDR_FILL = PatternFill("solid", fgColor="1F3864")
HDR_FONT = Font(bold=True, color="FFFFFF")
TOT_FILL = PatternFill("solid", fgColor="D9E1F2")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
MONEY = "#,##0"


# ---------- utilidades ----------
def _tramo(d: int) -> str:
    return TRAMOS[0] if d <= 30 else TRAMOS[1] if d <= 60 else TRAMOS[2] if d <= 90 else TRAMOS[3]


def _titulo(empresa: str, f: date) -> str:
    return f"COBRANZA {empresa} AL {f.day:02d} {MESES[f.month - 1]}"


def _hdr(ws, fila, titulos, col0=1):
    for i, t in enumerate(titulos, col0):
        c = ws.cell(fila, i, t)
        c.fill, c.font, c.border = HDR_FILL, HDR_FONT, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _fila_total(ws, fila, c0, c1, etiqueta_col=None, formulas=None):
    for c in range(c0, c1 + 1):
        cell = ws.cell(fila, c)
        cell.font, cell.fill, cell.border = Font(bold=True), TOT_FILL, BORDER


def _anchos(ws, anchos):
    for i, w in enumerate(anchos, 1):
        ws.column_dimensions[L(i)].width = w


def _archivo(nombre: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", nombre.upper()).strip("_") or "SIN_NOMBRE"


# ---------- preparación de datos ----------
def preparar(alm, cid: int, cid_ant: int | None = None):
    """Devuelve (fecha_corte, fecha_anterior|None, filas). Cada fila trae lo abonado antes del corte
    anterior ('previo'), lo cobrado desde entonces ('cobrado') y el saldo."""
    c = alm.corte(cid)
    fecha = date.fromisoformat(c["fecha"])
    ant = alm.corte(cid_ant) if cid_ant else alm.anterior(c["fecha"])
    prev = {l["clave"]: l for l in alm.lineas(ant["id"])} if ant else None
    nombres = {}
    filas = []
    for l in alm.lineas(cid):
        nombres.setdefault(l["cliente_norm"], l["cliente"])
        if prev is None:
            previo, cobrado = l["pagado"], 0
        else:
            p = prev.get(l["clave"])
            previo = p["pagado"] if p else 0
            cobrado = l["pagado"] - previo
        if l["saldo"] == 0 and cobrado == 0:
            continue                           # ya estaba pagada: no aparece en la cobranza
        dias = (fecha - l["fecha"]).days if l["fecha"] else 0
        filas.append({**l, "cliente": nombres[l["cliente_norm"]], "previo": previo, "cobrado": cobrado,
                      "dias": dias, "tramo": _tramo(dias) if l["saldo"] > 0 else "Sin deuda"})
    filas.sort(key=lambda f: (f["vendedor"], f["fecha"] or date.min, f["folio"]))
    return fecha, (date.fromisoformat(ant["fecha"]) if ant else None), filas


# ---------- 1) cobranza por vendedor ----------
def cobranza_vendedores(filas, fecha, fecha_ant, empresa, destino: Path, vendedores=None) -> list[Path]:
    rutas = []
    vendedores = set(vendedores or ()) | {f["vendedor"] for f in filas}
    for v in sorted(vendedores):
        mias = [f for f in filas if f["vendedor"] == v]
        wb = Workbook()
        ws = wb.active
        ws.title = "C X PAGAR"
        ws.sheet_view.showGridLines = False
        ws.merge_cells("C3:M3")
        ws.merge_cells("C4:M4")
        ws["C3"], ws["C4"] = f"COBRANZA {empresa} CIERRE {MESES[fecha.month - 1]}", v
        ws["C3"].font = Font(name="Calibri", bold=True, size=20, color="FFFFFF")
        ws["C3"].fill = PatternFill("solid", fgColor="1F3864")
        ws["C3"].alignment = Alignment(horizontal="center", vertical="center")
        ws["C4"].font = Font(name="Calibri", bold=True, size=16, color="1F3864")
        ws["C4"].alignment = Alignment(horizontal="center", vertical="center")
        _hdr(ws, 5, ["Folio", "Fecha", "Cliente Razon Social", "Comuna", "Total", "Abono"], col0=3)
        etq_cobro = f"Cobrado desde {fecha_ant:%d/%m}" if fecha_ant else "Cobrado en el período"
        _hdr(ws, 5, [etq_cobro], col0=9)
        _hdr(ws, 5, ["Por Pagar"], col0=13)
        ws.merge_cells("I5:L5")
        grupos = {}
        for f in mias:
            clave_mes = (f["fecha"].year, f["fecha"].month) if f["fecha"] else None
            grupos.setdefault(clave_mes, []).append(f)

        fila = 6
        subtotales = []
        for mes in sorted(grupos, key=lambda m: (m is None, m or (0, 0))):
            facturas = sorted(grupos[mes], key=lambda f: (f["fecha"] or date.min, f["folio"]))
            ws.cell(fila, 5, MESES[mes[1] - 1] if mes else "SIN FECHA")
            ws.cell(fila, 5).font = Font(name="Calibri", bold=True, size=13, color="1F3864")
            ws.cell(fila, 5).fill = PatternFill("solid", fgColor="D9E1F2")
            ws.merge_cells(start_row=fila, start_column=5, end_row=fila, end_column=13)
            fila += 1
            inicio = fila
            for f in facturas:
                for col in range(3, 14):
                    ws.cell(fila, col).border = BORDER
                    ws.cell(fila, col).font = Font(name="Calibri", size=11)
                    ws.cell(fila, col).alignment = Alignment(vertical="center", wrap_text=True)
                for col, valor in ((3, f["folio"]), (4, f["fecha"]), (5, f["cliente"]), (6, f["comuna"]),
                                   (7, f["total"]), (8, f["previo"]), (9, f["cobrado"])):
                    ws.cell(fila, col, valor)
                ws.merge_cells(start_row=fila, start_column=9, end_row=fila, end_column=12)
                ws.cell(fila, 13, f"=G{fila}-H{fila}-I{fila}")
                ws.cell(fila, 4).number_format = "dd/mm/yyyy"
                for col in (7, 8, 9, 13):
                    ws.cell(fila, col).number_format = '"$"#,##0'
                ws.row_dimensions[fila].height = 24
                fila += 1
            total_mes = fila
            ws.cell(total_mes, 5, "TOTAL MES")
            for col in (7, 8, 9, 13):
                ws.cell(total_mes, col, f"=SUM({L(col)}{inicio}:{L(col)}{fila - 1})")
                ws.cell(total_mes, col).number_format = '"$"#,##0'
            ws.merge_cells(start_row=total_mes, start_column=9, end_row=total_mes, end_column=12)
            _fila_total(ws, total_mes, 5, 13)
            subtotales.append(total_mes)
            fila += 1

        total_general = fila
        ws.cell(total_general, 5, "TOTAL GENERAL")
        for col in (7, 8, 9, 13):
            refs = ",".join(f"{L(col)}{r}" for r in subtotales)
            ws.cell(total_general, col, f"=SUM({refs})" if refs else "=0")
            ws.cell(total_general, col).number_format = '"$"#,##0'
        ws.merge_cells(start_row=total_general, start_column=9, end_row=total_general, end_column=12)
        _fila_total(ws, total_general, 5, 13)
        ws.row_dimensions[3].height = 36
        ws.row_dimensions[4].height = 30
        ws.row_dimensions[5].height = 34
        _anchos(ws, [3, 3, 15, 14, 48, 20, 16, 16, 11, 11, 11, 11, 18])
        ws.freeze_panes = "C6"
        ws.print_area = f"C3:M{total_general}"
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = 0.25
        ws.page_margins.top = ws.page_margins.bottom = 0.5
        destino.mkdir(parents=True, exist_ok=True)
        ruta = destino / f"COBRANZA_{_archivo(v)}_{fecha:%Y%m%d}.xlsx"
        wb.save(ruta)
        rutas.append(ruta)
    return rutas


# ---------- 2) consolidado: resumen + cartera + deudores + detalle ----------
def consolidado(filas, fecha, fecha_ant, empresa, destino: Path) -> Path:
    wb = Workbook()
    res, car, deu, det = wb.active, wb.create_sheet("CARTERA"), wb.create_sheet("DEUDORES"), wb.create_sheet("DETALLE")
    res.title = "RESUMEN"
    _hdr(det, 1, ["Vendedor", "Folio", "Fecha", "Cliente", "Comuna", "Total", "Abono previo",
                  "Cobrado en el período", "Por Pagar", "Días", "Tramo", "Tipo doc."])
    for i, f in enumerate(filas, 2):
        for c, val in enumerate([f["vendedor"], f["folio"], f["fecha"], f["cliente"], f["comuna"], f["total"],
                                 f["previo"], f["cobrado"]], 1):
            det.cell(i, c, val)
        det.cell(i, 9, f"=F{i}-G{i}-H{i}")
        det.cell(i, 10, f["dias"])
        det.cell(i, 11, f["tramo"])
        det.cell(i, 12, f["tipo"])
        det.cell(i, 3).number_format = "dd/mm/yyyy"
        for c in (6, 7, 8, 9):
            det.cell(i, c).number_format = MONEY
    n = max(len(filas) + 1, 2)
    _anchos(det, [22, 10, 12, 42, 16, 13, 13, 18, 13, 8, 10, 12])
    det.freeze_panes = "A2"
    det.auto_filter.ref = f"A1:L{n}"
    R = lambda col: f"DETALLE!${col}$2:${col}${n}"

    vend = sorted({f["vendedor"] for f in filas})
    res["A1"] = _titulo(empresa, fecha)
    res["A1"].font = Font(bold=True, size=14)
    res["A2"] = (f"Cobrado = lo abonado desde el corte del {fecha_ant:%d/%m/%Y}" if fecha_ant
                 else "Primer corte cargado: no hay corte anterior para medir lo cobrado en el período")
    _hdr(res, 4, ["Vendedor", "N° facturas", "Total facturas en cartera", "Abonado antes del período",
                  "Cobrado en el período", "Por Pagar", "% recaudado"])
    for i, v in enumerate(vend, 5):
        res.cell(i, 1, v)
        res.cell(i, 2, f"=COUNTIFS({R('A')},A{i})")
        for c, col in ((3, "F"), (4, "G"), (5, "H"), (6, "I")):
            res.cell(i, c, f"=SUMIFS({R(col)},{R('A')},A{i})")
        res.cell(i, 7, f"=IF(C{i}=0,0,(C{i}-F{i})/C{i})")
    rt = 5 + len(vend)
    res.cell(rt, 1, "TOTAL")
    for c in range(2, 7):
        res.cell(rt, c, f"=SUM({L(c)}5:{L(c)}{rt - 1})")
    res.cell(rt, 7, f"=IF(C{rt}=0,0,(C{rt}-F{rt})/C{rt})")
    for r in range(5, rt + 1):
        for c in range(3, 7):
            res.cell(r, c).number_format = MONEY
        res.cell(r, 7).number_format = "0.0%"
    _fila_total(res, rt, 1, 7)
    _anchos(res, [26, 12, 22, 22, 20, 16, 14])

    car["A1"] = f"CARTERA POR ANTIGÜEDAD AL {fecha:%d/%m/%Y} (días desde la emisión)"
    car["A1"].font = Font(bold=True, size=14)
    _hdr(car, 3, ["Vendedor"] + [f"{t} días" for t in TRAMOS] + ["Total deuda"])
    for i, v in enumerate(vend, 4):
        car.cell(i, 1, v)
        for j, t in enumerate(TRAMOS, 2):
            car.cell(i, j, f'=SUMIFS({R("I")},{R("A")},$A{i},{R("K")},"{t}")')
        car.cell(i, 6, f"=SUM(B{i}:E{i})")
    rc = 4 + len(vend)
    car.cell(rc, 1, "TOTAL")
    for c in range(2, 7):
        car.cell(rc, c, f"=SUM({L(c)}4:{L(c)}{rc - 1})")
    for r in range(4, rc + 1):
        for c in range(2, 7):
            car.cell(r, c).number_format = MONEY
    _fila_total(car, rc, 1, 6)
    _anchos(car, [26, 16, 16, 16, 16, 16])

    deudas = {}
    for f in filas:
        if f["saldo"] > 0:
            d = deudas.setdefault(f["cliente"], {"saldo": 0, "dias": 0})
            d["saldo"] += f["saldo"]
            d["dias"] = max(d["dias"], f["dias"])
    top = sorted(deudas.items(), key=lambda kv: -kv[1]["saldo"])[:60]
    deu["A1"] = f"PRINCIPALES DEUDORES AL {fecha:%d/%m/%Y}"
    deu["A1"].font = Font(bold=True, size=14)
    _hdr(deu, 3, ["Cliente", "Facturas con deuda", "Por Pagar", "% de la cartera", "Factura más antigua (días)"])
    for i, (cli, d) in enumerate(top, 4):
        deu.cell(i, 1, cli)
        deu.cell(i, 2, f'=COUNTIFS({R("D")},A{i},{R("I")},">0")')
        deu.cell(i, 3, f'=SUMIFS({R("I")},{R("D")},A{i})')
        deu.cell(i, 4, f"=IF(CARTERA!$F${rc}=0,0,C{i}/CARTERA!$F${rc})")
        deu.cell(i, 5, d["dias"])
        deu.cell(i, 3).number_format = MONEY
        deu.cell(i, 4).number_format = "0.0%"
    _anchos(deu, [44, 18, 16, 16, 24])

    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / f"CONSOLIDADO_COBRANZA_{fecha:%Y%m%d}.xlsx"
    wb.save(ruta)
    return ruta


# ---------- 3) comparativo entre dos cortes ----------
def comparativo(alm, cid_ant: int, cid_act: int, empresa: str, destino: Path) -> Path:
    ca, cb = alm.corte(cid_ant), alm.corte(cid_act)
    fa, fb = date.fromisoformat(ca["fecha"]), date.fromisoformat(cb["fecha"])
    A = {l["clave"]: l for l in alm.lineas(cid_ant)}
    B = {l["clave"]: l for l in alm.lineas(cid_act)}
    movs = []
    for k in sorted(set(A) | set(B), key=lambda k: (B.get(k) or A[k])["folio"]):
        a, b = A.get(k), B.get(k)
        base = b or a
        sa, sb = (a["saldo"] if a else 0), (b["saldo"] if b else 0)
        if sa == 0 and sb == 0:
            continue
        mov = "Nueva" if a is None else "Salió de cartera" if b is None else "Cobro/ajuste" if sa != sb else "Sin cambio"
        movs.append((base["vendedor"], base["folio"], base["cliente"], mov, sa, sb))
    movs.sort(key=lambda m: (m[0], m[1]))

    wb = Workbook()
    pte, mv = wb.active, wb.create_sheet("MOVIMIENTOS")
    pte.title = "PUENTE"
    _hdr(mv, 1, ["Vendedor", "Folio", "Cliente", "Movimiento", f"Saldo al {fa:%d/%m/%Y}", f"Saldo al {fb:%d/%m/%Y}", "Variación"])
    for i, m in enumerate(movs, 2):
        for c, val in enumerate(m, 1):
            mv.cell(i, c, val)
        mv.cell(i, 7, f"=F{i}-E{i}")
        for c in (5, 6, 7):
            mv.cell(i, c).number_format = MONEY
    n = max(len(movs) + 1, 2)
    _anchos(mv, [24, 10, 44, 18, 18, 18, 14])
    mv.freeze_panes = "A2"
    mv.auto_filter.ref = f"A1:G{n}"
    R = lambda col: f"MOVIMIENTOS!${col}$2:${col}${n}"

    pte["A1"] = f"COMPARATIVO DE CARTERA {empresa}: {fa:%d/%m/%Y} → {fb:%d/%m/%Y}"
    pte["A1"].font = Font(bold=True, size=14)
    _hdr(pte, 3, ["Vendedor", f"Saldo al {fa:%d/%m/%Y}", "+ Facturas nuevas", "− Cobrado y ajustes",
                  "− Salieron de cartera", f"= Saldo al {fb:%d/%m/%Y}", "Control (debe ser 0)", "Variación %"])
    vend = sorted({m[0] for m in movs})
    for i, v in enumerate(vend, 4):
        pte.cell(i, 1, v)
        pte.cell(i, 2, f"=SUMIFS({R('E')},{R('A')},$A{i})")
        pte.cell(i, 3, f'=SUMIFS({R("G")},{R("A")},$A{i},{R("D")},"Nueva")')
        pte.cell(i, 4, f'=-SUMIFS({R("G")},{R("A")},$A{i},{R("D")},"Cobro/ajuste")')
        pte.cell(i, 5, f'=-SUMIFS({R("G")},{R("A")},$A{i},{R("D")},"Salió de cartera")')
        pte.cell(i, 6, f"=SUMIFS({R('F')},{R('A')},$A{i})")
        pte.cell(i, 7, f"=B{i}+C{i}-D{i}-E{i}-F{i}")
        pte.cell(i, 8, f"=IF(B{i}=0,0,(F{i}-B{i})/B{i})")
    rt = 4 + len(vend)
    pte.cell(rt, 1, "TOTAL")
    for c in range(2, 8):
        pte.cell(rt, c, f"=SUM({L(c)}4:{L(c)}{rt - 1})")
    pte.cell(rt, 8, f"=IF(B{rt}=0,0,(F{rt}-B{rt})/B{rt})")
    for r in range(4, rt + 1):
        for c in range(2, 8):
            pte.cell(r, c).number_format = MONEY
        pte.cell(r, 8).number_format = "0.0%"
    _fila_total(pte, rt, 1, 8)
    pte.cell(rt + 2, 1, "Cobrado y ajustes: baja del saldo en facturas que siguen en cartera (puede incluir notas de crédito o correcciones).")
    pte.cell(rt + 3, 1, "Salieron de cartera: facturas que estaban con saldo y ya no aparecen (pagadas, anuladas o dadas de baja).")
    _anchos(pte, [26, 18, 18, 20, 20, 20, 18, 12])

    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / f"COMPARATIVO_{fa:%Y%m%d}_a_{fb:%Y%m%d}.xlsx"
    wb.save(ruta)
    return ruta


# ---------- 4) ventas por vendedor y mes ----------
def ventas(alm, empresa: str, destino: Path):
    todas = [l for l in alm.todas_las_lineas() if l["fecha"]]
    if not todas:
        raise ValueError("No hay facturas con fecha para calcular ventas.")
    meses = sorted({l["fecha"].year * 100 + l["fecha"].month for l in todas})[-24:]
    todas = [l for l in todas if l["fecha"].year * 100 + l["fecha"].month in meses]
    todas.sort(key=lambda l: (l["vendedor"], l["fecha"], l["folio"]))
    wb = Workbook()
    res, det = wb.active, wb.create_sheet("DETALLE")
    res.title = "VENTAS"
    _hdr(det, 1, ["Vendedor", "Mes (AAAAMM)", "Folio", "Fecha", "Cliente", "Total"])
    for i, l in enumerate(todas, 2):
        for c, val in enumerate([l["vendedor"], l["fecha"].year * 100 + l["fecha"].month, l["folio"], l["fecha"],
                                 l["cliente"], l["total"]], 1):
            det.cell(i, c, val)
        det.cell(i, 4).number_format = "dd/mm/yyyy"
        det.cell(i, 6).number_format = MONEY
    n = len(todas) + 1
    _anchos(det, [24, 14, 10, 12, 44, 14])
    det.auto_filter.ref = f"A1:F{n}"
    R = lambda col: f"DETALLE!${col}$2:${col}${n}"

    vend = sorted({l["vendedor"] for l in todas})
    res["A1"] = f"VENTAS POR VENDEDOR Y MES — {empresa}"
    res["A1"].font = Font(bold=True, size=14)
    _hdr(res, 3, ["Vendedor"] + [f"{MESES[m % 100 - 1][:3]} {m // 100}" for m in meses] + ["TOTAL"])
    for j, m in enumerate(meses, 2):
        c = res.cell(4, j, m)
        c.font = Font(color="808080", size=8)
    res.cell(4, 1, "(clave del mes)").font = Font(color="808080", size=8)
    for i, v in enumerate(vend, 5):
        res.cell(i, 1, v)
        for j in range(2, 2 + len(meses)):
            res.cell(i, j, f"=SUMIFS({R('F')},{R('A')},$A{i},{R('B')},{L(j)}$4)").number_format = MONEY
        res.cell(i, 2 + len(meses), f"=SUM(B{i}:{L(1 + len(meses))}{i})").number_format = MONEY
    rt = 5 + len(vend)
    res.cell(rt, 1, "TOTAL")
    for j in range(2, 3 + len(meses)):
        res.cell(rt, j, f"=SUM({L(j)}5:{L(j)}{rt - 1})").number_format = MONEY
    _fila_total(res, rt, 1, 2 + len(meses))
    d0, d1 = min(l["fecha"] for l in todas), max(l["fecha"] for l in todas)
    res.cell(rt + 2, 1, f"Basado en {len(todas)} facturas cargadas (emitidas entre {d0:%d/%m/%Y} y {d1:%d/%m/%Y}). "
                        "Si el Excel de Obuma solo trae facturas con deuda, las ya pagadas no entran en este informe.")
    _anchos(res, [26] + [14] * (len(meses) + 1))
    res.freeze_panes = "B5"
    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / f"VENTAS_POR_VENDEDOR_{d1:%Y%m%d}.xlsx"
    wb.save(ruta)
    return ruta


# ---------- orquestación ----------
def generar(alm, cid: int, opciones: set, destino: Path, empresa: str, cid_ant: int | None = None):
    """opciones: {'vendedores','consolidado','comparativo','ventas'} -> (rutas, avisos)."""
    destino = Path(destino)
    rutas, avisos = [], []
    fecha, fecha_ant, filas = preparar(alm, cid, cid_ant)
    ant = alm.corte(cid_ant) if cid_ant else alm.anterior(alm.corte(cid)["fecha"])
    if "vendedores" in opciones:
        vendedores = alm.vendedores(cid)
        rutas += cobranza_vendedores(filas, fecha, fecha_ant, empresa, destino / "por_vendedor", vendedores)
    if "consolidado" in opciones:
        rutas.append(consolidado(filas, fecha, fecha_ant, empresa, destino))
    if "comparativo" in opciones:
        if ant:
            rutas.append(comparativo(alm, ant["id"], cid, empresa, destino))
        else:
            avisos.append("No hay un corte anterior cargado: se omitió el comparativo.")
    if "ventas" in opciones:
        rutas.append(ventas(alm, empresa, destino))
    return rutas, avisos
