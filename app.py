"""Interfaz de escritorio para solicitar informes a agentes locales."""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.platform.application import ApplicationContext
from core.platform.runtime_config import ConfigCorruptionError

from core.agent_runtime import (
    ErrorAgentes,
    OrquestadorInformes,
    SolicitudNoSoportada,
    TrabajoPreparado,
)


ESTILO = """
QWidget { font-family: "Segoe UI"; font-size: 10pt; color: #1d1d1f; }
QMainWindow, QWidget#fondo, QWidget#contenido { background: #f5f5f7; }
QLabel#titulo { font-size: 24pt; font-weight: 650; color: #1d1d1f; }
QLabel#subtitulo, QLabel#secundario { color: #6e6e73; }
QLabel#paso { font-size: 12pt; font-weight: 650; color: #1d1d1f; }
QLabel#estadoAgente { color: #48484a; }
QGroupBox {
    background: #ffffff; font-size: 11pt; font-weight: 600;
    border: 1px solid #e5e5ea; border-radius: 12px;
    margin-top: 16px; padding: 18px 16px 14px;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 16px; padding: 0 6px;
    color: #1d1d1f; background: #f5f5f7;
}
QLineEdit, QComboBox {
    background: #ffffff; border: 1px solid #d2d2d7; border-radius: 8px;
    padding: 7px 10px; min-height: 22px;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border: 1px solid #007aff; }
QPlainTextEdit {
    background: #ffffff; border: 1px solid #d2d2d7; border-radius: 8px;
    padding: 10px; selection-background-color: #007aff;
}
QPushButton {
    background: #ffffff; border: 1px solid #d2d2d7; border-radius: 8px;
    padding: 8px 14px; min-height: 24px;
}
QPushButton:hover { background: #f2f2f7; border-color: #b8b8bd; }
QPushButton:pressed { background: #e5e5ea; }
QPushButton:disabled { color: #98989d; background: #f2f2f7; border-color: #e5e5ea; }
QPushButton#principal {
    background: #007aff; color: #ffffff; border: 0; border-radius: 9px;
    font-size: 11pt; font-weight: 650; padding: 11px 20px; min-height: 30px;
}
QPushButton#principal:hover { background: #0066d6; }
QScrollArea { border: 0; background: #f5f5f7; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 3px; }
QScrollBar::handle:vertical { background: #c7c7cc; border-radius: 5px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QFrame#tarjetaAgente {
    background: #fbfbfd; border: 1px solid #e5e5ea; border-radius: 9px;
}
"""


