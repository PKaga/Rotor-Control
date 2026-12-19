"""Behaviour of the real-time thread: update rate, stop latency, stall protection."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QCoreApplication, Qt                # noqa: E402

from rotorcontrol import drivers                             # noqa: E402
from rotorcontrol.controller import RotorThread              # noqa: E402

app = QCoreApplication.instance() or QCoreApplication([])


def run(stall_s=8.0):
    t = RotorThread("Simulator", "", poll_ms=100, stall_s=stall_s)
    log = {"pos": [], "target": [], "alarm": []}
    t.position.connect(lambda az, el, ms: log["pos"].append((time.monotonic(), az)), Qt.DirectConnection)
    t.target_changed.connect(lambda v: log["target"].append((time.monotonic(), v)), Qt.DirectConnection)
    t.alarm.connect(log["alarm"].append, Qt.DirectConnection)
    t.start()
    time.sleep(0.3)
    return t, log


def test_rate_and_stop_latency():
    t, log = run()
    t.move(180)
    time.sleep(1.0)
    sent = time.monotonic()
    t.stop_rotation()
    time.sleep(0.5)
    t.shutdown()
    gaps = [b[0] - a[0] for a, b in zip(log["pos"], log["pos"][1:])]
    assert max(gaps) < 0.5
    assert log["target"][-1][1] is None and log["target"][-1][0] - sent < 0.1
    assert abs(log["pos"][-1][1] - log["pos"][-3][1]) < 0.01      # really stopped


def test_stall_sends_stop(monkeypatch):
    stops = []
    monkeypatch.setattr(drivers.Simulator, "speed", 0.0)          # jammed rotator
    monkeypatch.setattr(drivers.Simulator, "stop", lambda self: stops.append(1))
    t, log = run(stall_s=0.5)
    t.move(90)
    time.sleep(1.2)
    t.shutdown()
    assert stops and log["alarm"] and log["target"][-1][1] is None


def test_shutdown_while_moving_stops(monkeypatch):
    stops = []
    monkeypatch.setattr(drivers.Simulator, "stop", lambda self: stops.append(1))
    t, _ = run()
    t.move(300)
    time.sleep(0.3)
    t.shutdown()
    assert stops
