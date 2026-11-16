from PySide6.QtWidgets import QMessageBox

def build_message_box(parent, title, message, icon=QMessageBox.Icon.Information):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setText(message)
    dialog.setIcon(icon)
    dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
    return dialog


def show_info(parent, title, message):
    return build_message_box(parent, title, message).exec()


def show_success(parent, title, message):
    return show_info(parent, title, message)


def show_warning(parent, title, message):
    return build_message_box(
        parent, title, message, QMessageBox.Icon.Warning
    ).exec()


def show_error(parent, title, message):
    return build_message_box(
        parent, title, message, QMessageBox.Icon.Critical
    ).exec()


def build_confirmation_box(parent, title, message, action_text="Continuar"):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(title)
    dialog.setText(message)
    dialog.setIcon(QMessageBox.Icon.Warning)
    cancel = dialog.addButton(
        "Cancelar", QMessageBox.ButtonRole.RejectRole
    )
    action = dialog.addButton(
        action_text, QMessageBox.ButtonRole.DestructiveRole
    )
    dialog.setDefaultButton(cancel)
    dialog.setEscapeButton(cancel)
    return dialog, action


def ask_confirmation(parent, title, message, action_text="Continuar"):
    dialog, action = build_confirmation_box(
        parent, title, message, action_text
    )
    dialog.exec()
    return dialog.clickedButton() is action
