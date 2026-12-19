"""Main window: connection, rotation control, map, overlays and log."""
import json
import os

from PyQt5.QtCore import QByteArray, QPoint, QStandardPaths, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QActionGroup, QDockWidget, QFrame, QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                             QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea,
                             QShortcut, QSlider, QSpinBox, QSplitter, QSystemTrayIcon,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from serial.tools import list_ports

from . import drivers, geo
from .controller import RotorThread, pick_azimuth
from .dxcc import Dxcc
from .logbook import EST_MARK, HEADERS, Logbook
from .mapview import OVERLAYS, MapView
from .themeeditor import ThemeEditor
from .themes import DEFAULT, THEMES, apply_colors, apply_theme, set_user_dir
from .widgets import Compass, DesktopWidget, app_icon

RANGES = [("0 … 360°", 0, 360), ("0 … 450° (overlap)", 0, 450), ("-180 … +180°", -180, 180),
          ("-180 … +540° (SPID)", -180, 540)]
LAYOUT_VERSION = 2   # raise when docks are added, so old saved layouts are replaced
DEFAULTS = {"driver": "Simulator", "port": "", "baud": 0, "grid": "JN97ML", "offset": 0.0,
            "range": 0, "elevation": False, "poll": 200, "beamwidth": 30, "beam_km": 8000,
            "projection": "eq", "grid_opacity": 45, "click_rotates": True, "long_path": False,
            "overlays": {}, "widget": False, "widget_pos": None,
            "theme": DEFAULT, "layout": "", "geometry": ""}


class Detector(QThread):
    progress = pyqtSignal(str)
    done = pyqtSignal(object, str)

    def __init__(self, port):
        super().__init__()
        self.port = port

    def run(self):
        try:
            key = drivers.autodetect(self.port, self.progress.emit, self.isInterruptionRequested)
            self.done.emit(key, "")
        except Exception as exc:
            self.done.emit(None, str(exc))


