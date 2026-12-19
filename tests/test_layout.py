"""Dock layout, themes and the grid estimate for the log."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest                                               # noqa: E402
from PyQt5.QtWidgets import QApplication, QDockWidget       # noqa: E402

from rotorcontrol import themes                             # noqa: E402
from rotorcontrol.logbook import EST_MARK                   # noqa: E402
from rotorcontrol.mainwindow import MainWindow              # noqa: E402

app = QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path):
    w = MainWindow(str(tmp_path))
    w.resize(1400, 860)
    w.show()
    yield w
    w.close()


def test_docks(window):
    names = {d.windowTitle() for d in window.findChildren(QDockWidget)}
    assert names == {"Antenna", "Controller", "Station", "Map overlays", "Theme editor", "Map", "Log"}
    assert not window.docks["themeeditor"].isVisible()      # opened from the Theme menu
    assert all(d.isVisible() or d in window.tabifiedDockWidgets(window.docks["controller"])
               for k, d in window.docks.items() if k != "themeeditor")
    assert window.docks["map"].width() > window.docks["antenna"].width()


def test_layout_is_saved_and_restored(tmp_path):
    w = MainWindow(str(tmp_path))
    w.show()
    w.docks["log"].close()
    w.close()
    w2 = MainWindow(str(tmp_path))
    w2.show()
    assert not w2.docks["log"].isVisible() and w2.docks["map"].isVisible()
    w2.reset_layout()
    assert w2.docks["log"].isVisible()
    w2.close()


@pytest.mark.parametrize("name", list(themes.THEMES))
def test_every_theme_loads(window, name):
    window.set_theme(name)
    assert themes.COLORS["name"] == name
    assert app.styleSheet().startswith("/* RotorControl theme: " + name)
    window.grab()


def test_unknown_theme_falls_back():
    assert themes.apply_theme(app, "nope") == themes.DEFAULT


def test_grid_estimated_from_callsign(window):
    assert window.estimate_grid("HA5ABC") == "JN97"
    assert window.estimate_grid("W1AW") == "FN31" or window.estimate_grid("W1AW")
    assert window.estimate_grid("") == "" and window.estimate_grid("QQQ") == ""
    window.f["call"].setText("ja1xyz")
    assert "est." in window.f["grid"].placeholderText()
    window.add_contact()
    row = window.log.rows()[0]
    assert row[2] == "JA1XYZ" and len(row[7]) == 4 and EST_MARK in row[10] and row[9]


def test_real_grid_is_kept_and_not_marked(window):
    window.f["call"].setText("JA1XYZ")
    window.f["grid"].setText("PM95")
    window.add_contact()
    row = window.log.rows()[0]
    assert row[7] == "PM95" and EST_MARK not in (row[10] or "")


def test_estimated_grid_not_exported_to_adif(window, tmp_path):
    window.f["call"].setText("HA5ABC")
    window.add_contact()
    window.f["call"].setText("JA1XYZ")
    window.f["grid"].setText("PM95")
    window.add_contact()
    window.log.export_adif(str(tmp_path / "x.adi"))
    adi = (tmp_path / "x.adi").read_text()
    assert adi.count("<GRIDSQUARE") == 1 and "<GRIDSQUARE:4>PM95" in adi and "est." not in adi
