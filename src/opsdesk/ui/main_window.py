from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QStackedWidget,
    QScrollArea,
    QMessageBox,
    QProgressDialog,
)

from ui.dialogs.smile_credentials_dialog import (
    SmileCredentialsDialog,
)
from ui.dialogs.smile_admin_credentials_dialog import (
    SmileAdminCredentialsDialog,
)
from ui.dialogs.message_dialogs import show_info

from ui.pages.smile_documents_page import (
    SmileDocumentsPage,
)
from ui.pages.room_schedules_page import (
    RoomSchedulesPage,
)
from ui.pages.smile_students_page import (
    SmileStudentsPage,
)
from ui.pages.smile_schedules_page import (
    SmileSchedulesPage,
)
from ui.pages.smile_subjects_page import (
    SmileSubjectsPage,
)

from modules.smile_documents.automation import (
    obtener_resumen_pendientes,
)

from ui.workers.smile_documents_worker import (
    SmileDocumentsWorker,
)
from ui.workers.room_schedules_worker import (
    RoomSchedulesWorker,
)
from ui.workers.smile_students_worker import (
    SmileStudentsWorker,
)
from ui.workers.smile_schedules_worker import (
    SmileSchedulesWorker,
)
from ui.workers.smile_subjects_worker import (
    SmileSubjectsWorker,
)

from infrastructure.database.database import (
    save_execution,
)

from ui.pages.history_page import (
    HistoryPage,
)

from ui.pages.settings_page import (
    SettingsPage,
)

