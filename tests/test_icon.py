"""The program icon: drawn at every size, and a valid multi-size .ico file."""
import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest                                               # noqa: E402
from PyQt5.QtWidgets import QApplication                    # noqa: E402

from rotorcontrol.widgets import ICON_SIZES, app_icon, draw_icon   # noqa: E402

app = QApplication.instance() or QApplication([])
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rotorcontrol", "data")


@pytest.mark.parametrize("size", ICON_SIZES)
def test_icon_drawn(size):
    img = draw_icon(size).toImage()
    assert img.width() == size and img.pixelColor(0, 0).alpha() == 0      # transparent corner
    assert img.pixelColor(size // 2, size // 2).alpha() == 255            # hub in the middle


def test_icon_has_all_sizes():
    assert {s.width() for s in app_icon().availableSizes()} >= {16, 32, 256}


def test_ico_file():
    data = open(os.path.join(DATA, "icon.ico"), "rb").read()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1) and count >= 6
    for i in range(count):
        w, h, _, _, planes, bpp, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n" and offset + size <= len(data)
    assert os.path.getsize(os.path.join(DATA, "icon.png")) > 1000
