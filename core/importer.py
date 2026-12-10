"""Lee un Excel/CSV exportado de Obuma (o de cualquier ERP) sin conocer su formato de antemano:
detecta la fila de encabezados y propone qué columna es cada dato. Ella lo confirma una vez y
la app lo recuerda para los siguientes archivos con las mismas columnas."""
import csv
import html.parser
from pathlib import Path

import openpyxl

from .util import norm_cliente, parse_date, parse_int, parse_money, up

# campo, etiqueta, obligatorio
CAMPOS = [
    ("folio", "Folio / N° de documento", True),
    ("fecha", "Fecha de emisión", True),
    ("cliente", "Cliente / Razón social", True),
    ("total", "Total", True),
    ("vendedor", "Vendedor", False),
    ("comuna", "Comuna", False),
    ("saldo", "Saldo / Por pagar", False),
    ("pagado", "Abonado / Pagado", False),
    ("tipo", "Tipo de documento", False),
    ("estado", "Estado (para excluir anuladas)", False),
]

EXACTO = {
    "tipo": ["TIPO", "TIPO DOCUMENTO", "TIPO DOC", "TIPO DE DOCUMENTO", "DOCUMENTO"],
    "folio": ["FOLIO", "NUMERO", "NRO", "N DOC", "NUM DOC", "NUMERO DOCUMENTO", "N DOCUMENTO",
              "NRO DOCUMENTO", "NUMERO DE DOCUMENTO", "N"],
    "fecha": ["FECHA", "FECHA EMISION", "FECHA DE EMISION", "FECHA DOCUMENTO", "EMISION"],
    "cliente": ["CLIENTE", "RAZON SOCIAL", "CLIENTE RAZON SOCIAL", "NOMBRE CLIENTE", "NOMBRE"],
    "comuna": ["COMUNA"],
    "vendedor": ["VENDEDOR", "VENDEDORA", "EJECUTIVO", "VEND"],
    "total": ["TOTAL", "MONTO TOTAL", "VALOR TOTAL", "MONTO", "TOTAL DOCUMENTO", "TOTAL VENTA"],
    "pagado": ["ABONO", "ABONOS", "PAGADO", "PAGOS", "MONTO PAGADO", "TOTAL PAGADO", "ABONADO", "COBRADO"],
    "saldo": ["SALDO", "POR PAGAR", "SALDO PENDIENTE", "PENDIENTE", "POR COBRAR", "DEUDA", "SALDO POR PAGAR"],
    "estado": ["ESTADO"],
}
CONTIENE = [
    ("tipo", ["TIPO"]), ("folio", ["FOLIO"]), ("fecha", ["FECHA"]), ("cliente", ["CLIENTE", "RAZON"]),
    ("comuna", ["COMUNA"]), ("vendedor", ["VENDEDOR"]),
    ("saldo", ["SALDO", "POR PAGAR", "POR COBRAR", "PENDIENTE"]),
    ("pagado", ["ABONO", "PAGADO", "ABONADO"]), ("total", ["TOTAL", "MONTO"]), ("estado", ["ESTADO"]),
]


def detectar(encabezados: list[str]) -> dict:
    """{campo: indice_de_columna} según nombres de columna parecidos."""
    cols = [up(h) for h in encabezados]
    res, usadas = {}, set()
    for campo, nombres in EXACTO.items():
        for i, c in enumerate(cols):
            if i not in usadas and c in nombres:
                res[campo] = i
                usadas.add(i)
                break
    for campo, claves in CONTIENE:
        if campo in res:
            continue
        for i, c in enumerate(cols):
            if i not in usadas and c and any(k in c for k in claves):
                res[campo] = i
                usadas.add(i)
                break
    return res


# ---------- lectura de archivos ----------
class _TablasHTML(html.parser.HTMLParser):
    """Muchos ERP exportan 'Excel' que en realidad es una tabla HTML."""
    def __init__(self):
        super().__init__()
        self.filas, self._fila, self._celda, self._en_celda = [], None, [], False

    def handle_starttag(self, tag, a):
        if tag == "tr":
            self._fila = []
        elif tag in ("td", "th"):
            self._en_celda, self._celda = True, []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._fila is not None:
            self._fila.append("".join(self._celda).strip())
            self._en_celda = False
        elif tag == "tr" and self._fila is not None:
            if any(self._fila):
                self.filas.append(self._fila)
            self._fila = None

    def handle_data(self, d):
        if self._en_celda:
            self._celda.append(d)


