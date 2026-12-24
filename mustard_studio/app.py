"""Application entry point."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path


APP_ICON = Path(__file__).resolve().parents[1] / "resources" / "app-icon.ico"


def _own_taskbar_button() -> None:
    """Windows groups a script's windows under python.exe and shows Python's icon, unless the program names itself."""
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MustardOS.ThemeStudio")
        except (AttributeError, OSError):
            pass                                 # only the taskbar icon depends on it


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    argv = list(sys.argv if argv is None else argv)
    _own_taskbar_button()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("MustardOS Theme Studio")
    app.setOrganizationName("MustardOS Theme Studio")
    app.setWindowIcon(QIcon(str(APP_ICON)))

    def excepthook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        sys.stderr.write(text)
        QMessageBox.critical(None, "Unexpected error",
                             "An unexpected error occurred. Your unsaved work is kept in the recovery snapshot.\n\n"
                             + text[-1800:])
    sys.excepthook = excepthook

    from .ui.main_window import MainWindow
    win = MainWindow()
    win.show()
    if len(argv) > 1:
        win.open_path(argv[1])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
