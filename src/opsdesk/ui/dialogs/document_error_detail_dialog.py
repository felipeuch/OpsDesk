import os
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QPushButton,
    QMessageBox,
)


class DocumentErrorDetailDialog(QDialog):
    def __init__(
        self,
        file_path,
        smile_code,
        audit_record,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("themed", True)

        self.file_path = file_path
        self.setWindowTitle("Detalle del error")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)

        title = QLabel("Detalle del error")
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold;"
        )
        layout.addWidget(title)

        details = QFormLayout()
        details.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.add_detail(
            details,
            "Archivo:",
            os.path.basename(file_path),
        )
        self.add_detail(
            details,
            "Código SMILE:",
            smile_code,
        )

        if audit_record:
            optional_fields = (
                (
                    "Fecha:",
                    self.format_date(
                        audit_record.get("fecha", "")
                    ),
                ),
                (
                    "Estado:",
                    audit_record.get("estado", ""),
                ),
                (
                    "Carpeta destino:",
                    audit_record.get("carpeta_destino", ""),
                ),
                (
                    "Detalle:",
                    audit_record.get("observacion", ""),
                ),
            )

            for label, value in optional_fields:
                if value:
                    self.add_detail(details, label, value)
        else:
            no_detail = QLabel(
                "No hay detalle de auditoría disponible "
                "para este documento."
            )
            no_detail.setWordWrap(True)
            no_detail.setStyleSheet(
                "color: #666666; padding: 8px 0;"
            )
            details.addRow("Auditoría:", no_detail)

        layout.addLayout(details)
        layout.addSpacing(15)

        buttons = QHBoxLayout()
        open_button = QPushButton("Abrir PDF")
        close_button = QPushButton("Cerrar")
        open_button.clicked.connect(self.open_pdf)
        close_button.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(open_button)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

    @staticmethod
    def add_detail(layout, label, value):
        value_label = QLabel(value or "--")
        value_label.setWordWrap(True)
        value_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addRow(label, value_label)

    @staticmethod
    def format_date(value):
        if not value:
            return ""

        try:
            date = datetime.strptime(
                value,
                "%Y-%m-%d %H:%M:%S",
            )
            return date.strftime(
                "%d/%m/%Y %H:%M:%S"
            )
        except ValueError:
            return value

    def open_pdf(self):
        if not os.path.exists(self.file_path):
            QMessageBox.warning(
                self,
                "Abrir PDF",
                "El archivo seleccionado ya no existe.",
            )
            return

        try:
            os.startfile(self.file_path)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Abrir PDF",
                "No fue posible abrir el PDF con la aplicación "
                "predeterminada de Windows.",
            )
            print(f"Error abriendo PDF desde el detalle: {exc}")
