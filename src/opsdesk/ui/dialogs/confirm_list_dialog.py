from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from ui.theme import set_button_role


class ConfirmListDialog(QDialog):
    """Muestra la lista completa de lo que se procesará y pide confirmar una vez."""

    def __init__(
        self,
        window_title,
        heading,
        detail,
        items,
        action_text,
        note="",
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("themed", True)
        self.setWindowTitle(window_title)
        self.setMinimumSize(460, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)

        title = QLabel(heading)
        title.setProperty("role", "dialogTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        detail_label = QLabel(detail)
        detail_label.setWordWrap(True)
        layout.addWidget(detail_label)

        if note:
            note_label = QLabel(note)
            note_label.setWordWrap(True)
            note_label.setProperty("muted", True)
            layout.addWidget(note_label)

        self.item_list = QListWidget()
        self.item_list.addItems(
            f"{indice}.  {item}" for indice, item in enumerate(items, start=1)
        )
        layout.addWidget(self.item_list, 1)

        buttons = QHBoxLayout()
        cancel_button = QPushButton("Cancelar")
        self.action_button = QPushButton(action_text)
        set_button_role(self.action_button, "destructive")
        cancel_button.setDefault(True)
        cancel_button.setAutoDefault(True)
        self.action_button.setAutoDefault(False)
        cancel_button.clicked.connect(self.reject)
        self.action_button.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(cancel_button)
        buttons.addWidget(self.action_button)
        layout.addLayout(buttons)
        cancel_button.setFocus()
