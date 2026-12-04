from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from ui.theme import set_button_role


def formatear_rut(rut):
    """12345678K → 12.345.678-K (solo para mostrar)."""
    rut = str(rut)
    if len(rut) < 2:
        return rut
    cuerpo, dv = rut[:-1], rut[-1]
    grupos = []
    while cuerpo:
        grupos.insert(0, cuerpo[-3:])
        cuerpo = cuerpo[:-3]
    return f"{'.'.join(grupos)}-{dv}"


class ConfirmDeleteStudentsDialog(QDialog):
    """Muestra todos los RUT que se inactivarán y pide confirmación una vez."""

    def __init__(self, file_name, ruts, skipped=0, parent=None):
        super().__init__(parent)
        self.setProperty("themed", True)
        self.setWindowTitle("Confirmar inactivación de alumnos")
        self.setMinimumSize(460, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)

        title = QLabel(f"Se inactivarán {len(ruts)} alumnos en SMILE")
        title.setProperty("role", "dialogTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        detail = QLabel(
            f"Archivo: {file_name}\n\n"
            "A cada alumno se le desmarcará «Activo» en su ficha de SMILE "
            "(no se borra; se puede volver a activar a mano). Solo se "
            "modificará un alumno cuando su RUT coincida exactamente con "
            "una única ficha activa."
        )
        detail.setWordWrap(True)
        layout.addWidget(detail)

        if skipped:
            skipped_label = QLabel(
                f"{skipped} filas del Excel se omitirán (RUT inválido o "
                "repetido). Puedes verlas en «Ver problemas»."
            )
            skipped_label.setWordWrap(True)
            skipped_label.setProperty("muted", True)
            layout.addWidget(skipped_label)

        self.rut_list = QListWidget()
        self.rut_list.addItems(
            f"{indice}.  {formatear_rut(rut)}"
            for indice, rut in enumerate(ruts, start=1)
        )
        layout.addWidget(self.rut_list, 1)

        buttons = QHBoxLayout()
        cancel_button = QPushButton("Cancelar")
        self.delete_button = QPushButton(f"Inactivar {len(ruts)} alumnos")
        set_button_role(self.delete_button, "destructive")
        cancel_button.setDefault(True)
        cancel_button.setAutoDefault(True)
        self.delete_button.setAutoDefault(False)
        cancel_button.clicked.connect(self.reject)
        self.delete_button.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.delete_button)
        layout.addLayout(buttons)
        cancel_button.setFocus()
