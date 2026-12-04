import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from infrastructure.single_instance import SingleInstance
from ui.dialogs.message_dialogs import (
    build_confirmation_box,
    build_message_box,
)
from ui.dialogs.smile_admin_credentials_dialog import (
    SmileAdminCredentialsDialog,
)
from ui.dialogs.smile_credentials_dialog import SmileCredentialsDialog
from ui.main_window import MainWindow
from ui.theme import APPLICATION_STYLE, apply_theme, set_button_role
from ui.widgets.excel_drop_zone import ExcelDropZone
from version import __version__


class UiShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_shared_drop_zone_accepts_local_files_and_emits_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            xlsx = Path(directory) / "alumnos.xlsx"
            pdf = Path(directory) / "documento.pdf"
            xlsx.write_bytes(b"xlsx")
            pdf.write_bytes(b"pdf")
            mime = QMimeData()
            mime.setUrls(
                [QUrl.fromLocalFile(str(xlsx)), QUrl.fromLocalFile(str(pdf))]
            )
            zone = ExcelDropZone()
            received = []
            zone.files_dropped.connect(received.append)
            zone.resize(500, 90)
            zone.show()
            self.app.processEvents()

            self.assertTrue(all(
                label.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                for label in zone.findChildren(QLabel)
            ))
            enter = QDragEnterEvent(
                QPoint(10, 10), Qt.DropAction.CopyAction, mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, enter)
            self.assertTrue(enter.isAccepted())
            self.assertEqual(enter.dropAction(), Qt.DropAction.CopyAction)

            move = QDragMoveEvent(
                QPoint(12, 12), Qt.DropAction.CopyAction, mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, move)
            self.assertTrue(move.isAccepted())

            drop = QDropEvent(
                QPointF(12, 12), Qt.DropAction.CopyAction, mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, drop)
            self.assertTrue(drop.isAccepted())
            self.assertEqual(
                [[Path(path) for path in paths] for paths in received],
                [[xlsx, pdf]],
            )
            zone.deleteLater()

    def test_shared_drop_zone_rejects_web_urls(self):
        mime = QMimeData()
        mime.setUrls([QUrl("https://example.com/alumnos.xlsx")])
        zone = ExcelDropZone()
        enter = QDragEnterEvent(
            QPoint(10, 10), Qt.DropAction.CopyAction, mime,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(zone, enter)
        self.assertFalse(enter.isAccepted())
        zone.deleteLater()

    def test_theme_exposes_primary_and_destructive_roles(self):
        apply_theme(self.app)
        self.assertEqual(self.app.styleSheet(), APPLICATION_STYLE)
        button = QPushButton("Acción")
        set_button_role(button, "primary")
        self.assertEqual(button.property("role"), "primary")
        set_button_role(button, "destructive")
        self.assertEqual(button.property("role"), "destructive")

    def test_theme_forces_light_palette_even_in_system_dark_mode(self):
        apply_theme(self.app)
        palette = self.app.palette()
        self.assertGreater(palette.color(QPalette.ColorRole.Window).lightness(), 200)
        self.assertGreater(palette.color(QPalette.ColorRole.Base).lightness(), 200)
        self.assertLess(palette.color(QPalette.ColorRole.Text).lightness(), 80)
        self.assertLess(palette.color(QPalette.ColorRole.WindowText).lightness(), 80)

    def test_main_window_builds_maximizes_and_uses_shared_drop_zones(self):
        apply_theme(self.app)
        window = MainWindow()
        window.showMaximized()
        self.app.processEvents()
        self.assertTrue(window.isMaximized())
        author = window.findChild(QLabel, "sidebarAuthor")
        version = window.findChild(QLabel, "sidebarVersion")
        self.assertIn("Creado por Felipe Silva", author.text())
        self.assertIn("linkedin.com/in/felipeasilvaf", author.text())
        self.assertTrue(author.openExternalLinks())
        self.assertEqual(version.text(), f"OpsDesk {__version__}")
        self.assertIsInstance(window.smile_students_page.drop_zone, ExcelDropZone)
        self.assertIsInstance(window.smile_schedules_page.drop_zone, ExcelDropZone)
        self.assertIsInstance(window.smile_subjects_page.drop_zone, ExcelDropZone)
        window.showMinimized()
        self.app.processEvents()
        window.restore_and_activate()
        self.app.processEvents()
        self.assertFalse(window.isMinimized())
        window.close()
        window.deleteLater()

    def test_credentials_dialogs_preserve_password_security(self):
        for dialog_type in (SmileCredentialsDialog, SmileAdminCredentialsDialog):
            dialog = dialog_type()
            self.assertEqual(
                dialog.password_input.echoMode(), QLineEdit.EchoMode.Password
            )
            self.assertTrue(dialog.windowTitle().startswith("Credenciales"))
            dialog.deleteLater()

    def test_message_helpers_build_consistent_dialogs(self):
        message = build_message_box(None, "Resultado", "Proceso completado")
        self.assertEqual(message.icon(), QMessageBox.Icon.Information)
        confirmation, action = build_confirmation_box(
            None, "Eliminar archivo", "Esta acción conserva el historial.", "Eliminar"
        )
        self.assertEqual(confirmation.icon(), QMessageBox.Icon.Warning)
        self.assertEqual(confirmation.defaultButton().text(), "Cancelar")
        self.assertEqual(action.text(), "Eliminar")
        self.assertIsNone(action.property("role"))
        self.assertNotIn("QMessageBox", APPLICATION_STYLE)
        message.deleteLater()
        confirmation.deleteLater()

    def test_single_instance_notifies_primary_instance(self):
        server_name = f"OpsDesk-test-{uuid.uuid4().hex}"
        primary = SingleInstance(server_name)
        secondary = SingleInstance(server_name)
        activations = []
        primary.activation_requested.connect(lambda: activations.append(True))
        try:
            self.assertTrue(primary.acquire())
            self.assertFalse(secondary.acquire())
        finally:
            secondary.close()
            primary.close()

        class RequestSocket:
            def readAll(self):
                return b"activate"

            def write(self, _data):
                return 2

            def flush(self):
                return True

            def disconnectFromServer(self):
                return None

        primary._read_request(RequestSocket())
        self.assertEqual(activations, [True])


if __name__ == "__main__":
    unittest.main()
