"""Real-time worker thread: owns the port, polls position, executes moves and stops."""
import queue
import time

from PyQt5.QtCore import QThread, pyqtSignal

from . import drivers

TOLERANCE = 2.0  # degrees at which a target counts as reached


def pick_azimuth(bearing, current, min_az, max_az, offset=0.0):
    """Controller azimuth for a true bearing, using overlap travel when it is shorter.

    offset = true heading minus controller reading. Returns None if unreachable.
    """
    raw = (bearing - offset) % 360
    options = [raw + k * 360 for k in (-1, 0, 1) if min_az <= raw + k * 360 <= max_az]
    if not options:
        return None
    return min(options, key=lambda a: abs(a - (current if current is not None else raw)))


class RotorThread(QThread):
    position = pyqtSignal(float, object, float)  # raw az, el or None, round-trip ms
    state = pyqtSignal(str, str)                 # connecting/connected/lost/disconnected, text
    target_changed = pyqtSignal(object)          # raw target az or None
    alarm = pyqtSignal(str)

    def __init__(self, key, port, baud=0, elevation=False, poll_ms=200, stall_s=8.0):
        super().__init__()
        self.args = (key, port, baud, elevation)
        self.interval = max(0.05, poll_ms / 1000)
        self.stall_s = stall_s
        self._q = queue.Queue()
        self._running = True
        self._target = None

    # ---- called from the GUI thread -------------------------------------
    def move(self, az, el=None):
        self._q.put(("move", az, el))

    def stop_rotation(self):
        # drop queued moves so a stop can never be overtaken by an older command
        with self._q.mutex:
            self._q.queue.clear()
        self._q.put(("stop",))

    def shutdown(self):
        self._running = False
        self._q.put(("wake",))
        self.wait(5000)

    # ---- worker ------------------------------------------------------------
    def _set_target(self, az):
        self._target = az
        self.target_changed.emit(az)

    def run(self):
        while self._running:
            drv = None
            try:
                self.state.emit("connecting", "Connecting …")
                drv = drivers.make_driver(*self.args)
                self._session(drv)
            except Exception as exc:  # unplugged cable, port busy, ...
                self.state.emit("lost", str(exc))
            finally:
                if drv is not None:
                    if self._target is not None:
                        self._safe_stop(drv)
                        self._set_target(None)
                    if drv.link:
                        try:
                            drv.link.close()
                        except Exception:
                            pass
            # reconnect after a pause; commands issued meanwhile are discarded
            end = time.monotonic() + 3
            while self._running and time.monotonic() < end:
                time.sleep(0.1)
            with self._q.mutex:
                self._q.queue.clear()
        self.state.emit("disconnected", "Disconnected")

    @staticmethod
    def _safe_stop(drv):
        try:
            drv.stop()
        except Exception:
            pass

    def _session(self, drv):
        connected, failures = False, 0
        started = next_poll = time.monotonic()
        moved_at, moved_pos = started, None
        last = None
        while self._running:
            try:
                cmd = self._q.get(timeout=max(0.0, next_poll - time.monotonic()))
            except queue.Empty:
                cmd = None
            if cmd:
                if cmd[0] == "stop":
                    drv.stop()
                    self._set_target(None)
                elif cmd[0] == "move" and connected:
                    try:
                        drv.move(cmd[1], cmd[2])
                    except drivers.RotorError as exc:
                        self.alarm.emit(f"Move rejected: {exc}")
                        continue
                    self._set_target(cmd[1])
                    moved_at, moved_pos = time.monotonic(), last
                next_poll = time.monotonic()  # report the effect immediately
                continue
            t0 = time.monotonic()
            next_poll = t0 + self.interval
            try:
                az, el = drv.read()
            except drivers.RotorError as exc:
                failures += 1
                # allow a few seconds for Arduino boot before the first reply
                if (connected and failures >= 4) or (not connected and t0 - started > 5):
                    raise drivers.RotorError(str(exc))
                continue
            now = time.monotonic()
            failures, last = 0, az
            if not connected:
                connected = True
                self.state.emit("connected", f"Connected: {drv.name}")
            self.position.emit(az, el, (now - t0) * 1000)
            if self._target is None:
                continue
            error = abs(az - self._target)
            if drv.wraps:
                error = min(error, abs(360 - error))
            if error <= TOLERANCE:
                # leave the controller to finish and brake by itself
                self._set_target(None)
            elif moved_pos is None or abs(az - moved_pos) >= 1:
                moved_at, moved_pos = now, az
            elif now - moved_at > self.stall_s:
                drv.stop()
                self._set_target(None)
                self.alarm.emit(f"Rotator not moving (at {az:.0f}°) - STOP sent. "
                                "Check brake, wiring, limits and power.")
