import os
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QMessageBox,
)


class ExecutionDetailDialog(QDialog):
    def __init__(
        self,
        execution,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("themed", True)

        self.execution = execution

        self.setWindowTitle(
            "Detalle de ejecución"
        )

        self.setMinimumWidth(520)

        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            25,
            25,
            25,
            25,
        )

        layout.setSpacing(12)

        # =========================
        # TÍTULO
        # =========================

        title = QLabel(
            self.execution["module_name"]
        )

        title.setStyleSheet(
            """
            font-size: 22px;
            font-weight: bold;
            """
        )

        layout.addWidget(title)

        # =========================
        # ESTADO
        # =========================

        status = self.execution["status"]

        if status == "completed":
            status_text = "✓ Completado"

        elif status == "completed_with_errors":
            status_text = (
                "⚠ Completado con errores"
            )

        else:
            status_text = "✕ Fallido"

        status_label = QLabel(
            status_text
        )

        status_label.setStyleSheet(
            "font-weight: bold;"
        )

        layout.addWidget(status_label)

        layout.addSpacing(10)

        # =========================
        # INFORMACIÓN
        # =========================

        info_card = QFrame()

        info_card.setStyleSheet(
            """
            QFrame {
                border: 1px solid #dddddd;
                border-radius: 8px;
                background-color: white;
            }

            QLabel {
                border: none;
            }
            """
        )

        info_layout = QVBoxLayout(
            info_card
        )

        started_at = datetime.fromisoformat(
            self.execution["started_at"]
        )

        finished_at = None

        if self.execution["finished_at"]:
            finished_at = datetime.fromisoformat(
                self.execution["finished_at"]
            )

        info_layout.addWidget(
            QLabel(
                "Inicio: "
                + started_at.strftime(
                    "%d/%m/%Y %H:%M:%S"
                )
            )
        )

        if finished_at:
            info_layout.addWidget(
                QLabel(
                    "Fin: "
                    + finished_at.strftime(
                        "%d/%m/%Y %H:%M:%S"
                    )
                )
            )

        username = self.execution["username"]

        if username:
            info_layout.addWidget(
                QLabel(
                    f"Usuario SMILE: {username}"
                )
            )

        duration = self.execution[
            "duration_seconds"
        ]

        info_layout.addWidget(
            QLabel(
                "Duración: "
                + self.format_duration(
                    duration
                )
            )
        )

        layout.addWidget(info_card)

        # =========================
        # RESULTADO
        # =========================

        results_card = QFrame()

        results_card.setStyleSheet(
            """
            QFrame {
                border: 1px solid #dddddd;
                border-radius: 8px;
                background-color: white;
            }

            QLabel {
                border: none;
            }
            """
        )

        results_layout = QVBoxLayout(
            results_card
        )

        results_title = QLabel(
            "Resultado"
        )

        results_title.setStyleSheet(
            """
            font-size: 16px;
            font-weight: bold;
            """
        )

        results_layout.addWidget(
            results_title
        )

        results_layout.addWidget(
            QLabel(
                f"Total: {self.execution['total']}"
            )
        )

        results_layout.addWidget(
            QLabel(
                "Procesados: "
                f"{self.execution['processed']}"
            )
        )

        results_layout.addWidget(
            QLabel(
                "Errores: "
                f"{self.execution['errors']}"
            )
        )

        results_layout.addWidget(
            QLabel(
                "Omitidos: "
                f"{self.execution['skipped']}"
            )
        )

        layout.addWidget(results_card)

        # =========================
        # MENSAJE
        # =========================

        message = self.execution["message"]

        if message:
            message_title = QLabel(
                "Mensaje"
            )

            message_title.setStyleSheet(
                """
                font-size: 16px;
                font-weight: bold;
                """
            )

            message_label = QLabel(
                message
            )

            message_label.setWordWrap(True)

            layout.addWidget(
                message_title
            )

            layout.addWidget(
                message_label
            )

        layout.addSpacing(10)

        # =========================
        # BOTONES
        # =========================

        buttons = QHBoxLayout()

        close_button = QPushButton(
            "Cerrar"
        )

        log_button = QPushButton(
            "Abrir log"
        )

        close_button.clicked.connect(
            self.accept
        )

        log_button.clicked.connect(
            self.open_log
        )

        log_path = self.execution[
            "log_path"
        ]

        if not log_path:
            log_button.setEnabled(False)
            log_button.setToolTip(
                "Esta ejecución no tiene "
                "un log asociado."
            )

        buttons.addStretch()
        buttons.addWidget(log_button)
        buttons.addWidget(close_button)

        layout.addLayout(buttons)

    def open_log(self):
        log_path = self.execution[
            "log_path"
        ]

        if not log_path:
            QMessageBox.information(
                self,
                "Log no disponible",
                (
                    "Esta ejecución no tiene "
                    "un archivo de log asociado."
                ),
            )

            return

        path = Path(log_path)

        if not path.exists():
            QMessageBox.warning(
                self,
                "Log no encontrado",
                (
                    "El archivo de log ya no existe "
                    "en la ruta registrada.\n\n"
                    f"{path}"
                ),
            )

            return

        try:
            os.startfile(path)

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Error",
                (
                    "No fue posible abrir el log.\n\n"
                    f"{exc}"
                ),
            )

    @staticmethod
    def format_duration(seconds):
        seconds = int(seconds or 0)

        minutes, seconds = divmod(
            seconds,
            60,
        )

        hours, minutes = divmod(
            minutes,
            60,
        )

        if hours:
            return (
                f"{hours} h "
                f"{minutes} min "
                f"{seconds} s"
            )

        if minutes:
            return (
                f"{minutes} min "
                f"{seconds} s"
            )

        return f"{seconds} s"
