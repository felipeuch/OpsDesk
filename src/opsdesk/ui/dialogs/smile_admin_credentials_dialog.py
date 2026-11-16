from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from ui.theme import set_button_role


class SmileAdminCredentialsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("themed", True)
        self.setWindowTitle("Credenciales de SMILE Administrador")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)
        title = QLabel("Credenciales de SMILE Administrador")
        title.setProperty("role", "dialogTitle")
        description = QLabel(
            "Estas credenciales se utilizarán únicamente durante esta "
            "ejecución y OpsDesk no guardará la contraseña."
        )
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(15)

        layout.addWidget(QLabel("Usuario de SMILE Administrador"))
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Usuario administrador")
        layout.addWidget(self.username_input)

        layout.addWidget(QLabel("Contraseña de SMILE Administrador"))
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Contraseña")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password_input)

        show_password = QCheckBox("Mostrar contraseña")
        show_password.toggled.connect(self.toggle_password)
        layout.addWidget(show_password)
        layout.addSpacing(18)

        buttons = QHBoxLayout()
        cancel_button = QPushButton("Cancelar")
        continue_button = QPushButton("Continuar")
        cancel_button.setDefault(True)
        continue_button.setDefault(False)
        set_button_role(continue_button, "primary")
        cancel_button.clicked.connect(self.reject)
        continue_button.clicked.connect(self.validate)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(continue_button)
        layout.addLayout(buttons)

    def toggle_password(self, visible):
        self.password_input.setEchoMode(
            QLineEdit.EchoMode.Normal
            if visible
            else QLineEdit.EchoMode.Password
        )

    def validate(self):
        if not self.username_input.text().strip():
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Ingresa tu usuario de SMILE Administrador.",
            )
            return
        if not self.password_input.text():
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Ingresa tu contraseña de SMILE Administrador.",
            )
            return
        self.accept()

    def take_credentials(self):
        credentials = {
            "username": self.username_input.text().strip(),
            "password": self.password_input.text(),
        }
        self.password_input.clear()
        return credentials

    def reject(self):
        self.password_input.clear()
        super().reject()
