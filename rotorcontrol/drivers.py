"""Rotator controller protocols.

Command formats were checked against the Hamlib rotator backends. Each driver talks to a
Link (serial or TCP) and never blocks longer than the link timeout.
"""
import re
import time

import serial


class RotorError(Exception):
    pass


class Link:
    """Thin wrapper over pyserial; also accepts URLs such as socket://host:port."""

    def __init__(self, port, baud, timeout=0.5):
        self.timeout = timeout
        s = serial.serial_for_url(port, do_not_open=True)
        s.baudrate, s.timeout, s.write_timeout = baud, 0.02, 1.0
        s.open()
        self.s = s

    def send(self, data):
        self.s.write(data)
        self.s.flush()

    def query(self, data, pattern, timeout=None):
        """Send data and read until the regex matches. Unrelated acks/echoes are skipped."""
        self.s.reset_input_buffer()
        self.send(data)
        buf = b""
        end = time.monotonic() + (timeout or self.timeout)
        while time.monotonic() < end:
            buf += self.s.read(self.s.in_waiting or 1)
            m = re.search(pattern, buf, re.DOTALL)
            if m:
                return m
        raise RotorError("No valid reply from controller" + (f" (got {buf[:40]!r})" if buf else ""))

    def close(self):
        self.s.close()


class Driver:
    name = ""
    baud = 9600
    has_elevation = False
    az_limits = (0, 450)   # what the protocol can express
    reply_timeout = 0.5
    wraps = False          # True if readings jump from 359 back to 0

    def __init__(self, link, elevation=False):
        self.link = link
        self.elevation = elevation and self.has_elevation

    def read(self):
        """Return (azimuth, elevation or None)."""
        raise NotImplementedError

    def move(self, az, el=None):
        raise NotImplementedError

    def stop(self):
        raise NotImplementedError


class GS232(Driver):
    name = "Yaesu GS-232A/B (also K3NG, ERC-M, RadioArtisan)"
    has_elevation = True

    def read(self):
        m = self.link.query(b"C2\r" if self.elevation else b"C\r",
                            rb"(?:AZ=|\+0)(\d{3})(?:\s*(?:EL=|\+0)(\d{3}))?\s*[\r\n]")
        el = float(m.group(2)) if self.elevation and m.group(2) else None
        return float(m.group(1)), el

    def move(self, az, el=None):
        if self.elevation and el is not None:
            self.link.send(b"W%03d %03d\r" % (round(az), round(el)))
        else:
            self.link.send(b"M%03d\r" % round(az))

    def stop(self):
        self.link.send(b"S\r")


class EasyComm2(Driver):
    name = "EasyComm II (SatNOGS, many Arduino rotators)"
    has_elevation = True
    az_limits = (-180, 540)

    def read(self):
        az = float(self.link.query(b"AZ\n", rb"AZ\s*(-?\d+(?:\.\d+)?)\s").group(1))
        el = None
        if self.elevation:
            el = float(self.link.query(b"EL\n", rb"EL\s*(-?\d+(?:\.\d+)?)\s").group(1))
        return az, el

    def move(self, az, el=None):
        cmd = "AZ%.1f" % az
        if self.elevation and el is not None:
            cmd += " EL%.1f" % el
        self.link.send((cmd + "\n").encode())

    def stop(self):
        self.link.send(b"SA SE\n")


def _spid_frame(k, h=b"\0\0\0\0", ph=0, v=b"\0\0\0\0", pv=0):
    return b"W" + h + bytes([ph]) + v + bytes([pv, k, 0x20])


class SpidRot1(Driver):
    name = "SPID Rot1Prog"
    baud = 1200
    az_limits = (-180, 540)

    def read(self):
        m = self.link.query(_spid_frame(0x1F), rb"W([\x00-\x09]{3})\x20")
        h = m.group(1)
        return float(h[0] * 100 + h[1] * 10 + h[2] - 360), None

    def move(self, az, el=None):
        self.link.send(_spid_frame(0x2F, b"%03d0" % (360 + round(az))))

    def stop(self):
        self.link.send(_spid_frame(0x0F))


class SpidRot2(Driver):
    name = "SPID Rot2Prog / MD-01 / MD-02"
    baud = 600
    has_elevation = True
    az_limits = (-180, 540)
    reply_timeout = 0.9
    _reply = rb"W([\x00-\x09]{4})(.)([\x00-\x09]{4})(.)\x20"

    def __init__(self, link, elevation=False):
        super().__init__(link, elevation)
        self.ph = self.pv = 0
        self._el = 0.0

    @staticmethod
    def _angle(d):
        return d[0] * 100 + d[1] * 10 + d[2] + d[3] / 10 - 360

    def read(self):
        m = self.link.query(_spid_frame(0x1F), self._reply)
        self.ph, self.pv = m.group(2)[0], m.group(4)[0]
        self._el = self._angle(m.group(3))
        return round(self._angle(m.group(1)), 1), round(self._el, 1) if self.elevation else None

    def move(self, az, el=None):
        if not self.ph:
            self.read()  # learn the controller's pulses-per-degree
        el = self._el if el is None else el
        self.link.send(_spid_frame(
            0x2F, b"%04d" % round(self.ph * (360 + az)), self.ph,
            b"%04d" % round(self.pv * (360 + el)), self.pv))

    def stop(self):
        self.link.send(_spid_frame(0x0F))


