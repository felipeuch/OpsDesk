import os
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QAbstractItemView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
)

from modules.smile_documents.automation import (
    eliminar_pdf_error,
    extraer_codigo,
    limpiar_pdfs_procesados,
    listar_pdfs_directos,
    obtener_pdfs_pendientes,
    obtener_resumen_pendientes,
    obtener_ultimos_registros_archivos,
    preparar_directorios,
)
from modules.smile_documents.config import (
    load_config,
)
from ui.dialogs.document_error_detail_dialog import (
    DocumentErrorDetailDialog,
)
from ui.widgets.folder_files_tab import (
    DeleteButtons,
    add_folder_tab,
    refresh_folder_tabs,
    set_folder_tabs_busy,
)


AUDIT_DATA_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class PdfDropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pdfDropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(76)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 8, 15, 8)
        layout.setSpacing(3)

        title = QLabel("Arrastra tus PDFs aquí")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "font-size: 15px; font-weight: bold; border: none;"
        )

        self.feedback_label = QLabel('o usa "+ Agregar PDFs"')
        self.feedback_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.feedback_label.setStyleSheet(
            "color: #666666; border: none;"
        )

        layout.addWidget(title)
        layout.addWidget(self.feedback_label)
        self.set_drag_active(False)

    def set_drag_active(self, active):
        if active:
            self.setStyleSheet(
                """
                QFrame#pdfDropZone {
                    border: 2px dashed #0f766e;
                    border-radius: 6px;
                    background-color: #e7f4f2;
                }
                """
            )
        else:
            self.setStyleSheet(
                """
                QFrame#pdfDropZone {
                    border: 2px dashed #bbc4ce;
                    border-radius: 6px;
                    background-color: #f8fafb;
                }
                """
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

        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
        ]
        self.files_dropped.emit(paths)
        event.acceptProposedAction()