def _leer_filas(path: Path) -> list[list]:
    suf = path.suffix.lower()
    head = path.read_bytes()[:512].lstrip().lower()
    if head.startswith(b"<") and (b"<html" in head or b"<table" in head or b"<!doctype" in head):
        p = _TablasHTML()
        p.feed(path.read_text(encoding="utf-8", errors="ignore"))
        return p.filas
    if suf in (".csv", ".txt"):
        raw = path.read_bytes()
        try:
            txt = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            txt = raw.decode("latin-1")
        dial = csv.Sniffer().sniff(txt[:4000], delimiters=";,\t|")
        return [r for r in csv.reader(txt.splitlines(), dial) if any(c.strip() for c in r)]
    if suf == ".xls" and not head.startswith(b"pk"):
        try:
            import xlrd
            ws = xlrd.open_workbook(path).sheet_by_index(0)
            return [ws.row_values(r) for r in range(ws.nrows)]
        except ImportError:
            raise ValueError("Este archivo es .xls antiguo. Ábrelo en Excel y guárdalo como .xlsx.")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def leer_tabla(path: Path):
    """Devuelve (encabezados, filas) eligiendo como encabezado la fila que más columnas reconoce."""
    filas = _leer_filas(Path(path))
    mejor, mejor_n = 0, -1
    for i, f in enumerate(filas[:40]):
        n = len(detectar([("" if c is None else str(c)) for c in f]))
        if n > mejor_n:
            mejor, mejor_n = i, n
    enc = [("" if c is None else str(c).strip()) for c in filas[mejor]]
    return enc, filas[mejor + 1:]


def firma(encabezados: list[str]) -> str:
    return "|".join(up(h) for h in encabezados if h)


# ---------- conversión a líneas estándar ----------
def convertir(filas: list[list], mapa: dict) -> tuple[list[dict], list[str]]:
    """mapa: {campo: indice}. Devuelve (lineas, avisos)."""
    falta = [etq for c, etq, ob in CAMPOS if ob and c not in mapa]
    if falta:
        raise ValueError("Falta indicar la columna de: " + ", ".join(falta))
    g = lambda fila, campo: (fila[mapa[campo]] if campo in mapa and mapa[campo] < len(fila) else None)
    lineas, avisos, vistos = [], [], set()
    sin_pago = "saldo" not in mapa and "pagado" not in mapa
    anuladas = sin_fecha = dup = 0
    for fila in filas:
        folio = parse_int(g(fila, "folio"))
        total = parse_money(g(fila, "total"))
        cliente = g(fila, "cliente")
        if folio is None or total is None or not str(cliente or "").strip():
            continue                                    # filas de totales, títulos, notas
        if "estado" in mapa and "ANUL" in up(g(fila, "estado") or ""):
            anuladas += 1
            continue
        tipo = up(g(fila, "tipo") or "")
        clave = f"{tipo}|{folio}"
        if clave in vistos:
            dup += 1
            continue
        vistos.add(clave)
        fecha = parse_date(g(fila, "fecha"))
        sin_fecha += fecha is None
        saldo = parse_money(g(fila, "saldo"))
        pagado = parse_money(g(fila, "pagado"))
        if saldo is None and pagado is not None:
            saldo = total - pagado
        if saldo is None:
            saldo = total
        pagado = total - saldo
        lineas.append({
            "clave": clave, "tipo": tipo, "folio": folio, "fecha": fecha,
            "cliente": " ".join(str(cliente).split()), "cliente_norm": norm_cliente(cliente),
            "comuna": " ".join(str(g(fila, "comuna") or "").split()),
            "vendedor": " ".join(str(g(fila, "vendedor") or "").split()).upper() or "SIN VENDEDOR",
            "total": total, "pagado": pagado, "saldo": saldo,
        })
    if sin_pago:
        avisos.append("El archivo no trae columna de saldo ni de abonos: todas las facturas se tratan como pendientes.")
    if "vendedor" not in mapa:
        avisos.append("No se indicó columna de vendedor: todo queda como 'SIN VENDEDOR'.")
    if anuladas:
        avisos.append(f"{anuladas} documentos anulados excluidos.")
    if dup:
        avisos.append(f"{dup} filas repetidas (mismo tipo y folio) ignoradas.")
    if sin_fecha:
        avisos.append(f"{sin_fecha} facturas sin fecha válida (no entrarán bien en antigüedad ni ventas por mes).")
    return lineas, avisos
