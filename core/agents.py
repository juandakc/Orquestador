"""Coordinación de agentes locales para planificar, generar y validar informes."""
import json
import re
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from . import reports


CAMPO_INFORME = (
    ("folio", "Folio", False),
    ("fecha", "Fecha de emisión", False),
    ("cliente", "Cliente", False),
    ("comuna", "Comuna", False),
    ("vendedor", "Vendedor", False),
    ("tipo", "Tipo de documento", False),
    ("total", "Total", True),
    ("pagado", "Abonado total", True),
    ("saldo", "Saldo pendiente", True),
    ("abono_previo", "Abonado antes del período", True),
    ("cobrado_periodo", "Cobrado en el período", True),
    ("dias_mora", "Días desde la emisión", True),
    ("tramo", "Tramo de antigüedad", False),
)
ETIQUETAS_CAMPO = {clave: etiqueta for clave, etiqueta, _ in CAMPO_INFORME}
CLAVES_NUMERICAS = {clave for clave, _, numerico in CAMPO_INFORME if numerico}


@dataclass(frozen=True)
class DefinicionInforme:
    clave: str
    categoria: str
    nombre: str
    descripcion: str
    generar: Callable | None = None
    campos: tuple[str, ...] = ()
    agrupar_por: str | None = None
    incluir_totales: bool = True


INFORMES_BASE = (
    DefinicionInforme("vendedores", "Cobranza y cartera", "Cobranza por vendedor",
                      "Un Excel por vendedor, con facturas, abonos y saldo pendiente."),
    DefinicionInforme("consolidado", "Cobranza y cartera", "Cartera consolidada",
                      "Resumen por vendedor, antigüedad de deuda y principales deudores."),
    DefinicionInforme("comparativo", "Seguimiento y ventas", "Comparativo entre cortes",
                      "Muestra facturas nuevas, pagos, ajustes y salidas de cartera."),
    DefinicionInforme("ventas", "Seguimiento y ventas", "Ventas por vendedor y mes",
                      "Compara ventas mensuales por vendedor usando los cortes cargados."),
)

CLAVES_INFORMES_INTEGRADOS = {informe.clave for informe in INFORMES_BASE}


class CatalogoInformes:
    """Catálogo integrado y extensible con informes configurables o generadores avanzados."""

    def __init__(self, informes=INFORMES_BASE):
        self._informes = {}
        for informe in informes:
            self.registrar(informe)

    def registrar(self, informe: DefinicionInforme):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", informe.clave):
            raise ValueError("La clave del informe debe usar minúsculas, números y guion bajo.")
        if informe.clave in self._informes:
            raise ValueError(f"Ya existe un informe con la clave {informe.clave!r}.")
        if not informe.nombre.strip() or not informe.categoria.strip():
            raise ValueError("El informe debe tener nombre y categoría.")
        if informe.clave not in CLAVES_INFORMES_INTEGRADOS and informe.generar is None:
            if not informe.campos or any(campo not in ETIQUETAS_CAMPO for campo in informe.campos):
                raise ValueError("Un informe personalizado debe seleccionar campos disponibles.")
            if len(set(informe.campos)) != len(informe.campos):
                raise ValueError("Un informe personalizado no puede repetir columnas.")
            if informe.agrupar_por and informe.agrupar_por not in informe.campos:
                raise ValueError("El campo de agrupación debe formar parte del informe.")
        self._informes[informe.clave] = informe

    def todos(self) -> list[DefinicionInforme]:
        return list(self._informes.values())

    def obtener(self, clave: str) -> DefinicionInforme | None:
        return self._informes.get(clave)

    def eliminar(self, clave: str):
        if clave in CLAVES_INFORMES_INTEGRADOS:
            raise ValueError("Los informes integrados no se pueden quitar del catálogo.")
        if clave not in self._informes:
            raise ValueError(f"No existe el informe {clave!r}.")
        del self._informes[clave]


class ErrorAgentes(RuntimeError):
    """Error visible de conexión, planificación o ejecución del flujo de agentes."""


class SolicitudNoSoportada(ValueError):
    """La solicitud pide datos que los informes seleccionados no pueden producir."""


