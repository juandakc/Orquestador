"""Iconos lineales monocromáticos para la navegación de Orquestador."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def navigation_icon(name: str, color: str) -> QIcon:
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2, 2)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    path = QPainterPath()
    if name == "home":
        path.moveTo(3, 11)
        path.lineTo(12, 3.5)
        path.lineTo(21, 11)
        path.lineTo(19, 11)
        path.lineTo(19, 20)
        path.lineTo(5, 20)
        path.lineTo(5, 11)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawRect(QRectF(10, 14, 4, 6))
    elif name == "projects":
        path.moveTo(3, 6)
        path.lineTo(9, 6)
        path.lineTo(11, 9)
        path.lineTo(21, 9)
        path.lineTo(20, 19)
        path.lineTo(4, 19)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "data":
        painter.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        painter.drawLine(4, 9, 20, 9)
        painter.drawLine(4, 14, 20, 14)
        painter.drawLine(9, 9, 9, 20)
        painter.drawLine(15, 9, 15, 20)
    elif name == "analysis":
        painter.drawLine(4, 20, 20, 20)
        painter.drawLine(4, 20, 4, 4)
        painter.drawRect(QRectF(7, 13, 3, 7))
        painter.drawRect(QRectF(12, 9, 3, 11))
        painter.drawRect(QRectF(17, 5, 3, 15))
    elif name == "reports":
        path.moveTo(6, 3)
        path.lineTo(15, 3)
        path.lineTo(19, 7)
        path.lineTo(19, 21)
        path.lineTo(6, 21)
        path.closeSubpath()
        path.moveTo(15, 3)
        path.lineTo(15, 7)
        path.lineTo(19, 7)
        painter.drawPath(path)
        painter.drawLine(9, 12, 16, 12)
        painter.drawLine(9, 16, 16, 16)
    elif name == "history":
        painter.drawEllipse(QRectF(3, 3, 18, 18))
        painter.drawLine(12, 7, 12, 12)
        painter.drawLine(12, 12, 16, 14)
        path.moveTo(3, 7)
        path.lineTo(3, 3)
        path.lineTo(7, 3)
        painter.drawPath(path)
    elif name == "settings":
        for y, x in ((6, 8), (12, 14), (18, 10)):
            painter.drawLine(4, y, 20, y)
            painter.drawEllipse(QRectF(x - 1.5, y - 1.5, 3, 3))
    else:
        painter.end()
        raise KeyError(f"Icono de navegación desconocido: {name}")

    painter.end()
    return QIcon(pixmap)
