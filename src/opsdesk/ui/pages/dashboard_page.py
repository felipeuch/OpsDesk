from datetime import datetime

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
)

from infrastructure.database.database import (
    get_executions,
)

from modules.smile_documents.automation import (
    obtener_resumen_pendientes,
)


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()

        self.build_ui()
        self.refresh()

    def build_ui(self):
        layout = QVBoxLayout(self)

        layout.setContentsMargins(
            35,
            30,
            35,
            30,
        )

        layout.setSpacing(16)

        title = QLabel("Dashboard")
        title.setProperty("role", "pageTitle")

        description = QLabel(
            "Resumen general de actividad de OpsDesk."
        )
        description.setProperty("muted", True)

        layout.addWidget(title)
        layout.addWidget(description)

        # =========================
        # TARJETAS RESUMEN
        # =========================

        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(12)

        self.executions_today_card = (
            self.create_stat_card(
                "Ejecuciones hoy",
                "0",
            )
        )

        self.completed_card = (
            self.create_stat_card(
                "Completadas",
                "0",
            )
        )

        self.errors_card = (
            self.create_stat_card(
                "Con errores",
                "0",
            )
        )

        self.pending_card = (
            self.create_stat_card(
                "PDF pendientes",
                "0",
            )
        )

        cards_layout.addWidget(
            self.executions_today_card["frame"]
        )

        cards_layout.addWidget(
            self.completed_card["frame"]
        )

        cards_layout.addWidget(
            self.errors_card["frame"]
        )

        cards_layout.addWidget(
            self.pending_card["frame"]
        )

        layout.addLayout(cards_layout)

        # =========================
        # ÚLTIMA EJECUCIÓN
        # =========================

        last_card = QFrame()
        last_card.setObjectName("card")

        last_layout = QVBoxLayout(
            last_card
        )

        last_title = QLabel(
            "Última ejecución"
        )
        last_title.setProperty("role", "cardTitle")

        self.last_module_label = QLabel(
            "Sin ejecuciones"
        )

        self.last_module_label.setStyleSheet("font-weight: 650;")

        self.last_status_label = QLabel("-")

        self.last_date_label = QLabel("-")

        self.last_result_label = QLabel("-")

        last_layout.addWidget(
            last_title
        )

        last_layout.addSpacing(8)

        last_layout.addWidget(
            self.last_module_label
        )

        last_layout.addWidget(
            self.last_status_label
        )

        last_layout.addWidget(
            self.last_date_label
        )

        last_layout.addWidget(
            self.last_result_label
        )

        layout.addWidget(last_card)

        layout.addStretch()

    def create_stat_card(
        self,
        title_text,
        initial_value,
    ):
        frame = QFrame()
        frame.setObjectName("statCard")
        frame.setMinimumHeight(108)

        layout = QVBoxLayout(frame)

        title = QLabel(title_text)
        title.setProperty("muted", True)

        value = QLabel(initial_value)
        value.setProperty("role", "statValue")

        layout.addWidget(title)
        layout.addWidget(value)
        layout.addStretch()

        return {
            "frame": frame,
            "value": value,
        }

    def refresh(self):
        executions = get_executions()

        today = datetime.now().date()

        executions_today = []

        for execution in executions:
            started = datetime.fromisoformat(
                execution["started_at"]
            )

            if started.date() == today:
                executions_today.append(
                    execution
                )

        completed = sum(
            1
            for execution in executions_today
            if execution["status"] == "completed"
        )

        with_errors = sum(
            1
            for execution in executions_today
            if execution["status"]
            in (
                "completed_with_errors",
                "failed",
            )
        )

        self.executions_today_card[
            "value"
        ].setText(
            str(len(executions_today))
        )

        self.completed_card[
            "value"
        ].setText(
            str(completed)
        )

        self.errors_card[
            "value"
        ].setText(
            str(with_errors)
        )

        # PDFs pendientes
        try:
            pending_summary = (
                obtener_resumen_pendientes()
            )

            self.pending_card[
                "value"
            ].setText(
                str(
                    pending_summary["total"]
                )
            )

        except Exception:
            self.pending_card[
                "value"
            ].setText("?")

        # Última ejecución
        if not executions:
            self.last_module_label.setText(
                "Sin ejecuciones"
            )

            self.last_status_label.setText(
                "-"
            )

            self.last_date_label.setText(
                "-"
            )

            self.last_result_label.setText(
                "-"
            )

            return

        last = executions[0]

        self.last_module_label.setText(
            last["module_name"]
        )

        status = last["status"]

        if status == "completed":
            status_text = "✓ Completado"

        elif status == "completed_with_errors":
            status_text = (
                "⚠ Completado con errores"
            )

        else:
            status_text = "✕ Fallido"

        self.last_status_label.setText(
            status_text
        )

        started = datetime.fromisoformat(
            last["started_at"]
        )

        self.last_date_label.setText(
            started.strftime(
                "%d/%m/%Y %H:%M"
            )
        )

        self.last_result_label.setText(
            (
                f"{last['processed']} procesados"
                f" · {last['errors']} errores"
                f" · {last['skipped']} omitidos"
            )
        )
