"""Comportamiento común para tablas de datos del workspace."""

from PySide6.QtWidgets import QAbstractItemView, QTableWidget


def configure_data_table(table: QTableWidget) -> None:
    """Aplica legibilidad y desplazamiento coherentes a tablas de datos."""
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setShowGrid(False)
    table.setHorizontalScrollMode(
        QAbstractItemView.ScrollMode.ScrollPerPixel
    )
    table.setVerticalScrollMode(
        QAbstractItemView.ScrollMode.ScrollPerPixel
    )
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setMinimumSectionSize(96)
