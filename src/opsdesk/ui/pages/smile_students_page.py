import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.smile_students.automation import (
    INCOMPATIBLE,
    REQUIERE_PREPARACION,
    add_input_files,
    create_template,
    clean_xlsx_files,
    delete_xlsx_file,
    format_modified,
    inspect_excel,
    is_automation_available,
    list_audit_logs,
    list_xlsx,
    prepare_excel,
    prepare_directories,
    read_audit_summary,
    select_latest_file,
)
from modules.smile_students.config import load_config
from ui.widgets.excel_drop_zone import ExcelDropZone
from ui.widgets.folder_files_tab import (
    DeleteButtons,
    add_folder_tab,
    refresh_folder_tabs,
    set_folder_tabs_busy,
)


class SmileStudentsPage(QWidget):
    back_requested = Signal()
    execute_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.execution_active = False
        self.automation_ready = False
        self.latest_valid = False
        self.inspections = {}
        self._managed_inputs = set()
        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(35, 20, 35, 20)
        layout.setSpacing(10)

        header = QHBoxLayout()
        back_button = QPushButton("← Volver")
        back_button.setFixedWidth(100)
        back_button.clicked.connect(self.back_requested.emit)
        header.addWidget(back_button)
        header.addStretch()
        layout.addLayout(header)

        title = QLabel("Crear Alumnos SMILE")
        title.setProperty("role", "pageTitle")
        description = QLabel(
            "Crea alumnos en SMILE Administrador a partir de un archivo Excel."
        )
        layout.addWidget(title)
        layout.addWidget(description)

        status_row = QHBoxLayout()
        self.automation_status = QLabel("Comprobando automatización...")
        self.automation_status.setStyleSheet("font-weight: bold;")
        network_note = QLabel("SMILE se comprobará al ejecutar.")
        network_note.setStyleSheet("color: #666666;")
        status_row.addWidget(self.automation_status)
        status_row.addSpacing(20)
        status_row.addWidget(network_note)
        status_row.addStretch()
        layout.addLayout(status_row)

        level_row = QHBoxLayout()
        level_label = QLabel("Nivel para todo el Excel")
        level_label.setStyleSheet("font-weight: bold;")
        self.level_combo = QComboBox()
        self.level_combo.addItems(["Pregrado", "Postgrado", "Otros"])
        self.level_combo.setMinimumWidth(180)
        level_row.addWidget(level_label)
        level_row.addWidget(self.level_combo)
        level_row.addStretch()
        help_button = QPushButton("¿Cómo debe ser el Excel?")
        template_button = QPushButton("Crear plantilla")
        help_button.clicked.connect(self.show_excel_help)
        template_button.clicked.connect(self.create_excel_template)
        level_row.addWidget(help_button)
        level_row.addWidget(template_button)
        layout.addLayout(level_row)

        self.tabs = QTabWidget()
        self.pending_table = self.create_table(
            ["Archivo", "Alumnos", "Estado"]
        )
        self.processed_table = self.create_table(["Archivo", "Fecha"])
        self.audit_table = self.create_table(
            ["Auditoría", "Fecha", "Registros", "Creados", "Duplicados", "Errores"]
        )
        self.build_pending_tab()
        self.build_processed_tab()
        self.build_audit_tab()
        layout.addWidget(self.tabs, 1)

        execute_row = QHBoxLayout()
        execute_row.addStretch()
        self.execute_button = QPushButton("Crear alumnos")
        self.execute_button.setMinimumSize(180, 42)
        self.execute_button.setProperty("role", "primary")
        self.execute_button.clicked.connect(
            lambda: self.execute_requested.emit(
                self.level_combo.currentText()
            )
        )
        execute_row.addWidget(self.execute_button)
        layout.addLayout(execute_row)
        self.refresh_status()

    def build_pending_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.pending_label = self.counter_label()
        self.pending_detail = QLabel("")
        self.pending_detail.setWordWrap(True)
        self.pending_detail.setStyleSheet("color: #8a4b08;")
        self.multiple_warning = QLabel(
            "Hay varios archivos pendientes. Se procesará el más reciente."
        )
        self.multiple_warning.setStyleSheet(
            "color: #8a4b08; font-weight: bold;"
        )
        self.drop_zone = ExcelDropZone(
            title="Arrastra aquí el Excel de alumnos"
        )
        self.drop_zone.files_dropped.connect(self.add_files)
        layout.addWidget(self.pending_label)
        layout.addWidget(self.multiple_warning)
        layout.addWidget(self.pending_detail)
        layout.addWidget(self.drop_zone)
        layout.addWidget(self.pending_table)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("+ Agregar Excel")
        self.prepare_button = QPushButton("Preparar Excel")
        self.problems_button = QPushButton("Ver problemas")
        self.pending_open_button = QPushButton("Abrir")
        self.pending_remove_button = QPushButton("Quitar")
        refresh_button = QPushButton("Actualizar")
        self.add_button.clicked.connect(self.choose_files)
        self.prepare_button.clicked.connect(self.prepare_selected_excel)
        self.problems_button.clicked.connect(self.show_selected_problems)
        self.pending_open_button.clicked.connect(
            lambda: self.open_selected(self.pending_table, "Pendientes")
        )
        self.pending_remove_button.clicked.connect(self.remove_pending)
        refresh_button.clicked.connect(self.refresh_status)
        self.pending_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.add_button,
            self.prepare_button,
            self.problems_button,
            self.pending_open_button,
            self.pending_remove_button,
            refresh_button,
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
        refresh_button = QPushButton("Actualizar")
        self.processed_open_button.clicked.connect(
            lambda: self.open_selected(self.processed_table, "Procesados")
        )
        self.processed_delete_button.clicked.connect(self.delete_processed)
        self.processed_clean_button.clicked.connect(self.clean_processed)
        refresh_button.clicked.connect(self.refresh_status)
        self.processed_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.processed_open_button,
            self.processed_delete_button,
            self.processed_clean_button,
            refresh_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        for button in (
            self.processed_delete_button,
            self.processed_clean_button,
        ):
            button.setProperty("role", "destructive")
        self.tabs.addTab(tab, "Procesados (0)")

    def build_audit_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.audit_label = self.counter_label()
        layout.addWidget(self.audit_label)
        layout.addWidget(self.audit_table)
        buttons = QHBoxLayout()
        self.audit_open_button = QPushButton("Abrir CSV")
        refresh_button = QPushButton("Actualizar")
        self.audit_open_button.clicked.connect(
            lambda: self.open_selected(self.audit_table, "Auditoría")
        )
        refresh_button.clicked.connect(self.refresh_status)
        self.audit_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        buttons.addWidget(self.audit_open_button)
        buttons.addWidget(refresh_button)
        buttons.addStretch()
        self.audit_delete_buttons = DeleteButtons(
            self, self.audit_table, buttons, "Auditoría",
            lambda: load_config().log_dir, suffixes={".csv"},
            refresh_fn=self.refresh_status, clean_text="Limpiar auditorías",
        )
        layout.addLayout(buttons)
        self.tabs.addTab(tab, "Auditoría (0)")
        add_folder_tab(
            self, self.tabs, "Errores", lambda: load_config().error_dir,
            description="Capturas de pantalla y archivos que quedaron con error al ejecutar.",
        )

    @staticmethod
    def create_table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )
        return table

    @staticmethod
    def counter_label():
        label = QLabel("Calculando...")
        label.setStyleSheet("font-size: 18px; font-weight: bold;")
        return label

    def refresh_status(self):
        refresh_folder_tabs(self)
        config = load_config()
        try:
            prepare_directories(config)
            pending = list_xlsx(config.input_dir)
            processed = list_xlsx(config.processed_dir)
            audits = list_audit_logs(config.log_dir)
            inspections = {
                path: inspect_excel(path)
                for path in pending
            }
            self.inspections = inspections
            self.load_pending(pending, inspections)
            self.load_simple_files(self.processed_table, processed)
            self.load_audits(audits)

            latest = select_latest_file(pending)
            latest_info = inspections.get(latest) if latest else None
            self.latest_valid = bool(latest_info and latest_info["valid"])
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
            self.processed_label.setText(
                f"{len(processed)} archivos procesados"
            )
            self.audit_label.setText(
                f"{len(audits)} archivos de auditoría"
            )
            self.multiple_warning.setVisible(len(pending) > 1)
            self.pending_detail.setText(
                self.latest_detail(latest_info) if latest_info else ""
            )
            self.tabs.setTabText(0, f"Pendientes ({len(pending)})")
            self.tabs.setTabText(1, f"Procesados ({len(processed)})")
            self.tabs.setTabText(2, f"Auditoría ({len(audits)})")
        except Exception as exc:
            self.inspections = {}
            self.latest_valid = False
            self.automation_ready = False
            self.pending_label.setText("No disponible")
            self.processed_label.setText("No disponible")
            self.audit_label.setText("No disponible")
            print(f"Error preparando Crear Alumnos SMILE: {exc}")
        self.update_action_buttons()

    def load_pending(self, files, inspections):
        self.pending_table.setRowCount(0)
        for path in files:
            info = inspections[path]
            row = self.pending_table.rowCount()
            self.pending_table.insertRow(row)
            self.set_path_item(self.pending_table, row, path)
            self.pending_table.setItem(
                row,
                1,
                QTableWidgetItem(
                    str(info["students"])
                    if info["classification"] != INCOMPATIBLE
                    else "--"
                ),
            )
            status = QTableWidgetItem(info["status"])
            details = []
            if info.get("error"):
                details.append(info["error"])
            if info.get("issues"):
                details.append(
                    f'{len(info["issues"])} registros con problemas.'
                )
            if details:
                status.setToolTip("\n".join(details))
            self.pending_table.setItem(row, 2, status)

    @staticmethod
    def latest_detail(info):
        details = []
        if info["classification"] == REQUIERE_PREPARACION:
            details.append(
                "El archivo más reciente requiere preparación antes de ejecutar."
            )
        elif info["classification"] == INCOMPATIBLE:
            details.append(
                "El archivo más reciente tiene un formato incompatible."
            )
        elif not info["students"]:
            details.append("El archivo más reciente no contiene alumnos.")
        if info.get("issues"):
            details.append(
                f'{info["students"]} alumnos detectados · '
                f'{len(info["issues"])} registros con problemas.'
            )
        if info.get("error"):
            details.append(info["error"])
        return " ".join(details)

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
                format_modified(path),
                summary["records"],
                summary["created"],
                summary["duplicates"],
                summary["errors"],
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
        pending_selected = bool(
            self.pending_table.selectionModel().selectedRows()
        )
        processed_selected = bool(
            self.processed_table.selectionModel().selectedRows()
        )
        audit_selected = bool(
            self.audit_table.selectionModel().selectedRows()
        )
        selected_info = self.selected_pending_info()
        self.pending_open_button.setEnabled(pending_selected)
        self.pending_remove_button.setEnabled(
            pending_selected and not self.execution_active
        )
        self.prepare_button.setEnabled(
            bool(
                selected_info
                and selected_info["classification"]
                == REQUIERE_PREPARACION
                and not self.execution_active
            )
        )
        self.problems_button.setEnabled(
            bool(selected_info and selected_info.get("issues"))
        )
        self.add_button.setEnabled(not self.execution_active)
        self.drop_zone.setEnabled(not self.execution_active)
        self.level_combo.setEnabled(not self.execution_active)
        self.processed_open_button.setEnabled(processed_selected)
        self.processed_delete_button.setEnabled(
            processed_selected and not self.execution_active
        )
        self.processed_clean_button.setEnabled(
            self.processed_table.rowCount() > 0
            and not self.execution_active
        )
        self.audit_open_button.setEnabled(audit_selected)
        self.execute_button.setEnabled(
            self.latest_valid
            and self.automation_ready
            and bool(self.level_combo.currentText())
            and not self.execution_active
        )

    def set_execution_active(self, active):
        set_folder_tabs_busy(self, active)
        self.execution_active = bool(active)
        self.update_action_buttons()

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Agregar Excel de alumnos",
            "",
            "Archivos Excel (*.xlsx)",
        )
        if files:
            self.add_files(files)

    def add_files(self, files):
        if self.execution_active:
            return
        result = add_input_files(files)
        self._managed_inputs.update(
            str(Path(path).resolve()) for path in result["added_paths"]
        )
        self.refresh_status()
        message = (
            f'{result["added"]} agregados · '
            f'{result["duplicates"]} duplicados · '
            f'{result["invalid"]} no compatibles · '
            f'{result["errors"]} con error.'
        )
        method = (
            QMessageBox.warning
            if result["duplicates"] or result["invalid"] or result["errors"]
            else QMessageBox.information
        )
        method(self, "Agregar Excel", message)

    def selected_pending_info(self):
        rows = self.pending_table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.pending_table.item(rows[0].row(), 0)
        if not item:
            return None
        return self.inspections.get(
            Path(item.data(Qt.ItemDataRole.UserRole))
        )

    def show_excel_help(self):
        QMessageBox.information(
            self,
            "¿Cómo debe ser el Excel?",
            (
                "Formato: .xlsx\n\n"
                "Columnas requeridas:\n"
                "RUT | NOMBRE | PATERNO | MATERNO\n\n"
                "Ejemplo:\n"
                "12.345.678-9 | Felipe Andrés | Silva | Fraile\n"
                "18.765.432-K | María José | Pérez | Soto\n\n"
                "RUT y NOMBRE son obligatorios. PATERNO y MATERNO deben "
                "existir como columnas. No se necesita Género ni Nivel. "
                "Los encabezados pueden estar dentro de las primeras 30 "
                "filas. Al agregarlo, OpsDesk copia el archivo y no modifica "
                "el original."
            ),
        )

    def create_excel_template(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Crear plantilla de alumnos",
            "Plantilla_Alumnos_SMILE.xlsx",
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
            QMessageBox.warning(
                self, "Crear plantilla", "No fue posible crear la plantilla."
            )
            print(f"Error creando plantilla de alumnos: {exc}")
            return
        QMessageBox.information(
            self,
            "Crear plantilla",
            f"La plantilla fue creada correctamente.\n\n{destination}",
        )

    def prepare_selected_excel(self):
        path = self.selected_path(self.pending_table, "Preparar Excel")
        if not path:
            return
        info = self.inspections.get(path)
        if not info or info["classification"] != REQUIERE_PREPARACION:
            QMessageBox.information(
                self,
                "Preparar Excel",
                "El archivo seleccionado no requiere preparación automática.",
            )
            return

        mapping = "\n".join(
            f'{info["mapping"][target]["source"]}  →  {target}'
            for target in ("RUT", "NOMBRE", "PATERNO", "MATERNO")
        )
        problems = (
            "\n".join(
                f'Fila {issue["row"]}: {issue["problem"]}'
                for issue in info["issues"][:8]
            )
            if info["issues"]
            else "No se detectaron problemas de registros."
        )
        if len(info["issues"]) > 8:
            problems += f'\n… y {len(info["issues"]) - 8} problemas más.'
        if not self.confirm(
            "Preparar Excel",
            (
                f"Archivo:\n{path.name}\n\n"
                f'Registros detectados: {info["students"]}\n\n'
                f"Mapeo detectado:\n{mapping}\n\n"
                f"Problemas encontrados:\n{problems}\n\n"
                "La preparación no completará datos faltantes."
            ),
            "Preparar Excel",
        ):
            return

        config = load_config()
        try:
            result = prepare_excel(path, config.input_dir)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Preparar Excel",
                "No fue posible preparar el archivo. El original no fue modificado.",
            )
            print(f"Error preparando Excel de alumnos: {exc}")
            self.refresh_status()
            return

        managed_key = str(path.resolve())
        source_removed = False
        if managed_key in self._managed_inputs:
            deletion = delete_xlsx_file(path, config.input_dir)
            source_removed = deletion["deleted"]
            if source_removed:
                self._managed_inputs.discard(managed_key)
        self._managed_inputs.add(str(result["path"].resolve()))
        self.refresh_status()
        note = (
            "La copia no preparada de Entrada fue retirada."
            if source_removed
            else "La fuente se conservó porque OpsDesk no puede confirmar cómo llegó a Entrada."
        )
        QMessageBox.information(
            self,
            "Preparar Excel",
            f'Archivo preparado:\n{result["path"].name}\n\n{note}',
        )

    def show_selected_problems(self):
        info = self.selected_pending_info()
        if not info or not info.get("issues"):
            QMessageBox.information(
                self, "Problemas del Excel", "No se detectaron problemas."
            )
            return
        text = "\n".join(
            f'Fila {issue["row"]}: {issue["problem"]}'
            for issue in info["issues"]
        )
        QMessageBox.warning(self, "Problemas del Excel", text)

    def selected_path(self, table, title):
        rows = table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(
                self, title, "Selecciona un archivo."
            )
            return None
        item = table.item(rows[0].row(), 0)
        return Path(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def open_selected(self, table, title):
        path = self.selected_path(table, title)
        if not path:
            return
        if not path.is_file():
            QMessageBox.warning(
                self,
                title,
                "El archivo ya no existe. La lista será actualizada.",
            )
            self.refresh_status()
            return
        try:
            os.startfile(path)
        except OSError as exc:
            QMessageBox.warning(
                self, title, "No fue posible abrir el archivo."
            )
            print(f"Error abriendo archivo de alumnos: {exc}")

    def remove_pending(self):
        path = self.selected_path(self.pending_table, "Pendientes")
        if not path:
            return
        if not self.confirm(
            "Quitar Excel pendiente",
            f"¿Deseas quitar este Excel de Pendientes?\n\n{path.name}",
            "Quitar",
        ):
            return
        config = load_config()
        result = delete_xlsx_file(path, config.input_dir)
        self.refresh_status()
        self.show_delete_result(result, "Quitar Excel pendiente")

    def delete_processed(self):
        path = self.selected_path(self.processed_table, "Procesados")
        if not path:
            return
        if not self.confirm(
            "Eliminar Excel procesado",
            (
                f"Se eliminará únicamente el archivo:\n\n{path.name}\n\n"
                "El historial y las auditorías se conservarán."
            ),
            "Eliminar",
        ):
            return
        config = load_config()
        result = delete_xlsx_file(path, config.processed_dir)
        self.refresh_status()
        self.show_delete_result(result, "Eliminar Excel procesado")

    def clean_processed(self):
        config = load_config()
        files = list_xlsx(config.processed_dir)
        if not files:
            self.refresh_status()
            return
        if not self.confirm(
            "Limpiar procesados",
            (
                "Se eliminarán todos los Excel almacenados en Procesados.\n\n"
                f"Se eliminarán {len(files)} archivos.\n\n"
                "El historial y las auditorías se conservarán."
            ),
            "Limpiar",
        ):
            return
        result = clean_xlsx_files(config.processed_dir)
        self.refresh_status()
        if result["failed"]:
            QMessageBox.warning(
                self,
                "Limpiar procesados",
                (
                    f'Se eliminaron {result["deleted"]} archivos.\n'
                    f'{result["failed"]} no pudieron eliminarse.'
                ),
            )
        else:
            QMessageBox.information(
                self,
                "Limpiar procesados",
                f'Se eliminaron {result["deleted"]} archivos procesados.',
            )

    def show_delete_result(self, result, title):
        if result["status"] == "deleted":
            QMessageBox.information(
                self, title, "El archivo fue eliminado correctamente."
            )
        elif result["status"] == "missing":
            QMessageBox.information(
                self, title, "El archivo ya no existe."
            )
        else:
            QMessageBox.warning(
                self,
                title,
                "No fue posible eliminar el archivo. Comprueba que no esté "
                "abierto e inténtalo nuevamente.",
            )
            if result.get("error"):
                print(f'Error eliminando {result["path"]}: {result["error"]}')

    def confirm(self, title, message, action_text):
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle(title)
        dialog.setText(message)
        cancel = dialog.addButton(
            "Cancelar", QMessageBox.ButtonRole.RejectRole
        )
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
            print(f"Error abriendo auditoría: {exc}")

    @staticmethod
    def destructive_style():
        return (
            "QPushButton { color: #a12622; border: 1px solid #d7a6a3;"
            "border-radius: 4px; padding: 5px 10px; }"
            "QPushButton:hover { background-color: #fbeeed; }"
            "QPushButton:disabled { color: #9a9a9a;"
            "border-color: #d8d8d8; background-color: #f4f4f4; }"
        )