def ruta_recurso(nombre: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / nombre


class TrabajoAgente(QThread):
    progreso = Signal(str)
    modelos_listos = Signal(list)
    plan_listo = Signal(object)
    informe_listo = Signal(object)
    error = Signal(str)

    def __init__(self, tipo: str, archivo: Path | None = None, modelo: str = "",
                 solicitud: str = "", salida: Path | None = None,
                 trabajo: TrabajoPreparado | None = None):
        super().__init__()
        self.tipo = tipo
        self.archivo = archivo
        self.modelo = modelo
        self.solicitud = solicitud
        self.salida = salida
        self.trabajo = trabajo

    def run(self):
        orquestador = OrquestadorInformes()
        try:
            if self.tipo == "modelos":
                self.modelos_listos.emit(orquestador.ollama.modelos())
            elif self.tipo == "preparar":
                trabajo = orquestador.preparar(
                    self.archivo, self.modelo, self.solicitud, self.progreso.emit
                )
                self.plan_listo.emit(trabajo)
            elif self.tipo == "generar":
                resultado = orquestador.ejecutar(
                    self.trabajo, self.salida, self.progreso.emit
                )
                self.informe_listo.emit(resultado)
        except (
            ErrorAgentes, SolicitudNoSoportada, OSError, ValueError, TypeError, KeyError, IndexError
        ) as exc:
            self.error.emit(str(exc))


class Ventana(QMainWindow):
    def __init__(self, context: ApplicationContext):
        super().__init__()
        self.context = context
        self.setWindowTitle("Agentes de informes | Marina Vital")
        self.setMinimumSize(980, 680)
        self.resize(1440, 960)
        self.archivo: Path | None = None
        self.trabajo: TrabajoPreparado | None = None
        self.resultado = None
        self.worker: TrabajoAgente | None = None
        self.worker_tipo: str | None = None
        self.pending_error: str | None = None
        self.modelos: list[str] = []
        self.ollama_disponible = False
        self.etiquetas_agente = {}
        self._construir()
        self._actualizar_botones()
        self.showMaximized()

    def _construir(self):
        central = QWidget()
        central.setObjectName("fondo")
        self.setCentralWidget(central)
        raiz = QVBoxLayout(central)
        raiz.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        raiz.addWidget(scroll)
        contenido = QWidget()
        contenido.setObjectName("contenido")
        contenido.setMinimumWidth(940)
        scroll.setWidget(contenido)

        layout = QVBoxLayout(contenido)
        layout.setContentsMargins(32, 24, 32, 28)
        layout.setSpacing(12)
        layout.addLayout(self._encabezado())

        columnas = QGridLayout()
        columnas.setHorizontalSpacing(22)
        columnas.setVerticalSpacing(8)
        columnas.setColumnStretch(0, 11)
        columnas.setColumnStretch(1, 9)

        izquierda = QVBoxLayout()
        izquierda.setSpacing(4)
        izquierda.addWidget(self._grupo_archivo())
        izquierda.addWidget(self._grupo_solicitud(), 1)

        derecha = QVBoxLayout()
        derecha.setSpacing(4)
        derecha.addWidget(self._grupo_agentes())
        derecha.addWidget(self._grupo_salida())
        derecha.addWidget(self._grupo_actividad(), 1)

        contenedor_izq = QWidget()
        contenedor_izq.setLayout(izquierda)
        contenedor_der = QWidget()
        contenedor_der.setLayout(derecha)
        columnas.addWidget(contenedor_izq, 0, 0)
        columnas.addWidget(contenedor_der, 0, 1)
        layout.addLayout(columnas, 1)

    def _encabezado(self):
        barra = QHBoxLayout()
        logo = QLabel()
        logo.setFixedSize(150, 86)
        pixmap = QPixmap(str(ruta_recurso("marina_vital_logo.png")))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(
                logo.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            ))
        logo.setAlignment(Qt.AlignCenter)
        barra.addWidget(logo)
        barra.addSpacing(16)
        textos = QVBoxLayout()
        titulo = QLabel("Informes Marina Vital")
        titulo.setObjectName("titulo")
        textos.addWidget(titulo)
        textos.addStretch()
        barra.addLayout(textos, 1)
        barra.addStretch()
        return barra

    def _grupo_archivo(self):
        grupo = QGroupBox("1  ·  Archivo del ERP")
        layout = QVBoxLayout(grupo)
        layout.setSpacing(10)
        fila = QHBoxLayout()
        self.boton_archivo = QPushButton("Seleccionar Excel…")
        self.boton_archivo.clicked.connect(self._seleccionar_archivo)
        fila.addWidget(self.boton_archivo)
        self.etiqueta_archivo = QLabel("No hay ningún archivo seleccionado.")
        self.etiqueta_archivo.setObjectName("secundario")
        self.etiqueta_archivo.setWordWrap(True)
        fila.addWidget(self.etiqueta_archivo, 1)
        layout.addLayout(fila)
        return grupo

    def _grupo_solicitud(self):
        grupo = QGroupBox("2  ·  ¿Qué información necesitas?")
        layout = QVBoxLayout(grupo)
        layout.setSpacing(10)
        ayuda = QLabel(
            "Escribe el objetivo con tus palabras. Puedes pedir columnas, filtros, agrupaciones "
            "y cálculos; el plan se presentará para revisión antes de crear el Excel."
        )
        ayuda.setObjectName("secundario")
        ayuda.setWordWrap(True)
        layout.addWidget(ayuda)
        self.solicitud = QPlainTextEdit()
        self.solicitud.setPlaceholderText(
            "Ejemplo: muestra vendedor, cliente, folio y por pagar; filtra los documentos con "
            "saldo mayor a cero y entrega un resumen del saldo total por vendedor."
        )
        self.solicitud.setMinimumHeight(190)
        self.solicitud.textChanged.connect(self._actualizar_botones)
        layout.addWidget(self.solicitud, 1)
        return grupo

    def _grupo_agentes(self):
        grupo = QGroupBox("3  ·  Agentes locales")
        layout = QVBoxLayout(grupo)
        layout.setSpacing(10)
        fila = QHBoxLayout()
        self.combo_modelos = QComboBox()
        self.combo_modelos.setMinimumWidth(180)
        self.combo_modelos.setPlaceholderText("Comprueba los modelos")
        self.combo_modelos.currentTextChanged.connect(self._actualizar_botones)
        fila.addWidget(QLabel("Modelo Ollama:"))
        fila.addWidget(self.combo_modelos, 1)
        self.boton_modelos = QPushButton("Comprobar Ollama")
        self.boton_modelos.clicked.connect(self._comprobar_ollama)
        fila.addWidget(self.boton_modelos)
        layout.addLayout(fila)
        self.estado_ollama = QLabel("Ollama no comprobado.")
        self.estado_ollama.setObjectName("secundario")
        layout.addWidget(self.estado_ollama)

        tarjetas = QGridLayout()
        tarjetas.setHorizontalSpacing(8)
        tarjetas.setVerticalSpacing(8)
        nombres = [
            ("lector", "Lector del Excel"),
            ("planificador", "Planificador"),
            ("generador", "Generador Excel"),
            ("verificador", "Verificador"),
        ]
        for indice, (clave, nombre) in enumerate(nombres):
            tarjeta = QFrame()
            tarjeta.setObjectName("tarjetaAgente")
            tarjeta_layout = QVBoxLayout(tarjeta)
            tarjeta_layout.setContentsMargins(10, 8, 10, 8)
            titulo = QLabel(nombre)
            titulo.setStyleSheet("font-weight: 600;")
            estado = QLabel("En espera")
            estado.setObjectName("estadoAgente")
            tarjeta_layout.addWidget(titulo)
            tarjeta_layout.addWidget(estado)
            tarjetas.addWidget(tarjeta, indice // 2, indice % 2)
            self.etiquetas_agente[clave] = estado
        layout.addLayout(tarjetas)
        return grupo

    def _grupo_salida(self):
        grupo = QGroupBox("4  ·  Generar informe")
        layout = QVBoxLayout(grupo)
        layout.setSpacing(10)
        fila = QHBoxLayout()
        self.carpeta_salida = QLineEdit(self._carpeta_documentos())
        self.carpeta_salida.setReadOnly(True)
        self.boton_carpeta = QPushButton("Elegir carpeta…")
        self.boton_carpeta.clicked.connect(self._seleccionar_carpeta)
        fila.addWidget(self.carpeta_salida, 1)
        fila.addWidget(self.boton_carpeta)
        layout.addLayout(fila)
        acciones = QHBoxLayout()
        self.estado = QLabel("Carga un archivo y comprueba Ollama para comenzar.")
        self.estado.setObjectName("secundario")
        self.estado.setWordWrap(True)
        acciones.addWidget(self.estado, 1)
        self.boton_generar = QPushButton("Analizar y generar")
        self.boton_generar.setObjectName("principal")
        self.boton_generar.clicked.connect(self._preparar)
        acciones.addWidget(self.boton_generar)
        layout.addLayout(acciones)
        self.boton_abrir = QPushButton("Abrir informe generado")
        self.boton_abrir.setVisible(False)
        self.boton_abrir.clicked.connect(self._abrir_informe)
        layout.addWidget(self.boton_abrir, alignment=Qt.AlignRight)
        return grupo

    def _grupo_actividad(self):
        grupo = QGroupBox("Actividad de los agentes")
        layout = QVBoxLayout(grupo)
        self.actividad = QPlainTextEdit()
        self.actividad.setReadOnly(True)
        self.actividad.setMaximumBlockCount(300)
        self.actividad.setMinimumHeight(160)
        self.actividad.setPlaceholderText(
            "Aquí verás la lectura del archivo, la planificación y la verificación de cálculos."
        )
        layout.addWidget(self.actividad)
        return grupo

    def _seleccionar_archivo(self):
        archivo, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar archivo del ERP",
            "",
            "Archivos de datos (*.xlsx *.xlsm *.xls *.csv *.txt);;Todos los archivos (*.*)",
        )
        if not archivo:
            return
        self.archivo = Path(archivo)
        self.etiqueta_archivo.setText(self.archivo.name)
        self.etiqueta_archivo.setToolTip(str(self.archivo))
        self.boton_abrir.setVisible(False)
        self._registrar(f"Archivo seleccionado: {self.archivo.name}")
        self._actualizar_botones()

    def _seleccionar_carpeta(self):
        carpeta = QFileDialog.getExistingDirectory(
            self, "Carpeta para guardar los informes", self.carpeta_salida.text()
        )
        if carpeta:
            self.carpeta_salida.setText(carpeta)
            self._actualizar_botones()

    def _comprobar_ollama(self):
        self.ollama_disponible = False
        self.modelos = []
        self.combo_modelos.clear()
        self.estado_ollama.setText("Conectando con Ollama local…")
        self._iniciar_trabajo("modelos")
        self._actualizar_botones()

    def _preparar(self):
        if not self.archivo or not self.solicitud.toPlainText().strip():
            return
        modelo = self.combo_modelos.currentText().strip()
        if not modelo:
            return
        self.trabajo = None
        self.resultado = None
        self.pending_error = None
        self.boton_abrir.setVisible(False)
        self._reiniciar_estados()
        self._registrar("Comenzando análisis del archivo y la solicitud.")
        self.estado.setText("Los agentes están analizando el archivo…")
        self._iniciar_trabajo(
            "preparar", archivo=self.archivo, modelo=modelo,
            solicitud=self.solicitud.toPlainText().strip(),
        )

    def _iniciar_trabajo(self, tipo, archivo=None, modelo="", solicitud="", salida=None, trabajo=None):
        if self.worker and self.worker.isRunning():
            return
        self.worker_tipo = tipo
        self.worker = TrabajoAgente(tipo, archivo, modelo, solicitud, salida, trabajo)
        self.worker.progreso.connect(self._progreso)
        self.worker.modelos_listos.connect(self._modelos_listos)
        self.worker.plan_listo.connect(self._plan_listo)
        self.worker.informe_listo.connect(self._informe_listo)
        self.worker.error.connect(self._error)
        self.worker.finished.connect(self._trabajo_terminado)
        self.worker.start()
        self._actualizar_botones()

    def _progreso(self, mensaje: str):
        self._registrar(mensaje)
        if "Agente lector:" in mensaje:
            self._estado_agente("lector", "Listo" if "detectadas" in mensaje else "En curso")
        elif "Agente planificador:" in mensaje:
            self._estado_agente("planificador", "Listo" if "propuesta lista" in mensaje else "En curso")
        elif "Agente generador:" in mensaje:
            self._estado_agente("generador", "En curso")
        elif "Agente verificador:" in mensaje:
            self._estado_agente(
                "verificador", "Listo" if "validación(es) correctas" in mensaje else "En curso"
            )

    def _modelos_listos(self, modelos: list[str]):
        self.modelos = modelos
        self.ollama_disponible = bool(modelos)
        self.combo_modelos.clear()
        self.combo_modelos.addItems(modelos)
        if modelos:
            modelo_liviano = self.combo_modelos.findText("qwen2.5:7b")
            if modelo_liviano >= 0:
                self.combo_modelos.setCurrentIndex(modelo_liviano)
            self.estado_ollama.setText(f"Ollama disponible · {len(modelos)} modelo(s) local(es).")
            self._registrar("Ollama está disponible. Los modelos listados se ejecutan localmente.")
        else:
            self.estado_ollama.setText("Ollama respondió, pero no hay modelos descargados.")
            self._registrar("No se encontraron modelos locales. Descarga uno en Ollama y vuelve a comprobar.")
        self._actualizar_botones()

    def _plan_listo(self, trabajo: TrabajoPreparado):
        self.trabajo = trabajo
        self._actualizar_botones()

    def _informe_listo(self, resultado):
        self.resultado = resultado

    def _error(self, mensaje: str):
        self.pending_error = mensaje
        self._registrar("Error: " + mensaje)
        if self.worker_tipo == "modelos":
            self.ollama_disponible = False
            self.estado_ollama.setText("No se pudo conectar con Ollama.")
        elif self.worker_tipo == "preparar":
            self._estado_agente("planificador", "Requiere atención")
        else:
            self._estado_agente("verificador", "Requiere atención")

    def _trabajo_terminado(self):
        tipo = self.worker_tipo
        if self.worker:
            self.worker.deleteLater()
        self.worker = None
        self.worker_tipo = None
        if self.pending_error:
            QMessageBox.critical(self, "No se pudo completar", self.pending_error)
            self.estado.setText("Corrige el problema indicado y vuelve a intentarlo.")
            self.pending_error = None
        elif tipo == "preparar" and self.trabajo:
            self.estado.setText("Plan preparado. Revísalo antes de generar el archivo.")
            self._mostrar_plan()
        elif tipo == "generar" and self.resultado:
            self.estado.setText(
                f"Informe verificado · {self.resultado.filas_incluidas} de "
                f"{self.resultado.filas_origen} filas incluidas."
            )
            self._registrar(
                f"Informe guardado: {self.resultado.archivo} · "
                f"{self.resultado.validaciones} validación(es) correctas."
            )
            self.boton_abrir.setVisible(True)
        self._actualizar_botones()

    def _mostrar_plan(self):
        if not self.trabajo:
            return
        texto = self._texto_plan(self.trabajo)
        dialogo = QDialog(self)
        dialogo.setWindowTitle("Revisar propuesta de informe")
        dialogo.resize(720, 600)
        layout = QVBoxLayout(dialogo)
        nota = QLabel(
            "El modelo local preparó este plan a partir de tu solicitud. Confirma los campos, "
            "filtros y cálculos antes de que el generador cree el Excel."
        )
        nota.setWordWrap(True)
        layout.addWidget(nota)
        detalle = QPlainTextEdit()
        detalle.setReadOnly(True)
        detalle.setPlainText(texto)
        layout.addWidget(detalle, 1)
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.button(QDialogButtonBox.Ok).setText("Generar con este plan")
        botones.button(QDialogButtonBox.Cancel).setText("Volver")
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        layout.addWidget(botones)
        if dialogo.exec() == QDialog.Accepted:
            self._generar()
        else:
            self._registrar("Plan cancelado; puedes modificar la solicitud y volver a analizar.")
            self.estado.setText("Plan cancelado. Ajusta la solicitud si necesitas cambios.")

    @staticmethod
    def _texto_plan(trabajo: TrabajoPreparado):
        plan = trabajo.plan
        fuente = trabajo.fuente
        modo = {"detail": "Detalle", "summary": "Resumen", "both": "Resumen y detalle"}[plan.modo]
        lineas = [
            f"Archivo: {fuente.archivo.name}",
            f"Datos detectados: {len(fuente.filas)} fila(s), {len(fuente.encabezados)} columna(s)",
            f"Solicitud: {trabajo.solicitud}",
            f"Título: {plan.titulo}",
            f"Salida: {modo}",
            "",
            "Columnas de detalle:",
        ]
        lineas.extend(
            f"  • {columna.origen} → {columna.nombre}" for columna in plan.columnas
        )
        lineas.append("Agrupar por: " + (", ".join(plan.agrupar_por) or "sin agrupación"))
        lineas.append("Agregaciones:")
        if plan.agregaciones:
            lineas.extend(
                f"  • {item.operacion}({item.columna}) → {item.nombre}"
                + (f" ({item.decimales} decimales)" if item.decimales is not None else "")
                for item in plan.agregaciones
            )
            for item in plan.agregaciones:
                lineas.extend(
                    f"    Filtro de {item.nombre}: {filtro.columna} {filtro.operador} {filtro.valor}"
                    for filtro in item.filtros
                )
        else:
            lineas.append("  • Ninguna")
        lineas.append("Ordenar resumen:")
        if plan.ordenar_por:
            sentido = "ascendente" if plan.ordenar_por.direccion == "asc" else "descendente"
            lineas.append(f"  • {plan.ordenar_por.columna}, {sentido}")
        else:
            lineas.append("  • Ninguno")
        lineas.append("Filtros:")
        if plan.filtros:
            lineas.extend(
                f"  • {item.columna} {item.operador} {item.valor}" for item in plan.filtros
            )
        else:
            lineas.append("  • Ninguno")
        lineas.append("Filtros sobre los resultados agrupados:")
        if plan.filtros_resumen:
            lineas.extend(
                f"  • {filtro.columna} {filtro.operador} {filtro.valor}"
                for filtro in plan.filtros_resumen
            )
        else:
            lineas.append("  • Ninguno")
        lineas.append(
            "Total general: " + ("sí" if plan.incluir_total_general else "no")
        )
        lineas.append("Supuestos del modelo:")
        if plan.supuestos:
            lineas.extend(f"  • {supuesto}" for supuesto in plan.supuestos)
        else:
            lineas.append("  • Ninguno")
        return "\n".join(lineas)

    def _generar(self):
        if not self.trabajo:
            return
        self.resultado = None
        self._estado_agente("generador", "En espera")
        self._estado_agente("verificador", "En espera")
        self._registrar("Generando el libro y recalculando los resultados para verificarlos.")
        self.estado.setText("Generando y comprobando el informe…")
        self._iniciar_trabajo(
            "generar",
            salida=Path(self.carpeta_salida.text()),
            trabajo=self.trabajo,
        )

    def _abrir_informe(self):
        if self.resultado and self.resultado.archivo.is_file():
            abierto = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.resultado.archivo)))
            if not abierto:
                QMessageBox.warning(
                    self, "No se pudo abrir el archivo",
                    f"El informe está guardado en:\n{self.resultado.archivo}",
                )

    def _actualizar_botones(self):
        ocupado = bool(self.worker and self.worker.isRunning())
        self.boton_archivo.setEnabled(not ocupado)
        self.boton_carpeta.setEnabled(not ocupado)
        self.boton_modelos.setEnabled(not ocupado)
        self.combo_modelos.setEnabled(not ocupado and self.ollama_disponible)
        listo = (
            self.archivo is not None
            and bool(self.solicitud.toPlainText().strip())
            and bool(self.combo_modelos.currentText().strip())
            and self.ollama_disponible
            and not ocupado
        )
        self.boton_generar.setEnabled(listo)

    def _reiniciar_estados(self):
        for clave in self.etiquetas_agente:
            self._estado_agente(clave, "En espera")

    def _estado_agente(self, clave: str, texto: str):
        if clave in self.etiquetas_agente:
            self.etiquetas_agente[clave].setText(texto)

    def _registrar(self, mensaje: str):
        marca = datetime.now().strftime("%H:%M:%S")
        self.actividad.appendPlainText(f"{marca}  {mensaje}")

    @staticmethod
    def _carpeta_documentos():
        documentos = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        carpeta = Path(documentos) / "Informes Marina Vital"
        return str(carpeta)

    def closeEvent(self, evento):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "Agentes en ejecución",
                "Espera a que termine la tarea antes de cerrar la aplicación.",
            )
            evento.ignore()
            return
        evento.accept()


def main():
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Orquestador")
    app.setOrganizationName("Orquestador")
    try:
        context = ApplicationContext.initialize()
    except (OSError, sqlite3.Error, ValueError, ConfigCorruptionError) as exc:
        QMessageBox.critical(
            None,
            "No se pudo iniciar Orquestador",
            "No fue posible preparar el almacenamiento local o cargar la configuración. "
            "Verifica los permisos, el espacio disponible y la integridad de la configuración.",
        )
        return 1
    window = MainWindow(context)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
