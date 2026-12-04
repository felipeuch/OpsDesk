import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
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

from modules.smile_treatments.automation import (
    APLICACIONES,
    SEGUN_EXCEL,
    es_asignatura_laboratorio,
    INCOMPATIBLE,
    add_input_files,
    clean_xlsx_files,
    create_template,
    delete_audit_files,
    delete_xlsx_file,
    format_modified,
    inspect_excel,
    is_automation_available,
    list_audit_logs,
    list_xlsx,
    prepare_directories,
    read_audit_summary,
    select_latest_file,
)
from modules.smile_treatments.config import load_config
from ui.dialogs.confirm_list_dialog import ConfirmListDialog
from ui.theme import set_button_role
from ui.widgets.excel_drop_zone import ExcelDropZone
from ui.widgets.folder_files_tab import (
    DeleteButtons,
    add_folder_tab,
    refresh_folder_tabs,
    set_folder_tabs_busy,
)


class SmileTreatmentsCreatePage(QWidget):
    back_requested = Signal()
    # Emite (ruta del Excel, aplicación, crear duplicados), ya confirmados.
    execute_requested = Signal(str, str, bool)

    def __init__(self):
        super().__init__()
        self.execution_active = False
        self.automation_ready = False
        self.latest_path = None
        self.latest_info = None
        self.inspections = {}
        self.build_ui()

    # ------------------------------------------------------------------
    # Construcción
    # ------------------------------------------------------------------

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

        title = QLabel("Crear Tratamientos SMILE")
        title.setProperty("role", "pageTitle")
        description = QLabel(
            "Crea tratamientos en SMILE Administrador (Trabajos → "
            "Tratamientos) desde un Excel con ASIGNATURA, DESCRIPCION y "
            "COSTO. La disciplina se completa igual que la asignatura."
        )
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        status_row = QHBoxLayout()
        self.automation_status = QLabel("Comprobando automatización...")
        self.automation_status.setStyleSheet("font-weight: bold;")
        status_row.addWidget(self.automation_status)
        status_row.addStretch()
        help_button = QPushButton("¿Cómo debe ser el Excel?")
        template_button = QPushButton("Crear plantilla")
        help_button.clicked.connect(self.show_excel_help)
        template_button.clicked.connect(self.create_excel_template)
        status_row.addWidget(help_button)
        status_row.addWidget(template_button)
        layout.addLayout(status_row)

        options_row = QHBoxLayout()
        application_label = QLabel("Aplicación")
        application_label.setStyleSheet("font-weight: bold;")
        self.application_combo = QComboBox()
        self.application_combo.addItem("::Seleccione::", "")
        for name in APLICACIONES:
            self.application_combo.addItem(name, name)
        self.application_combo.addItem(
            "Según el Excel (columna APLICACION)", SEGUN_EXCEL
        )
        self.application_combo.setMinimumWidth(260)
        self.application_combo.currentIndexChanged.connect(
            lambda *_: self.update_action_buttons()
        )
        self.duplicates_check = QCheckBox(
            "Crear aunque ya exista uno con la misma descripción"
        )
        self.duplicates_check.setToolTip(
            "Sin marcar (recomendado): si la descripción ya existe en SMILE, "
            "no se crea y se informa su código."
        )
        options_row.addWidget(application_label)
        options_row.addWidget(self.application_combo)
        options_row.addSpacing(24)
        options_row.addWidget(self.duplicates_check)
        options_row.addStretch()
        layout.addLayout(options_row)


        self.tabs = QTabWidget()
        self.pending_table = self.create_table(["Archivo", "Tratamientos", "Estado"])
        self.processed_table = self.create_table(["Archivo", "Fecha"])
        self.audit_table = self.create_table(
            ["Auditoría", "Fecha", "Registros", "Creados", "Ya existían", "Errores"]
        )
        self.build_pending_tab()
        self.build_processed_tab()
        self.build_audit_tab()
        layout.addWidget(self.tabs, 1)

        execute_row = QHBoxLayout()
        execute_row.addStretch()
        self.execute_button = QPushButton("Crear tratamientos")
        self.execute_button.setMinimumSize(180, 42)
        set_button_role(self.execute_button, "destructive")
        self.execute_button.clicked.connect(self.request_execution)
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
        self.multiple_warning.setStyleSheet("color: #8a4b08; font-weight: bold;")
        self.drop_zone = ExcelDropZone(
            title="Arrastra aquí el Excel de tratamientos"
        )
        self.drop_zone.files_dropped.connect(self.add_files)
        layout.addWidget(self.pending_label)
        layout.addWidget(self.multiple_warning)
        layout.addWidget(self.pending_detail)
        layout.addWidget(self.drop_zone)
        layout.addWidget(self.pending_table)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("+ Agregar Excel")
        self.problems_button = QPushButton("Ver problemas")
        self.pending_open_button = QPushButton("Abrir")
        self.pending_remove_button = QPushButton("Quitar")
        refresh_button = QPushButton("Actualizar")
        self.add_button.clicked.connect(self.choose_files)
        self.problems_button.clicked.connect(self.show_selected_problems)
        self.pending_open_button.clicked.connect(
            lambda: self.open_selected(self.pending_table, "Pendientes")
        )
        self.pending_remove_button.clicked.connect(self.remove_pending)
        refresh_button.clicked.connect(self.refresh_status)
        self.pending_table.itemSelectionChanged.connect(self.update_action_buttons)
        for button in (
            self.add_button,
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
        self.processed_table.itemSelectionChanged.connect(self.update_action_buttons)
        for button in (
            self.processed_open_button,
            self.processed_delete_button,
            self.processed_clean_button,
            refresh_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        for button in (self.processed_delete_button, self.processed_clean_button):
            button.setProperty("role", "destructive")
        self.tabs.addTab(tab, "Procesados (0)")

    def build_audit_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.audit_label = self.counter_label()
        layout.addWidget(self.audit_label)
        layout.addWidget(self.audit_table)
        buttons = QHBoxLayout()
        self.audit_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.audit_table.setToolTip(
            "Usa Ctrl o Mayús para seleccionar varias auditorías."
        )
        self.audit_open_button = QPushButton("Abrir CSV")
        self.audit_delete_button = QPushButton("Eliminar seleccionadas")
        self.audit_clean_button = QPushButton("Limpiar auditorías")
        refresh_button = QPushButton("Actualizar")
        self.audit_open_button.clicked.connect(
            lambda: self.open_selected(self.audit_table, "Auditoría")
        )
        self.audit_delete_button.clicked.connect(self.delete_selected_audits)
        self.audit_clean_button.clicked.connect(self.clean_audits)
        refresh_button.clicked.connect(self.refresh_status)
        self.audit_table.itemSelectionChanged.connect(self.update_action_buttons)
        for button in (self.audit_delete_button, self.audit_clean_button):
            button.setProperty("role", "destructive")
        buttons.addWidget(self.audit_open_button)
        buttons.addWidget(self.audit_delete_button)
        buttons.addWidget(self.audit_clean_button)
        buttons.addWidget(refresh_button)
        buttons.addStretch()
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
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        return table

    @staticmethod
    def counter_label():
        label = QLabel("Calculando...")
        label.setStyleSheet("font-size: 18px; font-weight: bold;")
        return label

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------

    def refresh_status(self):
        refresh_folder_tabs(self)
        config = load_config()
        try:
            prepare_directories(config)
            pending = list_xlsx(config.input_dir)
            processed = list_xlsx(config.processed_dir)
            audits = list_audit_logs(config.log_dir)
            self.inspections = {path: inspect_excel(path) for path in pending}
            self.load_pending(pending)
            self.load_simple_files(self.processed_table, processed)
            self.load_audits(audits)

            self.latest_path = select_latest_file(pending)
            self.latest_info = (
                self.inspections.get(self.latest_path) if self.latest_path else None
            )
            self.automation_ready = is_automation_available()
            self.automation_status.setText(
                "✓ Chromium y automatización disponibles"
                if self.automation_ready
                else "✕ Chromium o automatización no disponibles"
            )
            pending_text = f"{len(pending)} archivos pendientes"
            if self.latest_path:
                pending_text += f" · próximo: {self.latest_path.name}"
            self.pending_label.setText(pending_text)
            self.processed_label.setText(f"{len(processed)} archivos procesados")
            self.audit_label.setText(f"{len(audits)} archivos de auditoría")
            self.multiple_warning.setVisible(len(pending) > 1)
            self.pending_detail.setText(self.latest_detail(self.latest_info))
            self.tabs.setTabText(0, f"Pendientes ({len(pending)})")
            self.tabs.setTabText(1, f"Procesados ({len(processed)})")
            self.tabs.setTabText(2, f"Auditoría ({len(audits)})")
        except Exception as exc:
            self.inspections = {}
            self.latest_path = None
            self.latest_info = None
            self.automation_ready = False
            self.pending_label.setText("No disponible")
            self.processed_label.setText("No disponible")
            self.audit_label.setText("No disponible")
            print(f"Error preparando Crear Tratamientos SMILE: {exc}")
        self.update_action_buttons()

    @property
    def latest_valid(self):
        return bool(self.latest_info and self.latest_info["valid"])

    def load_pending(self, files):
        self.pending_table.setRowCount(0)
        for path in files:
            info = self.inspections[path]
            row = self.pending_table.rowCount()
            self.pending_table.insertRow(row)
            self.set_path_item(self.pending_table, row, path)
            self.pending_table.setItem(
                row,
                1,
                QTableWidgetItem(
                    str(info["treatments"])
                    if info["classification"] != INCOMPATIBLE
                    else "--"
                ),
            )
            status = QTableWidgetItem(info["status"])
            details = []
            if info.get("error"):
                details.append(info["error"])
            if info.get("issues"):
                details.append(f'{len(info["issues"])} filas con problemas.')
            if details:
                status.setToolTip("\n".join(details))
            self.pending_table.setItem(row, 2, status)

    @staticmethod
    def latest_detail(info):
        if not info:
            return ""
        details = []
        if info["classification"] == INCOMPATIBLE:
            details.append("El archivo más reciente tiene un formato incompatible.")
        if info.get("issues"):
            details.append(
                f'{info["treatments"]} tratamientos válidos · '
                f'{len(info["issues"])} filas con problemas que se omitirán.'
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
                summary["existing"],
                summary["errors"],
            )
            for column, value in enumerate(values, start=1):
                self.audit_table.setItem(row, column, QTableWidgetItem(str(value)))

    @staticmethod
    def set_path_item(table, row, path):
        item = QTableWidgetItem(path.name)
        item.setToolTip(path.name)
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        table.setItem(row, 0, item)

    def update_action_buttons(self):
        pending_selected = bool(self.pending_table.selectionModel().selectedRows())
        processed_selected = bool(self.processed_table.selectionModel().selectedRows())
        audit_selected = len(self.audit_table.selectionModel().selectedRows())
        selected_info = self.selected_pending_info()
        self.pending_open_button.setEnabled(pending_selected)
        self.pending_remove_button.setEnabled(pending_selected and not self.execution_active)
        self.problems_button.setEnabled(bool(selected_info and selected_info.get("issues")))
        self.add_button.setEnabled(not self.execution_active)
        self.drop_zone.setEnabled(not self.execution_active)
        self.processed_open_button.setEnabled(processed_selected)
        self.processed_delete_button.setEnabled(
            processed_selected and not self.execution_active
        )
        self.processed_clean_button.setEnabled(
            self.processed_table.rowCount() > 0 and not self.execution_active
        )
        self.audit_open_button.setEnabled(audit_selected == 1)
        self.audit_delete_button.setEnabled(
            audit_selected > 0 and not self.execution_active
        )
        self.audit_delete_button.setText(
            f"Eliminar seleccionadas ({audit_selected})"
            if audit_selected > 1
            else "Eliminar seleccionada"
        )
        self.audit_clean_button.setEnabled(
            self.audit_table.rowCount() > 0 and not self.execution_active
        )
        self.execute_button.setEnabled(
            self.latest_valid
            and self.automation_ready
            and bool(self.application_combo.currentData())
            and not self.execution_active
        )
        self.application_combo.setEnabled(not self.execution_active)
        self.duplicates_check.setEnabled(not self.execution_active)

    def set_execution_active(self, active):
        set_folder_tabs_busy(self, active)
        self.execution_active = bool(active)
        self.update_action_buttons()

    # ------------------------------------------------------------------
    # Ejecución
    # ------------------------------------------------------------------

    def request_execution(self):
        self.refresh_status()
        if not self.latest_valid or self.execution_active:
            return
        application = self.application_combo.currentData()
        if not application:
            QMessageBox.information(self, "Crear tratamientos", "Elige la aplicación.")
            return
        if application == SEGUN_EXCEL and not self.latest_info.get("has_application"):
            QMessageBox.warning(
                self,
                "Crear tratamientos",
                "El Excel no tiene columna APLICACION. Elige una aplicación fija.",
            )
            return
        records = self.latest_info["records"]
        skipped = len(self.latest_info.get("issues", []))
        duplicates = self.duplicates_check.isChecked()
        application_text = self.application_combo.currentText()

        def line(record):
            app = record["application"] if application == SEGUN_EXCEL else application
            lab = ""
            if es_asignatura_laboratorio(record["subject"]):
                lab = record["lab_work"] or "sin «Lleva laboratorio»"
            cost = f'{record["cost"]:,}'.replace(",", ".")
            return (
                f'{record["description"]}  ·  {record["subject"]}  ·  '
                f'{app or "SIN APLICACION"}  ·  ${cost}'
                + (f"  ·  Lab: {lab}" if lab else "")
            )

        dialog = ConfirmListDialog(
            "Confirmar creación de tratamientos",
            f"Se crearán hasta {len(records)} tratamientos en SMILE",
            (
                f"Archivo: {self.latest_path.name}\n"
                f"Aplicación: {application_text}\n"
                + (
                    "Se crearán aunque ya exista uno con la misma descripción.\n"
                    if duplicates
                    else "Los que ya existan con la misma descripción NO se crearán.\n"
                )
            ),
            [line(record) for record in records],
            f"Crear {len(records)}",
            note=(
                f"{skipped} filas del Excel se omitirán. Puedes verlas en "
                "«Ver problemas»."
                if skipped
                else ""
            ),
            parent=self,
        )
        dialog.resize(820, 600)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted:
            self.execute_requested.emit(str(self.latest_path), application, duplicates)

    # ------------------------------------------------------------------
    # Archivos
    # ------------------------------------------------------------------

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Agregar Excel de tratamientos", "", "Archivos Excel (*.xlsx)"
        )
        if files:
            self.add_files(files)

    def add_files(self, files):
        if self.execution_active:
            return
        result = add_input_files(files, load_config())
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
        return self.inspections.get(Path(item.data(Qt.ItemDataRole.UserRole)))

    def show_excel_help(self):
        QMessageBox.information(
            self,
            "¿Cómo debe ser el Excel?",
            (
                "Formato: .xlsx\n\n"
                "Columnas requeridas:\n"
                "ASIGNATURA · DESCRIPCION · COSTO (o COSTO 2026, PRECIO)\n\n"
                "Opcionales:\n"
                "APLICACION (CARA, GENERAL, PIEZA, SECCION, ENTRE DIENTES)\n"
                "TRABAJO LABORATORIO\n\n"
                "Con asignatura SERVICIO DE LABORATORIO: si la fila trae "
                "TRABAJO LABORATORIO se marca «Lleva laboratorio» y se agrega; "
                "si no, se crea sin el check (SMILE no lo guarda sin un "
                "trabajo) y se avisa al final.\n\n"
                "El COSTO va como número entero (4500); si viene con puntos "
                "(4.500) también se entiende. La disciplina se elige con el "
                "mismo nombre de la asignatura. La aplicación se elige en "
                "esta pantalla, o «Según el Excel» para usar la columna."
            ),
        )

    def create_excel_template(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Crear plantilla de tratamientos",
            "Plantilla_Crear_Tratamientos_SMILE.xlsx",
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
            QMessageBox.warning(self, "Crear plantilla", "No fue posible crear la plantilla.")
            print(f"Error creando plantilla de tratamientos: {exc}")
            return
        QMessageBox.information(
            self,
            "Crear plantilla",
            f"La plantilla fue creada correctamente.\n\n{destination}",
        )

    def show_selected_problems(self):
        info = self.selected_pending_info()
        if not info or not info.get("issues"):
            QMessageBox.information(self, "Problemas del Excel", "No se detectaron problemas.")
            return
        text = "\n".join(
            f'Fila {issue["row"]} ({issue["description"]}): {issue["problem"]}'
            for issue in info["issues"]
        )
        QMessageBox.warning(self, "Problemas del Excel", text)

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
            print(f"Error abriendo archivo: {exc}")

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
        result = delete_xlsx_file(path, load_config().input_dir)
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
        result = delete_xlsx_file(path, load_config().processed_dir)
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
                f'Se eliminaron {result["deleted"]} archivos.\n'
                f'{result["failed"]} no pudieron eliminarse.',
            )
        else:
            QMessageBox.information(
                self,
                "Limpiar procesados",
                f'Se eliminaron {result["deleted"]} archivos procesados.',
            )

    def selected_paths(self, table):
        paths = []
        for index in table.selectionModel().selectedRows():
            item = table.item(index.row(), 0)
            if item:
                paths.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        return paths

    def delete_selected_audits(self):
        paths = self.selected_paths(self.audit_table)
        if not paths:
            return
        names = "\n".join(path.name for path in paths[:10])
        if len(paths) > 10:
            names += f"\n… y {len(paths) - 10} más"
        if not self.confirm(
            "Eliminar auditorías",
            (
                f"Se eliminarán {len(paths)} archivos de auditoría:\n\n"
                f"{names}\n\nEl historial de ejecuciones se conserva."
            ),
            "Eliminar",
        ):
            return
        result = delete_audit_files(paths, load_config().log_dir)
        self.refresh_status()
        self.show_bulk_result("Eliminar auditorías", result)

    def clean_audits(self):
        config = load_config()
        files = list_audit_logs(config.log_dir)
        if not files:
            self.refresh_status()
            return
        if not self.confirm(
            "Limpiar auditorías",
            (
                f"Se eliminarán las {len(files)} auditorías de esta "
                "automatización.\n\nEl historial de ejecuciones se conserva."
            ),
            "Limpiar",
        ):
            return
        result = delete_audit_files(files, config.log_dir)
        self.refresh_status()
        self.show_bulk_result("Limpiar auditorías", result)

    def show_bulk_result(self, title, result):
        if result["failed"]:
            QMessageBox.warning(
                self,
                title,
                f'Se eliminaron {result["deleted"]} archivos.\n'
                f'{result["failed"]} no pudieron eliminarse; comprueba que '
                "no estén abiertos en Excel.",
            )
        else:
            QMessageBox.information(
                self, title, f'Se eliminaron {result["deleted"]} archivos.'
            )

    def show_delete_result(self, result, title):
        if result["status"] == "deleted":
            QMessageBox.information(self, title, "El archivo fue eliminado correctamente.")
        elif result["status"] == "missing":
            QMessageBox.information(self, title, "El archivo ya no existe.")
        else:
            QMessageBox.warning(
                self,
                title,
                "No fue posible eliminar el archivo. Comprueba que no esté "
                "abierto e inténtalo nuevamente.",
            )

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

    @staticmethod
    def open_audit(path, parent=None):
        if not path or not Path(path).is_file():
            QMessageBox.warning(parent, "Auditoría", "La auditoría ya no está disponible.")
            return
        try:
            os.startfile(path)
        except OSError as exc:
            QMessageBox.warning(parent, "Auditoría", "No fue posible abrir la auditoría.")
            print(f"Error abriendo auditoría: {exc}")
