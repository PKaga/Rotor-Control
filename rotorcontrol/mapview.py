"""Zoomable world map: equirectangular or azimuthal (centred on the QTH)."""
import json
import math
import os

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen,
                         QPixmap, QPolygonF, QTransform)
from PyQt5.QtWidgets import QWidget

from . import geo
from .dxcc import DATA
from .themes import COLORS

OVERLAYS = [("borders", "Country borders", True), ("prefixes", "DXCC prefixes", True),
            ("names", "Country names (zoomed)", False), ("grid", "Locator grid", True),
            ("gridlabels", "Grid labels", True), ("beam", "Antenna beam", True),
            ("rings", "Distance rings", False), ("greyline", "Day / night", True),
            ("contacts", "Logged contacts", True)]


def _load_countries():
    with open(os.path.join(DATA, "countries.json"), encoding="utf-8") as f:
        data = json.load(f)
    for c in data:
        rings = []
        for r in c["r"]:
            # unwrap longitudes so shapes crossing the date line stay continuous
            out = [tuple(r[0])]
            for lon, lat in r[1:]:
                prev = out[-1][0]
                out.append((lon + 360 * round((prev - lon) / 360), lat))
            if abs(out[-1][0] - out[0][0]) > 180:  # encircles a pole (Antarctica)
                pole = -90 if out[0][1] < 0 else 90
                out += [(out[-1][0], pole), (out[0][0], pole)]
            rings.append(out)
        c["r"] = rings
    return data


def _inside(lon, lat, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) / (y2 - y1) * (x2 - x1):
            hit = not hit
    return hit


