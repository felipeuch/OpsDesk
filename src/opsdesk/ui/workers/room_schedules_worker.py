from PySide6.QtCore import QThread, Signal

from modules.room_schedules.automation import run_automation


class RoomSchedulesWorker(QThread):
    progress = Signal(str)
    finished_process = Signal(dict)
    failed = Signal(dict)

    def run(self):
        self.progress.emit("Generando horarios con Microsoft Excel...")

        try:
            result = run_automation()
        except Exception as exc:
            result = {
                "success": False,
                "error": str(exc),
                "log_path": None,
                "duration": 0,
            }

        if result.get("success"):
            self.finished_process.emit(result)
        else:
            self.failed.emit(result)
