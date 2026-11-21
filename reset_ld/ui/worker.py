from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..reset import run_reset, run_root_wipe, ResetPlan


class ResetWorker(QThread):
    log = Signal(str)
    finished_result = Signal(bool, str)

    def __init__(self, ld, plan: ResetPlan):
        super().__init__()
        self._ld = ld
        self._plan = plan

    def run(self) -> None:
        try:
            runner = run_root_wipe if self._plan.mode == "root_wipe" else run_reset
            result = runner(self._ld, self._plan, self.log.emit)
            self.finished_result.emit(result.success, result.message)
        except Exception as exc:  # surface unexpected errors to the UI
            self.finished_result.emit(False, f"เกิดข้อผิดพลาด: {exc}")