class MapView(QWidget):
    clicked = pyqtSignal(float, float, str)   # lat, lon, locator
    hovered = pyqtSignal(str)

    def __init__(self, dxcc):
        super().__init__()
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.countries = _load_countries()
        self.dxcc = dxcc
        self.home = (47.5, 19.0)
        self.projection = "eq"
        self.overlay = {k: d for k, _, d in OVERLAYS}
        self.grid_opacity = 0.45
        self.beamwidth = 30.0
        self.beam_km = 8000.0
        self.heading = None        # true degrees
        self.target = None         # true degrees
        self.selected = None       # locator
        self.contacts = []         # (lat, lon, call)
        self.zoom = 1.0
        self.center = QPointF(0, 0)
        self._paths = None
        self._cache = None
        self._press = None
        self._dragging = False
        timer = QTimer(self)
        timer.timeout.connect(self.refresh)  # keeps the greyline current
        timer.start(60000)

    # ---- projection (world units are degrees, y grows downwards) ------------
    def project(self, lat, lon):
        if self.projection == "eq":
            return QPointF(lon, -lat)
        brg, dist = geo.bearing_distance(self.home[0], self.home[1], lat, lon)
        c, t = dist / geo.KM_PER_DEG, math.radians(brg)
        return QPointF(c * math.sin(t), -c * math.cos(t))

    def unproject(self, x, y):
        if self.projection == "eq":
            if abs(x) > 180 or abs(y) > 90:
                return None
            return -y, x
        c = math.hypot(x, y)
        if c > 180:
            return None
        return geo.destination(self.home[0], self.home[1],
                               math.degrees(math.atan2(x, -y)), c * geo.KM_PER_DEG)

    def scale(self):
        h = 180 if self.projection == "eq" else 360
        return min(self.width() / 360, self.height() / h) * self.zoom

    def transform(self):
        s = self.scale()
        return QTransform(s, 0, 0, s, self.width() / 2 - self.center.x() * s,
                          self.height() / 2 - self.center.y() * s)

    def to_screen(self, lat, lon):
        return self.transform().map(self.project(lat, lon))

    def at(self, pos):
        p = self.transform().inverted()[0].map(QPointF(pos))
        return self.unproject(p.x(), p.y())

    # ---- public -----------------------------------------------------------
    def refresh(self):
        self._cache = None
        self.update()

    def set_home(self, lat, lon):
        self.home = (lat, lon)
        if self.projection == "az":
            self._paths = None
        self.refresh()

    def set_projection(self, name):
        self.projection = name
        self._paths = None
        self.reset_view()

    def reset_view(self):
        self.zoom, self.center = 1.0, QPointF(0, 0)
        self.refresh()

    def zoom_by(self, factor, anchor=None):
        anchor = QPointF(anchor) if anchor is not None else QPointF(self.width() / 2,
                                                                   self.height() / 2)
        before = self.transform().inverted()[0].map(anchor)
        self.zoom = max(1.0, min(120.0, self.zoom * factor))
        after = self.transform().inverted()[0].map(anchor)
        self.center += before - after
        self._clamp()
        self.refresh()

    def center_home(self):
        self.zoom = max(self.zoom, 4.0)
        self.center = self.project(*self.home)
        self.refresh()

    def _clamp(self):
        my = 90 if self.projection == "eq" else 180
        self.center = QPointF(max(-180, min(180, self.center.x())),
                              max(-my, min(my, self.center.y())))

    # ---- geometry cache -----------------------------------------------------
    def _country_paths(self):
        if self._paths is not None:
            return self._paths
        fill, lines = QPainterPath(), QPainterPath()
        fill.setFillRule(Qt.OddEvenFill)
        anti = (-self.home[0], (self.home[1] + 360) % 360 - 180)
        for c in self.countries:
            for ring in c["r"]:
                if self.projection == "eq":
                    lo, hi = min(p[0] for p in ring), max(p[0] for p in ring)
                    shifts = [s for s in (-360, 0, 360) if lo + s < 180 and hi + s > -180]
                    for s in shifts:
                        poly = QPolygonF([QPointF(x + s, -y) for x, y in ring])
                        fill.addPolygon(poly)
                        lines.addPolygon(poly)
                else:
                    poly = QPolygonF([self.project(y, x) for x, y in ring])
                    lines.addPolygon(poly)
                    fill.addPolygon(poly)
                    # a ring around the antipode projects inside out
                    if any(_inside(anti[1] + s, anti[0], ring) for s in (-360, 0, 360)):
                        fill.addEllipse(QPointF(0, 0), 180, 180)
        self._paths = fill, lines
        return self._paths

    # ---- static layer ----------------------------------------------------------
    def _render_base(self):
        ratio = self.devicePixelRatioF()
        pm = QPixmap(int(self.width() * ratio), int(self.height() * ratio))
        pm.setDevicePixelRatio(ratio)
        pm.fill(QColor(COLORS["mapbg"]))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        t = self.transform()
        world = QPainterPath()
        if self.projection == "eq":
            world.addRect(QRectF(-180, -90, 360, 180))
        else:
            world.addEllipse(QPointF(0, 0), 180, 180)
        p.setTransform(t)
        p.fillPath(world, QColor(COLORS["sea"]))
        p.setClipPath(world)
        fill, lines = self._country_paths()
        p.fillPath(fill, QColor(COLORS["land"]))
        if self.overlay["borders"]:
            pen = QPen(QColor(COLORS["line"]), 1)
            pen.setCosmetic(True)
            p.strokePath(lines, pen)
        p.resetTransform()
        p.setClipPath(t.map(world))
        if self.overlay["greyline"]:
            self._draw_night(p)
        if self.overlay["grid"] or self.overlay["gridlabels"]:
            self._draw_grid(p)
        if self.overlay["rings"]:
            self._draw_rings(p)
        used = []
        if self.overlay["prefixes"]:
            self._draw_prefixes(p, used)
        if self.overlay["names"] and self.zoom >= 4:
            self._draw_names(p, used)
        p.end()
        return pm

    def _draw_night(self, p):
        step = 6
        w, h = self.width() // step + 2, self.height() // step + 2
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        inv = self.transform().inverted()[0]
        slat, slon = geo.subsolar_point()
        ss, cs = math.sin(math.radians(slat)), math.cos(math.radians(slat))
        for j in range(h):
            for i in range(w):
                q = inv.map(QPointF((i + 0.5) * step, (j + 0.5) * step))
                ll = self.unproject(q.x(), q.y())
                if not ll:
                    continue
                lat = math.radians(ll[0])
                sun = math.sin(lat) * ss + math.cos(lat) * cs * math.cos(math.radians(ll[1] - slon))
                if sun < 0:  # full darkness after ~12 degrees below the horizon
                    img.setPixel(i, j, int(min(1.0, -sun / 0.2) * 90) << 24)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, w * step, h * step), img)

    def _visible_bounds(self):
        pts = [self.at(QPointF(self.width() * i / 12, self.height() * j / 12))
               for i in range(13) for j in range(13)]
        if self.projection == "eq":
            inv = self.transform().inverted()[0]
            a, b = inv.map(QPointF(0, 0)), inv.map(QPointF(self.width(), self.height()))
            return max(-90, -b.y()), min(90, -a.y()), max(-180, a.x()), min(180, b.x())
        if any(x is None for x in pts) or self.zoom < 3:
            return -90, 90, -180, 180
        lats, lons = [x[0] for x in pts], [x[1] for x in pts]
        if max(lons) - min(lons) > 180 or max(abs(v) for v in lats) > 80:
            return min(lats), max(lats), -180, 180
        return min(lats), max(lats), min(lons), max(lons)

    def _line(self, p, coords):
        """Polyline of (lat, lon) pairs, broken where it wraps around the map."""
        path, prev = QPainterPath(), None
        t = self.transform()
        limit = 90 * self.scale()
        for lat, lon in coords:
            q = t.map(self.project(lat, lon))
            if prev is None or math.hypot(q.x() - prev.x(), q.y() - prev.y()) > limit:
                path.moveTo(q)
            else:
                path.lineTo(q)
            prev = q
        p.drawPath(path)

    def _draw_grid(self, p):
        s = self.scale()
        lat0, lat1, lon0, lon1 = self._visible_bounds()
        # (cell width, cell height, locator length, minimum zoom in px per cell)
        levels = [(20.0, 10.0, 2, 0), (2.0, 1.0, 4, 22), (1 / 12, 1 / 24, 6, 30)]
        shown = [lv for lv in levels if lv[0] * s >= lv[3]]
        alpha = int(255 * self.grid_opacity)
        crowded = self.projection == "az" and self.zoom < 2
        if crowded:
            alpha //= 2
        for n, (dx, dy, length, _) in enumerate(shown):
            xs = [-180 + dx * i for i in range(int((lon0 + 180) / dx), math.ceil((lon1 + 180) / dx) + 1)]
            ys = [-90 + dy * i for i in range(int((lat0 + 90) / dy), math.ceil((lat1 + 90) / dy) + 1)]
            if self.overlay["grid"]:
                color = QColor(COLORS["field" if length == 2 else "square"])
                color.setAlpha(alpha if length == 2 else int(alpha * 0.65))
                p.setPen(QPen(color, 1.3 if length == 2 else 0.8))
                segs = 1 if self.projection == "eq" else 40
                for x in xs:
                    self._line(p, [(ys[0] + (ys[-1] - ys[0]) * k / segs, x) for k in range(segs + 1)])
                for y in ys:
                    m = 1 if self.projection == "eq" else 90
                    self._line(p, [(y, xs[0] + (xs[-1] - xs[0]) * k / m) for k in range(m + 1)])
            # label only the finest level that has room for text
            finest = n == len(shown) - 1 or shown[n + 1][0] * s < 44
            if self.overlay["gridlabels"] and not crowded and finest and dx * s >= 28 and len(xs) * len(ys) < 1500:
                color = QColor(COLORS["label"])
                color.setAlpha(min(255, alpha + 60))
                p.setPen(color)
                p.setFont(QFont("Segoe UI", 8))
                for x in xs[:-1]:
                    for y in ys[:-1]:
                        if y + dy > 90 or x + dx > 180:
                            continue
                        # lower part of the cell, so prefixes in the middle stay readable
                        q = self.to_screen(y + dy * 0.22, x + dx / 2)
                        if self.rect().contains(q.toPoint()):
                            p.drawText(QRectF(q.x() - 30, q.y() - 8, 60, 16), Qt.AlignCenter,
                                       geo.latlon_to_locator(y + dy / 2, x + dx / 2, length).upper()[:4]
                                       + geo.latlon_to_locator(y + dy / 2, x + dx / 2, length)[4:])

    def _draw_rings(self, p):
        p.setFont(QFont("Segoe UI", 8))
        p.setPen(QPen(QColor(200, 200, 200, 90), 1, Qt.DashLine))
        for km in range(2500, 20000, 2500):
            pts = [geo.destination(*self.home, b, km) for b in range(0, 361, 3)]
            self._line(p, pts)
            q = self.to_screen(*pts[0])
            p.drawText(q + QPointF(3, -3), f"{km} km")

    def _label(self, p, used, q, text, color):
        fm = p.fontMetrics()
        r = QRectF(q.x() - fm.horizontalAdvance(text) / 2 - 2, q.y() - fm.height() / 2,
                   fm.horizontalAdvance(text) + 4, fm.height())
        if not QRectF(self.rect()).intersects(r) or any(r.intersects(u) for u in used):
            return
        used.append(r)
        p.setPen(QColor(0, 0, 0, 200))
        p.drawText(r.translated(1, 1), Qt.AlignCenter, text)
        p.setPen(color)
        p.drawText(r, Qt.AlignCenter, text)

    def _draw_prefixes(self, p, used):
        p.setFont(QFont("Segoe UI", 8 if self.zoom < 3 else 10, QFont.Bold))
        # common entities first so they win when labels collide
        first = ["K", "VE", "XE", "PY", "LU", "UA", "UA9", "BY", "VU", "VK", "ZL", "JA", "ZS",
                 "DL", "F", "G", "I", "EA", "SP", "HA", "SM", "UR", "TA", "SU", "5Z", "YB"]
        order = sorted(self.dxcc.entities,
                       key=lambda e: first.index(e.prefix) if e.prefix in first else 99)
        for e in order:
            self._label(p, used, self.to_screen(e.lat, e.lon), e.prefix, QColor(COLORS["prefix"]))

    def _draw_names(self, p, used):
        p.setFont(QFont("Segoe UI", 8))
        for c in self.countries:
            ring = max(c["r"], key=len)
            x = (min(a[0] for a in ring) + max(a[0] for a in ring)) / 2
            y = (min(a[1] for a in ring) + max(a[1] for a in ring)) / 2
            self._label(p, used, self.to_screen(y, (x + 180) % 360 - 180), c["n"], QColor(COLORS["name"]))

    # ---- live layer ----------------------------------------------------------
    def paintEvent(self, _):
        if self._cache is None:
            self._cache = self._render_base()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.setRenderHint(QPainter.Antialiasing)
        if self.overlay["contacts"]:
            p.setFont(QFont("Segoe UI", 8))
            for lat, lon, call in self.contacts:
                q = self.to_screen(lat, lon)
                p.setPen(QPen(QColor("#000000"), 1))
                p.setBrush(QColor(COLORS["contact"]))
                p.drawEllipse(q, 3.5, 3.5)
                if self.zoom >= 3:
                    p.setPen(QColor(COLORS["contact"]))
                    p.drawText(q + QPointF(6, 4), call)
        if self.selected:
            self._draw_square(p, self.selected)
        if self.overlay["beam"]:
            if self.heading is not None:
                self._draw_beam(p)
            if self.target is not None:
                p.setPen(QPen(QColor(COLORS["target"]), 2, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                self._ray(p, self.target, 19000)
        home = self.to_screen(*self.home)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(QColor(COLORS["home"]))
        p.drawEllipse(home, 5, 5)

    def _ray(self, p, bearing, km):
        self._line(p, [geo.destination(*self.home, bearing, max(1, km * i / 90)) for i in range(91)])

    def _draw_beam(self, p):
        half, n = self.beamwidth / 2, 8
        steps = 30
        grid = [[self.to_screen(*geo.destination(*self.home,
                                                 self.heading - half + self.beamwidth * i / n,
                                                 max(1, self.beam_km * k / steps)))
                 for k in range(steps + 1)] for i in range(n + 1)]
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        limit = 90 * self.scale()
        for i in range(n):
            for k in range(steps):
                quad = [grid[i][k], grid[i][k + 1], grid[i + 1][k + 1], grid[i + 1][k]]
                if max(q.x() for q in quad) - min(q.x() for q in quad) > limit:
                    continue  # cell crosses the date line
                # same winding everywhere so overlapping edges do not cancel
                area = sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(quad, quad[1:] + quad[:1]))
                path.addPolygon(QPolygonF(quad if area > 0 else quad[::-1]))
                path.closeSubpath()
        fillc = QColor(COLORS["beam"])
        fillc.setAlpha(55)
        p.fillPath(path, QBrush(fillc))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(COLORS["beam"]), 2.2))
        self._ray(p, self.heading, 19000)
        edgec = QColor(COLORS["beam"])
        edgec.setAlpha(150)
        p.setPen(QPen(edgec, 1))
        for edge in (-half, half):
            self._ray(p, self.heading + edge, self.beam_km)

    def _draw_square(self, p, loc):
        lat, lon = geo.locator_to_latlon(loc)
        w, h = {4: (2, 1), 6: (1 / 12, 1 / 24)}.get(len(loc), (20, 10))
        edge = ([(lat - h / 2, lon - w / 2 + w * i / 8) for i in range(9)]
                + [(lat + h / 2, lon + w / 2 - w * i / 8) for i in range(9)])
        poly = QPolygonF([self.to_screen(*c) for c in edge])
        p.setPen(QPen(QColor(COLORS["target"]), 2))
        sq = QColor(COLORS["target"])
        sq.setAlpha(70)
        p.setBrush(sq)
        p.drawPolygon(poly)
        r = poly.boundingRect()
        if r.width() < 10:
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r.center(), 9, 9)

    # ---- input -------------------------------------------------------------
    def resizeEvent(self, _):
        self._cache = None

    def wheelEvent(self, e):
        self.zoom_by(1.25 ** (e.angleDelta().y() / 120), e.pos())

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press, self._dragging = (e.pos(), QPointF(self.center)), False

    def mouseMoveEvent(self, e):
        if self._press and e.buttons() & Qt.LeftButton:
            d = e.pos() - self._press[0]
            if self._dragging or d.manhattanLength() > 6:
                self._dragging = True
                self.center = self._press[1] - QPointF(d) / self.scale()
                self._clamp()
                self.refresh()
                return
        ll = self.at(e.pos())
        if ll:
            brg, dist = geo.bearing_distance(*self.home, *ll)
            name = next((c["n"] for c in self.countries
                         if any(_inside(ll[1], ll[0], r) for r in c["r"])), "")
            self.hovered.emit(f"{geo.latlon_to_locator(*ll)}   {brg:.0f}°  (LP {(brg + 180) % 360:.0f}°)"
                              f"   {dist:,.0f} km   {name}")

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._press:
            return
        self._press = None
        ll = self.at(e.pos())
        if ll and not self._dragging:
            length = 6 if 2 * self.scale() >= 120 else 4
            loc = geo.latlon_to_locator(*ll, length)
            self.clicked.emit(ll[0], ll[1], loc[:4].upper() + loc[4:])
