"""A map click must ask first; nothing moves unless the user confirms."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest                                               # noqa: E402
from PyQt5.QtCore import Qt                                 # noqa: E402
from PyQt5.QtTest import QTest                              # noqa: E402
from PyQt5.QtWidgets import QApplication                    # noqa: E402

from rotorcontrol.mainwindow import MainWindow              # noqa: E402

app = QApplication.instance() or QApplication([])


def wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture
def window(tmp_path):
    w = MainWindow(str(tmp_path))
    w.show()
    w.toggle_connection()
    wait(0.6)
    yield w
    w.close()


def click_japan(w):
    QTest.mouseClick(w.map, Qt.LeftButton, pos=w.map.to_screen(35.5, 139.0).toPoint())
    wait(0.3)


def test_nothing_moves_before_confirmation(window):
    click_japan(window)
    assert window.confirm.isVisible() and "PM95" in window.confirm.text()
    assert window.raw_target is None and window.raw == 0


def test_rotate(window):
    click_japan(window)
    window.confirm_yes.click()
    wait(0.4)
    assert window.confirm is None and 40 < window.raw_target < 50


def test_cancel(window):
    click_japan(window)
    window.confirm_no.click()
    wait(0.4)
    assert window.confirm is None and window.raw_target is None and window.map.selected is None


def test_escape_cancels(window):
    click_japan(window)
    QTest.keyClick(window.confirm, Qt.Key_Escape)
    wait(0.4)
    assert window.confirm is None and window.raw_target is None


def test_stop_discards_question(window):
    click_japan(window)
    window.stop_rotation()
    wait(0.3)
    assert window.confirm is None and window.raw_target is None


def test_second_click_replaces_question(window):
    click_japan(window)
    first = window.confirm
    QTest.mouseClick(window.map, Qt.LeftButton, pos=window.map.to_screen(40, -100).toPoint())
    wait(0.3)
    assert window.confirm is not first and "PM95" not in window.confirm.text()
    assert window.raw_target is None


def test_disconnect_discards_question(window):
    click_japan(window)
    window.disconnect_rotor()
    assert window.confirm is None
