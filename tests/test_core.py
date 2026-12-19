"""Protocol tests against emulated controllers on a pseudo terminal, plus maths and log."""
import os
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rotorcontrol import drivers, geo                      # noqa: E402
from rotorcontrol.controller import pick_azimuth           # noqa: E402
from rotorcontrol.dxcc import Dxcc                         # noqa: E402
from rotorcontrol.logbook import Logbook                   # noqa: E402


class Fake:
    """Minimal controller emulator: moves instantly and records what it received."""

    def __init__(self, kind):
        import pty
        import tty
        self.kind, self.az, self.rx = kind, 123.0, b""
        self.master, slave = pty.openpty()
        tty.setraw(slave)
        self.port = os.ttyname(slave)
        self.slave = slave
        threading.Thread(target=self.run, daemon=True).start()

    def reply(self, data):
        os.write(self.master, data)

    def run(self):
        buf = b""
        while True:
            try:
                chunk = os.read(self.master, 100)
            except OSError:
                return
            self.rx += chunk
            buf = self.handle(buf + chunk)

    def handle(self, buf):
        k = self.kind
        if k == "spid":
            while True:
                buf = buf[buf.find(b"W"):] if b"W" in buf else b""  # resync on frame start
                if len(buf) < 13:
                    break
                f, buf = buf[:13], buf[13:]
                if f[11] == 0x2F:
                    self.az = int(f[1:5]) / 2 - 360  # 2 pulses per degree
                elif f[11] in (0x1F, 0x0F):
                    d = "%04d" % round((self.az + 360) * 10)
                    self.reply(b"W" + bytes(map(int, d)) + b"\x02\x03\x06\x00\x00\x02\x20")
            return buf
        term = {"gs232": b"\r", "easycomm": b"\n", "dcu": b";", "prosistel": b"\r"}[k]
        while term in buf:
            line, buf = buf.split(term, 1)
            if k == "gs232":
                if line == b"C":
                    self.reply(b"AZ=%03d\r\n" % self.az)
                elif line[:1] == b"M":
                    self.az = int(line[1:])
            elif k == "easycomm":
                if line == b"AZ":
                    self.reply(b"AZ%.1f\n" % self.az)
                elif line.startswith(b"AZ"):
                    self.az = float(line[2:].split()[0])
            elif k == "dcu":
                line = line.strip()
                if line == b"AI1":
                    self.reply(b";%03d" % self.az)
                elif line.startswith(b"AP1"):
                    self.az = float(line[3:])
            elif k == "prosistel":
                if line == b"\x02A?":
                    self.reply(b"\x02A,?,%d,R\r" % self.az)
                else:
                    m = re.match(rb"\x02AG(\d+)", line)
                    if m and m.group(1) != b"997":
                        self.az = int(m.group(1))
        return buf


@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo terminal")
@pytest.mark.parametrize("key,kind,stop", [
    ("GS232", "gs232", b"S\r"), ("EasyComm2", "easycomm", b"SA SE\n"),
    ("SpidRot2", "spid", b"\x0f\x20"), ("DCU1", "dcu", b";"),
    ("Prosistel", "prosistel", b"\x02AG997\r")])
def test_protocol(key, kind, stop):
    fake = Fake(kind)
    d = drivers.make_driver(key, fake.port)
    try:
        assert d.read()[0] == 123
        d.move(275)
        time.sleep(0.1)
        assert d.read()[0] == 275
        d.stop()
        time.sleep(0.1)
        assert fake.rx.endswith(stop)
    finally:
        d.link.close()


@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo terminal")
def test_silent_controller_times_out():
    fake = Fake("gs232")
    d = drivers.make_driver("EasyComm2", fake.port)
    t = time.monotonic()
    with pytest.raises(drivers.RotorError):
        d.read()
    assert time.monotonic() - t < 1
    d.link.close()


@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo terminal")
@pytest.mark.parametrize("kind,key", [("gs232", "GS232"), ("easycomm", "EasyComm2"), ("spid", "SpidRot2")])
def test_autodetect(kind, key):
    assert drivers.autodetect(Fake(kind).port) == key


def test_pick_azimuth():
    assert pick_azimuth(10, 350, 0, 450) == 370     # overlap is shorter
    assert pick_azimuth(10, 20, 0, 450) == 10
    assert pick_azimuth(10, 350, 0, 360) == 10      # no overlap available
    assert pick_azimuth(270, 0, -180, 180) == -90
    assert pick_azimuth(100, 90, 0, 360, offset=10) == 90
    assert pick_azimuth(200, 0, 0, 90) is None


def test_geo():
    for loc in ("JN97ml", "FN31pr", "AA00aa", "RR99xx"):
        assert geo.latlon_to_locator(*geo.locator_to_latlon(loc)) == loc
    brg, km = geo.bearing_distance(47.5, 19.04, 35.68, 139.69)   # Budapest - Tokyo
    assert 40 < brg < 50 and 8800 < km < 9300
    with pytest.raises(ValueError):
        geo.locator_to_latlon("ZZ99")


def test_dxcc():
    d = Dxcc()
    assert d.lookup("HA5ABC").name == "Hungary"
    assert d.lookup("JA1XYZ/P").name == "Japan"
    assert d.lookup("HA/DL1ABC").name == "Hungary"
    assert d.lookup("W1AW").lon < 0 < d.lookup("JA1AA").lon


def test_logbook(tmp_path):
    log = Logbook(str(tmp_path / "l.sqlite"))
    log.add(call="JA1XYZ", freq="14,074", mode="FT8", rst_sent="-12", rst_rcvd="-08", grid="PM95")
    log.export_adif(tmp_path / "a.adi")
    log.export_csv(tmp_path / "a.csv")
    adi = (tmp_path / "a.adi").read_text()
    assert "<CALL:6>JA1XYZ" in adi and "<BAND:3>20m" in adi and "<FREQ:6>14.074" in adi
    log.delete(log.rows()[0][0])
    assert not log.rows()
