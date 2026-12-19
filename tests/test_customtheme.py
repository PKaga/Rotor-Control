"""Custom themes: qt-material XML import, editor, save/delete, custom.qss."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest                                               # noqa: E402
from PyQt5.QtWidgets import QApplication                    # noqa: E402

from rotorcontrol import themes                             # noqa: E402
from rotorcontrol.mainwindow import MainWindow              # noqa: E402

app = QApplication.instance() or QApplication([])

QT_MATERIAL_XML = """<resources>
<color name="primaryColor">#00e5ff</color><color name="primaryLightColor">#6effff</color>
<color name="secondaryColor">#31363b</color><color name="secondaryLightColor">#4f5b62</color>
<color name="secondaryDarkColor">#232629</color><color name="primaryTextColor">#000000</color>
<color name="secondaryTextColor">#ffffff</color></resources>"""


@pytest.fixture
def window(tmp_path):
    w = MainWindow(str(tmp_path))
    w.show()
    yield w
    w.close()
    themes.scan_user_themes()


def test_read_qt_material_xml(tmp_path):
    f = tmp_path / "dark_teal.xml"
    f.write_text(QT_MATERIAL_XML)
    c = themes.read_xml(str(f))
    assert c["accent"] == "#00e5ff" and c["bg"] == "#31363b" and c["base"] == "#232629"
    assert c["text"] == "#ffffff" and set(themes.KEYS) <= set(c)       # every other colour derived


def test_roundtrip_and_own_names_win(tmp_path):
    f = tmp_path / "t.xml"
    colors = {k: themes.THEMES["Night Red"][k] for k in themes.KEYS}
    themes.write_xml(str(f), colors)
    assert themes.read_xml(str(f)) == colors


@pytest.mark.parametrize("bad", ["red; } QWidget { x", "#12345", "javascript", "#gggggg"])
def test_bad_colours_are_rejected(tmp_path, bad):
    f = tmp_path / "bad.xml"
    f.write_text(f'<resources><color name="primaryColor">{bad}</color></resources>')
    with pytest.raises(ValueError):
        themes.read_xml(str(f))


def test_not_xml_is_rejected(tmp_path):
    f = tmp_path / "x.xml"
    f.write_text("hello")
    with pytest.raises(ValueError):
        themes.read_xml(str(f))


def test_editor_save_use_delete(window, tmp_path, monkeypatch):
    ed = window.theme_editor
    ed.colors["accent"] = "#12ab34"
    ed.name.setText("My *Theme*")                       # unsafe characters are dropped
    ed.save()
    assert os.path.exists(tmp_path / "themes" / "My Theme.xml")
    assert window.cfg["theme"] == "My Theme"
    assert "#12ab34" in app.styleSheet() and "$" not in app.styleSheet()
    assert any(a.text() == "My Theme" for a in window.theme_menu.actions())
    ed.delete_btn.setEnabled(True)
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    ed.delete()
    assert not os.path.exists(tmp_path / "themes" / "My Theme.xml")
    assert window.cfg["theme"] == themes.DEFAULT


def test_builtin_name_is_refused(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    window.theme_editor.name.setText("Midnight")
    window.theme_editor.save()
    assert not themes.THEMES["Midnight"].get("custom")


def test_preview_does_not_change_saved_choice(window):
    window.preview_theme({k: "#336699" for k in themes.KEYS})
    assert themes.COLORS["name"] == "Preview" and window.cfg["theme"] == themes.DEFAULT


def test_saved_theme_is_loaded_at_start(tmp_path):
    (tmp_path / "themes").mkdir()
    (tmp_path / "themes" / "teal.xml").write_text(QT_MATERIAL_XML)
    (tmp_path / "settings.json").write_text('{"theme": "teal"}')
    w = MainWindow(str(tmp_path))
    assert themes.COLORS["name"] == "teal" and "#00e5ff" in app.styleSheet()
    w.close()
    themes.scan_user_themes()


def test_custom_qss_is_appended(tmp_path):
    w = MainWindow(str(tmp_path))
    (tmp_path / "custom.qss").write_text("QLabel { font-size: 33px; }")
    w.set_theme("Midnight")
    assert "font-size: 33px" in app.styleSheet()
    w.close()
