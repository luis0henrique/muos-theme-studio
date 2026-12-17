"""Application entry point."""
from __future__ import annotations

import sys
import traceback


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    argv = list(sys.argv if argv is None else argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("MustardOS Theme Studio")
    app.setOrganizationName("MustardOS Theme Studio")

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
