from __future__ import annotations

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
    QCheckBox, QGroupBox, QGridLayout, QLineEdit, QLabel, QPlainTextEdit,
    QMessageBox,
)

from .. import config
from ..config import Config, ALL_FIELDS
from ..ldconsole import LDConsole
from ..reset import ResetPlan
from .worker import ResetWorker
from .settings_dialog import SettingsDialog

_FIELD_LABELS = {
    "imei": "IMEI", "imsi": "IMSI", "simserial": "SIM serial",
    "androidid": "Android ID", "mac": "MAC", "device": "model/manufacturer",
    "pnumber": "เบอร์โทร",
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Reset LDPlayer Guest")
        self.cfg: Config = config.load()
        if not self.cfg.ldconsole_path:
            self.cfg.ldconsole_path = config.find_ldconsole()
        self._worker: ResetWorker | None = None

        central = QWidget()
        root = QVBoxLayout(central)

        # instance row
        top = QHBoxLayout()
        top.addWidget(QLabel("Instance:"))
        self.instance_combo = QComboBox()
        top.addWidget(self.instance_combo, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_instances)
        top.addWidget(refresh)
        settings_btn = QPushButton("ตั้งค่า")
        settings_btn.clicked.connect(self.open_settings)
        top.addWidget(settings_btn)
        root.addLayout(top)

        # identity fields
        id_box = QGroupBox("Random identity")
        grid = QGridLayout(id_box)
        self.field_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(ALL_FIELDS):
            cb = QCheckBox(_FIELD_LABELS[key])
            cb.setChecked(key in self.cfg.fields)
            self.field_checks[key] = cb
            grid.addWidget(cb, i // 4, i % 4)
        root.addWidget(id_box)

        # app data
        app_box = QGroupBox("App data")
        app_row = QHBoxLayout(app_box)
        self.pm_clear_check = QCheckBox("pm clear app data")
        self.pm_clear_check.setChecked(self.cfg.pm_clear)
        app_row.addWidget(self.pm_clear_check)
        app_row.addWidget(QLabel("Package:"))
        self.package_edit = QLineEdit(self.cfg.package)
        self.package_edit.setPlaceholderText("com.playpark.tsoc")
        app_row.addWidget(self.package_edit, 1)
        root.addWidget(app_box)

        # reset button + status
        action_row = QHBoxLayout()
        self.reset_btn = QPushButton("RESET GUEST")
        self.reset_btn.clicked.connect(self.start_reset)
        action_row.addWidget(self.reset_btn, 1)
        self.status_label = QLabel("พร้อม")
        action_row.addWidget(self.status_label)
        root.addLayout(action_row)

        # log
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        root.addWidget(self.log_view, 1)

        self.setCentralWidget(central)
        self.resize(560, 480)
        self.refresh_instances()

    def append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def _ldconsole(self) -> LDConsole | None:
        if not self.cfg.ldconsole_path:
            QMessageBox.warning(self, "ไม่พบ ldconsole.exe",
                                "ยังไม่ได้ตั้ง path ของ ldconsole.exe กรุณาตั้งใน 'ตั้งค่า'")
            return None
        return LDConsole(self.cfg.ldconsole_path)

    def refresh_instances(self) -> None:
        self.instance_combo.clear()
        ld = self._ldconsole()
        if ld is None:
            return
        try:
            instances = ld.list_instances()
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"ดึงรายชื่อ instance ไม่ได้: {exc}")
            return
        for inst in instances:
            running = " (เปิดอยู่)" if inst.running else ""
            self.instance_combo.addItem(f"{inst.index} - {inst.name}{running}", inst.index)

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg.ldconsole_path or "", self.cfg.boot_timeout, self)
        if dlg.exec():
            path, timeout = dlg.get_values()
            self.cfg.ldconsole_path = path or None
            self.cfg.boot_timeout = timeout
            self._save_cfg()
            self.refresh_instances()

    def _collect_fields(self) -> list[str]:
        return [k for k, cb in self.field_checks.items() if cb.isChecked()]

    def _save_cfg(self) -> None:
        self.cfg.fields = self._collect_fields()
        self.cfg.pm_clear = self.pm_clear_check.isChecked()
        self.cfg.package = self.package_edit.text().strip()
        config.save(self.cfg)

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.warning(self, "กำลังทำงาน",
                                "กำลัง reset อยู่ กรุณารอให้เสร็จก่อนปิด")
            event.ignore()
            return
        event.accept()

    def start_reset(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if self.instance_combo.currentData() is None:
            QMessageBox.warning(self, "ไม่มี instance", "เลือก instance ก่อน")
            return
        ld = self._ldconsole()
        if ld is None:
            return
        self._save_cfg()

        pm_clear = self.pm_clear_check.isChecked()
        package = self.package_edit.text().strip()
        if pm_clear and not package:
            QMessageBox.warning(self, "ไม่มี package", "เปิด pm clear แต่ยังไม่ได้ใส่ package")
            return

        warn = "ยืนยันการ reset?"
        if pm_clear:
            warn += f"\n\n⚠ จะล้างข้อมูลแอป {package} อย่างถาวร"
        if QMessageBox.question(
                self, "ยืนยัน", warn,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        plan = ResetPlan(
            index=int(self.instance_combo.currentData()),
            fields=self._collect_fields(),
            pm_clear=pm_clear,
            package=package,
            boot_timeout=self.cfg.boot_timeout,
        )
        self.log_view.clear()
        self.reset_btn.setEnabled(False)
        self.status_label.setText("กำลังทำงาน...")
        self._worker = ResetWorker(ld, plan)
        self._worker.log.connect(self.append_log)
        self._worker.finished_result.connect(self.on_finished)
        self._worker.start()

    def on_finished(self, success: bool, message: str) -> None:
        self.append_log(message)
        self.status_label.setText("เสร็จ" if success else "ผิดพลาด")
        self.reset_btn.setEnabled(True)
