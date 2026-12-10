import math
import re
import unicodedata
from datetime import date, datetime, timedelta


def up(s) -> str:
    """Mayúsculas, sin tildes y con espacios simples."""
    t = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", t).strip()


def norm_cliente(s) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9& ]", " ", up(s))).strip()


def _redondear(x: float) -> int:
    """Redondeo comercial (0,5 sube), no el 'bancario' de Python."""
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def parse_money(v):
    """Acepta 1234, 1234.0, '$ 1.234.567', '1.234,50', '(1.234)'. Devuelve int (pesos) o None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return _redondear(v)
    s = str(v).strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = re.sub(r"[^\d.,]", "", s)
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        n = _redondear(float(s))
    except ValueError:
        return None
    return -n if neg else n


def parse_int(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    d = re.sub(r"\D", "", str(v))
    return int(d) if d else None


def parse_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:      # número de serie de Excel
        return (datetime(1899, 12, 30) + timedelta(days=float(v))).date()
    if isinstance(v, str) and v.strip():
        s = v.strip().split()[0]
        for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                pass
    return None


MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
         "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]


def fmt_fecha(d: date) -> str:
    return d.strftime("%d/%m/%Y")
