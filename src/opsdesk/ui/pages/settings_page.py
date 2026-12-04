from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QFrame,
    QFileDialog,
    QMessageBox,
)

from modules.smile_documents.config import (
    SmileConfig,
    load_config,
    save_config,
    reset_config,
)


class SettingsPage(QWidget):
    config_saved = Signal()

    def __init__(self):
        super().__init__()

        self.build_ui()
        self.load_values()

    def build_ui(self):
        layout = QVBoxLayout(self)

        layout.setContentsMargins(
            35,
            30,
            35,
            30,
        )

        layout.setSpacing(15)

        title = QLabel("Configuración")
        title.setProperty("role", "pageTitle")

        description = QLabel(
            "Configuración general de los módulos de OpsDesk."
        )

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(15)

        # =============================
        # DOCUMENTOS SMILE
        # =============================

        card = QFrame()
        card.setObjectName("card")

        card_layout = QVBoxLayout(card)

        card_layout.setContentsMargins(
            20,
            20,
            20,
            20,
        )

        card_layout.setSpacing(10)

        section_title = QLabel(
            "Documentos SMILE (Aditamentos)"
        )

        section_title.setStyleSheet(
            """
            font-size: 18px;
            font-weight: bold;
            border: none;
            """
        )

        section_description = QLabel(
            "Parámetros utilizados por la automatización "
            "de carga de documentos."
        )

        section_description.setWordWrap(True)

        card_layout.addWidget(
            section_title
        )

        card_layout.addWidget(
            section_description
        )

        card_layout.addSpacing(10)

        # URL
        card_layout.addWidget(
            QLabel("URL de SMILE")
        )

        self.smile_url_input = QLineEdit()

        card_layout.addWidget(
            self.smile_url_input
        )

        # Carpeta destino SMILE
        card_layout.addWidget(
            QLabel(
                "Carpeta destino en SMILE"
            )
        )

        self.target_folder_input = QLineEdit()

        card_layout.addWidget(
            self.target_folder_input
        )

        # Rutas
        self.pending_input = self.create_path_field(
            card_layout,
            "Carpeta Pendientes",
        )

        self.processed_input = self.create_path_field(
            card_layout,
            "Carpeta Procesados",
        )

        self.error_input = self.create_path_field(
            card_layout,
            "Carpeta Error",
        )

        self.log_input = self.create_path_field(
            card_layout,
            "Carpeta de auditoría",
        )

        layout.addWidget(card)

        layout.addStretch()

        # =============================
        # BOTONES
        # =============================

        buttons = QHBoxLayout()

        reset_button = QPushButton(
            "Restaurar valores"
        )

        save_button = QPushButton(
            "Guardar cambios"
        )

        save_button.setMinimumWidth(150)
        save_button.setMinimumHeight(38)
        save_button.setProperty("role", "primary")

        reset_button.clicked.connect(
            self.restore_defaults
        )

        save_button.clicked.connect(
            self.save
        )

        buttons.addWidget(
            reset_button
        )

        buttons.addStretch()

        buttons.addWidget(
            save_button
        )

        layout.addLayout(buttons)

    def create_path_field(
        self,
        parent_layout,
        label_text,
    ):
        parent_layout.addWidget(
            QLabel(label_text)
        )

        row = QHBoxLayout()

        line_edit = QLineEdit()

        browse_button = QPushButton(
            "Examinar"
        )

        browse_button.setFixedWidth(100)

        browse_button.clicked.connect(
            lambda: self.select_directory(
                line_edit
            )
        )

        row.addWidget(line_edit)
        row.addWidget(browse_button)

        parent_layout.addLayout(row)

        return line_edit

    def select_directory(
        self,
        field,
    ):
        current = field.text().strip()

        directory = QFileDialog.getExistingDirectory(
            self,
            "Seleccionar carpeta",
            current,
        )

        if directory:
            field.setText(directory)

    def load_values(self):
        config = load_config()

        self.smile_url_input.setText(
            config.smile_url
        )

        self.target_folder_input.setText(
            config.target_folder
        )

        self.pending_input.setText(
            str(config.pending_dir)
        )

        self.processed_input.setText(
            str(config.processed_dir)
        )

        self.error_input.setText(
            str(config.error_dir)
        )

        self.log_input.setText(
            str(config.log_dir)
        )

    def save(self):
        smile_url = (
            self.smile_url_input
            .text()
            .strip()
        )

        target_folder = (
            self.target_folder_input
            .text()
            .strip()
        )

        pending = (
            self.pending_input
            .text()
            .strip()
        )

        processed = (
            self.processed_input
            .text()
            .strip()
        )

        error = (
            self.error_input
            .text()
            .strip()
        )

        log = (
            self.log_input
            .text()
            .strip()
        )

        if not smile_url:
            QMessageBox.warning(
                self,
                "Configuración",
                "Debes ingresar la URL de SMILE.",
            )
            return

        if not (
            smile_url.startswith("http://")
            or smile_url.startswith("https://")
        ):
            QMessageBox.warning(
                self,
                "Configuración",
                "La URL de SMILE no es válida.",
            )
            return

        if not target_folder:
            QMessageBox.warning(
                self,
                "Configuración",
                (
                    "Debes indicar la carpeta "
                    "destino de SMILE."
                ),
            )
            return

        if not all(
            [
                pending,
                processed,
                error,
                log,
            ]
        ):
            QMessageBox.warning(
                self,
                "Configuración",
                (
                    "Todas las rutas deben "
                    "estar configuradas."
                ),
            )
            return

        config = SmileConfig(
            smile_url=smile_url,
            target_folder=target_folder,
            pending_dir=Path(pending),
            processed_dir=Path(processed),
            error_dir=Path(error),
            log_dir=Path(log),
        )

        try:
            save_config(config)

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Configuración",
                (
                    "No fue posible guardar "
                    "la configuración.\n\n"
                    f"{exc}"
                ),
            )
            return

        self.config_saved.emit()

        QMessageBox.information(
            self,
            "Configuración",
            "Configuración guardada correctamente.",
        )

    def restore_defaults(self):
        answer = QMessageBox.question(
            self,
            "Restaurar configuración",
            (
                "¿Deseas restaurar los valores "
                "predeterminados de Documentos SMILE (Aditamentos)?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            reset_config()
            self.load_values()
            self.config_saved.emit()

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Configuración",
                (
                    "No fue posible restaurar "
                    "la configuración.\n\n"
                    f"{exc}"
                ),
            )
            return

        QMessageBox.information(
            self,
            "Configuración",
            "Valores predeterminados restaurados.",
        )