class OllamaLocal:
    """Cliente limitado a Ollama en localhost; no transmite archivos a servicios externos."""

    def __init__(self, modelo: str = "", timeout: int = 180):
        self.modelo = modelo.strip()
        self.timeout = timeout

    def _solicitar_json(self, ruta: str, cuerpo: dict | None = None):
        datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
        solicitud = urllib.request.Request(
            f"http://127.0.0.1:11434{ruta}",
            data=datos,
            headers={"Content-Type": "application/json"} if datos is not None else {},
            method="POST" if datos is not None else "GET",
        )
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(solicitud, timeout=self.timeout) as respuesta:
                return json.loads(respuesta.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            raise ErrorAgentes(
                "No se pudo conectar con Ollama en este equipo. Inicia Ollama y vuelve a comprobar la conexión."
            ) from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ErrorAgentes("Ollama devolvió una respuesta inválida.") from exc

    def modelos(self) -> list[str]:
        respuesta = self._solicitar_json("/api/tags")
        modelos = respuesta.get("models") if isinstance(respuesta, dict) else None
        if not isinstance(modelos, list):
            raise ErrorAgentes("Ollama no devolvió una lista de modelos.")
        return [modelo["name"] for modelo in modelos
                if isinstance(modelo, dict) and isinstance(modelo.get("name"), str)]

    def planificar(self, solicitud: str, informes: list[DefinicionInforme]) -> dict:
        if not self.modelo:
            raise ValueError("Selecciona un modelo local de Ollama.")
        disponibles = [
            {"clave": i.clave, "nombre": i.nombre, "descripcion": i.descripcion}
            for i in informes
        ]
        sistema = (
            "Eres el agente planificador de un sistema de informes financieros. "
            "Evalúa si la solicitud puede satisfacerse usando exclusivamente los informes disponibles. "
            "No inventes columnas, datos, filtros, cálculos ni informes. No tienes acceso a los archivos ni "
            "a datos de clientes. Devuelve únicamente JSON con las claves "
            '"no_cubiertas" (lista de requisitos explícitos que no pueden satisfacerse) y '
            '"observaciones" (lista breve de límites o aclaraciones). Si todo está cubierto, usa listas vacías.'
        )
        contenido = json.dumps(
            {"solicitud": solicitud, "informes_seleccionados": disponibles},
            ensure_ascii=False,
        )
        respuesta = self._solicitar_json("/api/chat", {
            "model": self.modelo,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": contenido},
            ],
        })
        try:
            texto = respuesta["message"]["content"]
            plan = json.loads(texto)
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ErrorAgentes("El agente planificador devolvió un plan inválido.") from exc
        if not isinstance(plan, dict):
            raise ErrorAgentes("El agente planificador devolvió un plan inválido.")
        for clave in ("no_cubiertas", "observaciones"):
            valores = plan.get(clave, [])
            if not isinstance(valores, list) or any(not isinstance(valor, str) for valor in valores):
                raise ErrorAgentes("El agente planificador devolvió un plan inválido.")
            plan[clave] = [valor.strip() for valor in valores if valor.strip()]
        return plan


