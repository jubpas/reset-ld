from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..reset import run_many, summarize, ResetPlan


class ResetWorker(QThread):
    """Resets the given instances one after another off the UI thread."""

    log = Signal(str)
    progress = Signal(int, int)  # done, total
    finished_result = Signal(bool, str)

    def __init__(self, ld, plans: list[ResetPlan]):
        super().__init__()
        self._ld = ld
        self._plans = plans
        self._stop = False

    def request_stop(self) -> None:
        """Stop after the instance currently being reset (never mid-reset)."""
        self._stop = True

    def run(self) -> None:
        total = len(self._plans)
        try:
            results = run_many(self._ld, self._plans, self.log.emit,
                               should_stop=lambda: self._stop,
                               on_progress=self.progress.emit)
            summary = summarize(results, total)
            self.finished_result.emit(summary.success, summary.message)
        except Exception as exc:  # surface unexpected errors to the UI
            self.finished_result.emit(False, f"เกิดข้อผิดพลาด: {exc}")