class MainWindow(QMainWindow):
    def __init__(self, data_dir=None):
        super().__init__()
        self.setWindowTitle("RotorControl")
        self.setWindowIcon(app_icon())
        self.resize(1380, 860)
        self.dir = data_dir or QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
        os.makedirs(self.dir, exist_ok=True)
        self.cfg = dict(DEFAULTS)
        try:
            with open(os.path.join(self.dir, "settings.json"), encoding="utf-8") as f:
                self.cfg.update(json.load(f))
        except (OSError, ValueError):
            pass
        set_user_dir(os.path.join(self.dir, "themes"))   # the user's own theme .xml files
        if self.cfg["theme"] not in THEMES:
            self.cfg["theme"] = DEFAULT
        apply_theme(QApplication.instance(), self.cfg["theme"])
        self.dxcc = Dxcc()
        self.log = Logbook(os.path.join(self.dir, "log.sqlite"))
        self.thread = None
        self.detector = None
        self.raw = None            # controller azimuth
        self.el = None
        self.raw_target = None
        self.confirm = None        # open "rotate?" question after a map click

        self.map = MapView(self.dxcc)
        self.map.clicked.connect(self.on_map_click)
        self.map.hovered.connect(lambda s: self.hover.setText(s))

        # every panel is a dock widget: drag, tab, float or close it (View menu brings it back)
        self.docks = {}
        panels = {}
        for key, build in (("map", self._map_panel), ("log", self._log_panel), ("antenna", self._rotor_box),
                           ("controller", self._connection_box), ("station", self._station_box),
                           ("overlays", self._overlay_box), ("themeeditor", self._theme_panel)):
            panels[key] = build()
        for key, title in (("antenna", "Antenna"), ("controller", "Controller"), ("station", "Station"),
                           ("overlays", "Map overlays"), ("themeeditor", "Theme editor"), ("map", "Map"),
                           ("log", "Log")):
            panel = panels[key]
            if isinstance(panel, QGroupBox):
                panel.setTitle("")
            if key not in ("map", "log"):  # side panels scroll when the window is small
                scroll = QScrollArea()
                scroll.setWidget(panel)
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QFrame.NoFrame)
                scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                panel = scroll
            dock = QDockWidget(title, self)
            dock.setObjectName("dock_" + key)
            dock.setWidget(panel)
            self.docks[key] = dock
        self.setDockNestingEnabled(True)
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        central = QWidget()          # no fixed centre: the docks fill the whole window
        central.setMaximumSize(0, 0)
        self.setCentralWidget(central)
        self.latency = QLabel("")
        self.statusBar().addPermanentWidget(self.latency)

        self.widget = DesktopWidget()
        self.widget.setWindowIcon(app_icon())
        self.widget.stop.connect(self.stop_rotation)
        self.widget.show_main.connect(self.raise_main)
        self.widget.moved.connect(lambda p: self.cfg.update(widget_pos=[p.x(), p.y()]))
        self.widget.closed.connect(self._widget_closed)
        if self.cfg["widget_pos"]:
            pos = QPoint(*self.cfg["widget_pos"])
            if any(s.availableGeometry().contains(pos) for s in QApplication.screens()):
                self.widget.move(pos)
        self._make_tray()

        QShortcut(QKeySequence(Qt.Key_Escape), self, self.stop_rotation, context=Qt.ApplicationShortcut)
        self._make_menus()
        self.default_layout()
        try:
            if self.cfg["geometry"]:
                self.restoreGeometry(QByteArray.fromBase64(self.cfg["geometry"].encode()))
            if self.cfg["layout"] and not self.restoreState(QByteArray.fromBase64(self.cfg["layout"].encode()), LAYOUT_VERSION):
                self.default_layout()
        except Exception:
            self.default_layout()
        self.apply_station()
        self.refresh_log()
        if self.cfg["widget"]:
            self.widget_btn.setChecked(True)

    # ---- UI construction ------------------------------------------------------
    def _rotor_box(self):
        box = QGroupBox("Antenna")
        v = QVBoxLayout(box)
        self.compass = Compass(230)
        self.compass.setToolTip("Click near the rim to turn to that heading")
        self.compass.clicked.connect(self.turn_to)
        v.addWidget(self.compass)
        self.readout = QLabel("Not connected")
        self.readout.setAlignment(Qt.AlignCenter)
        v.addWidget(self.readout)
        stop = QPushButton("STOP  (Esc)")
        stop.setObjectName("stop")
        stop.setMinimumHeight(40)
        stop.clicked.connect(self.stop_rotation)
        v.addWidget(stop)
        row = QHBoxLayout()
        for d in (-45, -5, 5, 45):
            b = QPushButton(f"{d:+d}°")
            b.clicked.connect(lambda _, d=d: self.nudge(d))
            row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout()
        self.goto = QLineEdit()
        self.goto.setPlaceholderText("Degrees, locator or callsign")
        self.goto.returnPressed.connect(self.on_goto)
        go = QPushButton("Turn")
        go.clicked.connect(self.on_goto)
        row.addWidget(self.goto)
        row.addWidget(go)
        v.addLayout(row)
        row = QHBoxLayout()
        self.el_spin = QDoubleSpinBox()
        self.el_spin.setRange(0, 90)
        self.el_spin.setPrefix("Elevation ")
        self.el_spin.setSuffix("°")
        self.el_btn = QPushButton("Set")
        self.el_btn.clicked.connect(self.set_elevation)
        row.addWidget(self.el_spin)
        row.addWidget(self.el_btn)
        v.addLayout(row)
        self.long_path = QCheckBox("Long path")
        self.long_path.setChecked(self.cfg["long_path"])
        v.addWidget(self.long_path)
        return box

    def _connection_box(self):
        box = QGroupBox("Controller")
        f = QFormLayout(box)
        self.driver = QComboBox()
        for key, cls in drivers.DRIVERS.items():
            self.driver.addItem(cls.name, key)
        self.driver.setCurrentIndex(max(0, self.driver.findData(self.cfg["driver"])))
        self.driver.currentIndexChanged.connect(self._driver_changed)
        self.driver.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.driver.view().setMinimumWidth(320)
        f.addRow("Type", self.driver)
        row = QHBoxLayout()
        self.port = QComboBox()
        self.port.setEditable(True)
        self.port.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.port.view().setMinimumWidth(320)
        ref = QPushButton("⟳")
        ref.setToolTip("Rescan USB / COM ports")
        ref.clicked.connect(self.refresh_ports)
        row.addWidget(self.port, 1)
        row.addWidget(ref)
        f.addRow("Port", row)
        self.baud = QComboBox()
        self.baud.addItem("Default", 0)
        for b in (600, 1200, 4800, 9600, 19200, 38400, 57600, 115200, 460800):
            self.baud.addItem(str(b), b)
        self.baud.setCurrentIndex(max(0, self.baud.findData(self.cfg["baud"])))
        f.addRow("Baud", self.baud)
        self.elevation = QCheckBox("Has elevation")
        self.elevation.setChecked(self.cfg["elevation"])
        f.addRow("", self.elevation)
        row = QHBoxLayout()
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.detect_btn = QPushButton("Auto-detect")
        self.detect_btn.clicked.connect(self.autodetect)
        row.addWidget(self.connect_btn)
        row.addWidget(self.detect_btn)
        f.addRow(row)
        self.refresh_ports()
        self._driver_changed()
        return box

    def _station_box(self):
        box = QGroupBox("Station")
        f = QFormLayout(box)
        self.grid = QLineEdit(self.cfg["grid"])
        self.grid.editingFinished.connect(self.apply_station)
        f.addRow("My locator", self.grid)
        self.range = QComboBox()
        for name, _, _ in RANGES:
            self.range.addItem(name)
        self.range.setCurrentIndex(self.cfg["range"])
        self.range.setToolTip("Must match your rotator's real mechanical travel")
        f.addRow("Travel", self.range)
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-180, 180)
        self.offset.setValue(self.cfg["offset"])
        self.offset.setSuffix("°")
        self.offset.setToolTip("True heading minus controller reading")
        self.offset.valueChanged.connect(self.apply_station)
        f.addRow("Az offset", self.offset)
        self.poll = QSpinBox()
        self.poll.setRange(100, 900)
        self.poll.setSingleStep(50)
        self.poll.setValue(self.cfg["poll"])
        self.poll.setSuffix(" ms")
        self.poll.setToolTip("Takes effect on the next connect")
        f.addRow("Update every", self.poll)
        return box

    def _overlay_box(self):
        box = QGroupBox("Map overlays")
        v = QVBoxLayout(box)
        self.checks = {}
        for key, label, default in OVERLAYS:
            c = QCheckBox(label)
            c.setChecked(self.cfg["overlays"].get(key, default))
            c.toggled.connect(self.apply_overlays)
            v.addWidget(c)
            self.checks[key] = c
        f = QFormLayout()

        def slider(lo, hi, value):
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(value)
            s.valueChanged.connect(self.apply_overlays)
            return s

        self.opacity = slider(10, 100, self.cfg["grid_opacity"])
        self.width_slider = slider(5, 120, self.cfg["beamwidth"])
        self.range_slider = slider(1000, 19000, self.cfg["beam_km"])
        self.width_label, self.range_label = QLabel(), QLabel()
        f.addRow("Grid opacity", self.opacity)
        f.addRow(self.width_label, self.width_slider)
        f.addRow(self.range_label, self.range_slider)
        v.addLayout(f)
        self.apply_overlays()
        return box

    def _map_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.proj = QComboBox()
        self.proj.addItem("World map", "eq")
        self.proj.addItem("Azimuthal (from my QTH)", "az")
        self.proj.setCurrentIndex(max(0, self.proj.findData(self.cfg["projection"])))
        self.proj.currentIndexChanged.connect(lambda: self.map.set_projection(self.proj.currentData()))
        self.map.projection = self.proj.currentData()
        bar.addWidget(self.proj)
        for text, fn in (("Zoom +", lambda: self.map.zoom_by(1.6)), ("Zoom −", lambda: self.map.zoom_by(1 / 1.6)),
                         ("My QTH", self.map.center_home), ("Whole world", self.map.reset_view)):
            b = QPushButton(text)
            b.clicked.connect(lambda _, fn=fn: fn())
            bar.addWidget(b)
        self.click_rotates = QCheckBox("Click map to rotate")
        self.click_rotates.setToolTip("A map click asks you to confirm before the antenna moves")
        self.click_rotates.setChecked(self.cfg["click_rotates"])
        bar.addWidget(self.click_rotates)
        bar.addStretch()
        self.widget_btn = QPushButton("Desktop widget")
        self.widget_btn.setCheckable(True)
        self.widget_btn.toggled.connect(self.toggle_widget)
        bar.addWidget(self.widget_btn)
        v.addLayout(bar)
        v.addWidget(self.map, 1)
        self.hover = QLabel("Wheel = zoom, drag = pan, click = select grid square")
        v.addWidget(self.hover)
        return w

    def _log_panel(self):
        box = QGroupBox("Log - signal reports and contacts (UTC, stamped on Add)")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        self.f = {}
        for key, hint, width in (("call", "Call", 110), ("freq", "MHz", 70), ("mode", "Mode", 60),
                                 ("rst_sent", "RST sent", 70), ("rst_rcvd", "RST rcvd", 70),
                                 ("grid", "Grid", 80), ("notes", "Notes", 120)):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.setMinimumWidth(50)
            if key != "notes":
                e.setMaximumWidth(width)
            e.returnPressed.connect(self.add_contact)
            row.addWidget(e, 1 if key == "notes" else 0)
            self.f[key] = e
        self.f["call"].textChanged.connect(self._call_changed)
        add = QPushButton("Add")
        add.clicked.connect(self.add_contact)
        row.addWidget(add)
        v.addLayout(row)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        v.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Turn to selected", self.turn_to_selected), ("Delete", self.delete_selected),
                         ("Export CSV", lambda: self.export("csv")), ("Export ADIF", lambda: self.export("adi"))):
            b = QPushButton(text)
            b.clicked.connect(lambda _, fn=fn: fn())
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        return box

    def _make_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        menu = QMenu(self)
        menu.addAction("Open RotorControl", self.raise_main)
        menu.addAction("Show / hide desktop widget", lambda: self.widget_btn.toggle())
        menu.addAction("STOP rotation", self.stop_rotation)
        menu.addSeparator()
        menu.addAction("Quit", self.close)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda r: self.raise_main() if r == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    # ---- layout / themes ------------------------------------------------------------
    def _make_menus(self):
        bar = self.menuBar()
        view = bar.addMenu("&View")
        for dock in self.docks.values():
            view.addAction(dock.toggleViewAction())
        view.addSeparator()
        view.addAction("&Reset layout", self.reset_layout)
        view.addAction("Desktop &widget", lambda: self.widget_btn.toggle())
        self.theme_menu = bar.addMenu("&Theme")
        self._fill_theme_menu()

    def _fill_theme_menu(self):
        menu = self.theme_menu
        menu.clear()
        group = QActionGroup(self)
        custom = False
        for name, t in THEMES.items():
            if t.get("custom") and not custom:
                menu.addSeparator()
                custom = True
            act = menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(name == self.cfg["theme"])
            act.triggered.connect(lambda _, n=name: self.set_theme(n))
            group.addAction(act)
        menu.addSeparator()
        menu.addAction(self.docks["themeeditor"].toggleViewAction())
        menu.addAction("&Import theme (XML) …", self.theme_editor.import_xml)

    def _theme_panel(self):
        self.theme_editor = ThemeEditor(self.cfg["theme"])
        self.theme_editor.preview.connect(self.preview_theme)
        self.theme_editor.saved.connect(self.on_theme_saved)
        self.theme_editor.deleted.connect(self.on_theme_deleted)
        return self.theme_editor

    def default_layout(self):
        d = self.docks
        for dock in d.values():
            dock.setFloating(False)
            dock.show()
        d["themeeditor"].hide()   # opened from the Theme menu
        self.addDockWidget(Qt.LeftDockWidgetArea, d["antenna"])
        self.splitDockWidget(d["antenna"], d["controller"], Qt.Vertical)
        self.tabifyDockWidget(d["controller"], d["station"])
        self.tabifyDockWidget(d["station"], d["overlays"])
        self.tabifyDockWidget(d["overlays"], d["themeeditor"])
        d["themeeditor"].hide()
        d["controller"].raise_()
        self.addDockWidget(Qt.RightDockWidgetArea, d["map"])
        self.splitDockWidget(d["map"], d["log"], Qt.Vertical)
        self.resizeDocks([d["antenna"], d["map"]], [350, 1000], Qt.Horizontal)
        self.resizeDocks([d["antenna"], d["controller"]], [470, 330], Qt.Vertical)
        self.resizeDocks([d["map"], d["log"]], [560, 240], Qt.Vertical)

    def reset_layout(self):
        self.default_layout()
        QTimer.singleShot(0, self.default_layout)  # sizes only stick once the window is laid out

    def _theme_changed(self):
        self.map.refresh()
        self.compass.update()
        self.widget.compass.update()

    def set_theme(self, name):
        self.cfg["theme"] = apply_theme(QApplication.instance(), name)
        self.theme_editor.load(self.cfg["theme"])
        self._theme_changed()

    def preview_theme(self, colors):
        """Unsaved colours from the theme editor; the saved choice is not touched."""
        apply_colors(QApplication.instance(), colors, "Preview")
        self._theme_changed()

    def on_theme_saved(self, name):
        self._fill_theme_menu()
        self.set_theme(name)
        self._fill_theme_menu()
        self.statusBar().showMessage(f"Theme '{name}' saved", 5000)

    def on_theme_deleted(self, name):
        if self.cfg["theme"] == name:
            self.set_theme(DEFAULT)
        self._fill_theme_menu()

    # ---- station / overlays ------------------------------------------------------
    def home(self):
        return self.map.home

    def apply_station(self):
        try:
            self.map.set_home(*geo.locator_to_latlon(self.grid.text()))
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 5000)
        self.update_view()
        self.refresh_contacts()

    def apply_overlays(self):
        m = self.map
        m.overlay = {k: c.isChecked() for k, c in self.checks.items()}
        m.grid_opacity = self.opacity.value() / 100
        m.beamwidth = self.width_slider.value()
        m.beam_km = self.range_slider.value()
        self.width_label.setText(f"Beam {m.beamwidth}°")
        self.range_label.setText(f"{m.beam_km / 1000:.0f}k km")
        m.refresh()

    # ---- connection -------------------------------------------------------------
    def refresh_ports(self):
        current = self.port.currentData() or self.port.currentText() or self.cfg["port"]
        self.port.clear()
        for p in sorted(list_ports.comports()):
            self.port.addItem(f"{p.device} - {p.description}", p.device)
        i = self.port.findData(current)
        if i >= 0:
            self.port.setCurrentIndex(i)
        else:
            self.port.setEditText(current)

    def port_name(self):
        i = self.port.findText(self.port.currentText())
        return self.port.itemData(i) if i >= 0 else self.port.currentText().strip()

    def _driver_changed(self):
        key = self.driver.currentData()
        cls = drivers.DRIVERS[key]
        self.port.setEnabled(key != "Simulator")
        self.baud.setEnabled(key not in ("Simulator", "Rotctld"))
        self.elevation.setEnabled(cls.has_elevation)
        self.port.lineEdit().setPlaceholderText("localhost:4533" if key == "Rotctld" else "COM3")

    def toggle_connection(self):
        if self.thread:
            self.disconnect_rotor()
            return
        key = self.driver.currentData()
        el = self.elevation.isChecked() and drivers.DRIVERS[key].has_elevation
        self.thread = RotorThread(key, self.port_name(), self.baud.currentData(), el, self.poll.value())
        self.thread.position.connect(self.on_position)
        self.thread.state.connect(self.on_state)
        self.thread.target_changed.connect(self.on_target)
        self.thread.alarm.connect(self.on_alarm)
        self.thread.start()
        self.connect_btn.setText("Disconnect")
        for w in (self.driver, self.port, self.baud, self.elevation, self.detect_btn):
            w.setEnabled(False)

    def disconnect_rotor(self):
        self.close_confirm()
        if self.thread:
            if self.raw_target is not None:
                self.thread.stop_rotation()
                self.thread.msleep(200)
            self.thread.shutdown()
            self.thread = None
        self.raw = self.el = self.raw_target = None
        self.connect_btn.setText("Connect")
        for w in (self.driver, self.detect_btn):
            w.setEnabled(True)
        self._driver_changed()
        self.latency.setText("")
        self.statusBar().showMessage("Disconnected", 4000)
        self.update_view()

    def autodetect(self):
        port = self.port_name()
        if not port:
            self.statusBar().showMessage("Select a port first", 5000)
            return
        self.detect_btn.setEnabled(False)
        self.connect_btn.setEnabled(False)
        self.detector = Detector(port)
        self.detector.progress.connect(self.statusBar().showMessage)
        self.detector.done.connect(self._detected)
        self.detector.start()

    def _detected(self, key, error):
        self.detect_btn.setEnabled(True)
        self.connect_btn.setEnabled(True)
        if key:
            self.driver.setCurrentIndex(self.driver.findData(key))
            self.baud.setCurrentIndex(0)
            self.toggle_connection()
        else:
            QMessageBox.information(self, "Auto-detect", error or
                                    "No controller answered at the default baud rates. "
                                    "Select the type and baud rate by hand.")

    # ---- worker signals ----------------------------------------------------------
    def on_state(self, state, text):
        if not self.thread:
            return
        self.statusBar().showMessage(text if state != "lost" else f"Link lost: {text} - retrying …")
        if state in ("lost", "connecting"):
            self.close_confirm()
            self.raw = self.el = None
            self.latency.setText("")
            self.update_view()

    def on_position(self, az, el, ms):
        if not self.thread:
            return
        self.raw, self.el = az, el
        self.latency.setText(f"controller reply {ms:.0f} ms")
        self.update_view()

    def on_target(self, raw):
        self.raw_target = raw
        if raw is None and not self.confirm:
            self.map.selected = None
        self.update_view()

    def on_alarm(self, text):
        self.statusBar().showMessage(text)
        self.tray.showMessage("RotorControl", text, QSystemTrayIcon.Warning)
        QApplication.beep()
        QMessageBox.warning(self, "Rotator alarm", text)

    def update_view(self):
        off = self.offset.value() if hasattr(self, "offset") else 0
        heading = None if self.raw is None else (self.raw + off) % 360
        target = None if self.raw_target is None else (self.raw_target + off) % 360
        if not hasattr(self, "compass"):
            return
        self.compass.set_values(heading, target)
        if hasattr(self, "widget"):
            self.widget.compass.set_values(heading, target)
            self.tray.setToolTip("RotorControl" if heading is None else f"Antenna {heading:.0f}°")
        self.map.heading, self.map.target = heading, target
        self.map.update()
        if heading is None:
            self.readout.setText("Not connected")
        else:
            text = f"Heading {heading:.1f}°"
            if self.el is not None:
                text += f"   El {self.el:.1f}°"
            if target is not None:
                text += f"   →  {target:.0f}°"
            self.readout.setText(text)
        self.el_spin.setEnabled(self.el is not None)
        self.el_btn.setEnabled(self.el is not None)

    # ---- rotation ----------------------------------------------------------------
    def turn_to(self, bearing, elevation=None):
        """Rotate to a true bearing. Returns True if a command was sent."""
        if not self.thread or self.raw is None:
            self.statusBar().showMessage("Connect to a rotator first", 5000)
            return False
        _, lo, hi = RANGES[self.range.currentIndex()]
        dlo, dhi = drivers.DRIVERS[self.driver.currentData()].az_limits
        raw = pick_azimuth(bearing, self.raw, max(lo, dlo), min(hi, dhi), self.offset.value())
        if raw is None:
            self.statusBar().showMessage(f"{bearing:.0f}° is outside the rotator's travel", 5000)
            return False
        self.thread.move(raw, elevation)
        self.statusBar().showMessage(f"Turning to {bearing % 360:.0f}°", 5000)
        return True

    def turn_to_point(self, lat, lon, label):
        brg, dist = geo.bearing_distance(*self.home(), lat, lon)
        path = "short path"
        if self.long_path.isChecked():
            brg, dist, path = (brg + 180) % 360, 40030 - dist, "long path"
        if self.turn_to(brg):
            self.statusBar().showMessage(f"Turning to {label}: {brg:.0f}° {path}, {dist:,.0f} km", 8000)

    def on_map_click(self, lat, lon, locator):
        self.close_confirm()
        self.map.selected = locator
        self.map.update()
        self.f["grid"].setText(locator)
        if not self.click_rotates.isChecked():
            return
        if not self.thread or self.raw is None:
            self.statusBar().showMessage("Connect to a rotator first", 5000)
            return
        self.ask_rotate(locator)

    def ask_rotate(self, locator):
        """Ask before turning. Not modal, so every STOP control stays usable."""
        point = geo.locator_to_latlon(locator)
        brg, dist = geo.bearing_distance(*self.home(), *point)
        path = "short path"
        if self.long_path.isChecked():
            brg, dist, path = (brg + 180) % 360, 40030 - dist, "long path"
        text = (f"Rotate the antenna to {locator}?\n\n"
                f"Bearing: {brg:.0f}° ({path})\nDistance: {dist:,.0f} km\n"
                f"Current heading: {(self.raw + self.offset.value()) % 360:.0f}°")
        if self.raw_target is not None:
            text += "\n\nThe antenna is turning now. Cancel lets that movement continue."
        box = QMessageBox(QMessageBox.Question, "Confirm rotation", text, QMessageBox.NoButton, self)
        self.confirm_yes = box.addButton("Rotate", QMessageBox.AcceptRole)
        self.confirm_no = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(self.confirm_yes)
        box.setEscapeButton(self.confirm_no)
        box.setModal(False)

        def answered(_):
            if self.confirm is not box:
                return
            self.confirm = None
            box.deleteLater()
            if box.clickedButton() is self.confirm_yes:
                if self.turn_to(brg):
                    self.statusBar().showMessage(
                        f"Turning to {locator}: {brg:.0f}° {path}, {dist:,.0f} km", 8000)
            else:
                self.map.selected = None
                self.map.update()

        box.finished.connect(answered)
        self.confirm = box
        box.show()

    def close_confirm(self):
        """Drop a pending question without moving."""
        if self.confirm:
            box, self.confirm = self.confirm, None
            box.hide()
            box.deleteLater()

    def on_goto(self):
        text = self.goto.text().strip()
        if not text:
            return
        try:
            self.turn_to(float(text.replace(",", ".").rstrip("°")) % 360)
            return
        except (ValueError, OverflowError):
            pass
        try:
            lat, lon = geo.locator_to_latlon(text)
            self.map.selected = text[:4].upper() + text[4:].lower()
            self.turn_to_point(lat, lon, self.map.selected)
            return
        except ValueError:
            pass
        e = self.dxcc.lookup(text)
        if e:
            self.turn_to_point(e.lat, e.lon, f"{text.upper()} ({e.name})")
        else:
            self.statusBar().showMessage(f"Don't know where '{text}' is", 5000)

    def nudge(self, delta):
        base = self.raw_target if self.raw_target is not None else self.raw
        if base is None or not self.thread:
            return
        _, lo, hi = RANGES[self.range.currentIndex()]
        dlo, dhi = drivers.DRIVERS[self.driver.currentData()].az_limits
        # stays inside the travel limits instead of wrapping the long way round
        self.thread.move(max(lo, dlo, min(hi, dhi, base + delta)), None)

    def set_elevation(self):
        if self.thread and self.raw is not None:
            hold = self.raw_target if self.raw_target is not None else self.raw
            self.thread.move(hold, self.el_spin.value())

    def stop_rotation(self):
        self.close_confirm()
        self.map.selected = None
        self.map.update()
        if self.thread:
            self.thread.stop_rotation()
            self.statusBar().showMessage("STOP sent", 4000)

    # ---- log ---------------------------------------------------------------------
    def estimate_grid(self, call):
        """4-character locator of the callsign's DXCC entity (a rough guess), or ''."""
        e = self.dxcc.lookup(call) if call.strip() else None
        return geo.latlon_to_locator(e.lat, e.lon, 4) if e else ""

    def _call_changed(self, text):
        loc = self.estimate_grid(text)
        self.f["grid"].setPlaceholderText(f"{loc} (est.)" if loc else "Grid")

    def add_contact(self):
        row = {k: e.text().strip() for k, e in self.f.items()}
        row["call"] = row["call"].upper()
        if not row["call"]:
            self.statusBar().showMessage("Enter a callsign", 4000)
            return
        point = None
        if row["grid"]:
            try:
                point = geo.locator_to_latlon(row["grid"])
            except ValueError as exc:
                self.statusBar().showMessage(str(exc), 5000)
                return
        else:
            e = self.dxcc.lookup(row["call"])
            if e:
                point = (e.lat, e.lon)
                row["grid"] = self.estimate_grid(row["call"])
                row["notes"] = f'{row["notes"]} {EST_MARK}'.strip()
        if point:
            row["km"] = round(geo.bearing_distance(*self.home(), *point)[1])
        if self.raw is not None:
            row["azimuth"] = round((self.raw + self.offset.value()) % 360)
        self.log.add(**row)
        for k in ("call", "rst_sent", "rst_rcvd", "grid", "notes"):
            self.f[k].clear()
        self.f["call"].setFocus()
        self.refresh_log()

    def refresh_log(self):
        rows = self.log.rows()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, value in enumerate(r[1:]):
                item = QTableWidgetItem("" if value is None else str(value))
                item.setData(Qt.UserRole, r[0])
                self.table.setItem(i, j, item)
        self.refresh_contacts()

    def refresh_contacts(self):
        if not hasattr(self, "table"):
            return
        points = []
        for r in self.log.rows()[:100]:
            call, grid = r[2], r[7]
            try:
                points.append((*geo.locator_to_latlon(grid), call))
            except ValueError:
                e = self.dxcc.lookup(call)
                if e:
                    points.append((e.lat, e.lon, call))
        self.map.contacts = points
        self.map.update()

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        return self.table.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None

    def turn_to_selected(self):
        row_id = self._selected()
        r = next((r for r in self.log.rows() if r[0] == row_id), None)
        if not r:
            return
        try:
            self.turn_to_point(*geo.locator_to_latlon(r[7]), r[2])
        except ValueError:
            e = self.dxcc.lookup(r[2])
            if e:
                self.turn_to_point(e.lat, e.lon, r[2])

    def delete_selected(self):
        row_id = self._selected()
        if row_id is not None and QMessageBox.question(self, "Delete", "Delete this log entry?") == QMessageBox.Yes:
            self.log.delete(row_id)
            self.refresh_log()

    def export(self, kind):
        path, _ = QFileDialog.getSaveFileName(self, "Export log", f"rotorlog.{kind}", f"*.{kind}")
        if not path:
            return
        try:
            (self.log.export_csv if kind == "csv" else self.log.export_adif)(path)
        except OSError as exc:
            QMessageBox.warning(self, "Export", str(exc))

    # ---- window / widget -----------------------------------------------------------
    def toggle_widget(self, on):
        self.cfg["widget"] = on
        self.widget.setVisible(on)

    def _widget_closed(self):
        if not getattr(self, "_quitting", False):
            self.widget_btn.setChecked(False)

    def raise_main(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def save_settings(self):
        self.cfg.update(
            driver=self.driver.currentData(), port=self.port_name(), baud=self.baud.currentData(),
            grid=self.grid.text(), offset=self.offset.value(), range=self.range.currentIndex(),
            elevation=self.elevation.isChecked(), poll=self.poll.value(),
            beamwidth=self.width_slider.value(), beam_km=self.range_slider.value(),
            projection=self.proj.currentData(), grid_opacity=self.opacity.value(),
            click_rotates=self.click_rotates.isChecked(), long_path=self.long_path.isChecked(),
            overlays={k: c.isChecked() for k, c in self.checks.items()},
            layout=bytes(self.saveState(LAYOUT_VERSION).toBase64()).decode(),
            geometry=bytes(self.saveGeometry().toBase64()).decode())
        with open(os.path.join(self.dir, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=1)

    def closeEvent(self, e):
        self._quitting = True
        self.save_settings()
        if self.detector:
            self.detector.requestInterruption()
            self.detector.wait(5000)
        self.disconnect_rotor()
        self.widget.close()
        self.tray.hide()
        e.accept()
        QApplication.quit()
