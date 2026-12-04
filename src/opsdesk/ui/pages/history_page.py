from datetime import datetime, timedelta

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QMessageBox,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QScrollArea,
)

from infrastructure.database.database import (
    clear_executions,
    delete_executions,
    get_executions,
)
from ui.theme import set_button_role


CLEAN_OPTIONS = (
    ("Todo el historial", None),
    ("Registros de más de 7 días", 7),
    ("Registros de más de 30 días", 30),
    ("Registros de más de 90 días", 90),
)


class ClearHistoryDialog(QDialog):
    """Pregunta qué parte del historial limpiar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("themed", True)
        self.setWindowTitle("Limpiar historial")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)

        title = QLabel("Limpiar historial")
        title.setProperty("role", "dialogTitle")
        detail = QLabel(
            "Se borrarán los registros de ejecuciones de esta pantalla. "
            "Los archivos de auditoría (CSV) de cada automatización no se "
            "tocan."
        )
        detail.setWordWrap(True)
        self.option_combo = QComboBox()
        for text, days in CLEAN_OPTIONS:
            self.option_combo.addItem(text, days)

        layout.addWidget(title)
        layout.addWidget(detail)
        layout.addSpacing(6)
        layout.addWidget(QLabel("¿Qué quieres borrar?"))
        layout.addWidget(self.option_combo)
        layout.addSpacing(12)

        buttons = QHBoxLayout()
        cancel_button = QPushButton("Cancelar")
        self.clean_button = QPushButton("Limpiar")
        set_button_role(self.clean_button, "destructive")
        cancel_button.setDefault(True)
        cancel_button.clicked.connect(self.reject)
        self.clean_button.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.clean_button)
        layout.addLayout(buttons)

    def selected_cutoff(self):
        days = self.option_combo.currentData()
        if days is None:
            return None
        return datetime.now() - timedelta(days=days)

    def selected_text(self):
        return self.option_combo.currentText().lower()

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
        self.clear_button = QPushButton("Limpiar historial")
        set_button_role(self.clear_button, "destructive")
        self.clear_button.clicked.connect(self.clear_history)

        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.clear_button)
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
        self.clear_button.setEnabled(bool(executions))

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

        delete_button = QPushButton("Eliminar")
        delete_button.setFixedWidth(100)
        set_button_role(delete_button, "destructive")
        delete_button.clicked.connect(
            lambda checked=False, item=execution:
                self.delete_execution(item)
        )

        detail_layout.addWidget(
            delete_button
        )
        detail_layout.addWidget(
            detail_button
        )

        layout.addLayout(
            detail_layout
        )

        return card

    def confirm(self, title, message, action_text):
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle(title)
        dialog.setText(message)
        cancel = dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        action = dialog.addButton(action_text, QMessageBox.ButtonRole.DestructiveRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        return dialog.clickedButton() is action

    def delete_execution(self, execution):
        started = datetime.fromisoformat(execution["started_at"])
        if not self.confirm(
            "Eliminar registro",
            (
                "¿Eliminar este registro del historial?\n\n"
                f'{execution["module_name"]} · '
                f'{started.strftime("%d/%m/%Y %H:%M")}\n\n'
                "El archivo de auditoría de la automatización se conserva."
            ),
            "Eliminar",
        ):
            return
        try:
            delete_executions([execution["id"]])
        except Exception as exc:
            QMessageBox.warning(
                self, "Eliminar registro", "No fue posible eliminar el registro."
            )
            print(f"Error eliminando registro de historial: {exc}")
        self.refresh()

    def clear_history(self):
        dialog = ClearHistoryDialog(self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        cutoff = dialog.selected_cutoff()
        dialog.deleteLater()
        if not accepted:
            return

        executions = get_executions()
        affected = [
            execution
            for execution in executions
            if cutoff is None
            or datetime.fromisoformat(execution["started_at"]) < cutoff
        ]
        if not affected:
            QMessageBox.information(
                self,
                "Limpiar historial",
                "No hay registros que cumplan esa condición.",
            )
            return
        if not self.confirm(
            "Limpiar historial",
            (
                f"Se eliminarán {len(affected)} de {len(executions)} "
                "registros del historial.\n\nEsta acción no se puede deshacer."
            ),
            "Limpiar",
        ):
            return
        try:
            removed = clear_executions(cutoff)
        except Exception as exc:
            QMessageBox.warning(
                self, "Limpiar historial", "No fue posible limpiar el historial."
            )
            print(f"Error limpiando historial: {exc}")
            self.refresh()
            return
        self.refresh()
        QMessageBox.information(
            self,
            "Limpiar historial",
            f"Se eliminaron {removed} registros del historial.",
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

    def show_execution_detail(
        self,
        execution,
    ):
        dialog = ExecutionDetailDialog(
            execution,
            self,
        )

        dialog.exec()
