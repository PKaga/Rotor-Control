"""Theme editor panel: change colours with live preview, save them as a theme, import qt-material XML."""
import os
import re

from PyQt5.QtCore import QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices
from PyQt5.QtWidgets import (QColorDialog, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                             QMessageBox, QPushButton, QVBoxLayout, QWidget)

from . import themes


def safe_name(text):
    return re.sub(r"[^\w \-]", "", text, flags=re.UNICODE).strip()[:40]


class ThemeEditor(QWidget):
    preview = pyqtSignal(dict)      # colours changed, not saved yet
    saved = pyqtSignal(str)         # a theme file was written (name)
    deleted = pyqtSignal(str)

    def __init__(self, current):
        super().__init__()
        self.colors = {}
        self.buttons = {}
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Pick a theme to start from, click a colour to change it (live preview),\n"
                             "then give it a name and save."))
        self.base = QComboBox()
        self.base.activated.connect(lambda: self.load(self.base.currentText(), preview=True))
        lay.addWidget(self.base)
        for title, keys in (("Interface", themes.UI_KEYS), ("Map and compass", themes.MAP_KEYS)):
            head = QLabel(f"<b>{title}</b>")
            lay.addWidget(head)
            for key, label in keys:
                row = QHBoxLayout()
                row.addWidget(QLabel(label), 1)
                b = QPushButton()
                b.setMinimumWidth(96)
                b.clicked.connect(lambda _, k=key, t=label: self.pick(k, t))
                row.addWidget(b)
                self.buttons[key] = b
                lay.addLayout(row)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Name of the new theme")
        lay.addWidget(self.name)
        row = QHBoxLayout()
        for text, fn in (("Save theme", self.save), ("Delete", self.delete), ("Import XML …", self.import_xml),
                         ("Folder", self.open_folder)):
            b = QPushButton(text)
            b.clicked.connect(lambda _, fn=fn: fn())
            row.addWidget(b)
            if text == "Delete":
                self.delete_btn = b
        lay.addLayout(row)
        hint = QLabel("Themes are .xml files in the themes folder (qt-material colour format).\n"
                      "custom.qss next to it adds your own style rules to every theme.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch()
        self.refresh_list()
        self.load(current)

    def refresh_list(self):
        current = self.base.currentText()
        self.base.clear()
        self.base.addItems(list(themes.THEMES))
        i = self.base.findText(current)
        if i >= 0:
            self.base.setCurrentIndex(i)

    def load(self, name, preview=False):
        """Show the colours of a theme in the editor."""
        t = themes.THEMES.get(name) or themes.THEMES[themes.DEFAULT]
        self.colors = {k: t[k] for k in themes.KEYS}
        i = self.base.findText(name)
        if i >= 0:
            self.base.setCurrentIndex(i)
        self.delete_btn.setEnabled(bool(t.get("custom")))
        self.name.setText(name if t.get("custom") else "")
        self._swatches()
        if preview:
            self.preview.emit(dict(self.colors))

    def _swatches(self):
        for k, b in self.buttons.items():
            c = self.colors[k]
            fg = "#000000" if QColor(c).lightness() > 128 else "#ffffff"
            b.setText(c)
            b.setStyleSheet(f"QPushButton {{ background: {c}; color: {fg}; border: 1px solid #888; }}")

    def pick(self, key, label):
        c = QColorDialog.getColor(QColor(self.colors[key]), self, label)
        if c.isValid():
            self.colors[key] = c.name()
            self._swatches()
            self.preview.emit(dict(self.colors))

    def _write(self, name):
        path = os.path.join(themes.USER_DIR, name + ".xml")
        themes.write_xml(path, self.colors)
        themes.scan_user_themes()
        self.refresh_list()
        self.load(name)
        self.saved.emit(name)

    def save(self):
        name = safe_name(self.name.text())
        if not name:
            QMessageBox.information(self, "Save theme", "Enter a name for the theme first.")
            return
        if name in themes.THEMES and not themes.THEMES[name].get("custom"):
            QMessageBox.information(self, "Save theme", f"'{name}' is a built-in theme. Choose another name.")
            return
        try:
            self._write(name)
        except OSError as exc:
            QMessageBox.warning(self, "Save theme", str(exc))

    def delete(self):
        name = self.base.currentText()
        if not themes.THEMES.get(name, {}).get("custom"):
            return
        if QMessageBox.question(self, "Delete theme", f"Delete the theme '{name}'?") != QMessageBox.Yes:
            return
        try:
            os.remove(os.path.join(themes.USER_DIR, name + ".xml"))
        except OSError as exc:
            QMessageBox.warning(self, "Delete theme", str(exc))
            return
        themes.scan_user_themes()
        self.refresh_list()
        self.deleted.emit(name)
        self.load(themes.DEFAULT)

    def import_xml(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import theme", "", "Theme colours (*.xml)")
        if not path:
            return
        try:
            colors = themes.read_xml(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Import theme", str(exc))
            return
        name = safe_name(os.path.splitext(os.path.basename(path))[0]) or "Imported"
        while name in themes.THEMES and not themes.THEMES[name].get("custom"):
            name += " (imported)"
        self.colors = colors
        try:
            self._write(name)
        except OSError as exc:
            QMessageBox.warning(self, "Import theme", str(exc))

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(themes.USER_DIR))
