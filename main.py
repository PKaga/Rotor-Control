import sys
import traceback

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from rotorcontrol.mainwindow import MainWindow
from rotorcontrol.widgets import app_icon


def main():
    if sys.platform == "win32":  # own taskbar group and icon instead of python.exe's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RotorControl.App")
        except Exception:
            pass
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("RotorControl")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    def crash(kind, value, tb):  # PyQt5 would otherwise abort the whole program
        text = "".join(traceback.format_exception(kind, value, tb))
        print(text, file=sys.stderr)
        QMessageBox.critical(None, "RotorControl error", text[-1500:])

    sys.excepthook = crash
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
