from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QFormLayout, QLineEdit, QSpinBox, QPushButton, QHBoxLayout,
    QVBoxLayout, QDialogButtonBox, QFileDialog, QWidget, QPlainTextEdit,
)


class SettingsDialog(QDialog):
    def __init__(self, ldconsole_path: str, boot_timeout: int,
                 wipe_paths: list[str] | None = None, parent=None, *,
                 mumu: bool = False, adb_path: str = ""):
        super().__init__(parent)
        self._mumu = mumu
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
        form.addRow("mumutool:" if mumu else "ldconsole.exe:", path_widget)
        self._adb_edit = QLineEdit(adb_path)
        if mumu:
            self._adb_edit.setPlaceholderText("Auto-detect bundled MuMu ADB")
            form.addRow("MuMu ADB (optional):", self._adb_edit)

        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(10, 600)
        self._timeout_spin.setValue(boot_timeout)
        self._timeout_spin.setSuffix(" วินาที")
        form.addRow("รอ boot นานสุด:", self._timeout_spin)

        self._wipe_edit = QPlainTextEdit("\n".join(wipe_paths or []))
        self._wipe_edit.setPlaceholderText(
            "หนึ่ง path ต่อบรรทัด — ใช้ {pkg} แทนชื่อ package")
        self._wipe_edit.setMinimumHeight(110)
        form.addRow("ไฟล์ที่ลบ (โหมดล้าง guest):", self._wipe_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "เลือก mumutool" if self._mumu else "เลือก ldconsole.exe", "",
            "All (*)" if self._mumu else "ldconsole.exe (ldconsole.exe);;All (*.*)")
        if path:
            self._path_edit.setText(path)

    def get_adb_path(self) -> str:
        return self._adb_edit.text().strip()

    def get_values(self) -> tuple[str, int, list[str]]:
        wipe_paths = [ln.strip() for ln in self._wipe_edit.toPlainText().splitlines()
                      if ln.strip()]
        return self._path_edit.text().strip(), self._timeout_spin.value(), wipe_paths
