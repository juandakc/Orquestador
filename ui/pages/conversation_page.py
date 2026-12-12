"""Interfaz principal de conversación para solicitar análisis empresariales."""

from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


_SUPPORTED_SUFFIXES = frozenset({".csv", ".xls", ".xlsx", ".xlsm"})


class _PromptInput(QPlainTextEdit):
    submit_requested = Signal()

    def keyPressEvent(self, event):
        if (
            event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class _MessageCard(QFrame):
    action_requested = Signal(str, str)

    def __init__(self, message, attachment_name="", parent=None):
        super().__init__(parent)
        self.message_id = message.id
        self.setObjectName("assistantMessage" if message.role == "assistant" else "userMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.role_label = QLabel("Orquestador" if message.role == "assistant" else "Tú")
        self.role_label.setObjectName("messageRole")
        header.addWidget(self.role_label)
        header.addStretch(1)
        self.status_label = QLabel()
        self.status_label.setObjectName("messageStatus")
        header.addWidget(self.status_label)
        layout.addLayout(header)

        self.content_label = QLabel()
        self.content_label.setObjectName("messageContent")
        self.content_label.setWordWrap(True)
        self.content_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.content_label)

        self.attachment_label = QLabel()
        self.attachment_label.setObjectName("messageAttachment")
        self.attachment_label.setWordWrap(True)
        self.attachment_label.setVisible(bool(attachment_name))
        layout.addWidget(self.attachment_label)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 4, 0, 0)
        self.actions_layout.addStretch(1)
        layout.addLayout(self.actions_layout)
        self.set_message(message, attachment_name)

    def set_message(self, message, attachment_name=""):
        self.content_label.setText(message.content)
        self.attachment_label.setText(
            f"📎  {Path(attachment_name).name}" if attachment_name else ""
        )
        self.attachment_label.setVisible(bool(attachment_name))
        self.status_label.setText(
            "Procesando…" if message.status == "processing"
            else "No se pudo completar" if message.status == "failed"
            else ""
        )
        self.status_label.setVisible(bool(self.status_label.text()))

    def add_action(self, label, action_id, *, enabled=True):
        button = QPushButton(label)
        button.setObjectName("messageAction")
        button.setEnabled(enabled)
        button.clicked.connect(
            lambda checked=False: self.action_requested.emit(
                self.message_id,
                action_id,
            )
        )
        self.actions_layout.insertWidget(self.actions_layout.count() - 1, button)
        return button

    def clear_actions(self):
        while self.actions_layout.count() > 1:
            item = self.actions_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()


