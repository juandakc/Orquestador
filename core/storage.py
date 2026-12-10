"""Guarda cada archivo cargado como un 'corte' (foto de la cartera a una fecha) en una base SQLite local."""
import json
import sqlite3
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cortes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fecha TEXT NOT NULL UNIQUE,
  archivo TEXT,
  creado TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS lineas (
  corte_id INTEGER NOT NULL REFERENCES cortes(id) ON DELETE CASCADE,
  clave TEXT NOT NULL, tipo TEXT, folio INTEGER NOT NULL, fecha TEXT,
  cliente TEXT, cliente_norm TEXT, comuna TEXT, vendedor TEXT,
  total INTEGER, pagado INTEGER, saldo INTEGER,
  PRIMARY KEY (corte_id, clave)
);
CREATE TABLE IF NOT EXISTS vendedores (
  corte_id INTEGER NOT NULL REFERENCES cortes(id) ON DELETE CASCADE,
  nombre TEXT NOT NULL,
  PRIMARY KEY (corte_id, nombre)
);
CREATE TABLE IF NOT EXISTS nomina_vendedores (
  nombre TEXT PRIMARY KEY,
  activo INTEGER NOT NULL DEFAULT 1
);
"""


class Almacen:
    def __init__(self, carpeta: Path | None = None):
        self.carpeta = Path(carpeta) if carpeta else Path.home() / "InformesCobranza"
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.carpeta / "datos.db")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.db.execute(
            "INSERT OR IGNORE INTO nomina_vendedores(nombre) "
            "SELECT nombre FROM vendedores"
        )
        self.db.execute(
            "INSERT OR IGNORE INTO nomina_vendedores(nombre) "
            "SELECT DISTINCT vendedor FROM lineas WHERE vendedor IS NOT NULL AND TRIM(vendedor) <> ''"
        )
        self.db.commit()

    # --- cortes ---
    def guardar_corte(self, fecha: date, archivo: str, lineas: list[dict], vendedores=None) -> int:
        self.db.execute("DELETE FROM cortes WHERE fecha=?", (fecha.isoformat(),))      # recargar = reemplazar
        cid = self.db.execute("INSERT INTO cortes(fecha, archivo) VALUES (?,?)",
                              (fecha.isoformat(), archivo)).lastrowid
        self.db.executemany(
            "INSERT INTO lineas VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, l["clave"], l["tipo"], l["folio"], l["fecha"].isoformat() if l["fecha"] else None,
              l["cliente"], l["cliente_norm"], l["comuna"], l["vendedor"], l["total"], l["pagado"], l["saldo"])
             for l in lineas])
        nombres = {" ".join(str(nombre).split()).upper() for nombre in (vendedores or ()) if str(nombre).strip()}
        nombres.update(
            " ".join(str(l["vendedor"]).split()).upper() for l in lineas if l.get("vendedor")
        )
        self.db.executemany("INSERT INTO vendedores VALUES (?,?)", [(cid, n) for n in nombres])
        self.db.executemany(
            "INSERT OR IGNORE INTO nomina_vendedores(nombre) VALUES (?)", [(nombre,) for nombre in nombres]
        )
        self.db.commit()
        return cid

    def cortes(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT c.id, c.fecha, c.archivo, COUNT(l.clave) AS n, COALESCE(SUM(l.saldo),0) AS saldo "
            "FROM cortes c LEFT JOIN lineas l ON l.corte_id=c.id GROUP BY c.id ORDER BY c.fecha DESC").fetchall()

    def corte(self, cid: int):
        return self.db.execute("SELECT * FROM cortes WHERE id=?", (cid,)).fetchone()

    def anterior(self, fecha: str):
        return self.db.execute("SELECT * FROM cortes WHERE fecha<? ORDER BY fecha DESC LIMIT 1", (fecha,)).fetchone()

    def lineas(self, cid: int) -> list[dict]:
        out = []
        for r in self.db.execute("SELECT * FROM lineas WHERE corte_id=?", (cid,)):
            d = dict(r)
            d["fecha"] = date.fromisoformat(d["fecha"]) if d["fecha"] else None
            out.append(d)
        return out

    def vendedores(self, cid: int) -> list[str]:
        if self.corte(cid) is None:
            return []
        return [r["nombre"] for r in self.db.execute(
            "SELECT nombre FROM nomina_vendedores WHERE activo=1 ORDER BY nombre"
        )]

    def nomina_vendedores(self) -> list[dict]:
        return [
            {"nombre": r["nombre"], "activo": bool(r["activo"])}
            for r in self.db.execute("SELECT nombre, activo FROM nomina_vendedores ORDER BY nombre")
        ]

    def guardar_nomina_vendedores(self, activos):
        nombres_activos = {" ".join(str(nombre).split()).upper() for nombre in activos if str(nombre).strip()}
        self.db.execute("UPDATE nomina_vendedores SET activo=0")
        self.db.executemany(
            "INSERT INTO nomina_vendedores(nombre, activo) VALUES (?,1) "
            "ON CONFLICT(nombre) DO UPDATE SET activo=1",
            [(nombre,) for nombre in nombres_activos],
        )
        self.db.commit()

    def todas_las_lineas(self) -> list[dict]:
        """Todas las facturas conocidas; si una está en varios cortes gana el más reciente."""
        vistas = {}
        for c in sorted(self.cortes(), key=lambda r: r["fecha"]):
            for l in self.lineas(c["id"]):
                vistas[l["clave"]] = l
        return list(vistas.values())

    def eliminar_corte(self, cid: int):
        self.db.execute("DELETE FROM cortes WHERE id=?", (cid,))
        self.db.commit()

    # --- preferencias y perfiles de columnas ---
    def _json(self, nombre):
        p = self.carpeta / nombre
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def _guardar_json(self, nombre, datos):
        (self.carpeta / nombre).write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")

    def config(self) -> dict:
        return {"empresa": "CODIAL SPA", **self._json("config.json")}

    def guardar_config(self, **kw):
        self._guardar_json("config.json", {**self._json("config.json"), **kw})

    def perfil(self, firma: str):
        return self._json("perfiles.json").get(firma)

    def guardar_perfil(self, firma: str, nombres_por_campo: dict):
        p = self._json("perfiles.json")
        p[firma] = nombres_por_campo
        self._guardar_json("perfiles.json", p)

    def informes_personalizados(self) -> list[dict]:
        return self._json("informes_personalizados.json").get("informes", [])

    def guardar_informe_personalizado(self, informe: dict):
        informes = self.informes_personalizados()
        if any(actual["clave"] == informe["clave"] for actual in informes):
            raise ValueError(f"Ya existe el informe {informe['clave']!r}.")
        informes.append(informe)
        self._guardar_json("informes_personalizados.json", {"informes": informes})

    def eliminar_informe_personalizado(self, clave: str):
        informes = self.informes_personalizados()
        restantes = [informe for informe in informes if informe["clave"] != clave]
        if len(restantes) == len(informes):
            raise ValueError(f"No existe el informe {clave!r}.")
        self._guardar_json("informes_personalizados.json", {"informes": restantes})
