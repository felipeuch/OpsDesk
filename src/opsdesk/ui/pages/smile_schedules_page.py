import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from modules.smile_schedules.automation import (
    add_input_files,
    calculate_operations,
    clean_captures,
    clean_xlsx_files,
    delete_capture,
    delete_xlsx_file,
    format_modified,
    inspect_excel,
    is_automation_available,
    list_audit_logs,
    list_captures,
    list_xlsx,
    prepare_directories,
    read_audit_summary,
    select_latest_file,
)
from modules.smile_schedules.config import load_config
from modules.smile_schedules.robot import ASIGNATURAS
from modules.smile_students.automation import create_template
from ui.widgets.excel_drop_zone import ExcelDropZone
from ui.widgets.folder_files_tab import (
    DeleteButtons,
    add_folder_tab,
    refresh_folder_tabs,
    set_folder_tabs_busy,
)


class SmileSchedulesPage(QWidget):
    back_requested = Signal()
    execute_requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.execution_active = False
        self.automation_ready = False
        self.latest_info = None
        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(35, 18, 35, 18)
        layout.setSpacing(8)

        header = QHBoxLayout()
        back_button = QPushButton("← Volver")
        back_button.setFixedWidth(100)
        back_button.clicked.connect(self.back_requested.emit)
        header.addWidget(back_button)
        header.addStretch()
        layout.addLayout(header)

        title = QLabel("Asignar Horarios a Alumnos")
        title.setProperty("role", "pageTitle")
        description = QLabel(
            "Asigna horarios a alumnos en una o varias asignaturas de SMILE."
        )
        layout.addWidget(title)
        layout.addWidget(description)

        status_row = QHBoxLayout()
        self.automation_status = QLabel("Comprobando automatización...")
        self.automation_status.setStyleSheet("font-weight: bold;")
        status_row.addWidget(self.automation_status)
        status_row.addSpacing(20)
        status_row.addWidget(QLabel("SMILE se comprobará al ejecutar."))
        status_row.addStretch()
        help_button = QPushButton("¿Cómo debe ser el Excel?")
        template_button = QPushButton("Crear plantilla")
        help_button.clicked.connect(self.show_excel_help)
        template_button.clicked.connect(self.create_excel_template)
        status_row.addWidget(help_button)
        status_row.addWidget(template_button)
        layout.addLayout(status_row)

        selection_row = QHBoxLayout()
        selection_panel = QFrame()
        selection_layout = QVBoxLayout(selection_panel)
        selection_layout.setContentsMargins(0, 0, 10, 0)
        selection_title = QLabel("Asignaturas")
        selection_title.setStyleSheet("font-size: 17px; font-weight: bold;")
        self.subject_search = QLineEdit()
        self.subject_search.setPlaceholderText("Buscar asignatura")
        self.subject_search.textChanged.connect(self.filter_subjects)
        self.subject_list = QListWidget()
        self.subject_list.setMinimumHeight(145)
        self.subject_list.setMaximumHeight(175)
        for subject in ASIGNATURAS:
            item = QListWidgetItem(subject)
            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
            )
            item.setCheckState(Qt.CheckState.Unchecked)
            self.subject_list.addItem(item)
        self.subject_list.itemChanged.connect(self.subject_selection_changed)
        subject_actions = QHBoxLayout()
        self.select_all_button = QPushButton("Seleccionar todas")
        self.clear_subjects_button = QPushButton("Limpiar selección")
        self.select_all_button.clicked.connect(
            lambda: self.set_all_subjects(True)
        )
        self.clear_subjects_button.clicked.connect(
            lambda: self.set_all_subjects(False)
        )
        self.subject_count = QLabel("Seleccionadas: 0")
        subject_actions.addWidget(self.select_all_button)
        subject_actions.addWidget(self.clear_subjects_button)
        subject_actions.addStretch()
        subject_actions.addWidget(self.subject_count)
        selection_layout.addWidget(selection_title)
        selection_layout.addWidget(self.subject_search)
        selection_layout.addWidget(self.subject_list)
        selection_layout.addLayout(subject_actions)

        schedule = QFrame()
        schedule.setObjectName("fixedSchedule")
        schedule.setFixedWidth(285)
        schedule.setStyleSheet(
            "QFrame#fixedSchedule { border: 1px solid #d8d8d8;"
            "border-radius: 6px; background: #fafbfc; }"
            "QLabel { border: none; }"
        )
        schedule_layout = QVBoxLayout(schedule)
        schedule_title = QLabel("Horario fijo")
        schedule_title.setStyleSheet("font-size: 17px; font-weight: bold;")
        schedule_layout.addWidget(schedule_title)
        schedule_layout.addWidget(QLabel("Lunes - Jueves: 08:30 - 19:00"))
        schedule_layout.addWidget(QLabel("Viernes: 08:30 - 20:30"))
        schedule_layout.addWidget(QLabel("Sábado: 08:30 - 14:00"))
        schedule_layout.addWidget(QLabel("Domingo: Sin horario"))
        schedule_layout.addStretch()
        selection_row.addWidget(selection_panel, 1)
        selection_row.addWidget(schedule)
        layout.addLayout(selection_row)

        self.tabs = QTabWidget()
        self.pending_table = self.create_table(
            ["Archivo", "Alumnos", "Hoja detectada", "Estado"]
        )
        self.processed_table = self.create_table(["Archivo", "Fecha"])
        self.audit_table = self.create_table(
            [
                "Auditoría", "Fecha", "Registros", "Grabados",
                "No encontrados", "Ambiguos", "Mensajes", "Errores",
            ]
        )
        self.capture_table = self.create_table(["Captura", "Fecha"])
        self.build_pending_tab()
        self.build_processed_tab()
        self.build_audit_tab()
        self.build_capture_tab()
        layout.addWidget(self.tabs, 1)

        execute_row = QHBoxLayout()
        self.operation_count = QLabel("Operaciones máximas: 0")
        execute_row.addWidget(self.operation_count)
        execute_row.addStretch()
        self.execute_button = QPushButton("Asignar horarios")
        self.execute_button.setMinimumSize(180, 42)
        self.execute_button.setProperty("role", "primary")
        self.execute_button.clicked.connect(self.request_execution)
        execute_row.addWidget(self.execute_button)
        layout.addLayout(execute_row)
        self.refresh_status()

    def build_pending_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.pending_label = self.counter_label()
        self.multiple_warning = QLabel(
            "Hay varios archivos pendientes. Se procesará el más reciente."
        )
        self.multiple_warning.setStyleSheet(
            "color: #8a4b08; font-weight: bold;"
        )
        self.pending_detail = QLabel("")
        self.pending_detail.setWordWrap(True)
        self.drop_zone = ExcelDropZone()
        self.drop_zone.files_dropped.connect(self.add_files)
        layout.addWidget(self.pending_label)
        layout.addWidget(self.multiple_warning)
        layout.addWidget(self.pending_detail)
        layout.addWidget(self.drop_zone)
        layout.addWidget(self.pending_table)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("+ Agregar Excel")
        self.pending_open_button = QPushButton("Abrir")
        self.pending_remove_button = QPushButton("Quitar")
        refresh = QPushButton("Actualizar")
        self.add_button.clicked.connect(self.choose_files)
        self.pending_open_button.clicked.connect(
            lambda: self.open_selected(self.pending_table, "Pendientes")
        )
        self.pending_remove_button.clicked.connect(self.remove_pending)
        refresh.clicked.connect(self.refresh_status)
        self.pending_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.add_button,
            self.pending_open_button,
            self.pending_remove_button,
            refresh,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.tabs.addTab(tab, "Pendientes (0)")

    def build_processed_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.processed_label = self.counter_label()
        layout.addWidget(self.processed_label)
        layout.addWidget(self.processed_table)
        buttons = QHBoxLayout()
        self.processed_open_button = QPushButton("Abrir")
        self.processed_delete_button = QPushButton("Eliminar")
        self.processed_clean_button = QPushButton("Limpiar procesados")
        refresh = QPushButton("Actualizar")
        self.processed_open_button.clicked.connect(
            lambda: self.open_selected(self.processed_table, "Procesados")
        )
        self.processed_delete_button.clicked.connect(self.delete_processed)
        self.processed_clean_button.clicked.connect(self.clean_processed)
        refresh.clicked.connect(self.refresh_status)
        self.processed_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.processed_open_button,
            self.processed_delete_button,
            self.processed_clean_button,
            refresh,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.processed_delete_button.setProperty("role", "destructive")
        self.processed_clean_button.setProperty("role", "destructive")
        self.tabs.addTab(tab, "Procesados (0)")

    def build_audit_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.audit_label = self.counter_label()
        layout.addWidget(self.audit_label)
        layout.addWidget(self.audit_table)
        buttons = QHBoxLayout()
        self.audit_open_button = QPushButton("Abrir CSV")
        refresh = QPushButton("Actualizar")
        self.audit_open_button.clicked.connect(
            lambda: self.open_selected(self.audit_table, "Auditoría")
        )
        refresh.clicked.connect(self.refresh_status)
        self.audit_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        buttons.addWidget(self.audit_open_button)
        buttons.addWidget(refresh)
        buttons.addStretch()
        self.audit_delete_buttons = DeleteButtons(
            self, self.audit_table, buttons, "Auditoría",
            lambda: load_config().log_dir, suffixes={".csv"},
            refresh_fn=self.refresh_status, clean_text="Limpiar auditorías",
        )
        layout.addLayout(buttons)
        self.tabs.addTab(tab, "Auditoría (0)")

    def build_capture_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.capture_label = self.counter_label()
        layout.addWidget(self.capture_label)
        layout.addWidget(self.capture_table)
        buttons = QHBoxLayout()
        self.capture_open_button = QPushButton("Abrir")
        self.capture_delete_button = QPushButton("Eliminar")
        self.capture_clean_button = QPushButton("Limpiar errores")
        refresh = QPushButton("Actualizar")
        self.capture_open_button.clicked.connect(
            lambda: self.open_selected(self.capture_table, "Capturas")
        )
        self.capture_delete_button.clicked.connect(self.delete_selected_capture)
        self.capture_clean_button.clicked.connect(self.clean_all_captures)
        refresh.clicked.connect(self.refresh_status)
        self.capture_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.capture_open_button,
            self.capture_delete_button,
            self.capture_clean_button,
            refresh,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.capture_delete_button.setProperty("role", "destructive")
        self.capture_clean_button.setProperty("role", "destructive")
        self.tabs.addTab(tab, "Errores (0)")

    @staticmethod
    def create_table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        return table

    @staticmethod
    def counter_label():
        label = QLabel("Calculando...")
        label.setStyleSheet("font-size: 18px; font-weight: bold;")
        return label

    def selected_subjects(self):
        return [
            self.subject_list.item(index).text()
            for index in range(self.subject_list.count())
            if self.subject_list.item(index).checkState()
            == Qt.CheckState.Checked
        ]

    def subject_selection_changed(self):
        selected = self.selected_subjects()
        self.subject_count.setText(f"Seleccionadas: {len(selected)}")
        students = self.latest_info.get("students", 0) if self.latest_info else 0
        self.operation_count.setText(
            f"Operaciones máximas: {calculate_operations(students, selected)}"
        )
        self.update_action_buttons()

    def set_all_subjects(self, checked):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.subject_list.blockSignals(True)
        for index in range(self.subject_list.count()):
            self.subject_list.item(index).setCheckState(state)
        self.subject_list.blockSignals(False)
        self.subject_selection_changed()

    def filter_subjects(self, text):
        query = text.strip().casefold()
        for index in range(self.subject_list.count()):
            item = self.subject_list.item(index)
            item.setHidden(query not in item.text().casefold())

    def refresh_status(self):
        refresh_folder_tabs(self)
        config = load_config()
        try:
            prepare_directories(config)
            pending = list_xlsx(config.input_dir)
            processed = list_xlsx(config.processed_dir)
            audits = list_audit_logs(config.log_dir)
            captures = list_captures(config.error_dir)
            inspections = {path: inspect_excel(path) for path in pending}
            latest = select_latest_file(pending)
            self.latest_info = inspections.get(latest) if latest else None
            self.load_pending(pending, inspections)
            self.load_simple_files(self.processed_table, processed)
            self.load_audits(audits)
            self.load_simple_files(self.capture_table, captures)
            self.automation_ready = is_automation_available()
            self.automation_status.setText(
                "✓ Chromium y automatización disponibles"
                if self.automation_ready
                else "✕ Chromium o automatización no disponibles"
            )
            pending_text = f"{len(pending)} archivos pendientes"
            if latest:
                pending_text += f" · próximo: {latest.name}"
            self.pending_label.setText(pending_text)
            self.pending_detail.setText(
                self.latest_info.get("error")
                if self.latest_info and self.latest_info.get("error")
                else ""
            )
            self.multiple_warning.setVisible(len(pending) > 1)
            self.processed_label.setText(f"{len(processed)} archivos procesados")
            self.audit_label.setText(f"{len(audits)} archivos de auditoría")
            self.capture_label.setText(f"{len(captures)} capturas de error")
            self.tabs.setTabText(0, f"Pendientes ({len(pending)})")
            self.tabs.setTabText(1, f"Procesados ({len(processed)})")
            self.tabs.setTabText(2, f"Auditoría ({len(audits)})")
            self.tabs.setTabText(3, f"Errores ({len(captures)})")
        except Exception as exc:
            self.latest_info = None
            self.automation_ready = False
            print(f"Error preparando Asignar Horarios: {exc}")
        self.subject_selection_changed()

    def load_pending(self, files, inspections):
        self.pending_table.setRowCount(0)
        for path in files:
            info = inspections[path]
            row = self.pending_table.rowCount()
            self.pending_table.insertRow(row)
            self.set_path_item(self.pending_table, row, path)
            values = (info["students"], info["sheet"], info["status"])
            for column, value in enumerate(values, start=1):
                item = QTableWidgetItem(str(value))
                if column == 3 and info.get("error"):
                    item.setToolTip(info["error"])
                self.pending_table.setItem(row, column, item)

    def load_simple_files(self, table, files):
        table.setRowCount(0)
        for path in files:
            row = table.rowCount()
            table.insertRow(row)
            self.set_path_item(table, row, path)
            table.setItem(row, 1, QTableWidgetItem(format_modified(path)))

    def load_audits(self, files):
        self.audit_table.setRowCount(0)
        for path in files:
            summary = read_audit_summary(path)
            row = self.audit_table.rowCount()
            self.audit_table.insertRow(row)
            self.set_path_item(self.audit_table, row, path)
            values = (
                format_modified(path), summary["records"], summary["grabbed"],
                summary["not_found"], summary["ambiguous"],
                summary["smile_messages"], summary["errors"],
            )
            for column, value in enumerate(values, start=1):
                self.audit_table.setItem(
                    row, column, QTableWidgetItem(str(value))
                )

    @staticmethod
    def set_path_item(table, row, path):
        item = QTableWidgetItem(path.name)
        item.setToolTip(path.name)
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        table.setItem(row, 0, item)

    def update_action_buttons(self):
        pending_selected = bool(self.pending_table.selectionModel().selectedRows())
        processed_selected = bool(
            self.processed_table.selectionModel().selectedRows()
        )
        audit_selected = bool(self.audit_table.selectionModel().selectedRows())
        capture_selected = bool(
            self.capture_table.selectionModel().selectedRows()
        )
        self.pending_open_button.setEnabled(pending_selected)
        self.pending_remove_button.setEnabled(
            pending_selected and not self.execution_active
        )
        self.add_button.setEnabled(not self.execution_active)
        self.drop_zone.setEnabled(not self.execution_active)
        self.subject_list.setEnabled(not self.execution_active)
        self.subject_search.setEnabled(not self.execution_active)
        self.select_all_button.setEnabled(not self.execution_active)
        self.clear_subjects_button.setEnabled(not self.execution_active)
        self.processed_open_button.setEnabled(processed_selected)
        self.processed_delete_button.setEnabled(
            processed_selected and not self.execution_active
        )
        self.processed_clean_button.setEnabled(
            self.processed_table.rowCount() > 0 and not self.execution_active
        )
        self.audit_open_button.setEnabled(audit_selected)
        self.capture_open_button.setEnabled(capture_selected)
        self.capture_delete_button.setEnabled(
            capture_selected and not self.execution_active
        )
        self.capture_clean_button.setEnabled(
            self.capture_table.rowCount() > 0 and not self.execution_active
        )
        self.execute_button.setEnabled(
            bool(
                self.latest_info
                and self.latest_info["valid"]
                and self.selected_subjects()
                and self.automation_ready
                and not self.execution_active
            )
        )

    def set_execution_active(self, active):
        set_folder_tabs_busy(self, active)
        self.execution_active = bool(active)
        self.update_action_buttons()

    def request_execution(self):
        subjects = self.selected_subjects()
        if not self.latest_info or not self.latest_info["valid"] or not subjects:
            return
        students = self.latest_info["students"]
        operations = calculate_operations(students, subjects)
        dialog = QDialog(self)
        dialog.setProperty("themed", True)
        dialog.setWindowTitle("Confirmar asignación de horarios")
        dialog.setMinimumWidth(520)
        layout = QVBoxLayout(dialog)
        summary = QLabel(
            f"Alumnos: {students}\n"
            f"Asignaturas: {len(subjects)}\n"
            f"Operaciones máximas: {operations}"
        )
        assignments = QTextEdit()
        assignments.setReadOnly(True)
        assignments.setMaximumHeight(160)
        assignments.setPlainText("\n".join(f"- {item}" for item in subjects))
        schedule = QLabel(
            "Horario:\nLun-Jue 08:30-19:00\nVie 08:30-20:30\n"
            "Sáb 08:30-14:00\n\n¿Deseas continuar?"
        )
        buttons = QDialogButtonBox()
        cancel = buttons.addButton(
            "Cancelar", QDialogButtonBox.ButtonRole.RejectRole
        )
        proceed = buttons.addButton(
            "Continuar", QDialogButtonBox.ButtonRole.AcceptRole
        )
        cancel.setDefault(True)
        proceed.setDefault(False)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(summary)
        layout.addWidget(QLabel("Asignaturas:"))
        layout.addWidget(assignments)
        layout.addWidget(schedule)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.execute_requested.emit(subjects)

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Agregar Excel de alumnos", "", "Archivos Excel (*.xlsx)"
        )
        if files:
            self.add_files(files)

    def add_files(self, files):
        if self.execution_active:
            return
        result = add_input_files(files)
        self.refresh_status()
        message = (
            f'{result["received"]} archivos recibidos\n'
            f'{result["added"]} agregados\n'
            f'{result["duplicates"]} duplicados\n'
            f'{result["invalid"]} no compatibles\n'
            f'{result["errors"]} con error'
        )
        method = (
            QMessageBox.warning
            if result["duplicates"] or result["invalid"] or result["errors"]
            else QMessageBox.information
        )
        method(self, "Agregar Excel", message)

    def selected_path(self, table, title):
        rows = table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, title, "Selecciona un archivo.")
            return None
        item = table.item(rows[0].row(), 0)
        return Path(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def open_selected(self, table, title):
        path = self.selected_path(table, title)
        if not path:
            return
        if not path.is_file():
            QMessageBox.warning(
                self, title, "El archivo ya no existe. La lista será actualizada."
            )
            self.refresh_status()
            return
        try:
            os.startfile(path)
        except OSError as exc:
            QMessageBox.warning(self, title, "No fue posible abrir el archivo.")
            print(f"Error abriendo archivo de horarios: {exc}")

    def remove_pending(self):
        path = self.selected_path(self.pending_table, "Pendientes")
        if path and self.confirm(
            "Quitar Excel pendiente",
            f"¿Deseas quitar este Excel de Pendientes?\n\n{path.name}",
            "Quitar",
        ):
            result = delete_xlsx_file(path, load_config().input_dir)
            self.refresh_status()
            self.show_delete_result(result, "Quitar Excel pendiente")

    def delete_processed(self):
        path = self.selected_path(self.processed_table, "Procesados")
        if path and self.confirm(
            "Eliminar Excel procesado",
            f"Se eliminará únicamente:\n\n{path.name}\n\n"
            "El historial y las auditorías se conservarán.",
            "Eliminar",
        ):
            result = delete_xlsx_file(path, load_config().processed_dir)
            self.refresh_status()
            self.show_delete_result(result, "Eliminar Excel procesado")

    def clean_processed(self):
        config = load_config()
        files = list_xlsx(config.processed_dir)
        if not files:
            return
        if self.confirm(
            "Limpiar procesados",
            f"Se eliminarán {len(files)} Excel procesados.\n\n"
            "El historial y las auditorías se conservarán.",
            "Limpiar",
        ):
            self.show_clean_result(
                clean_xlsx_files(config.processed_dir), "Limpiar procesados"
            )

    def delete_selected_capture(self):
        path = self.selected_path(self.capture_table, "Capturas")
        if path and self.confirm(
            "Eliminar captura",
            f"Se eliminará únicamente:\n\n{path.name}",
            "Eliminar",
        ):
            result = delete_capture(path, load_config().error_dir)
            self.refresh_status()
            self.show_delete_result(result, "Eliminar captura")

    def clean_all_captures(self):
        config = load_config()
        files = list_captures(config.error_dir)
        if not files:
            return
        if self.confirm(
            "Limpiar capturas",
            f"Se eliminarán {len(files)} capturas de error.",
            "Limpiar",
        ):
            self.show_clean_result(
                clean_captures(config.error_dir), "Limpiar capturas"
            )

    def show_clean_result(self, result, title):
        self.refresh_status()
        if result["failed"]:
            QMessageBox.warning(
                self, title,
                f'Se eliminaron {result["deleted"]} archivos.\n'
                f'{result["failed"]} no pudieron eliminarse.',
            )
        else:
            QMessageBox.information(
                self, title, f'Se eliminaron {result["deleted"]} archivos.'
            )

    def show_delete_result(self, result, title):
        if result["status"] == "deleted":
            QMessageBox.information(self, title, "El archivo fue eliminado.")
        elif result["status"] == "missing":
            QMessageBox.information(self, title, "El archivo ya no existe.")
        else:
            QMessageBox.warning(
                self, title,
                "No fue posible eliminar el archivo. Comprueba que no esté abierto.",
            )

    def show_excel_help(self):
        QMessageBox.information(
            self,
            "¿Cómo debe ser el Excel?",
            "Formato: .xlsx\n\nColumnas: RUT | NOMBRE | PATERNO | MATERNO\n\n"
            "Los encabezados deben estar dentro de las primeras 30 filas y "
            "40 columnas. Pueden estar en cualquiera de las hojas; OpsDesk "
            "utilizará la primera hoja compatible. RUT y NOMBRE son "
            "obligatorios por alumno.",
        )

    def create_excel_template(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Crear plantilla", "Plantilla_Horarios_Alumnos.xlsx",
            "Archivos Excel (*.xlsx)",
        )
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".xlsx":
            destination = destination.with_suffix(".xlsx")
        try:
            create_template(destination)
        except OSError as exc:
            QMessageBox.warning(self, "Crear plantilla", "No fue posible crearla.")
            print(f"Error creando plantilla de horarios: {exc}")
            return
        QMessageBox.information(
            self, "Crear plantilla", f"Plantilla creada:\n\n{destination}"
        )

    def confirm(self, title, message, action_text):
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle(title)
        dialog.setText(message)
        cancel = dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        action = dialog.addButton(
            action_text, QMessageBox.ButtonRole.DestructiveRole
        )
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        return dialog.clickedButton() is action

    @staticmethod
    def open_audit(path, parent=None):
        if not path or not Path(path).is_file():
            QMessageBox.warning(
                parent, "Auditoría", "La auditoría ya no está disponible."
            )
            return
        try:
            os.startfile(path)
        except OSError as exc:
            QMessageBox.warning(
                parent, "Auditoría", "No fue posible abrir la auditoría."
            )
            print(f"Error abriendo auditoría de horarios: {exc}")

    @staticmethod
    def destructive_style():
        return (
            "QPushButton { color: #a12622; border: 1px solid #d7a6a3;"
            "border-radius: 4px; padding: 5px 10px; }"
            "QPushButton:hover { background-color: #fbeeed; }"
            "QPushButton:disabled { color: #9a9a9a; border-color: #d8d8d8;"
            "background-color: #f4f4f4; }"
        )
