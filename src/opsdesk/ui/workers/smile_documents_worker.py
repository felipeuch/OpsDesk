from datetime import datetime
import traceback

from PySide6.QtCore import QThread, Signal

from modules.smile_documents.robot import (
    procesar_documentos,
)
from modules.smile_documents.config import (
    load_config,
)


class SmileDocumentsWorker(QThread):
    progress = Signal(object)
    finished_process = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        username: str,
        password: str,
        parent=None,
    ):
        super().__init__(parent)

        self.username = username
        self.password = password

        self.log_path = None

    def create_log_file(self):
        now = datetime.now()
        config = load_config()

        directory = (
            config.log_dir
            / "executions"
            / now.strftime("%Y")
            / now.strftime("%m")
        )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        filename = (
            now.strftime("%Y%m%d_%H%M%S")
            + "_smile_documents.log"
        )

        self.log_path = directory / filename

        self.write_log(
            "INFO",
            "Inicio de ejecución Documentos SMILE",
        )

        self.write_log(
            "INFO",
            f"Usuario SMILE: {self.username}",
        )

    def write_log(
        self,
        level: str,
        message: str,
    ):
        if not self.log_path:
            return

        timestamp = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        line = (
            f"{timestamp} "
            f"{level:<7} "
            f"{message}\n"
        )

        with open(
            self.log_path,
            "a",
            encoding="utf-8",
        ) as file:
            file.write(line)

    def handle_progress(self, data):
        message = data.get(
            "mensaje",
            "Procesando...",
        )

        self.write_log(
            "INFO",
            message,
        )

        self.progress.emit(data)

    def run(self):
        try:
            self.create_log_file()

            resultado = procesar_documentos(
                username=self.username,
                password=self.password,
                progress_callback=self.handle_progress,
            )

            self.write_log(
                "INFO",
                (
                    "Resultado: "
                    f"{resultado.get('procesados', 0)} procesados, "
                    f"{resultado.get('errores', 0)} errores, "
                    f"{resultado.get('omitidos', 0)} omitidos."
                ),
            )

            self.write_log(
                "INFO",
                "Ejecución terminada.",
            )

            resultado["log_path"] = str(
                self.log_path
            )

            self.finished_process.emit(
                resultado
            )

        except Exception as exc:
            self.write_log(
                "ERROR",
                str(exc),
            )

            self.write_log(
                "ERROR",
                traceback.format_exc(),
            )

            self.failed.emit(
                str(exc)
            )

        finally:
            self.password = None