class OrquestadorInformes:
    def __init__(self, cliente: OllamaLocal, catalogo: CatalogoInformes | None = None):
        self.cliente = cliente
        self.catalogo = catalogo or CatalogoInformes()

    def ejecutar(self, almacen, cid: int, opciones: set[str], base: Path, empresa: str,
                 cid_ant: int | None, solicitud: str, progreso: Callable[[str], None] | None = None):
        def informar(texto):
            if progreso:
                progreso(texto)

        if not solicitud.strip():
            raise SolicitudNoSoportada("Describe qué información necesitas en los informes.")
        if not opciones:
            raise SolicitudNoSoportada("Selecciona al menos un tipo de informe.")

        informes = []
        for clave in sorted(opciones):
            informe = self.catalogo.obtener(clave)
            if informe is None:
                raise SolicitudNoSoportada(f"El catálogo no contiene el informe {clave!r}.")
            informes.append(informe)

        corte = almacen.corte(cid)
        if corte is None:
            raise SolicitudNoSoportada("El corte seleccionado ya no está disponible.")
        informar(f"Agente importador: corte {corte['fecha']} listo para procesar.")

        informar("Agente planificador IA: revisando la solicitud con el catálogo seleccionado.")
        plan = self.cliente.planificar(solicitud, informes)
        informar("Agente planificador IA: solicitud revisada con el catálogo.")
        if plan["no_cubiertas"]:
            requisitos = "; ".join(plan["no_cubiertas"])
            raise SolicitudNoSoportada(
                f"El catálogo actual no cubre estos requisitos: {requisitos}. "
                "No se generaron informes para evitar omitir información solicitada."
            )

        destino = Path(base) / f"corte_{corte['fecha']}"
        informar("Agente generador: creando los Excel con las reglas financieras existentes.")
        integrados = {i.clave for i in informes if i.clave in CLAVES_INFORMES_INTEGRADOS}
        rutas, avisos = reports.generar(
            almacen, cid, integrados, destino, empresa, cid_ant
        ) if integrados else ([], [])
        for informe in informes:
            if informe.generar is not None:
                nuevas_rutas, nuevos_avisos = informe.generar(
                    almacen, cid, destino, empresa, cid_ant
                )
                rutas.extend(nuevas_rutas)
                avisos.extend(nuevos_avisos)
            elif informe.clave not in CLAVES_INFORMES_INTEGRADOS:
                rutas.append(generar_informe_personalizado(
                    almacen, cid, destino, empresa, cid_ant, informe
                ))
        informar(f"Agente generador: {len(rutas)} archivo(s) listos para validar.")
        avisos.extend(plan["observaciones"])
        if not rutas:
            raise SolicitudNoSoportada(
                "No se generaron archivos. Revisa si el corte contiene datos para los informes seleccionados."
            )

        informar("Agente validador: comprobando que cada Excel exista y se pueda abrir.")
        validar_archivos(rutas)
        informar(f"Agente validador: {len(rutas)} archivo(s) comprobados correctamente.")
        return destino, rutas, avisos


def generar_informe_personalizado(almacen, cid: int, destino: Path, empresa: str,
                                 cid_ant: int | None, informe: DefinicionInforme) -> Path:
    corte = almacen.corte(cid)
    if corte is None:
        raise SolicitudNoSoportada("El corte seleccionado ya no está disponible.")
    fecha_corte = date.fromisoformat(corte["fecha"])
    corte_anterior = almacen.corte(cid_ant) if cid_ant else almacen.anterior(corte["fecha"])
    anteriores = {linea["clave"]: linea for linea in almacen.lineas(corte_anterior["id"])} \
        if corte_anterior else {}
    filas = []
    for linea in almacen.lineas(cid):
        dias = (fecha_corte - linea["fecha"]).days if linea["fecha"] else 0
        anterior = anteriores.get(linea["clave"])
        if corte_anterior:
            abono_previo = anterior["pagado"] if anterior else 0
            cobrado = linea["pagado"] - abono_previo
        else:
            abono_previo, cobrado = linea["pagado"], 0
        tramo = ("0-30" if dias <= 30 else "31-60" if dias <= 60 else "61-90" if dias <= 90 else "91+") \
            if linea["saldo"] > 0 else "Sin deuda"
        filas.append({
            **linea,
            "abono_previo": abono_previo,
            "cobrado_periodo": cobrado,
            "dias_mora": dias,
            "tramo": tramo,
        })
    if not filas:
        raise SolicitudNoSoportada("El corte no contiene filas para el informe personalizado.")

    columnas = [campo for campo in informe.campos if campo in ETIQUETAS_CAMPO]
    numericas = [campo for campo in columnas if campo in CLAVES_NUMERICAS]
    wb = openpyxl.Workbook()
    if informe.agrupar_por:
        resumen = wb.active
        resumen.title = "RESUMEN"
        grupos = {}
        for fila in filas:
            clave = fila.get(informe.agrupar_por)
            grupos.setdefault(clave, []).append(fila)
        columnas_resumen = [informe.agrupar_por, "cantidad"] + numericas
        etiquetas_resumen = [ETIQUETAS_CAMPO[informe.agrupar_por], "Cantidad"] + [
            ETIQUETAS_CAMPO[campo] for campo in numericas
        ]
        filas_resumen = []
        for clave in sorted(grupos, key=lambda valor: "" if valor is None else str(valor).casefold()):
            conjunto = grupos[clave]
            filas_resumen.append({
                informe.agrupar_por: clave,
                "cantidad": len(conjunto),
                **{campo: sum(fila[campo] or 0 for fila in conjunto) for campo in numericas},
            })
        if informe.incluir_totales:
            filas_resumen.append({
                informe.agrupar_por: "TOTAL GENERAL",
                "cantidad": len(filas),
                **{campo: sum(fila[campo] or 0 for fila in filas) for campo in numericas},
                "_total": True,
            })
        _escribir_hoja_personalizada(resumen, f"{informe.nombre} — {empresa}", columnas_resumen,
                                     etiquetas_resumen, filas_resumen)
    else:
        wb.active.title = "DETALLE"

    detalle = wb["DETALLE"] if "DETALLE" in wb.sheetnames else wb.create_sheet("DETALLE")
    filas_detalle = [{campo: fila.get(campo) for campo in columnas} for fila in filas]
    if informe.incluir_totales and numericas:
        filas_detalle.append({
            **{campo: ("TOTAL GENERAL" if indice == 0 else None)
               for indice, campo in enumerate(columnas)},
            **{campo: sum(fila[campo] or 0 for fila in filas) for campo in numericas},
            "_total": True,
        })
    _escribir_hoja_personalizada(detalle, f"{informe.nombre} — {empresa}", columnas,
                                 [ETIQUETAS_CAMPO[campo] for campo in columnas], filas_detalle)

    nombre = re.sub(r"[^A-Z0-9]+", "_", informe.nombre.upper()).strip("_") or "INFORME"
    ruta = Path(destino) / f"{nombre}_{informe.clave.upper()}_{fecha_corte:%Y%m%d}.xlsx"
    Path(destino).mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