class ConversationPage(QWidget):
    """Transcript, adjunto y compositor; las operaciones se ejecutan en MainWindow."""

    message_submitted = Signal(str, object)
    action_requested = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cards = {}
        self.pending_attachment: Path | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 8, 24, 16)
        root.setSpacing(12)

        self.status_label = QLabel("Ollama local · la privacidad se mantiene en este equipo.")
        self.status_label.setObjectName("muted")
        root.addWidget(self.status_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setObjectName("conversationScroll")
        self.transcript = QWidget()
        self.transcript_layout = QVBoxLayout(self.transcript)
        self.transcript_layout.setContentsMargins(0, 8, 0, 8)
        self.transcript_layout.setSpacing(10)
        self.empty_state = QLabel(
            "Adjunta un Excel o CSV y cuéntame qué necesitas analizar."
        )
        self.empty_state.setObjectName("conversationEmpty")
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state.setWordWrap(True)
        self.transcript_layout.addWidget(self.empty_state)
        self.transcript_layout.addStretch(1)
        self.scroll.setWidget(self.transcript)
        root.addWidget(self.scroll, 1)

        self.attachment_row = QHBoxLayout()
        self.attachment_label = QLabel()
        self.attachment_label.setObjectName("muted")
        self.attachment_label.setVisible(False)
        self.remove_attachment_button = QPushButton("Quitar")
        self.remove_attachment_button.setVisible(False)
        self.attachment_row.addWidget(self.attachment_label, 1)
        self.attachment_row.addWidget(self.remove_attachment_button)
        root.addLayout(self.attachment_row)

        composer = QFrame()
        composer.setObjectName("conversationComposer")
        composer_layout = QHBoxLayout(composer)
        composer_layout.setContentsMargins(10, 8, 10, 8)
        composer_layout.setSpacing(8)
        self.attach_button = QPushButton("＋")
        self.attach_button.setAccessibleName("Adjuntar archivo Excel o CSV")
        self.attach_button.setToolTip("Adjuntar Excel o CSV")
        self.attach_button.setObjectName("attachButton")
        composer_layout.addWidget(self.attach_button, alignment=Qt.AlignmentFlag.AlignBottom)
        self.prompt_input = _PromptInput()
        self.prompt_input.setAccessibleName("Escribe tu solicitud para Orquestador")
        self.prompt_input.setPlaceholderText(
            "Adjuntar archivo o escribir qué necesitas analizar…"
        )
        self.prompt_input.setMaximumHeight(116)
        self.prompt_input.setMinimumHeight(44)
        composer_layout.addWidget(self.prompt_input, 1)
        self.send_button = QPushButton("Enviar")
        self.send_button.setObjectName("primaryButton")
        self.send_button.setAccessibleName("Enviar solicitud")
        composer_layout.addWidget(self.send_button, alignment=Qt.AlignmentFlag.AlignBottom)
        root.addWidget(composer)

        self.attach_button.clicked.connect(self.choose_attachment)
        self.remove_attachment_button.clicked.connect(self.clear_attachment)
        self.send_button.clicked.connect(self.submit_message)
        self.prompt_input.submit_requested.connect(self.submit_message)
        self.setAcceptDrops(True)
        self.setStyleSheet(
            """
            QScrollArea#conversationScroll { background: transparent; }
            QFrame#assistantMessage {
                background: #f3f4f6;
                border: 1px solid #e3e5e8;
                border-radius: 12px;
            }
            QFrame#userMessage {
                background: #ffffff;
                border: 1px solid #e3e5e8;
                border-radius: 12px;
            }
            QLabel#messageRole { font-weight: 600; }
            QLabel#messageStatus, QLabel#messageAttachment, QLabel#muted {
                color: #68717d;
            }
            QLabel#messageContent { color: #1b1f24; }
            QLabel#conversationEmpty { color: #68717d; font-size: 15pt; }
            QFrame#conversationComposer {
                background: #ffffff;
                border: 1px solid #d5d9de;
                border-radius: 18px;
            }
            QPushButton#attachButton {
                min-width: 34px;
                min-height: 34px;
                border-radius: 17px;
                font-size: 18pt;
                padding: 0;
            }
            QPushButton#messageAction {
                padding: 7px 12px;
            }
            """
        )

    def choose_attachment(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Adjuntar archivo",
            "",
            "Excel o CSV (*.csv *.xls *.xlsx *.xlsm)",
        )
        if path:
            self.set_attachment(Path(path))

    def set_attachment(self, path: Path):
        source = Path(path).expanduser()
        if source.suffix.casefold() not in _SUPPORTED_SUFFIXES:
            self.status_label.setText("Solo se admiten archivos Excel y CSV.")
            return False
        if not source.is_file():
            self.status_label.setText("No se encontró el archivo seleccionado.")
            return False
        self.pending_attachment = source
        self.attachment_label.setText(f"Adjunto: {source.name}")
        self.attachment_label.setVisible(True)
        self.remove_attachment_button.setVisible(True)
        self.prompt_input.setFocus()
        return True

    def clear_attachment(self):
        self.pending_attachment = None
        self.attachment_label.clear()
        self.attachment_label.hide()
        self.remove_attachment_button.hide()

    def submit_message(self):
        text = self.prompt_input.toPlainText().strip()
        if not text and self.pending_attachment is None:
            return
        attachment = self.pending_attachment
        self.prompt_input.clear()
        self.clear_attachment()
        self.message_submitted.emit(text, attachment)

    def add_message(self, message, *, attachment_name=""):
        self.empty_state.hide()
        card = _MessageCard(message, attachment_name, self.transcript)
        card.action_requested.connect(self.action_requested)
        alignment = (
            Qt.AlignmentFlag.AlignRight
            if message.role == "user"
            else Qt.AlignmentFlag.AlignLeft
        )
        self.transcript_layout.insertWidget(
            self.transcript_layout.count() - 1,
            card,
            alignment=alignment,
        )
        self._cards[message.id] = card
        self._scroll_to_bottom()
        return card

    def update_message(self, message, *, attachment_name=""):
        card = self._cards.get(message.id)
        if card is None:
            return self.add_message(message, attachment_name=attachment_name)
        card.set_message(message, attachment_name)
        self._scroll_to_bottom()
        return card

    def add_action(self, message_id, label, action_id, *, enabled=True):
        card = self._cards.get(message_id)
        if card is None:
            return None
        return card.add_action(label, action_id, enabled=enabled)

    def clear_actions(self, message_id):
        card = self._cards.get(message_id)
        if card is not None:
            card.clear_actions()

    def clear_conversation(self):
        for card in self._cards.values():
            self.transcript_layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()
        self.empty_state.show()
        self.clear_attachment()
        self.set_busy(False)

    def set_busy(self, busy: bool):
        self.prompt_input.setEnabled(not busy)
        self.attach_button.setEnabled(not busy)
        self.send_button.setEnabled(not busy)
        self.send_button.setText("Procesando…" if busy else "Enviar")

    def set_provider_status(self, provider: str, model: str, *, configured: bool):
        if provider == "ollama" and configured:
            self.status_label.setText(f"IA local configurada · Ollama · {model}")
        elif provider == "ollama":
            self.status_label.setText(
                "Ollama local no está configurado. Selecciona un modelo en Más → Configuración."
            )
        else:
            self.status_label.setText(
                f"Proveedor «{provider}» no disponible en esta instalación."
            )

    def set_status(self, text):
        self.status_label.setText(text)

    def dragEnterEvent(self, event):
        if self._local_supported_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if len(paths) != 1:
            self.status_label.setText("Adjunta un archivo a la vez.")
            event.ignore()
            return
        if self.set_attachment(paths[0]):
            event.acceptProposedAction()
        else:
            event.ignore()

    @staticmethod
    def _local_supported_files(event):
        return bool(
            event.mimeData().hasUrls()
            and any(
                url.isLocalFile()
                and Path(url.toLocalFile()).suffix.casefold() in _SUPPORTED_SUFFIXES
                for url in event.mimeData().urls()
            )
        )

    def _scroll_to_bottom(self):
        QTimer.singleShot(
            0,
            lambda: self.scroll.verticalScrollBar().setValue(
                self.scroll.verticalScrollBar().maximum()
            ),
        )