class DCU1(Driver):
    name = "Hy-Gain DCU-1 / Rotor-EZ / ERC"
    baud = 4800
    az_limits = (0, 360)
    wraps = True

    def read(self):
        m = self.link.query(b"AI1;", rb";(\d{3})|(\d{3});")
        return float(m.group(1) or m.group(2)), None

    def move(self, az, el=None):
        self.link.send(b"AP1%03d;AM1;" % round(az))

    def stop(self):
        self.link.send(b";")


class RT21(DCU1):
    name = "Green Heron RT-21"

    def read(self):
        return float(self.link.query(b"BI1;", rb"(\d{1,3}\.\d)\s*;").group(1)), None

    def move(self, az, el=None):
        self.link.send(b"AP1%05.1f\r;" % az)


class Prosistel(Driver):
    name = "Prosistel Control Box D"
    az_limits = (0, 360)
    wraps = True
    scale, stop_code = 1, 997

    def __init__(self, link, elevation=False):
        super().__init__(link, elevation)
        link.send(b"\x02AS\r")  # switch off continuous position reporting

    def read(self):
        m = self.link.query(b"\x02A?\r", rb"\x02A,\?,(\d+),[A-Z]\r")
        return int(m.group(1)) / self.scale, None

    def move(self, az, el=None):
        self.link.send(b"\x02AG%d\r" % round(az * self.scale))

    def stop(self):
        self.link.send(b"\x02AG%d\r" % self.stop_code)


class ProsistelCombi(Prosistel):
    name = "Prosistel Combi-Track (0.1 degree)"
    scale, stop_code = 10, 9777


class Rotctld(Driver):
    name = "Hamlib rotctld (network, any other controller)"
    has_elevation = True
    az_limits = (-180, 540)

    def read(self):
        m = self.link.query(b"p\n", rb"(?:^|\n)(-?\d+\.?\d*)\n(-?\d+\.?\d*)\n")
        return float(m.group(1)), float(m.group(2)) if self.elevation else None

    def _command(self, data):
        code = self.link.query(data, rb"RPRT (-?\d+)").group(1)
        if code != b"0":
            raise RotorError("rotctld error " + code.decode())

    def move(self, az, el=None):
        self._command(b"P %.1f %.1f\n" % (az, el or 0))

    def stop(self):
        self._command(b"S\n")


class Simulator(Driver):
    name = "Simulator (no hardware)"
    has_elevation = True
    speed = 12.0  # degrees per second

    def __init__(self, link=None, elevation=False):
        super().__init__(link, elevation)
        self.az, self.el = 0.0, 0.0
        self.target = (None, None)
        self._t = time.monotonic()

    def _step(self):
        now = time.monotonic()
        d, self._t = (now - self._t) * self.speed, now
        taz, tel = self.target
        if taz is not None:
            self.az += max(-d, min(d, taz - self.az))
        if tel is not None:
            self.el += max(-d, min(d, tel - self.el))

    def read(self):
        self._step()
        return self.az, self.el if self.elevation else None

    def move(self, az, el=None):
        self._step()
        self.target = (az, el)

    def stop(self):
        self._step()
        self.target = (None, None)


DRIVERS = {c.__name__: c for c in (Simulator, GS232, EasyComm2, SpidRot2, SpidRot1, DCU1,
                                   RT21, Prosistel, ProsistelCombi, Rotctld)}
PROBE_ORDER = ("GS232", "EasyComm2", "SpidRot2", "SpidRot1", "RT21", "DCU1",
               "ProsistelCombi", "Prosistel")


def make_driver(key, port, baud=0, elevation=False):
    cls = DRIVERS[key]
    if cls is Simulator:
        return cls(None, elevation)
    if not port:
        raise RotorError("No port selected")
    if cls is Rotctld and "://" not in port:
        port = "socket://" + port
    link = Link(port, baud or cls.baud, cls.reply_timeout)
    try:
        return cls(link, elevation)
    except Exception:
        link.close()
        raise


def autodetect(port, progress=lambda s: None, cancelled=lambda: False):
    """Find the protocol on a port by sending position queries only (never a move)."""
    boot_wait = 2.0  # Arduino based controllers reset when the port opens
    for key in PROBE_ORDER:
        if cancelled():
            return None
        progress(f"Probing {DRIVERS[key].name} …")
        drv = make_driver(key, port)
        try:
            time.sleep(boot_wait)
            boot_wait = 0.3
            good = 0
            # the first query may be lost: it flushes bytes left over from earlier probes
            for _ in range(3):
                try:
                    drv.read()
                    good += 1
                except RotorError:
                    pass
                if good == 2:
                    return key
        finally:
            drv.link.close()
    return None
