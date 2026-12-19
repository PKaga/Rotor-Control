"""Compass dial, floating desktop widget and the dark theme."""
import math

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPalette,
                         QPen, QPixmap, QPolygonF, QRadialGradient)
from PyQt5.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .themes import COLORS
from .themes import apply_theme as apply_dark_theme  # noqa: F401  (older name)


class Compass(QWidget):
    clicked = pyqtSignal(float)

    def __init__(self, size=200):
        super().__init__()
        self.setMinimumSize(size, size)
        self.heading = None
        self.target = None

    def set_values(self, heading, target):
        self.heading, self.target = heading, target
        self.update()

    def _geom(self):
        return QPointF(self.width() / 2, self.height() / 2), min(self.width(), self.height()) / 2 - 4

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, r = self._geom()
        p.setPen(QPen(QColor(COLORS["ring"]), 2))
        p.setBrush(QColor(COLORS["face"]))
        p.drawEllipse(c, r, r)

        def at(deg, radius):
            a = math.radians(deg)
            return c + QPointF(math.sin(a) * radius, -math.cos(a) * radius)

        for d in range(0, 360, 10):
            p.setPen(QPen(QColor(COLORS["tick"]), 2 if d % 90 == 0 else 1))
            p.drawLine(at(d, r - (9 if d % 30 == 0 else 5)), at(d, r - 1))
        p.setFont(QFont("Segoe UI", max(7, int(r / 10)), QFont.Bold))
        p.setPen(QColor(COLORS["dial"]))
        for d, t in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
            q = at(d, r - 20)
            p.drawText(QRectF(q.x() - 12, q.y() - 10, 24, 20), Qt.AlignCenter, t)
        if self.target is not None:
            p.setPen(QPen(QColor(COLORS["target"]), 3, Qt.DashLine))
            p.drawLine(c, at(self.target, r - 3))
        if self.heading is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COLORS["beam"]))
            p.drawPolygon(QPolygonF([at(self.heading, r - 12), at(self.heading + 140, r * 0.16),
                                     at(self.heading - 140, r * 0.16)]))
        box = QRectF(c.x() - r * 0.42, c.y() + r * 0.18, r * 0.84, r * 0.34)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 190))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Consolas", max(10, int(r / 6)), QFont.Bold))
        p.drawText(box, Qt.AlignCenter, "---" if self.heading is None else f"{self.heading % 360:05.1f}°")

    def mousePressEvent(self, e):
        c, r = self._geom()
        dx, dy = e.x() - c.x(), e.y() - c.y()
        if e.button() == Qt.LeftButton and r * 0.55 < math.hypot(dx, dy) <= r:
            self.clicked.emit(math.degrees(math.atan2(dx, -dy)) % 360)
        else:
            e.ignore()  # lets the floating widget be dragged


class DesktopWidget(QWidget):
    """Small always-on-top compass. Drag to move; it cannot start a rotation."""
    stop = pyqtSignal()
    show_main = pyqtSignal()
    moved = pyqtSignal(QPoint)
    closed = pyqtSignal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Rotor widget")
        self.compass = Compass(160)
        self._drag = None
        stop = QPushButton("STOP")
        stop.setObjectName("stop")
        stop.clicked.connect(self.stop)
        main = QPushButton("Open")
        main.clicked.connect(self.show_main)
        hide = QPushButton("✕")
        hide.setFixedWidth(30)
        hide.clicked.connect(self.close)
        row = QHBoxLayout()
        for b in (stop, main, hide):
            row.addWidget(b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(self.compass)
        lay.addLayout(row)
        self.resize(200, 230)

    def mousePressEvent(self, e):
        self._drag = e.globalPos() - self.pos()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None
        self.moved.emit(self.pos())

    def closeEvent(self, e):
        self.closed.emit()
        e.accept()


ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
_icon = None


def draw_icon(size):
    """The program icon: compass ring, antenna beam and needle on a dark tile (vector, any size)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100, size / 100)
    small = size < 32
    tile = QLinearGradient(0, 0, 0, 100)
    tile.setColorAt(0, QColor("#24394f"))
    tile.setColorAt(1, QColor("#09101a"))
    p.setPen(QPen(QColor("#3b5877"), 1.6))
    p.setBrush(QBrush(tile))
    p.drawRoundedRect(QRectF(3, 3, 94, 94), 22, 22)

    c = QPointF(50, 50)
    heading = 40

    def at(deg, r):
        a = math.radians(deg)
        return QPointF(50 + math.sin(a) * r, 50 - math.cos(a) * r)

    beam = QPainterPath()                     # the antenna's main lobe
    beam.moveTo(c)
    beam.arcTo(QRectF(16, 16, 68, 68), 90 - (heading + 25), 50)
    beam.closeSubpath()
    glow = QRadialGradient(c, 34)
    glow.setColorAt(0, QColor(0, 220, 255, 50))
    glow.setColorAt(1, QColor(0, 220, 255, 165))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(glow))
    p.drawPath(beam)

    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#00dcff"), 7 if small else 5))
    p.drawEllipse(c, 34, 34)
    if not small:
        p.setPen(QPen(QColor("#8fd8ee"), 3, Qt.SolidLine, Qt.RoundCap))
        for d in (90, 180, 270):
            p.drawLine(at(d, 24), at(d, 28.5))
        p.setPen(Qt.NoPen)                    # north marker
        p.setBrush(QColor("#ffb02e"))
        p.drawPolygon(QPolygonF([QPointF(43.5, 21.5), QPointF(56.5, 21.5), QPointF(50, 32)]))

    def kite(tip, color):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([tip, at(heading + 90, 6.5), at(heading - 90, 6.5)]))

    kite(at(heading + 180, 21), "#ffb02e")    # tail
    kite(at(heading, 31), "#00f0ff")          # needle
    p.setPen(QPen(QColor("#09101a"), 1.8))
    p.setBrush(QColor("#f2fbff"))
    p.drawEllipse(c, 5.2, 5.2)
    p.end()
    return pm


def app_icon():
    """Window, tray and taskbar icon with crisp pixmaps for every size."""
    global _icon
    if _icon is None:
        _icon = QIcon()
        for size in ICON_SIZES:
            _icon.addPixmap(draw_icon(size))
    return _icon