from ui.pages.dashboard_page import (
    DashboardPage,
)
from ui.theme import set_button_role
from version import __version__

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

       

        self.setWindowTitle("OpsDesk")
        self.resize(1100, 700)

        central_widget = QWidget()
        central_widget.setObjectName("appRoot")
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ============================
        # SIDEBAR
        # ============================

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 18, 0, 14)
        sidebar_layout.setSpacing(2)

        title = QLabel("OpsDesk")
        title.setObjectName("brandName")
        title.setContentsMargins(18, 4, 18, 4)
        sidebar_layout.addWidget(title)
        sidebar_layout.addSpacing(18)

        dashboard_button = QPushButton("Dashboard")
        automations_button = QPushButton("Automatizaciones")
        history_button = QPushButton("Historial")
        settings_button = QPushButton("Configuración")

        self.nav_buttons = {
            "dashboard": dashboard_button,
            "automations": automations_button,
            "history": history_button,
            "settings": settings_button,
        }
        for button in self.nav_buttons.values():
            button.setCheckable(True)
            button.setAutoExclusive(True)
            set_button_role(button, "navigation")

        sidebar_layout.addWidget(dashboard_button)
        sidebar_layout.addWidget(automations_button)
        for text in ("Diagnósticos", "Herramientas", "Sistemas", "Procedimientos"):
            placeholder = QPushButton(text)
            placeholder.setEnabled(False)
            set_button_role(placeholder, "navigation")
            sidebar_layout.addWidget(placeholder)
        sidebar_layout.addWidget(history_button)

        sidebar_layout.addStretch()
        sidebar_layout.addWidget(settings_button)
        sidebar_layout.addSpacing(12)
        version_label = QLabel(f"OpsDesk {__version__}")
        version_label.setObjectName("sidebarVersion")
        version_label.setContentsMargins(18, 0, 18, 0)
        author_label = QLabel("Creado por Felipe Silva")
        author_label.setObjectName("sidebarAuthor")
        author_label.setContentsMargins(18, 0, 18, 0)
        sidebar_layout.addWidget(version_label)
        sidebar_layout.addWidget(author_label)

        # ============================
        # CONTENEDOR DE PÁGINAS
        # ============================

        self.pages = QStackedWidget()
        self.pages.setObjectName("pageStack")

        # Página Automatizaciones
        self.automations_page = self.create_automations_page()

        # Página Documentos SMILE
        self.smile_page = SmileDocumentsPage()
        self.room_schedules_page = RoomSchedulesPage()
        self.smile_students_page = SmileStudentsPage()
        self.smile_schedules_page = SmileSchedulesPage()
        self.smile_subjects_page = SmileSubjectsPage()
        self.history_page = HistoryPage()
        self.settings_page = SettingsPage()
        self.dashboard_page = DashboardPage()

        self.pages.addWidget(self.automations_page)
        self.pages.addWidget(self.smile_page)
        self.pages.addWidget(self.room_schedules_page)
        self.pages.addWidget(self.smile_students_page)
        self.pages.addWidget(self.smile_schedules_page)
        self.pages.addWidget(self.smile_subjects_page)
        self.pages.addWidget(self.history_page)
        self.pages.addWidget(self.settings_page)
        self.pages.addWidget(self.dashboard_page)

        # Eventos

        self.pages.setCurrentWidget(
             self.dashboard_page
        )
        self._set_active_navigation("dashboard")

        dashboard_button.clicked.connect(
            self.show_dashboard
        )

        automations_button.clicked.connect(
            self.show_automations
        )

        self.settings_page.config_saved.connect(
            self.smile_page.refresh_status
        )

        settings_button.clicked.connect(
            self.show_settings
        )

        history_button.clicked.connect(
            self.show_history
        )


        self.smile_page.back_requested.connect(
            self.show_automations
        )

        self.smile_page.execute_requested.connect(
            self.execute_smile
        )

        self.room_schedules_page.back_requested.connect(
            self.show_automations
        )
        self.room_schedules_page.generate_requested.connect(
            self.execute_room_schedules
        )
        self.smile_students_page.back_requested.connect(
            self.show_automations
        )
        self.smile_students_page.execute_requested.connect(
            self.execute_smile_students
        )
        self.smile_schedules_page.back_requested.connect(
            self.show_automations
        )
        self.smile_schedules_page.execute_requested.connect(
            self.execute_smile_schedules
        )
        self.smile_subjects_page.back_requested.connect(
            self.show_automations
        )
        self.smile_subjects_page.execute_requested.connect(
            self.execute_smile_subjects
        )

        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.pages)

    def create_automations_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(35, 26, 35, 30)
        layout.setSpacing(12)

        title = QLabel("Automatizaciones")
        title.setProperty("role", "pageTitle")

        description = QLabel(
            "Automatizaciones disponibles en OpsDesk."
        )
        description.setProperty("muted", True)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(8)

        cards = (
            (
                "Documentos SMILE",
                "Carga documentos pendientes en las fichas de SMILE.",
                self.open_smile_module,
            ),
            (
                "Horarios de Salas",
                "Genera el horario semanal de salas desde la fuente configurada.",
                self.open_room_schedules_module,
            ),
            (
                "Crear Alumnos SMILE",
                "Crea alumnos en SMILE Administrador desde un archivo Excel.",
                self.open_smile_students_module,
            ),
            (
                "Asignar Horarios a Alumnos",
                "Asigna horarios a alumnos en una o varias asignaturas.",
                self.open_smile_schedules_module,
            ),
            (
                "Asignar Asignaturas a Alumnos",
                "Asigna alumnos a una o varias asignaturas de SMILE.",
                self.open_smile_subjects_module,
            ),
        )
        for card_title, card_description, callback in cards:
            layout.addWidget(
                self._create_automation_card(
                    card_title, card_description, callback
                )
            )
        layout.addStretch()
        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        return page

    @staticmethod
    def _create_automation_card(title_text, description_text, callback):
        card = QFrame()
        card.setObjectName("automationCard")
        card.setMinimumHeight(112)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 14, 18, 14)
        card_layout.setSpacing(5)

        title = QLabel(title_text)
        title.setProperty("role", "cardTitle")
        description = QLabel(description_text)
        description.setProperty("muted", True)
        description.setWordWrap(True)
        open_button = QPushButton("Abrir módulo")
        open_button.setFixedWidth(128)
        set_button_role(open_button, "primary")
        open_button.clicked.connect(callback)

        card_layout.addWidget(title)
        card_layout.addWidget(description)
        card_layout.addStretch()
        card_layout.addWidget(open_button)
        return card

    def open_smile_module(self):
        self._set_active_navigation("automations")
        self.smile_page.refresh_status()
        self.pages.setCurrentWidget(self.smile_page)

    def open_room_schedules_module(self):
        self._set_active_navigation("automations")
        self.room_schedules_page.refresh_status()
        self.pages.setCurrentWidget(self.room_schedules_page)

    def open_smile_students_module(self):
        self._set_active_navigation("automations")
        self.smile_students_page.refresh_status()
        self.pages.setCurrentWidget(self.smile_students_page)

    def open_smile_schedules_module(self):
        self._set_active_navigation("automations")
        self.smile_schedules_page.refresh_status()
        self.pages.setCurrentWidget(self.smile_schedules_page)

    def open_smile_subjects_module(self):
        self._set_active_navigation("automations")
        self.smile_subjects_page.refresh_status()
        self.pages.setCurrentWidget(self.smile_subjects_page)

    def show_automations(self):
        self._set_active_navigation("automations")
        self.pages.setCurrentWidget(
            self.automations_page
        )

    def _set_active_navigation(self, name):
        button = self.nav_buttons.get(name)
        if button is not None:
            button.setChecked(True)

    def restore_and_activate(self):
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized:
            state &= ~Qt.WindowState.WindowMinimized
            state |= Qt.WindowState.WindowActive
            self.setWindowState(state)
        self.show()
        self.raise_()
        self.activateWindow()

    def execute_smile(self):
        resumen = obtener_resumen_pendientes()

        total = resumen["total"]

        if total == 0:
            show_info(
                self,
                "Documentos SMILE",
                "No hay documentos PDF pendientes.",
            )
            return

        validos = len(resumen["validos"])
        invalidos = len(resumen["invalidos"])

        confirmacion = QMessageBox.question(
            self,
            "Ejecutar automatización",
            (
                f"Se encontraron {total} documentos pendientes.\n\n"
                f"Válidos: {validos}\n"
                f"Con advertencias: {invalidos}\n\n"
                "¿Deseas iniciar el procesamiento en SMILE?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
        )

        if confirmacion != QMessageBox.StandardButton.Yes:
            return

        dialog = SmileCredentialsDialog(self)

        if not dialog.exec():
            return

        credentials = dialog.get_credentials()

        username = credentials["username"]
        password = credentials["password"]

        self.smile_execution_started_at = datetime.now()
        self.smile_execution_username = username

        self.progress_dialog = QProgressDialog(
            "Iniciando automatización...",
            "",
            0,
            max(total, 1),
            self,
        )

        # Todavía no tenemos cancelación segura,
        # por eso no mostramos botón Cancelar.
        self.progress_dialog.setCancelButton(None)

        self.progress_dialog.setWindowTitle(
            "Documentos SMILE"
        )

        self.progress_dialog.setMinimumDuration(0)
        self.progress_dialog.setValue(0)

        self.smile_documents_worker = (
            SmileDocumentsWorker(
                username=username,
                password=password,
                parent=self,
            )
        )

        self.smile_documents_worker.progress.connect(
            self.update_smile_progress
        )

        self.smile_documents_worker.finished_process.connect(
            self.smile_process_finished
        )

        self.smile_documents_worker.failed.connect(
            self.smile_process_failed
        )

        self.smile_documents_worker.start()

    def update_smile_progress(self, data):
        actual = data.get("actual", 0)
        total = data.get("total", 0)
        mensaje = data.get(
            "mensaje",
            "Procesando...",
        )

        self.progress_dialog.setMaximum(
            max(total, 1)
        )

        self.progress_dialog.setValue(
            actual
        )

        self.progress_dialog.setLabelText(
            mensaje
        )

    def smile_process_finished(self, resultado):
        self.progress_dialog.close()

        finished_at = datetime.now()

        total = resultado.get("total", 0)
        procesados = resultado.get(
            "procesados",
            0,
        )
        errores = resultado.get(
            "errores",
            0,
        )
        omitidos = resultado.get(
            "omitidos",
            0,
        )

        # Estado general de la ejecución
        if errores == 0:
            status = "completed"
            message = "Proceso completado correctamente."
        else:
            status = "completed_with_errors"
            message = (
                "Proceso completado con uno o más errores."
            )

        # Guardar historial en SQLite
        try:
            save_execution(
                module_id="smile_documents",
                module_name="Documentos SMILE",
                started_at=self.smile_execution_started_at,
                finished_at=finished_at,
                status=status,
                username=self.smile_execution_username,
                total=total,
                processed=procesados,
                errors=errores,
                skipped=omitidos,
                message=message,
                log_path=resultado.get("log_path"),
            )

        except Exception as exc:
            print(
                f"No se pudo guardar historial: {exc}"
            )

        QMessageBox.information(
            self,
            "Proceso terminado",
            (
                "Automatización finalizada.\n\n"
                f"Total: {total}\n"
                f"Procesados: {procesados}\n"
                f"Errores: {errores}\n"
                f"Omitidos: {omitidos}"
            ),
        )

        self.smile_page.refresh_status()

        self.smile_documents_worker.deleteLater()
        self.smile_documents_worker = None

    def smile_process_failed(self, error):
        self.progress_dialog.close()

        finished_at = datetime.now()

        try:
            save_execution(
                module_id="smile_documents",
                module_name="Documentos SMILE",
                started_at=self.smile_execution_started_at,
                finished_at=finished_at,
                status="failed",
                username=self.smile_execution_username,
                total=0,
                processed=0,
                errors=1,
                skipped=0,
                message=error,
                log_path=(
                    str(self.smile_documents_worker.log_path)
                    if self.smile_documents_worker.log_path
                    else None
                ),
            )

        except Exception as exc:
            print(
                f"No se pudo guardar historial: {exc}"
            )

        QMessageBox.critical(
            self,
            "Error en Documentos SMILE",
            (
                "La automatización no pudo continuar.\n\n"
                f"{error}"
            ),
        )


        self.smile_page.refresh_status()
        self.smile_documents_worker.deleteLater()
        self.smile_documents_worker = None

    def execute_room_schedules(self):
        if getattr(self, "room_schedules_worker", None):
            return

        self.room_schedules_started_at = datetime.now()
        self.room_schedules_page.set_execution_active(True)
        self.room_schedules_progress = QProgressDialog(
            "Preparando Microsoft Excel...",
            "",
            0,
            0,
            self,
        )
        self.room_schedules_progress.setCancelButton(None)
        self.room_schedules_progress.setWindowTitle("Horarios de Salas")
        self.room_schedules_progress.setMinimumDuration(0)

        self.room_schedules_worker = RoomSchedulesWorker(parent=self)
        self.room_schedules_worker.progress.connect(
            self.update_room_schedules_progress
        )
        self.room_schedules_worker.finished_process.connect(
            self.room_schedules_finished
        )
        self.room_schedules_worker.failed.connect(
            self.room_schedules_failed
        )
        self.room_schedules_worker.start()

    def update_room_schedules_progress(self, message):
        self.room_schedules_progress.setLabelText(message)

    def room_schedules_finished(self, result):
        finished_at = datetime.now()
        self.room_schedules_progress.close()

        message = "Horarios generados correctamente."
        try:
            save_execution(
                module_id="room_schedules",
                module_name="Horarios de Salas",
                started_at=self.room_schedules_started_at,
                finished_at=finished_at,
                status="completed",
                username=None,
                total=1,
                processed=1,
                errors=0,
                skipped=0,
                message=message,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        self.room_schedules_page.set_execution_active(False)
        self.room_schedules_page.refresh_status()

        output_path = result.get("output_path")
        output_name = (
            Path(output_path).name
            if output_path
            else "No identificado"
        )
        week = result.get("week") or "No identificada"
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setWindowTitle("Horarios de Salas")
        dialog.setText(
            "Horarios generados correctamente.\n\n"
            f"Semana: {week}\n"
            f"Resultado: {output_name}"
        )
        open_button = dialog.addButton(
            "Abrir resultado",
            QMessageBox.ButtonRole.ActionRole,
        )
        close_button = dialog.addButton(
            "Cerrar",
            QMessageBox.ButtonRole.AcceptRole,
        )
        open_button.setEnabled(bool(output_path))
        dialog.setDefaultButton(close_button)
        dialog.exec()
        if dialog.clickedButton() is open_button:
            self.room_schedules_page.open_path(output_path, self)

        self.room_schedules_worker.deleteLater()
        self.room_schedules_worker = None

    def room_schedules_failed(self, result):
        finished_at = datetime.now()
        self.room_schedules_progress.close()
        error = result.get("error") or (
            "La automatización de Horarios de Salas no pudo completarse."
        )

        try:
            save_execution(
                module_id="room_schedules",
                module_name="Horarios de Salas",
                started_at=self.room_schedules_started_at,
                finished_at=finished_at,
                status="failed",
                username=None,
                total=1,
                processed=0,
                errors=1,
                skipped=0,
                message=error,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        QMessageBox.critical(
            self,
            "Horarios de Salas",
            error,
        )
        self.room_schedules_page.set_execution_active(False)
        self.room_schedules_page.refresh_status()
        self.room_schedules_worker.deleteLater()
        self.room_schedules_worker = None

    def execute_smile_students(self, level):
        if getattr(self, "smile_students_worker", None):
            return

        dialog = SmileAdminCredentialsDialog(self)
        if not dialog.exec():
            dialog.deleteLater()
            return

        credentials = dialog.take_credentials()
        dialog.deleteLater()
        username = credentials.pop("username")
        password = credentials.pop("password")
        credentials.clear()

        self.smile_students_started_at = datetime.now()
        self.smile_students_username = username
        self.smile_students_page.set_execution_active(True)
        self.smile_students_progress = QProgressDialog(
            "Iniciando sesión en SMILE Administrador...",
            "",
            0,
            1,
            self,
        )
        self.smile_students_progress.setCancelButton(None)
        self.smile_students_progress.setWindowTitle(
            "Crear Alumnos SMILE"
        )
        self.smile_students_progress.setMinimumDuration(0)
        self.smile_students_progress.setValue(0)

        self.smile_students_worker = SmileStudentsWorker(
            username=username,
            password=password,
            level=level,
            parent=self,
        )
        password = None
        self.smile_students_worker.progress.connect(
            self.update_smile_students_progress
        )
        self.smile_students_worker.finished_process.connect(
            self.smile_students_finished
        )
        self.smile_students_worker.failed.connect(
            self.smile_students_failed
        )
        self.smile_students_worker.start()

    def update_smile_students_progress(self, data):
        total = max(data.get("total", 0), 1)
        self.smile_students_progress.setMaximum(total)
        self.smile_students_progress.setValue(data.get("actual", 0))
        self.smile_students_progress.setLabelText(
            data.get("mensaje", "Procesando alumnos...")
        )

    def smile_students_finished(self, result):
        finished_at = datetime.now()
        self.smile_students_progress.close()
        errors = result.get("errores", 0)
        status = "completed" if errors == 0 else "completed_with_errors"
        message = (
            "Excel movido a Procesados."
            if errors == 0
            else "Excel conservado en Pendientes para reintento."
        )
        try:
            save_execution(
                module_id="smile_students",
                module_name="Crear Alumnos SMILE",
                started_at=self.smile_students_started_at,
                finished_at=finished_at,
                status=status,
                username=self.smile_students_username,
                total=result.get("total", 0),
                processed=result.get("creados", 0),
                errors=errors,
                skipped=result.get("duplicados", 0),
                message=message,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        self.smile_students_page.set_execution_active(False)
        self.smile_students_page.refresh_status()
        summary = QMessageBox(self)
        summary.setIcon(QMessageBox.Icon.Information)
        summary.setWindowTitle("Proceso terminado")
        summary.setText(
            "Proceso terminado.\n\n"
            f'Total: {result.get("total", 0)}\n'
            f'Creados: {result.get("creados", 0)}\n'
            f'Duplicados: {result.get("duplicados", 0)}\n'
            f"Errores: {errors}\n\n"
            f"{message}"
        )
        audit_path = result.get("log_path")
        audit_button = summary.addButton(
            "Ver auditoría",
            QMessageBox.ButtonRole.ActionRole,
        )
        close_button = summary.addButton(
            "Cerrar",
            QMessageBox.ButtonRole.AcceptRole,
        )
        audit_button.setEnabled(bool(audit_path))
        summary.setDefaultButton(close_button)
        summary.exec()
        if summary.clickedButton() is audit_button:
            self.smile_students_page.open_audit(audit_path, self)

        self.smile_students_worker.deleteLater()
        self.smile_students_worker = None

    def smile_students_failed(self, result):
        finished_at = datetime.now()
        self.smile_students_progress.close()
        error = result.get("error") or (
            "La creación de alumnos no pudo completarse."
        )
        try:
            save_execution(
                module_id="smile_students",
                module_name="Crear Alumnos SMILE",
                started_at=self.smile_students_started_at,
                finished_at=finished_at,
                status="failed",
                username=self.smile_students_username,
                total=0,
                processed=0,
                errors=1,
                skipped=0,
                message=error,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        QMessageBox.critical(
            self,
            "Crear Alumnos SMILE",
            f"La automatización no pudo continuar.\n\n{error}",
        )
        self.smile_students_page.set_execution_active(False)
        self.smile_students_page.refresh_status()
        self.smile_students_worker.deleteLater()
        self.smile_students_worker = None

    def execute_smile_schedules(self, subjects):
        if getattr(self, "smile_schedules_worker", None):
            return

        dialog = SmileAdminCredentialsDialog(self)
        if not dialog.exec():
            dialog.deleteLater()
            return
        credentials = dialog.take_credentials()
        dialog.deleteLater()
        username = credentials.pop("username")
        password = credentials.pop("password")
        credentials.clear()

        self.smile_schedules_started_at = datetime.now()
        self.smile_schedules_username = username
        self.smile_schedules_page.set_execution_active(True)
        self.smile_schedules_progress = QProgressDialog(
            "Iniciando sesión en SMILE Administrador...", "", 0, 1, self
        )
        self.smile_schedules_progress.setCancelButton(None)
        self.smile_schedules_progress.setWindowTitle(
            "Asignar Horarios a Alumnos"
        )
        self.smile_schedules_progress.setMinimumDuration(0)
        self.smile_schedules_progress.setValue(0)

        self.smile_schedules_worker = SmileSchedulesWorker(
            username=username,
            password=password,
            subjects=subjects,
            parent=self,
        )
        password = None
        self.smile_schedules_worker.progress.connect(
            self.update_smile_schedules_progress
        )
        self.smile_schedules_worker.finished_process.connect(
            self.smile_schedules_finished
        )
        self.smile_schedules_worker.failed.connect(
            self.smile_schedules_failed
        )
        self.smile_schedules_worker.start()

    def update_smile_schedules_progress(self, data):
        total = max(data.get("total_operaciones", 0), 1)
        self.smile_schedules_progress.setMaximum(total)
        self.smile_schedules_progress.setValue(data.get("actual", 0))
        self.smile_schedules_progress.setLabelText(
            data.get("mensaje", "Asignando horarios...")
        )

    def smile_schedules_finished(self, result):
        finished_at = datetime.now()
        self.smile_schedules_progress.close()
        pending = sum(
            result.get(key, 0)
            for key in (
                "no_encontrados", "ambiguos", "mensajes_smile", "errores"
            )
        )
        status = "completed" if pending == 0 else "completed_with_errors"
        history_message = (
            f'{result.get("grabados", 0)} grabados · '
            f'{result.get("no_encontrados", 0)} no encontrados · '
            f'{result.get("ambiguos", 0)} ambiguos · '
            f'{result.get("mensajes_smile", 0)} mensajes SMILE · '
            f'{result.get("errores", 0)} errores'
        )
        try:
            save_execution(
                module_id="smile_schedules",
                module_name="Asignar Horarios a Alumnos",
                started_at=self.smile_schedules_started_at,
                finished_at=finished_at,
                status=status,
                username=self.smile_schedules_username,
                total=result.get("total_operaciones", 0),
                processed=result.get("grabados", 0),
                errors=pending,
                skipped=0,
                message=history_message,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        self.smile_schedules_page.set_execution_active(False)
        self.smile_schedules_page.refresh_status()
        file_message = (
            "El Excel fue movido a Procesados."
            if pending == 0
            else "El Excel permanece en Pendientes porque existen registros "
            "que requieren revisión."
        )
        summary = QMessageBox(self)
        summary.setIcon(QMessageBox.Icon.Information)
        summary.setWindowTitle("Proceso terminado")
        summary.setText(
            "Proceso terminado.\n\n"
            f'Alumnos: {result.get("total_alumnos", 0)}\n'
            f'Asignaturas: {result.get("total_asignaturas", 0)}\n'
            f'Operaciones: {result.get("total_operaciones", 0)}\n\n'
            f'Grabados: {result.get("grabados", 0)}\n'
            f'No encontrados: {result.get("no_encontrados", 0)}\n'
            f'Ambiguos: {result.get("ambiguos", 0)}\n'
            f'Mensajes SMILE: {result.get("mensajes_smile", 0)}\n'
            f'Errores: {result.get("errores", 0)}\n\n{file_message}'
        )
        audit_path = result.get("log_path")
        audit_button = summary.addButton(
            "Ver auditoría", QMessageBox.ButtonRole.ActionRole
        )
        close_button = summary.addButton(
            "Cerrar", QMessageBox.ButtonRole.AcceptRole
        )
        audit_button.setEnabled(bool(audit_path))
        summary.setDefaultButton(close_button)
        summary.exec()
        if summary.clickedButton() is audit_button:
            self.smile_schedules_page.open_audit(audit_path, self)

        self.smile_schedules_worker.deleteLater()
        self.smile_schedules_worker = None
        self.smile_schedules_username = None

    def smile_schedules_failed(self, result):
        finished_at = datetime.now()
        self.smile_schedules_progress.close()
        error = result.get("error") or (
            "La asignación de horarios no pudo completarse."
        )
        try:
            save_execution(
                module_id="smile_schedules",
                module_name="Asignar Horarios a Alumnos",
                started_at=self.smile_schedules_started_at,
                finished_at=finished_at,
                status="failed",
                username=self.smile_schedules_username,
                total=0,
                processed=0,
                errors=1,
                skipped=0,
                message=error,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")
        QMessageBox.critical(
            self,
            "Asignar Horarios a Alumnos",
            f"La automatización no pudo continuar.\n\n{error}",
        )
        self.smile_schedules_page.set_execution_active(False)
        self.smile_schedules_page.refresh_status()
        self.smile_schedules_worker.deleteLater()
        self.smile_schedules_worker = None
        self.smile_schedules_username = None

    def execute_smile_subjects(self, subjects):
        if getattr(self, "smile_subjects_worker", None):
            return

        dialog = SmileAdminCredentialsDialog(self)
        if not dialog.exec():
            dialog.deleteLater()
            return
        credentials = dialog.take_credentials()
        dialog.deleteLater()
        username = credentials.pop("username")
        password = credentials.pop("password")
        credentials.clear()

        self.smile_subjects_started_at = datetime.now()
        self.smile_subjects_username = username
        self.smile_subjects_page.set_execution_active(True)
        self.smile_subjects_progress = QProgressDialog(
            "Iniciando sesión en SMILE Administrador...", "", 0, 1, self
        )
        self.smile_subjects_progress.setCancelButton(None)
        self.smile_subjects_progress.setWindowTitle(
            "Asignar Asignaturas a Alumnos"
        )
        self.smile_subjects_progress.setMinimumDuration(0)
        self.smile_subjects_progress.setValue(0)

        self.smile_subjects_worker = SmileSubjectsWorker(
            username=username,
            password=password,
            subjects=subjects,
            parent=self,
        )
        password = None
        self.smile_subjects_worker.progress.connect(
            self.update_smile_subjects_progress
        )
        self.smile_subjects_worker.finished_process.connect(
            self.smile_subjects_finished
        )
        self.smile_subjects_worker.failed.connect(
            self.smile_subjects_failed
        )
        self.smile_subjects_worker.start()

    def update_smile_subjects_progress(self, data):
        total = max(data.get("total_operaciones", 0), 1)
        self.smile_subjects_progress.setMaximum(total)
        self.smile_subjects_progress.setValue(data.get("actual", 0))
        self.smile_subjects_progress.setLabelText(
            data.get("mensaje", "Asignando asignaturas...")
        )

    def smile_subjects_finished(self, result):
        finished_at = datetime.now()
        self.smile_subjects_progress.close()
        pending = sum(
            result.get(key, 0)
            for key in ("no_encontrados", "mensajes_smile", "errores")
        )
        status = "completed" if pending == 0 else "completed_with_errors"
        history_message = (
            f'{result.get("asignados", 0)} asignados · '
            f'{result.get("ya_asignados", 0)} ya asignados · '
            f'{result.get("no_encontrados", 0)} no encontrados · '
            f'{result.get("mensajes_smile", 0)} mensajes SMILE · '
            f'{result.get("errores", 0)} errores'
        )
        try:
            save_execution(
                module_id="smile_subjects",
                module_name="Asignar Asignaturas a Alumnos",
                started_at=self.smile_subjects_started_at,
                finished_at=finished_at,
                status=status,
                username=self.smile_subjects_username,
                total=result.get("total_operaciones", 0),
                processed=result.get("asignados", 0),
                errors=pending,
                skipped=result.get("ya_asignados", 0),
                message=history_message,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")

        self.smile_subjects_page.set_execution_active(False)
        self.smile_subjects_page.refresh_status()
        file_message = (
            "El Excel fue movido a Procesados."
            if pending == 0
            else "El Excel permanece en Pendientes porque existen registros "
            "que requieren revisión."
        )
        summary = QMessageBox(self)
        summary.setIcon(QMessageBox.Icon.Information)
        summary.setWindowTitle("Proceso terminado")
        summary.setText(
            "Proceso terminado.\n\n"
            f'Alumnos: {result.get("total_alumnos", 0)}\n'
            f'Asignaturas: {result.get("total_asignaturas", 0)}\n'
            f'Operaciones: {result.get("total_operaciones", 0)}\n\n'
            f'Asignados: {result.get("asignados", 0)}\n'
            f'Ya asignados: {result.get("ya_asignados", 0)}\n'
            f'No encontrados: {result.get("no_encontrados", 0)}\n'
            f'Mensajes SMILE: {result.get("mensajes_smile", 0)}\n'
            f'Errores: {result.get("errores", 0)}\n\n{file_message}'
        )
        audit_path = result.get("log_path")
        audit_button = summary.addButton(
            "Ver auditoría", QMessageBox.ButtonRole.ActionRole
        )
        close_button = summary.addButton(
            "Cerrar", QMessageBox.ButtonRole.AcceptRole
        )
        audit_button.setEnabled(bool(audit_path))
        summary.setDefaultButton(close_button)
        summary.exec()
        if summary.clickedButton() is audit_button:
            self.smile_subjects_page.open_audit(audit_path, self)

        self.smile_subjects_worker.deleteLater()
        self.smile_subjects_worker = None
        self.smile_subjects_username = None

    def smile_subjects_failed(self, result):
        finished_at = datetime.now()
        self.smile_subjects_progress.close()
        error = result.get("error") or (
            "La asignación de asignaturas no pudo completarse."
        )
        try:
            save_execution(
                module_id="smile_subjects",
                module_name="Asignar Asignaturas a Alumnos",
                started_at=self.smile_subjects_started_at,
                finished_at=finished_at,
                status="failed",
                username=self.smile_subjects_username,
                total=0,
                processed=0,
                errors=1,
                skipped=0,
                message=error,
                log_path=result.get("log_path"),
            )
        except Exception as exc:
            print(f"No se pudo guardar historial: {exc}")
        QMessageBox.critical(
            self,
            "Asignar Asignaturas a Alumnos",
            f"La automatización no pudo continuar.\n\n{error}",
        )
        self.smile_subjects_page.set_execution_active(False)
        self.smile_subjects_page.refresh_status()
        self.smile_subjects_worker.deleteLater()
        self.smile_subjects_worker = None
        self.smile_subjects_username = None

    def show_history(self):
        self._set_active_navigation("history")
        self.history_page.refresh()

        self.pages.setCurrentWidget(
            self.history_page
        )

    def show_settings(self):
        self._set_active_navigation("settings")
        self.settings_page.load_values()

        self.pages.setCurrentWidget(
            self.settings_page
        )


    def show_dashboard(self):
        self._set_active_navigation("dashboard")
        self.dashboard_page.refresh()

        self.pages.setCurrentWidget(
            self.dashboard_page
        )

    
