from datetime import datetime
import traceback

from PySide6.QtCore import QThread, Signal

from modules.smile_treatments.config import load_config
from modules.smile_treatments.robot import procesar_creaciones


class SmileTreatmentsCreateWorker(QThread):
    progress = Signal(object)
    finished_process = Signal(object)
    failed = Signal(object)

    def __init__(self, username, password, excel_path, application, duplicates, parent=None):
        super().__init__(parent)
        self.username = username
        self.password = password
        self.excel_path = excel_path
        self.application = application
        self.duplicates = bool(duplicates)

    def redact(self, value):
        text = str(value)
        if self.password:
            text = text.replace(self.password, "[REDACTED]")
        return text

    def create_technical_log(self, error):
        config = load_config()
        directory = config.log_dir / "executions"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (
            datetime.now().strftime("%Y%m%d_%H%M%S")
            + "_smile_treatments_create.log"
        )
        path.write_text(
            self.redact(f"{error}\n\n{traceback.format_exc()}"),
            encoding="utf-8",
        )
        return path

    def run(self):
        try:
            result = procesar_creaciones(
                username=self.username,
                password=self.password,
                aplicacion=self.application,
                crear_duplicados=self.duplicates,
                excel_path=self.excel_path,
                progress_callback=self.progress.emit,
            )
            self.finished_process.emit(result)
        except Exception as exc:
            safe_error = self.redact(exc)
            log_path = None
            try:
                log_path = self.create_technical_log(safe_error)
            except OSError as log_error:
                print(f"No se pudo crear log técnico de creación de tratamientos: {log_error}")
            self.failed.emit(
                {
                    "error": safe_error,
                    "log_path": str(log_path) if log_path else None,
                }
            )
        finally:
            self.password = None
            self.username = None
