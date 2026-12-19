"""Writes rotorcontrol/data/icon.ico (all Windows sizes) and icon.png from the drawn icon.

Run:  python tools/make_icon.py        (needs PyQt5; the result is already included in the project)
"""
import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice      # noqa: E402
from PyQt5.QtGui import QGuiApplication                      # noqa: E402

from rotorcontrol.widgets import draw_icon                   # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(size):
    data, buf = QByteArray(), None
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    draw_icon(size).save(buf, "PNG")
    return bytes(data)


def main():
    app = QGuiApplication([])
    out = os.path.join(os.path.dirname(HERE), "rotorcontrol", "data")
    images = [(s, png_bytes(s)) for s in SIZES]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    with open(os.path.join(out, "icon.ico"), "wb") as f:
        f.write(head + entries + blobs)
    with open(os.path.join(out, "icon.png"), "wb") as f:
        f.write(png_bytes(256))
    del app


if __name__ == "__main__":
    main()
