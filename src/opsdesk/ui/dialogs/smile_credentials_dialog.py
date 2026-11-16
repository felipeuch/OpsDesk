from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QCheckBox,
    QMessageBox,
)
from ui.theme import set_button_role


class SmileCredentialsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("themed", True)

        self.setWindowTitle("Credenciales de SMILE")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)

        title = QLabel("Credenciales de SMILE")
        title.setProperty("role", "dialogTitle")

        description = QLabel(
            "Estas credenciales se utilizan para iniciar sesión en "
            "SMILE durante esta ejecución."
        )
        description.setWordWrap(True)

        privacy_note = QLabel(
            "OpsDesk no guarda tu contraseña."
        )
        privacy_note.setProperty("role", "privacy")

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addWidget(privacy_note)
        layout.addSpacing(15)

        layout.addWidget(QLabel("Usuario de SMILE"))

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Usuario SMILE")
        layout.addWidget(self.username_input)

        layout.addWidget(QLabel("Contraseña de SMILE"))

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Contraseña SMILE")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password_input)

        self.show_password = QCheckBox("Mostrar contraseña")
        self.show_password.stateChanged.connect(self.toggle_password)
        layout.addWidget(self.show_password)

        layout.addSpacing(20)

        buttons = QHBoxLayout()

        cancel_button = QPushButton("Cancelar")
        execute_button = QPushButton("Continuar")
        cancel_button.setDefault(True)
        execute_button.setDefault(False)
        set_button_role(execute_button, "primary")

        cancel_button.clicked.connect(self.reject)
        execute_button.clicked.connect(self.validate)

        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(execute_button)

        layout.addLayout(buttons)

    def toggle_password(self):
        if self.show_password.isChecked():
            self.password_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

    def validate(self):
        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username:
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Ingresa tu usuario de SMILE.",
            )
            return

        if not password:
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Ingresa tu contraseña de SMILE.",
            )
            return

        self.accept()

    def get_credentials(self):
        return {
            "username": self.username_input.text().strip(),
            "password": self.password_input.text(),
        }
