from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QSpinBox, QPushButton, QHBoxLayout,
    QVBoxLayout, QDialogButtonBox, QFileDialog, QWidget,
)


class SettingsDialog(QDialog):
    def __init__(self, ldconsole_path: str, boot_timeout: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ตั้งค่า")
        form = QFormLayout()

        self._path_edit = QLineEdit(ldconsole_path or "")
        browse = QPushButton("เลือก...")
        browse.clicked.connect(self._browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self._path_edit)
        path_row.addWidget(browse)
        path_widget = QWidget()
        path_widget.setLayout(path_row)
        form.addRow("ldconsole.exe:", path_widget)

        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(10, 600)
        self._timeout_spin.setValue(boot_timeout)
        self._timeout_spin.setSuffix(" วินาที")
        form.addRow("รอ boot นานสุด:", self._timeout_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "เลือก ldconsole.exe", "",
                                             "ldconsole.exe (ldconsole.exe);;All (*.*)")
        if path:
            self._path_edit.setText(path)

    def get_values(self) -> tuple[str, int]:
        return self._path_edit.text().strip(), self._timeout_spin.value()
