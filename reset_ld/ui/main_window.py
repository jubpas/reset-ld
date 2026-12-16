from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
    QCheckBox, QGroupBox, QGridLayout, QLineEdit, QLabel, QPlainTextEdit,
    QMessageBox, QListWidget, QListWidgetItem, QStyledItemDelegate,
)

from .. import config
from ..config import Config, ALL_FIELDS
from ..ldconsole import LDConsole
from ..mumu import MuMuConsole, SUPPORTED_FIELDS, UNSUPPORTED_REASON, find_mumutool
from ..reset import FILE_MODES, ResetPlan, SETTING_FILE, TSOC_FILES
from .worker import ResetWorker
from .settings_dialog import SettingsDialog

_FIELD_LABELS = {
    "imei": "IMEI", "imsi": "IMSI", "simserial": "SIM serial",
    "androidid": "Android ID", "mac": "MAC", "device": "model/manufacturer",
    "pnumber": "เบอร์โทร",
}


class InstanceCheckDelegate(QStyledItemDelegate):
    """Make the full instance row a target for a single click."""

    def editorEvent(self, event, model, option, index):
        if (event.type() == QEvent.MouseButtonRelease
                and event.button() == Qt.LeftButton
                and option.rect.contains(event.position().toPoint())
                and index.flags() & Qt.ItemIsEnabled
                and index.flags() & Qt.ItemIsUserCheckable):
            checked = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
            return model.setData(index, Qt.Unchecked if checked else Qt.Checked, Qt.CheckStateRole)
        return super().editorEvent(event, model, option, index)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._mumu = sys.platform == "darwin"
        self.setWindowTitle("Reset MuMuPlayer Guest" if self._mumu else "Reset LDPlayer Guest")
        self.cfg: Config = config.load()
        if self._mumu and not self.cfg.mumutool_path:
            self.cfg.mumutool_path = find_mumutool()
        elif not self._mumu and not self.cfg.ldconsole_path:
            self.cfg.ldconsole_path = config.find_ldconsole()
        self._worker: ResetWorker | None = None

        central = QWidget()
        root = QVBoxLayout(central)

        # instances: checkable list -> reset all checked ones in one click
        inst_box = QGroupBox("Instance (ติ๊กได้หลายตัว)")
        inst_col = QVBoxLayout(inst_box)
        self.instance_list = QListWidget()
        self.instance_list.setItemDelegate(InstanceCheckDelegate(self.instance_list))
        self.instance_list.setMaximumHeight(140)
        self.instance_list.itemChanged.connect(self._update_reset_label)
        inst_col.addWidget(self.instance_list)
        inst_btns = QHBoxLayout()
        select_all = QPushButton("เลือกทั้งหมด")
        select_all.clicked.connect(lambda: self._set_all_checked(True))
        inst_btns.addWidget(select_all)
        select_none = QPushButton("ไม่เลือก")
        select_none.clicked.connect(lambda: self._set_all_checked(False))
        inst_btns.addWidget(select_none)
        inst_btns.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_instances)
        inst_btns.addWidget(refresh)
        settings_btn = QPushButton("ตั้งค่า")
        settings_btn.clicked.connect(self.open_settings)
        inst_btns.addWidget(settings_btn)
        inst_col.addLayout(inst_btns)
        root.addWidget(inst_box)

        # mode
        mode_box = QGroupBox("โหมด")
        mode_row = QHBoxLayout(mode_box)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("เปลี่ยน identity (ไม่ root)", "identity")
        self.mode_combo.addItem("ล้าง guest — ลบ cache (root)", "root_wipe")
        self.mode_combo.addItem("ลบเฉพาะ Setting.txt (TSOC)", "setting_file")
        self.mode_combo.addItem("ลบ 4 ไฟล์ (TSOC)", "four_files")
        self.mode_combo.setCurrentIndex(1 if self.cfg.root_wipe else 0)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self.mode_combo, 1)
        root.addWidget(mode_box)

        # identity fields
        id_box = QGroupBox("Random identity")
        grid = QGridLayout(id_box)
        self.field_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(ALL_FIELDS):
            cb = QCheckBox(_FIELD_LABELS[key])
            cb.setChecked(key in self.cfg.fields)
            if self._mumu and key not in SUPPORTED_FIELDS:
                cb.setChecked(False)
                cb.setEnabled(False)
                cb.setToolTip(UNSUPPORTED_REASON)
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

        # one emulator at a time: close each instance before the next boots
        self.close_check = QCheckBox("ปิด instance หลังทำเสร็จ (ประหยัด RAM — เปิดทีละตัว)")
        self.close_check.setToolTip(
            "ทำเสร็จตัวไหนปิดตัวนั้นก่อนเริ่มตัวถัดไป\n"
            "ไม่ติ๊ก = เปิด instance ค้างไว้ทุกตัวหลัง reset")
        self.close_check.setChecked(self.cfg.close_when_done)
        root.addWidget(self.close_check)

        # reset button + status
        action_row = QHBoxLayout()
        self.reset_btn = QPushButton("RESET GUEST")
        self.reset_btn.clicked.connect(self.start_reset)
        action_row.addWidget(self.reset_btn, 1)
        self.stop_btn = QPushButton("หยุด")
        self.stop_btn.setToolTip("หยุดหลังจาก instance ที่กำลังทำอยู่เสร็จ")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_reset)
        action_row.addWidget(self.stop_btn)
        self.status_label = QLabel("พร้อม")
        action_row.addWidget(self.status_label)
        root.addLayout(action_row)

        # log
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        root.addWidget(self.log_view, 1)

        self.setCentralWidget(central)
        self.resize(600, 640)
        self._id_box = id_box
        self._app_box = app_box
        self._on_mode_changed()
        self.refresh_instances()

    def _on_mode_changed(self, *_) -> None:
        """Root-wipe uses only the package; identity/pm-clear are identity-mode."""
        root_wipe = self.mode_combo.currentData() == "root_wipe"
        file_only = self.mode_combo.currentData() in FILE_MODES
        self._id_box.setEnabled(not (root_wipe or file_only))
        self._app_box.setEnabled(not file_only)
        self.close_check.setEnabled(not file_only)
        self.pm_clear_check.setEnabled(not (root_wipe or file_only))
        self._update_reset_label()
        if root_wipe and not self.package_edit.text().strip():
            self.package_edit.setText("com.playpark.tsoc")

    def append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def _ldconsole(self) -> LDConsole | MuMuConsole | None:
        if self._mumu:
            if not self.cfg.mumutool_path:
                self.append_log("MuMuPlayer not found. Set the mumutool path in Settings.")
                return None
            return MuMuConsole(self.cfg.mumutool_path, self.cfg.mumu_adb_path)
        if not self.cfg.ldconsole_path:
            QMessageBox.warning(self, "ไม่พบ ldconsole.exe",
                                "ยังไม่ได้ตั้ง path ของ ldconsole.exe กรุณาตั้งใน 'ตั้งค่า'")
            return None
        return LDConsole(self.cfg.ldconsole_path)

    def _checked_indices(self) -> list[int]:
        return [self.instance_list.item(i).data(Qt.UserRole)
                for i in range(self.instance_list.count())
                if self.instance_list.item(i).checkState() == Qt.Checked]

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.Checked if checked else Qt.Unchecked
        for i in range(self.instance_list.count()):
            self.instance_list.item(i).setCheckState(state)

    def _update_reset_label(self, *_) -> None:
        n = len(self._checked_indices())
        action = "ลบ Setting.txt" if self.mode_combo.currentData() == "setting_file" else "RESET GUEST"
        if self.mode_combo.currentData() == "four_files":
            action = "ลบ 4 ไฟล์"
        self.reset_btn.setText(f"{action} ({n} instance)" if n else action)

    def refresh_instances(self) -> None:
        # keep the user's ticks across refreshes; first load restores saved ones
        keep = set(self._checked_indices()) if self.instance_list.count() \
            else set(self.cfg.selected_instances)
        self.instance_list.clear()
        self._update_reset_label()
        ld = self._ldconsole()
        if ld is None:
            return
        try:
            instances = ld.list_instances()
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"ดึงรายชื่อ instance ไม่ได้: {exc}")
            return
        self.instance_list.blockSignals(True)
        for inst in instances:
            running = " (เปิดอยู่)" if inst.running else ""
            item = QListWidgetItem(f"{inst.index} - {inst.name}{running}")
            item.setData(Qt.UserRole, inst.index)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if inst.index in keep else Qt.Unchecked)
            self.instance_list.addItem(item)
        self.instance_list.blockSignals(False)
        self._update_reset_label()

    def open_settings(self) -> None:
        tool_path = self.cfg.mumutool_path if self._mumu else self.cfg.ldconsole_path
        dlg = SettingsDialog(tool_path or "", self.cfg.boot_timeout,
                             self.cfg.wipe_paths, self, mumu=self._mumu,
                             adb_path=self.cfg.mumu_adb_path or "")
        if dlg.exec():
            path, timeout, wipe_paths = dlg.get_values()
            if self._mumu:
                self.cfg.mumutool_path = path or None
                self.cfg.mumu_adb_path = dlg.get_adb_path() or None
            else:
                self.cfg.ldconsole_path = path or None
            self.cfg.boot_timeout = timeout
            self.cfg.wipe_paths = wipe_paths or list(config.DEFAULT_WIPE_PATHS)
            self._save_cfg()
            self.refresh_instances()

    def _collect_fields(self) -> list[str]:
        return [k for k, cb in self.field_checks.items() if cb.isChecked()]

    def _save_cfg(self) -> None:
        self.cfg.fields = self._collect_fields()
        self.cfg.pm_clear = self.pm_clear_check.isChecked()
        self.cfg.package = self.package_edit.text().strip()
        self.cfg.root_wipe = self.mode_combo.currentData() == "root_wipe"
        self.cfg.selected_instances = self._checked_indices()
        self.cfg.close_when_done = self.close_check.isChecked()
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
        indices = self._checked_indices()
        if not indices:
            QMessageBox.warning(self, "ไม่มี instance", "ติ๊กเลือก instance อย่างน้อย 1 ตัว")
            return
        ld = self._ldconsole()
        if ld is None:
            return
        self._save_cfg()

        mode = self.mode_combo.currentData()
        pm_clear = self.pm_clear_check.isChecked()
        package = self.package_edit.text().strip()

        if mode == "four_files":
            warn = ("ยืนยันหยุดเกม TSOC และลบไฟล์ต่อไปนี้?\n" + "\n".join(TSOC_FILES)
                    + "\n\nถ้า adb ไม่มีสิทธิ์ root (เช่น MuMu) โปรแกรมจะปิด instance → เปิด root ชั่วคราว"
                    " → ลบไฟล์ → ปิด root → เปิด instance ให้เอง")
        elif mode == "setting_file":
            warn = f"ยืนยันลบเฉพาะไฟล์นี้?\n{SETTING_FILE}"
        elif mode == "root_wipe":
            if not package:
                QMessageBox.warning(self, "ไม่มี package",
                                    "โหมดล้าง guest ต้องใส่ package ของเกม")
                return
            warn = ("ยืนยันล้าง guest (root)?\n\n"
                    f"จะเปิด root ชั่วคราว → ลบ cache guest ของ {package} → "
                    "ปิด root → รีสตาร์ท instance\n\n"
                    "เสร็จแล้วเปิดเกม + login ใหม่ เพื่อรับ guest ใหม่")
        else:
            if pm_clear and not package:
                QMessageBox.warning(self, "ไม่มี package",
                                    "เปิด pm clear แต่ยังไม่ได้ใส่ package")
                return
            warn = "ยืนยันการ reset?"
            if pm_clear:
                warn += f"\n\n⚠ จะล้างข้อมูลแอป {package} อย่างถาวร"

        names = ", ".join(f"#{i}" for i in indices)
        warn = (f"Instance ที่จะทำ ({len(indices)} ตัว): {names}\n"
                "ทำทีละตัวตามลำดับ\n\n" + warn)
        if QMessageBox.question(
                self, "ยืนยัน", warn,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        plans = [
            ResetPlan(
                index=index,
                fields=self._collect_fields(),
                pm_clear=pm_clear,
                package=package,
                boot_timeout=self.cfg.boot_timeout,
                mode=mode,
                wipe_paths=list(self.cfg.wipe_paths),
                close_when_done=self.close_check.isChecked(),
            )
            for index in indices
        ]
        self.log_view.clear()
        self._set_running(True)
        self.status_label.setText(f"กำลังทำงาน 0/{len(plans)}")
        self._worker = ResetWorker(ld, plans)
        self._worker.log.connect(self.append_log)
        self._worker.progress.connect(self.on_progress)
        self._worker.finished_result.connect(self.on_finished)
        self._worker.start()

    def _set_running(self, running: bool) -> None:
        self.reset_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)
        self.instance_list.setEnabled(not running)
        self.close_check.setEnabled(not running and self.mode_combo.currentData() not in FILE_MODES)

    def stop_reset(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self.stop_btn.setEnabled(False)
            self.append_log("⏹ จะหยุดหลังจาก instance ที่กำลังทำอยู่เสร็จ ...")

    def on_progress(self, done: int, total: int) -> None:
        self.status_label.setText(f"กำลังทำงาน {done}/{total}")

    def on_finished(self, success: bool, message: str) -> None:
        self.append_log(message)
        self.status_label.setText("เสร็จ" if success else "มีบางตัวผิดพลาด")
        self._set_running(False)
