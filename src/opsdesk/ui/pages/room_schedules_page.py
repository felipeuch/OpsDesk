import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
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

from modules.room_schedules.automation import (
    add_input_files,
    clean_xlsx_files,
    delete_xlsx_file,
    get_input_files,
    is_excel_available,
    list_xlsx,
    prepare_directories,
    select_latest_input,
)
from modules.room_schedules.config import load_config
from ui.widgets.folder_files_tab import (
    DeleteButtons,
    add_folder_tab,
    refresh_folder_tabs,
    set_folder_tabs_busy,
)


class ExcelDropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("excelDropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(72)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 8, 15, 8)
        layout.setSpacing(3)

        title = QLabel("Arrastra tu reporte Excel aquí")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "font-size: 15px; font-weight: bold; border: none;"
        )
        detail = QLabel('o usa "+ Agregar Excel"')
        detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        detail.setStyleSheet("color: #666666; border: none;")
        layout.addWidget(title)
        layout.addWidget(detail)
        self.set_drag_active(False)

    def set_drag_active(self, active):
        color = "#0f766e" if active else "#bbc4ce"
        background = "#e7f4f2" if active else "#f8fafb"
        self.setStyleSheet(
            "QFrame#excelDropZone {"
            f"border: 2px dashed {color};"
            "border-radius: 6px;"
            f"background-color: {background};"
            "}"
        )

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self.set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.set_drag_active(False)
        event.accept()

    def dropEvent(self, event):
        self.set_drag_active(False)
        if not event.mimeData().hasUrls():
            event.ignore()
            return

        self.files_dropped.emit(
            [url.toLocalFile() for url in event.mimeData().urls()]
        )
        event.acceptProposedAction()