class SmileDocumentsPage(QWidget):
    back_requested = Signal()
    execute_requested = Signal()

    def __init__(self):
        super().__init__()

        self.build_ui()

    def build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(35, 20, 35, 20)
        layout.setSpacing(10)

        # Cabecera
        header_layout = QHBoxLayout()

        back_button = QPushButton("← Volver")
        back_button.setFixedWidth(100)
        back_button.clicked.connect(self.back_requested.emit)

        header_layout.addWidget(back_button)
        header_layout.addStretch()

        layout.addLayout(header_layout)

        title = QLabel("Documentos SMILE (Aditamentos)")
        title.setProperty("role", "pageTitle")

        description = QLabel(
            "Organiza y carga documentos PDF en las fichas "
            "de pacientes de SMILE."
        )
        description.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(description)

        summary_layout = QHBoxLayout()
        summary_layout.setSpacing(24)
        self.pending_summary = self.create_summary_label(
            "Pendientes: 0"
        )
        self.processed_summary = self.create_summary_label(
            "Procesados: 0"
        )
        self.error_summary = self.create_summary_label(
            "Errores: 0"
        )
        summary_layout.addWidget(self.pending_summary)
        summary_layout.addWidget(self.processed_summary)
        summary_layout.addWidget(self.error_summary)
        summary_layout.addStretch()
        layout.addLayout(summary_layout)

        # Estado del módulo
        requirements_card = QFrame()
        requirements_card.setObjectName("statusCard")

        requirements_layout = QHBoxLayout(requirements_card)
        requirements_layout.setContentsMargins(14, 10, 14, 10)
        requirements_layout.setSpacing(20)

        requirements_title = QLabel("Estado del módulo")
        requirements_title.setStyleSheet(
            "font-weight: bold; border: none;"
        )

        self.folder_status = QLabel("○ Carpeta de documentos")
        self.smile_status = QLabel("○ Acceso a SMILE")

        for label in (
            self.folder_status,
            self.smile_status,
        ):
            label.setStyleSheet("border: none;")

        requirements_layout.addWidget(requirements_title)
        requirements_layout.addWidget(self.folder_status)
        requirements_layout.addWidget(self.smile_status)
        requirements_layout.addStretch()

        layout.addWidget(requirements_card)

        self.documents_tabs = QTabWidget()

        pending_tab = QWidget()
        pending_layout = QVBoxLayout(pending_tab)
        self.pending_label = self.create_counter_label()
        self.pending_drop_zone = PdfDropZone()
        self.pending_drop_zone.files_dropped.connect(
            self.add_files_to_pending
        )
        self.pending_feedback_label = (
            self.pending_drop_zone.feedback_label
        )
        self.pending_feedback_label.setWordWrap(True)
        self.pending_table = self.create_document_table(
            ["Archivo", "Código SMILE", "Estado"]
        )
        pending_layout.addWidget(self.pending_label)
        pending_layout.addWidget(self.pending_drop_zone)
        pending_layout.addWidget(self.pending_table)

        pending_buttons = QHBoxLayout()
        add_button = QPushButton("+ Agregar PDFs")
        self.pending_open_button = QPushButton("Abrir")
        self.pending_remove_button = QPushButton("Quitar")
        pending_refresh_button = QPushButton("Actualizar")

        add_button.clicked.connect(self.add_pdfs)
        self.pending_open_button.clicked.connect(
            self.open_selected_pdf
        )
        self.pending_remove_button.clicked.connect(
            self.remove_selected_pdf
        )
        pending_refresh_button.clicked.connect(self.refresh_status)
        self.pending_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )

        for button in (
            add_button,
            self.pending_open_button,
            self.pending_remove_button,
            pending_refresh_button,
        ):
            pending_buttons.addWidget(button)
        pending_buttons.addStretch()
        pending_layout.addLayout(pending_buttons)

        processed_tab = QWidget()
        processed_layout = QVBoxLayout(processed_tab)
        self.processed_label = self.create_counter_label()
        self.processed_table = self.create_document_table(
            ["Archivo", "Código SMILE"]
        )
        processed_layout.addWidget(self.processed_label)
        processed_layout.addWidget(self.processed_table)

        processed_buttons = QHBoxLayout()
        self.processed_open_button = QPushButton("Abrir")
        self.clear_processed_button = QPushButton("Limpiar procesados")
        processed_refresh_button = QPushButton("Actualizar")
        self.processed_open_button.clicked.connect(
            lambda: self.open_selected_pdf(
                self.processed_table,
                "Documentos procesados",
            )
        )
        processed_refresh_button.clicked.connect(self.refresh_status)
        self.clear_processed_button.clicked.connect(
            self.clear_processed_documents
        )
        self.processed_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        processed_buttons.addWidget(self.processed_open_button)
        processed_buttons.addWidget(self.clear_processed_button)
        processed_buttons.addWidget(processed_refresh_button)
        processed_buttons.addStretch()
        self.processed_delete_buttons = DeleteButtons(
            self, self.processed_table, processed_buttons, "Procesados",
            lambda: load_config().processed_dir, suffixes={".pdf"},
            refresh_fn=self.refresh_status, delete_text="Eliminar",
            with_clean=False, insert_at=1,
        )
        processed_layout.addLayout(processed_buttons)

        error_tab = QWidget()
        error_layout = QVBoxLayout(error_tab)
        self.error_label = self.create_counter_label()
        self.error_table = self.create_document_table(
            ["Archivo", "Código SMILE", "Último error"]
        )
        error_header = self.error_table.horizontalHeader()
        error_header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        error_layout.addWidget(self.error_label)
        error_layout.addWidget(self.error_table)

        error_buttons = QHBoxLayout()
        self.error_open_button = QPushButton("Abrir")
        self.error_detail_button = QPushButton("Ver detalle")
        self.retry_button = QPushButton("Volver a pendientes")
        self.error_delete_button = QPushButton("Eliminar")
        error_refresh_button = QPushButton("Actualizar")
        self.error_open_button.clicked.connect(
            lambda: self.open_selected_pdf(
                self.error_table,
                "Documentos con error",
            )
        )
        self.error_detail_button.clicked.connect(
            self.show_error_detail
        )
        self.retry_button.clicked.connect(self.return_to_pending)
        self.error_delete_button.clicked.connect(
            self.delete_error_document
        )
        error_refresh_button.clicked.connect(self.refresh_status)
        self.error_table.itemSelectionChanged.connect(
            self.update_action_buttons
        )
        error_buttons.addWidget(self.error_open_button)
        error_buttons.addWidget(self.error_detail_button)
        error_buttons.addWidget(self.retry_button)
        error_buttons.addWidget(self.error_delete_button)
        error_buttons.addWidget(error_refresh_button)
        error_buttons.addStretch()
        self.error_clean_buttons = DeleteButtons(
            self, self.error_table, error_buttons, "Errores",
            lambda: load_config().error_dir, suffixes={".pdf"},
            refresh_fn=self.refresh_status, clean_text="Limpiar errores",
            with_delete=False, insert_at=4, multi=False,
        )
        error_layout.addLayout(error_buttons)

        self.documents_tabs.addTab(pending_tab, "Pendientes (0)")
        self.documents_tabs.addTab(processed_tab, "Procesados (0)")
        self.documents_tabs.addTab(error_tab, "Errores (0)")
        add_folder_tab(
            self, self.documents_tabs, "Auditoría", lambda: load_config().log_dir,
            description="Registros de cada ejecución.",
        )
        layout.addWidget(self.documents_tabs, 1)

        # Botón ejecutar
        execute_layout = QHBoxLayout()
        execute_layout.addStretch()

        self.execute_button = QPushButton("Ejecutar automatización")
        self.execute_button.setMinimumWidth(210)
        self.execute_button.setMinimumHeight(42)
        self.execute_button.setProperty("role", "primary")

        self.execute_button.clicked.connect(
            self.execute_requested.emit
        )

        execute_layout.addWidget(self.execute_button)

        layout.addLayout(execute_layout)

        for button in (
            self.clear_processed_button,
            self.error_delete_button,
        ):
            button.setProperty("role", "destructive")

        self.refresh_status()

    @staticmethod
    def create_summary_label(text):
        label = QLabel(text)
        label.setStyleSheet(
            "font-size: 14px; font-weight: bold; color: #343a40;"
        )
        return label

    @staticmethod
    def create_counter_label():
        label = QLabel("Calculando...")
        label.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        return label

    @staticmethod
    def create_document_table(headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setSortingEnabled(False)
        table.setTextElideMode(
            Qt.TextElideMode.ElideMiddle
        )
        table.setStyleSheet(
            """
            QTableWidget {
                border: 1px solid #dddddd;
                gridline-color: #eeeeee;
            }

            QHeaderView::section {
                background-color: #f4f5f7;
                border: none;
                border-bottom: 1px solid #dddddd;
                padding: 6px;
                font-weight: bold;
            }
            """
        )

        header = table.horizontalHeader()
        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.Stretch,
        )
        for column in range(1, len(headers)):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        return table

    def refresh_status(self):
        refresh_folder_tabs(self)
        try:
            preparar_directorios()

            config = load_config()
            resumen = obtener_resumen_pendientes()
            pending_files = obtener_pdfs_pendientes()
            processed_files = self.get_pdfs(config.processed_dir)
            error_files = self.get_pdfs(config.error_dir)

            self.load_document_table(
                self.pending_table,
                pending_files,
                include_status=True,
            )
            self.load_document_table(
                self.processed_table,
                processed_files,
            )
            self.load_error_table(error_files)

            total = resumen["total"]
            invalidos = len(resumen["invalidos"])

            self.folder_status.setText(
                "✓ Carpetas de trabajo disponibles"
            )

            if total == 0:
                self.pending_label.setText(
                    "0 documentos pendientes"
                )

            elif invalidos == 0:
                self.pending_label.setText(
                    f"{total} documentos pendientes"
                )

            else:
                self.pending_label.setText(
                    f"{total} documentos pendientes "
                    f"({invalidos} con advertencias)"
                )

            processed_total = len(processed_files)
            error_total = len(error_files)
            self.processed_label.setText(
                f"{processed_total} documentos procesados"
            )
            self.error_label.setText(
                f"{error_total} documentos con error"
            )
            self.pending_summary.setText(
                f"Pendientes: {total}"
            )
            self.processed_summary.setText(
                f"Procesados: {processed_total}"
            )
            self.error_summary.setText(
                f"Errores: {error_total}"
            )
            self.documents_tabs.setTabText(
                0,
                f"Pendientes ({total})",
            )
            self.documents_tabs.setTabText(
                1,
                f"Procesados ({processed_total})",
            )
            self.documents_tabs.setTabText(
                2,
                f"Errores ({error_total})",
            )

            self.smile_status.setText(
                "○ Acceso a SMILE se verificará al ejecutar"
            )
            self.update_action_buttons()

        except Exception as exc:
            self.folder_status.setText(
                "✕ Error accediendo a las carpetas"
            )

            self.pending_label.setText(
                "No disponible"
            )
            self.processed_label.setText("No disponible")
            self.error_label.setText("No disponible")
            self.pending_summary.setText("Pendientes: --")
            self.processed_summary.setText("Procesados: --")
            self.error_summary.setText("Errores: --")
            self.update_action_buttons()

            print(
                f"Error preparando módulo SMILE: {exc}"
            )

    @staticmethod
    def get_pdfs(directory):
        return listar_pdfs_directos(directory)

    @staticmethod
    def load_document_table(
        table,
        files,
        include_status=False,
    ):
        table.setRowCount(0)

        for archivo in files:
            codigo = extraer_codigo(
                archivo.name
            )

            row = table.rowCount()
            table.insertRow(row)

            file_item = QTableWidgetItem(
                archivo.name
            )
            file_item.setToolTip(archivo.name)
            file_item.setData(
                Qt.ItemDataRole.UserRole,
                str(archivo),
            )

            code_item = QTableWidgetItem(
                codigo
                if codigo
                else "--"
            )

            items = [file_item, code_item]
            if include_status:
                status_item = QTableWidgetItem(
                    "Listo"
                    if codigo
                    else "Advertencia"
                )
                status_item.setForeground(
                    QBrush(
                        QColor(
                            "#256b3a"
                            if codigo
                            else "#8a4b08"
                        )
                    )
                )
                items.append(status_item)

            for item in items:
                item.setFlags(
                    item.flags()
                    & ~Qt.ItemFlag.ItemIsEditable
                )

            for column, item in enumerate(items):
                table.setItem(row, column, item)

    def load_error_table(self, files):
        records = obtener_ultimos_registros_archivos(
            archivo.name
            for archivo in files
        )
        self.load_document_table(
            self.error_table,
            files,
        )

        for row, archivo in enumerate(files):
            record = records.get(archivo.name)
            observation = (
                record.get("observacion", "")
                if record
                else ""
            )
            error_item = QTableWidgetItem(
                observation
                or "Sin detalle disponible"
            )
            error_item.setToolTip(error_item.text())
            error_item.setFlags(
                error_item.flags()
                & ~Qt.ItemFlag.ItemIsEditable
            )
            self.error_table.setItem(
                row,
                2,
                error_item,
            )

            file_item = self.error_table.item(row, 0)
            file_item.setData(
                AUDIT_DATA_ROLE,
                record,
            )

    def update_action_buttons(self):
        pending_selected = bool(
            self.pending_table.selectionModel().selectedRows()
        )
        processed_selected = bool(
            self.processed_table.selectionModel().selectedRows()
        )
        error_selected = bool(
            self.error_table.selectionModel().selectedRows()
        )

        self.pending_open_button.setEnabled(pending_selected)
        self.pending_remove_button.setEnabled(pending_selected)
        self.processed_open_button.setEnabled(processed_selected)
        self.clear_processed_button.setEnabled(
            self.processed_table.rowCount() > 0
        )
        self.error_open_button.setEnabled(error_selected)
        self.error_detail_button.setEnabled(error_selected)
        self.retry_button.setEnabled(error_selected)
        self.error_delete_button.setEnabled(error_selected)
        self.execute_button.setEnabled(
            self.pending_table.rowCount() > 0
        )

    def selected_pdf_path(
        self,
        table=None,
        section_title="Documentos pendientes",
    ):
        table = table or self.pending_table
        selected_rows = (
            table.selectionModel()
            .selectedRows()
        )

        if not selected_rows:
            QMessageBox.information(
                self,
                section_title,
                "Selecciona un documento PDF.",
            )
            return None

        row = selected_rows[0].row()
        item = table.item(row, 0)

        if item is None:
            QMessageBox.information(
                self,
                section_title,
                "Selecciona un documento PDF.",
            )
            return None

        return item.data(
            Qt.ItemDataRole.UserRole
        )

    def add_pdfs(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Agregar PDFs pendientes",
            "",
            "Archivos PDF (*.pdf)",
        )

        if not files:
            return

        self.add_files_to_pending(files)

    def add_files_to_pending(self, files):
        result = {
            "received": len(files),
            "added": 0,
            "duplicates": 0,
            "invalid": 0,
            "errors": 0,
        }

        try:
            config = load_config()
            config.pending_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            for source in files:
                if not source:
                    result["invalid"] += 1
                    continue

                source_path = Path(source)

                try:
                    is_pdf = (
                        source_path.is_file()
                        and source_path.suffix.lower() == ".pdf"
                    )
                except OSError:
                    is_pdf = False

                if not is_pdf:
                    result["invalid"] += 1
                    continue

                destination = (
                    config.pending_dir
                    / source_path.name
                )

                if destination.exists():
                    result["duplicates"] += 1
                    continue

                try:
                    shutil.copy2(
                        source_path,
                        destination,
                    )
                    result["added"] += 1
                except OSError as exc:
                    result["errors"] += 1
                    print(
                        "No se pudo copiar un PDF a Pendientes: "
                        f"{source_path}: {exc}"
                    )

            if result["added"] > 0:
                self.refresh_status()

            self.show_add_summary(result)

        except Exception as exc:
            result["errors"] += (
                result["received"]
                - result["added"]
                - result["duplicates"]
                - result["invalid"]
            )
            self.show_add_summary(result)
            QMessageBox.critical(
                self,
                "Agregar PDFs",
                "No fue posible agregar los PDFs. "
                "Revisa que la carpeta esté disponible y vuelve a intentarlo.",
            )
            print(f"Error agregando PDFs a Pendientes: {exc}")

        return result

    def show_add_summary(self, result):
        has_issues = any(
            result[key]
            for key in (
                "duplicates",
                "invalid",
                "errors",
            )
        )

        if not has_issues:
            noun = "PDF" if result["added"] == 1 else "PDFs"
            message = (
                f'{result["added"]} {noun} agregados a Pendientes.'
            )
        else:
            parts = [
                f'{result["received"]} recibidos',
                f'{result["added"]} agregados',
            ]
            if result["duplicates"]:
                parts.append(
                    f'{result["duplicates"]} duplicados'
                )
            if result["invalid"]:
                parts.append(
                    f'{result["invalid"]} no compatibles (solo PDF)'
                )
            if result["errors"]:
                parts.append(
                    f'{result["errors"]} no se pudieron copiar'
                )
            message = " · ".join(parts) + "."

        self.pending_feedback_label.setText(message)
        color = "#8a4b08" if has_issues else "#256b3a"
        self.pending_feedback_label.setStyleSheet(
            f"color: {color}; font-weight: bold;"
        )
        self.pending_feedback_label.setVisible(True)

    def open_selected_pdf(
        self,
        table=None,
        section_title="Documentos pendientes",
    ):
        file_path = self.selected_pdf_path(
            table,
            section_title,
        )

        if not file_path:
            return

        if not os.path.exists(file_path):
            QMessageBox.warning(
                self,
                "Abrir PDF",
                (
                    "El archivo seleccionado ya no existe. "
                    "La lista será actualizada."
                ),
            )
            self.refresh_status()
            return

        try:
            os.startfile(file_path)

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Abrir PDF",
                "No fue posible abrir el PDF con la aplicación "
                "predeterminada de Windows.",
            )
            print(f"Error abriendo PDF: {exc}")

    def show_error_detail(self):
        file_path = self.selected_pdf_path(
            self.error_table,
            "Documentos con error",
        )

        if not file_path:
            return

        selected_rows = (
            self.error_table.selectionModel()
            .selectedRows()
        )
        row = selected_rows[0].row()
        file_item = self.error_table.item(row, 0)
        code_item = self.error_table.item(row, 1)
        audit_record = file_item.data(
            AUDIT_DATA_ROLE
        )

        dialog = DocumentErrorDetailDialog(
            file_path=file_path,
            smile_code=code_item.text(),
            audit_record=audit_record,
            parent=self,
        )
        dialog.exec()

    def return_to_pending(self):
        file_path = self.selected_pdf_path(
            self.error_table,
            "Documentos con error",
        )

        if not file_path:
            return

        if not os.path.exists(file_path):
            QMessageBox.warning(
                self,
                "Volver a pendientes",
                (
                    "El archivo seleccionado ya no existe. "
                    "Las listas serán actualizadas."
                ),
            )
            self.refresh_status()
            return

        answer = QMessageBox.question(
            self,
            "Volver a pendientes",
            "¿Deseas volver este documento a Pendientes?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            config = load_config()
            config.pending_dir.mkdir(
                parents=True,
                exist_ok=True,
            )
            destination = (
                config.pending_dir
                / os.path.basename(file_path)
            )

            if destination.exists():
                QMessageBox.warning(
                    self,
                    "Volver a pendientes",
                    (
                        "Ya existe un archivo con el mismo nombre "
                        "en Pendientes. El documento permanecerá "
                        "en Error."
                    ),
                )
                return

            shutil.move(file_path, destination)
            self.refresh_status()

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Volver a pendientes",
                "No fue posible volver el documento a Pendientes. "
                "Revisa que las carpetas estén disponibles.",
            )
            print(f"Error moviendo PDF a Pendientes: {exc}")

    def clear_processed_documents(self):
        total = self.processed_table.rowCount()
        if total == 0:
            return

        message_box = QMessageBox(self)
        message_box.setIcon(QMessageBox.Icon.Warning)
        message_box.setWindowTitle("Limpiar documentos procesados")
        message_box.setText(
            "Se eliminarán todos los PDF almacenados en Procesados.\n\n"
            f"Se eliminarán {total} archivos.\n\n"
            "Esta acción no elimina el historial de ejecuciones ni "
            "los registros de auditoría.\n\n"
            "¿Deseas continuar?"
        )
        cancel_button = message_box.addButton(
            "Cancelar",
            QMessageBox.ButtonRole.RejectRole,
        )
        clear_button = message_box.addButton(
            "Limpiar",
            QMessageBox.ButtonRole.DestructiveRole,
        )
        message_box.setDefaultButton(cancel_button)
        message_box.exec()

        if message_box.clickedButton() is not clear_button:
            return

        result = limpiar_pdfs_procesados()
        for nombre, error in result["errores"]:
            print(
                "No se pudo eliminar un PDF procesado: "
                f"{nombre}: {error}"
            )

        self.refresh_status()

        if result["fallidos"]:
            QMessageBox.warning(
                self,
                "Limpiar documentos procesados",
                (
                    f'Se eliminaron {result["eliminados"]} documentos.\n'
                    f'{result["fallidos"]} archivos no pudieron eliminarse.'
                ),
            )
        else:
            QMessageBox.information(
                self,
                "Limpiar documentos procesados",
                f'Se eliminaron {result["eliminados"]} documentos procesados.',
            )

    def delete_error_document(self):
        file_path = self.selected_pdf_path(
            self.error_table,
            "Documentos con error",
        )
        if not file_path:
            return

        file_name = Path(file_path).name
        message_box = QMessageBox(self)
        message_box.setIcon(QMessageBox.Icon.Warning)
        message_box.setWindowTitle("Eliminar documento con error")
        message_box.setText(
            "Se eliminará el PDF:\n\n"
            f"{file_name}\n\n"
            "Esta acción eliminará únicamente el archivo físico de la "
            "carpeta Errores.\n\n"
            "El historial de OpsDesk y los registros de auditoría se "
            "conservarán.\n\n"
            "¿Deseas continuar?"
        )
        cancel_button = message_box.addButton(
            "Cancelar",
            QMessageBox.ButtonRole.RejectRole,
        )
        delete_button = message_box.addButton(
            "Eliminar",
            QMessageBox.ButtonRole.DestructiveRole,
        )
        message_box.setDefaultButton(cancel_button)
        message_box.exec()

        if message_box.clickedButton() is not delete_button:
            return

        result = eliminar_pdf_error(file_name)
        estado = result["estado"]

        if estado == "eliminado":
            self.refresh_status()
            return

        if estado == "inexistente":
            QMessageBox.information(
                self,
                "Eliminar documento con error",
                "El documento ya no existe. La lista será actualizada.",
            )
            self.refresh_status()
            return

        QMessageBox.warning(
            self,
            "Eliminar documento con error",
            "No fue posible eliminar el documento. Comprueba que no "
            "esté abierto e inténtalo nuevamente.",
        )
        if result["error"]:
            print(
                "No se pudo eliminar un PDF de Error: "
                f"{file_name}: {result['error']}"
            )

    def remove_selected_pdf(self):
        file_path = self.selected_pdf_path()

        if not file_path:
            return

        if not os.path.exists(file_path):
            QMessageBox.warning(
                self,
                "Quitar PDF",
                (
                    "El archivo seleccionado ya no existe. "
                    "La lista será actualizada."
                ),
            )
            self.refresh_status()
            return

        answer = QMessageBox.question(
            self,
            "Quitar PDF",
            "¿Deseas quitar este documento de Pendientes?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            os.remove(file_path)
            self.refresh_status()

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Quitar PDF",
                "No fue posible quitar el documento de Pendientes. "
                "Comprueba que el archivo no esté abierto.",
            )
            print(f"Error quitando PDF de Pendientes: {exc}")

    @staticmethod
    def card_style():
        return """
            QFrame {
                border: 1px solid #d8d8d8;
                border-radius: 8px;
                background-color: white;
            }
        """