def _escribir_hoja_personalizada(ws, titulo: str, columnas: list[str], etiquetas: list[str],
                                 filas: list[dict]):
    ws.sheet_view.showGridLines = False
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columnas))
    ws.cell(1, 1, titulo).font = Font(bold=True, size=14, color="1F3864")
    ws.cell(1, 1).alignment = Alignment(vertical="center")
    for indice, etiqueta in enumerate(etiquetas, 1):
        celda = ws.cell(3, indice, etiqueta)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="1F3864")
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for fila_indice, fila in enumerate(filas, 4):
        es_total = fila.get("_total", False)
        for columna_indice, clave in enumerate(columnas, 1):
            celda = ws.cell(fila_indice, columna_indice, fila.get(clave))
            if clave in CLAVES_NUMERICAS or clave == "cantidad":
                celda.number_format = "#,##0"
            elif clave == "fecha":
                celda.number_format = "dd/mm/yyyy"
            if es_total:
                celda.font = Font(bold=True)
                celda.fill = PatternFill("solid", fgColor="D9E1F2")
    ws.freeze_panes = "A4"
    ultima_fila = max(3, len(filas) + 3)
    ultima_columna = get_column_letter(len(columnas))
    ws.auto_filter.ref = f"A3:{ultima_columna}{ultima_fila}"
    for indice, etiqueta in enumerate(etiquetas, 1):
        valores = [str(fila.get(columnas[indice - 1]) or "") for fila in filas[:100]]
        ancho = max([len(etiqueta)] + [len(valor) for valor in valores])
        ws.column_dimensions[get_column_letter(indice)].width = min(max(ancho + 2, 12), 42)


def validar_archivos(rutas: list[Path]):
    for ruta in rutas:
        ruta = Path(ruta)
        if not ruta.is_file() or ruta.stat().st_size == 0:
            raise ErrorAgentes(f"El archivo esperado no existe o está vacío: {ruta.name}")
        if ruta.suffix.lower() != ".xlsx":
            raise ErrorAgentes(f"El archivo generado no es un Excel .xlsx: {ruta.name}")
        try:
            libro = openpyxl.load_workbook(ruta, read_only=True, data_only=False)
            hojas = libro.sheetnames
            libro.close()
        except (OSError, InvalidFileException, zipfile.BadZipFile) as exc:
            raise ErrorAgentes(f"No se pudo validar el Excel {ruta.name}: {exc}") from exc
        if not hojas:
            raise ErrorAgentes(f"El Excel generado no contiene hojas: {ruta.name}")
