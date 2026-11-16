from datetime import datetime

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QScrollArea,
)

from infrastructure.database.database import (
    get_executions,
)

from ui.dialogs.execution_detail_dialog import (
    ExecutionDetailDialog,
)

class HistoryPage(QWidget):
    def __init__(self):
        super().__init__()

        self.build_ui()

    def build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(35, 30, 35, 30)
        main_layout.setSpacing(15)

        # Cabecera
        header = QHBoxLayout()

        title = QLabel("Historial")
        title.setProperty("role", "pageTitle")

        refresh_button = QPushButton("Actualizar")
        refresh_button.setFixedWidth(110)
        refresh_button.clicked.connect(
            self.refresh
        )

        header.addWidget(title)
        header.addStretch()
        header.addWidget(refresh_button)

        main_layout.addLayout(header)

        description = QLabel(
            "Ejecuciones realizadas desde OpsDesk."
        )

        main_layout.addWidget(description)
        main_layout.addSpacing(10)

        # Área con scroll
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(
            QFrame.Shape.NoFrame
        )

        self.container = QWidget()

        self.history_layout = QVBoxLayout(
            self.container
        )

        self.history_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.history_layout.setSpacing(12)

        self.scroll.setWidget(
            self.container
        )

        main_layout.addWidget(
            self.scroll
        )

        self.refresh()

    def refresh(self):
        # Borrar tarjetas existentes
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)

            widget = item.widget()

            if widget:
                widget.deleteLater()

        executions = get_executions()

        if not executions:
            empty = QLabel(
                "Todavía no existen ejecuciones registradas."
            )

            empty.setStyleSheet(
                "font-size: 15px; color: #666;"
            )

            self.history_layout.addWidget(
                empty
            )

            self.history_layout.addStretch()

            return

        for execution in executions:
            card = self.create_execution_card(
                execution
            )

            self.history_layout.addWidget(
                card
            )

        self.history_layout.addStretch()

    def create_execution_card(
        self,
        execution,
    ):
        card = QFrame()
        card.setObjectName("historyCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(
            18,
            16,
            18,
            16,
        )

        # Fecha
        started_at = datetime.fromisoformat(
            execution["started_at"]
        )

        date_label = QLabel(
            started_at.strftime(
                "%d/%m/%Y %H:%M"
            )
        )

        date_label.setStyleSheet(
            """
            border: none;
            color: #666666;
            font-size: 12px;
            """
        )

        # Nombre módulo
        module_label = QLabel(
            execution["module_name"]
        )

        module_label.setStyleSheet(
            """
            border: none;
            font-size: 17px;
            font-weight: bold;
            """
        )

        # Estado
        status = execution["status"]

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
            """
            border: none;
            font-weight: bold;
            """
        )

        # Resultados
        processed = execution["processed"]
        errors = execution["errors"]
        skipped = execution["skipped"]

        result_label = QLabel(
            (
                f"Procesados: {processed}   ·   "
                f"Errores: {errors}   ·   "
                f"Omitidos: {skipped}"
            )
        )

        result_label.setStyleSheet(
            "border: none;"
        )

        # Duración
        duration = execution[
            "duration_seconds"
        ]

        duration_label = QLabel(
            f"Duración: {self.format_duration(duration)}"
        )

        duration_label.setStyleSheet(
            """
            border: none;
            color: #666666;
            """
        )

        # Usuario
        username = execution["username"]

        if username:
            user_label = QLabel(
                f"Usuario SMILE: {username}"
            )

            user_label.setStyleSheet(
                """
                border: none;
                color: #666666;
                """
            )

            layout.addWidget(date_label)
            layout.addWidget(module_label)
            layout.addWidget(status_label)
            layout.addWidget(result_label)
            layout.addWidget(duration_label)
            layout.addWidget(user_label)

        else:
            layout.addWidget(date_label)
            layout.addWidget(module_label)
            layout.addWidget(status_label)
            layout.addWidget(result_label)
            layout.addWidget(duration_label)

        # Botón detalle
        detail_layout = QHBoxLayout()

        detail_layout.addStretch()

        detail_button = QPushButton(
            "Ver detalle"
        )

        detail_button.setFixedWidth(
            110
        )

        detail_button.clicked.connect(
            lambda checked=False, item=execution:
                self.show_execution_detail(item)
        )

        detail_layout.addWidget(
            detail_button
        )

        layout.addLayout(
            detail_layout
        )

        return card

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

    def show_execution_detail(
        self,
        execution,
    ):
        dialog = ExecutionDetailDialog(
            execution,
            self,
        )

        dialog.exec()
