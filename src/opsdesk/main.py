import sys

from PySide6.QtWidgets import QApplication

from infrastructure.single_instance import SingleInstance
from ui.theme import apply_theme
from version import __version__

def main():
    app = QApplication(sys.argv)

    app.setApplicationName("OpsDesk")
    app.setOrganizationName("OpsDesk")
    app.setApplicationVersion(__version__)
    apply_theme(app)

    instance = SingleInstance()
    if not instance.acquire():
        return 0

    from infrastructure.database.database import initialize_database
    from ui.main_window import MainWindow

    initialize_database()

    window = MainWindow()
    instance.activation_requested.connect(window.restore_and_activate)
    app.aboutToQuit.connect(instance.close)
    window.showMaximized()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
