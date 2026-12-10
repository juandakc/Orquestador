"""Importa los Excel de cobranza armados a mano ('C X PAGAR'), para tener historia y poder comparar."""
import re
from pathlib import Path

import openpyxl

from .util import norm_cliente, parse_date, parse_money, up


def _pick_sheet(wb):
    for ws in wb.worksheets:
        if ws.title.strip().upper() in ("C X PAGAR", "COBRANZA"):
            return ws
    return wb.worksheets[0]


def _find_header(ws):
    for r in range(1, 15):
        cells = {c.column: up(c.value) for c in ws[r] if c.value is not None}
        if "FOLIO" in cells.values() and "TOTAL" in cells.values():
            return r, cells
    raise ValueError(f"No se encontró la fila de encabezados en la hoja {ws.title!r}")


def _col(cells, *keys):
    return next((c for c, v in cells.items() if any(k in v for k in keys)), None)


def _vendedor(ws, respaldo):
    for r in range(1, 8):
        for c in ws[r]:
            if isinstance(c.value, str) and "COBRANZA" in c.value.upper():
                for rr in range(r + 1, r + 4):
                    for cc in ws[rr]:
                        if isinstance(cc.value, str) and cc.value.strip():
                            return re.sub(r"\s+", " ", cc.value).strip().upper()
    return respaldo


def leer(path: Path) -> tuple[list[dict], list[str]]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = _pick_sheet(wb)
    h, cells = _find_header(ws)
    cf, cc, ct = _col(cells, "FOLIO"), _col(cells, "CLIENTE"), _col(cells, "TOTAL")
    cm, ca, cp = _col(cells, "COMUNA"), _col(cells, "ABONO"), _col(cells, "POR PAGAR")
    cd = _col(cells, "FECHA") or cf + 1
    primera_pago = (ca or ct) + 1
    pagos = [c for c in sorted(cells) if primera_pago <= c < (cp or 10 ** 6)] if ca else []
    vend = _vendedor(ws, re.sub(r"[_ ]+", " ", path.stem.replace("_DIC", "")).strip().upper())
    lineas = []
    for r in range(h + 1, ws.max_row + 1):
        folio, cli, tot = ws.cell(r, cf).value, ws.cell(r, cc).value, ws.cell(r, ct).value
        if not (isinstance(folio, (int, float)) and isinstance(cli, str) and isinstance(tot, (int, float))):
            continue
        txt = " ".join(str(c.value) for c in ws[r] if isinstance(c.value, str))
        if "ANULAD" in up(txt):
            continue
        total = parse_money(tot)
        pagado = (parse_money(ws.cell(r, ca).value) or 0) if ca else 0
        pagado += sum(parse_money(ws.cell(r, c).value) or 0 for c in pagos)
        lineas.append({
            "clave": f"|{int(folio)}", "tipo": "", "folio": int(folio),
            "fecha": parse_date(ws.cell(r, cd).value), "cliente": " ".join(cli.split()),
            "cliente_norm": norm_cliente(cli),
            "comuna": (ws.cell(r, cm).value or "").strip() if cm else "",
            "vendedor": vend, "total": total, "pagado": pagado, "saldo": total - pagado,
        })
    return lineas, []


def leer_varios(paths) -> tuple[list[dict], list[str]]:
    todas, avisos, vistas = [], [], {}
    for p in paths:
        ls, _ = leer(Path(p))
        for l in ls:
            if l["clave"] in vistas:
                avisos.append(f"Folio {l['folio']} repetido ({vistas[l['clave']]} y {l['vendedor']}): se conserva el primero.")
                continue
            vistas[l["clave"]] = l["vendedor"]
            todas.append(l)
    return todas, avisos
