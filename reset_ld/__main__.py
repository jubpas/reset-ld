from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

# Absolute import: PyInstaller runs this file as a top-level script (no parent
# package), so a relative import would crash the frozen exe on startup.
from reset_ld.ui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