class RoomSchedulesPage(QWidget):
    back_requested = Signal()
    generate_requested = Signal()

    def __init__(self):
        super().__init__()
        self.execution_active = False
        self.excel_ready = False
        self.template_ready = False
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

        title = QLabel("Horarios de Salas")
        title.setProperty("role", "pageTitle")
        description = QLabel(
            "Genera el horario semanal de salas a partir del reporte original."
        )
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        status_card = QFrame()
        status_card.setObjectName("statusCard")
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(14, 10, 14, 10)
        status_layout.setSpacing(20)
        status_title = QLabel("Estado del módulo")
        status_title.setStyleSheet("font-weight: bold; border: none;")
        self.excel_status = QLabel("○ Microsoft Excel")
        self.template_status = QLabel("○ Plantilla")
        self.excel_status.setStyleSheet("border: none;")
        self.template_status.setStyleSheet("border: none;")
        status_layout.addWidget(status_title)
        status_layout.addWidget(self.excel_status)
        status_layout.addWidget(self.template_status)
        status_layout.addStretch()
        layout.addWidget(status_card)

        self.tabs = QTabWidget()
        self.pending_table = self.create_table()
        self.generated_table = self.create_table()
        self.processed_table = self.create_table()

        pending_tab = QWidget()
        pending_layout = QVBoxLayout(pending_tab)
        self.pending_label = self.create_counter_label()
        self.multiple_files_warning = QLabel(
            "Hay varios reportes pendientes. Se procesará el más reciente."
        )
        self.multiple_files_warning.setStyleSheet(
            "color: #8a4b08; font-weight: bold;"
        )
        self.drop_zone = ExcelDropZone()
        self.drop_zone.files_dropped.connect(self.add_files)
        pending_layout.addWidget(self.pending_label)
        pending_layout.addWidget(self.multiple_files_warning)
        pending_layout.addWidget(self.drop_zone)
        pending_layout.addWidget(self.pending_table)

        pending_buttons = QHBoxLayout()
        self.add_input_button = QPushButton("+ Agregar Excel")
        self.pending_open_button = QPushButton("Abrir")
        self.pending_remove_button = QPushButton("Quitar")
        pending_refresh_button = QPushButton("Actualizar")
        self.add_input_button.clicked.connect(self.choose_files)
        self.pending_open_button.clicked.connect(
            lambda: self.open_selected(
                self.pending_table,
                "Reportes pendientes",
            )
        )
        self.pending_remove_button.clicked.connect(self.remove_selected)
        pending_refresh_button.clicked.connect(self.refresh_status)
        self.pending_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        for button in (
            self.add_input_button,
            self.pending_open_button,
            self.pending_remove_button,
            pending_refresh_button,
        ):
            pending_buttons.addWidget(button)
        pending_buttons.addStretch()
        pending_layout.addLayout(pending_buttons)

        generated_tab = QWidget()
        generated_layout = QVBoxLayout(generated_tab)
        self.generated_label = self.create_counter_label()
        generated_layout.addWidget(self.generated_label)
        generated_layout.addWidget(self.generated_table)
        generated_buttons = QHBoxLayout()
        self.generated_open_button = QPushButton("Abrir")
        self.generated_delete_button = QPushButton("Eliminar")
        self.generated_clean_button = QPushButton("Limpiar generados")
        generated_refresh_button = QPushButton("Actualizar")
        self.generated_open_button.clicked.connect(
            lambda: self.open_selected(
                self.generated_table,
                "Horarios generados",
            )
        )
        self.generated_delete_button.clicked.connect(
            self.delete_generated
        )
        self.generated_clean_button.clicked.connect(
            self.clean_generated
        )
        generated_refresh_button.clicked.connect(self.refresh_status)
        self.generated_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        generated_buttons.addWidget(self.generated_open_button)
        generated_buttons.addWidget(self.generated_delete_button)
        generated_buttons.addWidget(self.generated_clean_button)
        generated_buttons.addWidget(generated_refresh_button)
        generated_buttons.addStretch()
        generated_layout.addLayout(generated_buttons)

        processed_tab = QWidget()
        processed_layout = QVBoxLayout(processed_tab)
        self.processed_label = self.create_counter_label()
        processed_layout.addWidget(self.processed_label)
        processed_layout.addWidget(self.processed_table)
        processed_buttons = QHBoxLayout()
        self.processed_open_button = QPushButton("Abrir")
        self.processed_delete_button = QPushButton("Eliminar")
        self.processed_clean_button = QPushButton("Limpiar procesados")
        processed_refresh_button = QPushButton("Actualizar")
        self.processed_open_button.clicked.connect(
            lambda: self.open_selected(
                self.processed_table,
                "Reportes procesados",
            )
        )
        self.processed_delete_button.clicked.connect(
            self.delete_processed
        )
        self.processed_clean_button.clicked.connect(
            self.clean_processed
        )
        processed_refresh_button.clicked.connect(self.refresh_status)
        self.processed_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        processed_buttons.addWidget(self.processed_open_button)
        processed_buttons.addWidget(self.processed_delete_button)
        processed_buttons.addWidget(self.processed_clean_button)
        processed_buttons.addWidget(processed_refresh_button)
        processed_buttons.addStretch()
        processed_layout.addLayout(processed_buttons)

        for button in (
            self.generated_delete_button,
            self.generated_clean_button,
            self.processed_delete_button,
            self.processed_clean_button,
        ):
            button.setProperty("role", "destructive")

        self.tabs.addTab(pending_tab, "Pendientes (0)")
        self.tabs.addTab(generated_tab, "Generados (0)")
        self.tabs.addTab(processed_tab, "Procesados (0)")
        add_folder_tab(
            self, self.tabs, "Auditoría", lambda: load_config().log_dir,
            description="Registros de cada vez que se generaron horarios.",
        )
        layout.addWidget(self.tabs, 1)

        generate_layout = QHBoxLayout()
        generate_layout.addStretch()
        self.generate_button = QPushButton("Generar horarios")
        self.generate_button.setMinimumWidth(190)
        self.generate_button.setMinimumHeight(42)
        self.generate_button.setProperty("role", "primary")
        self.generate_button.clicked.connect(self.generate_requested.emit)
        generate_layout.addWidget(self.generate_button)
        layout.addLayout(generate_layout)

        self.refresh_status()

    @staticmethod
    def create_counter_label():
        label = QLabel("Calculando...")
        label.setStyleSheet("font-size: 18px; font-weight: bold;")
        return label

    @staticmethod
    def create_table():
        table = QTableWidget(0, 2)
        table.setHorizontalHeaderLabels(["Archivo", "Fecha"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setSortingEnabled(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        return table

    def refresh_status(self):
        refresh_folder_tabs(self)
        try:
            config = load_config()
            prepare_directories(config)
            pending = get_input_files(config)
            generated = list_xlsx(config.output_dir)
            processed = list_xlsx(config.processed_dir)

            self.load_table(self.pending_table, pending)
            self.load_table(self.generated_table, generated)
            self.load_table(self.processed_table, processed)

            self.excel_ready = is_excel_available()
            self.template_ready = config.template_path.is_file()
            self.excel_status.setText(
                "✓ Microsoft Excel disponible"
                if self.excel_ready
                else "✕ Microsoft Excel no disponible"
            )
            self.template_status.setText(
                "✓ Plantilla disponible"
                if self.template_ready
                else "✕ Plantilla no disponible"
            )

            latest = select_latest_input(pending)
            pending_text = f"{len(pending)} reportes pendientes"
            if latest and len(pending) > 1:
                pending_text += f" · próximo: {latest.name}"
            self.pending_label.setText(pending_text)
            self.generated_label.setText(
                f"{len(generated)} horarios generados"
            )
            self.processed_label.setText(
                f"{len(processed)} reportes procesados"
            )
            self.multiple_files_warning.setVisible(len(pending) > 1)
            self.tabs.setTabText(0, f"Pendientes ({len(pending)})")
            self.tabs.setTabText(1, f"Generados ({len(generated)})")
            self.tabs.setTabText(2, f"Procesados ({len(processed)})")
        except Exception as exc:
            self.pending_label.setText("No disponible")
            self.generated_label.setText("No disponible")
            self.processed_label.setText("No disponible")
            self.excel_ready = False
            self.template_ready = False
            print(f"Error preparando Horarios de Salas: {exc}")

        self.update_action_buttons()

    @staticmethod
    def load_table(table, files):
        table.setRowCount(0)
        for path in files:
            row = table.rowCount()
            table.insertRow(row)
            file_item = QTableWidgetItem(path.name)
            file_item.setToolTip(path.name)
            file_item.setData(Qt.ItemDataRole.UserRole, str(path))
            modified = datetime.fromtimestamp(path.stat().st_mtime)
            date_item = QTableWidgetItem(
                modified.strftime("%d/%m/%Y %H:%M")
            )
            table.setItem(row, 0, file_item)
            table.setItem(row, 1, date_item)

    def update_action_buttons(self):
        self.pending_open_button.setEnabled(
            bool(self.pending_table.selectionModel().selectedRows())
        )
        self.pending_remove_button.setEnabled(
            bool(self.pending_table.selectionModel().selectedRows())
            and not self.execution_active
        )
        self.add_input_button.setEnabled(not self.execution_active)
        self.drop_zone.setEnabled(not self.execution_active)
        self.generated_open_button.setEnabled(
            bool(self.generated_table.selectionModel().selectedRows())
        )
        self.generated_delete_button.setEnabled(
            bool(self.generated_table.selectionModel().selectedRows())
            and not self.execution_active
        )
        self.generated_clean_button.setEnabled(
            self.generated_table.rowCount() > 0
            and not self.execution_active
        )
        self.processed_open_button.setEnabled(
            bool(self.processed_table.selectionModel().selectedRows())
        )
        self.processed_delete_button.setEnabled(
            bool(self.processed_table.selectionModel().selectedRows())
            and not self.execution_active
        )
        self.processed_clean_button.setEnabled(
            self.processed_table.rowCount() > 0
            and not self.execution_active
        )
        self.generate_button.setEnabled(
            self.pending_table.rowCount() > 0
            and self.excel_ready
            and self.template_ready
            and not self.execution_active
        )

    def set_execution_active(self, active):
        set_folder_tabs_busy(self, active)
        self.execution_active = bool(active)
        self.update_action_buttons()

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Agregar reporte Excel",
            "",
            "Archivos Excel (*.xlsx)",
        )
        if files:
            self.add_files(files)

    def add_files(self, files):
        if self.execution_active:
            return {
                "received": len(files),
                "added": 0,
                "duplicates": 0,
                "invalid": 0,
                "errors": 0,
            }

        result = add_input_files(files)
        self.refresh_status()

        parts = [
            f'{result["added"]} agregados',
            f'{result["duplicates"]} duplicados',
            f'{result["invalid"]} no compatibles',
            f'{result["errors"]} con error',
        ]
        message = " · ".join(parts) + "."
        if result["duplicates"] or result["invalid"] or result["errors"]:
            QMessageBox.warning(self, "Agregar Excel", message)
        else:
            QMessageBox.information(self, "Agregar Excel", message)
        return result

    def selected_path(self, table, title):
        rows = table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(
                self,
                title,
                "Selecciona un archivo Excel.",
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
            QMessageBox.critical(
                self,
                title,
                "No fue posible abrir el archivo con Microsoft Excel.",
            )
            print(f"Error abriendo Excel: {exc}")

    def remove_selected(self):
        path = self.selected_path(self.pending_table, "Reportes pendientes")
        if not path:
            return

        answer = QMessageBox.question(
            self,
            "Quitar reporte",
            "¿Deseas quitar este reporte de Pendientes?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        config = load_config()
        try:
            if (
                path.parent.resolve() != config.input_dir.resolve()
                or path.suffix.lower() != ".xlsx"
            ):
                raise ValueError("Ruta de Entrada no válida")
            path.unlink()
            self.refresh_status()
        except FileNotFoundError:
            QMessageBox.information(
                self,
                "Quitar reporte",
                "El archivo ya no existe. La lista será actualizada.",
            )
            self.refresh_status()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "Quitar reporte",
                "No fue posible quitar el reporte. Comprueba que no esté abierto.",
            )
            print(f"Error quitando reporte Excel: {exc}")

    def delete_generated(self):
        config = load_config()
        self.delete_managed_file(
            table=self.generated_table,
            directory=config.output_dir,
            selection_title="Horarios generados",
            confirmation_title="Eliminar horario generado",
            description=(
                "Esta acción eliminará únicamente el archivo generado."
            ),
        )

    def delete_processed(self):
        config = load_config()
        self.delete_managed_file(
            table=self.processed_table,
            directory=config.processed_dir,
            selection_title="Reportes procesados",
            confirmation_title="Eliminar reporte procesado",
            description=(
                "Esta acción elimina únicamente el archivo físico procesado."
            ),
        )

    def delete_managed_file(
        self,
        table,
        directory,
        selection_title,
        confirmation_title,
        description,
    ):
        path = self.selected_path(table, selection_title)
        if not path:
            return

        confirmed = self.confirm_destructive_action(
            title=confirmation_title,
            message=(
                "Se eliminará el archivo:\n\n"
                f"{path.name}\n\n"
                f"{description}\n"
                "El historial y los logs de OpsDesk se conservarán.\n\n"
                "¿Deseas continuar?"
            ),
            action_text="Eliminar",
        )
        if not confirmed:
            return

        result = delete_xlsx_file(path, directory)
        self.refresh_status()

        if result["status"] == "deleted":
            QMessageBox.information(
                self,
                confirmation_title,
                "El archivo fue eliminado correctamente.",
            )
        elif result["status"] == "missing":
            QMessageBox.information(
                self,
                confirmation_title,
                "El archivo ya no existe. La lista fue actualizada.",
            )
        else:
            QMessageBox.warning(
                self,
                confirmation_title,
                "No fue posible eliminar el archivo. Comprueba que no esté "
                "abierto en Excel e inténtalo nuevamente.",
            )
            if result["error"]:
                print(
                    "Error eliminando archivo de Horarios de Salas: "
                    f'{result["path"]}: {result["error"]}'
                )

    def clean_generated(self):
        config = load_config()
        self.clean_managed_files(
            directory=config.output_dir,
            confirmation_title="Limpiar horarios generados",
            introduction=(
                "Se eliminarán todos los archivos Excel generados."
            ),
            success_name="archivos generados",
        )

    def clean_processed(self):
        config = load_config()
        self.clean_managed_files(
            directory=config.processed_dir,
            confirmation_title="Limpiar reportes procesados",
            introduction=(
                "Se eliminarán todos los reportes almacenados en Procesados."
            ),
            success_name="reportes procesados",
        )

    def clean_managed_files(
        self,
        directory,
        confirmation_title,
        introduction,
        success_name,
    ):
        files = list_xlsx(directory)
        if not files:
            self.refresh_status()
            return

        confirmed = self.confirm_destructive_action(
            title=confirmation_title,
            message=(
                f"{introduction}\n\n"
                f"Se eliminarán {len(files)} archivos.\n\n"
                "El historial de ejecuciones y los logs se conservarán.\n\n"
                "¿Deseas continuar?"
            ),
            action_text="Limpiar",
        )
        if not confirmed:
            return

        result = clean_xlsx_files(directory)
        self.refresh_status()

        if result["failed"]:
            QMessageBox.warning(
                self,
                confirmation_title,
                (
                    f'Se eliminaron {result["deleted"]} archivos.\n'
                    f'{result["failed"]} archivos no pudieron eliminarse.'
                ),
            )
            for failure in result["failures"]:
                print(
                    "Error limpiando Horarios de Salas: "
                    f'{failure["path"]}: '
                    f'{failure["error"] or failure["status"]}'
                )
        else:
            QMessageBox.information(
                self,
                confirmation_title,
                (
                    f'Se eliminaron {result["deleted"]} '
                    f"{success_name}."
                ),
            )

    def confirm_destructive_action(self, title, message, action_text):
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle(title)
        dialog.setText(message)
        cancel_button = dialog.addButton(
            "Cancelar",
            QMessageBox.ButtonRole.RejectRole,
        )
        action_button = dialog.addButton(
            action_text,
            QMessageBox.ButtonRole.DestructiveRole,
        )
        dialog.setDefaultButton(cancel_button)
        dialog.setEscapeButton(cancel_button)
        dialog.exec()
        return dialog.clickedButton() is action_button

    @staticmethod
    def open_path(path, parent=None):
        if not path or not Path(path).is_file():
            QMessageBox.warning(
                parent,
                "Abrir resultado",
                "El archivo generado ya no está disponible.",
            )
            return
        try:
            os.startfile(path)
        except OSError as exc:
            QMessageBox.critical(
                parent,
                "Abrir resultado",
                "No fue posible abrir el archivo generado.",
            )
            print(f"Error abriendo resultado: {exc}")

    @staticmethod
    def card_style():
        return (
            "QFrame { border: 1px solid #d8d8d8; border-radius: 8px;"
            "background-color: white; }"
        )

    @staticmethod
    def destructive_button_style():
        return (
            "QPushButton { color: #a12622; border: 1px solid #d7a6a3;"
            "border-radius: 4px; padding: 5px 10px; }"
            "QPushButton:hover { background-color: #fbeeed; }"
            "QPushButton:disabled { color: #9a9a9a;"
            "border-color: #d8d8d8; background-color: #f4f4f4; }"
        )
