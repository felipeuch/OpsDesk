import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from PySide6.QtWidgets import QApplication
from modules.smile_documents import automation
from ui.pages import smile_documents_page


class SmileDocumentsFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.config = SimpleNamespace(
            pending_dir=root / "Pendientes",
            processed_dir=root / "Procesados",
            error_dir=root / "Error",
            log_dir=root / "Logs",
            smile_url="https://example.invalid",
        )
        for directory in (
            self.config.pending_dir,
            self.config.processed_dir,
            self.config.error_dir,
            self.config.log_dir,
        ):
            directory.mkdir(parents=True)

        self.config_patch = patch.object(
            automation,
            "load_config",
            return_value=self.config,
        )
        self.config_patch.start()

    def tearDown(self):
        self.config_patch.stop()
        self.temp_dir.cleanup()

    def test_clean_processed_empty(self):
        result = automation.limpiar_pdfs_procesados()

        self.assertEqual(result["encontrados"], 0)
        self.assertEqual(result["eliminados"], 0)
        self.assertEqual(result["fallidos"], 0)

    def test_clean_processed_deletes_only_direct_pdfs(self):
        for name in ("uno.pdf", "dos.PDF", "tres.Pdf"):
            (self.config.processed_dir / name).write_bytes(b"pdf")
        text_file = self.config.processed_dir / "notas.txt"
        text_file.write_text("conservar", encoding="utf-8")
        subdirectory = self.config.processed_dir / "subcarpeta"
        subdirectory.mkdir()
        nested_pdf = subdirectory / "anidado.pdf"
        nested_pdf.write_bytes(b"pdf")

        result = automation.limpiar_pdfs_procesados()

        self.assertEqual(result["encontrados"], 3)
        self.assertEqual(result["eliminados"], 3)
        self.assertEqual(result["fallidos"], 0)
        self.assertTrue(text_file.exists())
        self.assertTrue(subdirectory.is_dir())
        self.assertTrue(nested_pdf.exists())

    def test_clean_processed_continues_after_delete_error(self):
        blocked = self.config.processed_dir / "bloqueado.pdf"
        removable = self.config.processed_dir / "removible.pdf"
        blocked.write_bytes(b"pdf")
        removable.write_bytes(b"pdf")
        original_unlink = Path.unlink

        def unlink(path, *args, **kwargs):
            if path.name == blocked.name:
                raise PermissionError("archivo bloqueado")
            return original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=unlink):
            result = automation.limpiar_pdfs_procesados()

        self.assertEqual(result["eliminados"], 1)
        self.assertEqual(result["fallidos"], 1)
        self.assertTrue(blocked.exists())
        self.assertFalse(removable.exists())

    def test_delete_error_pdf_keeps_other_files(self):
        selected = self.config.error_dir / "82455.PDF"
        other = self.config.error_dir / "91231.pdf"
        selected.write_bytes(b"pdf")
        other.write_bytes(b"pdf")

        result = automation.eliminar_pdf_error(selected.name)

        self.assertEqual(result["estado"], "eliminado")
        self.assertFalse(selected.exists())
        self.assertTrue(other.exists())

    def test_delete_error_reports_missing_file(self):
        result = automation.eliminar_pdf_error("inexistente.pdf")

        self.assertEqual(result["estado"], "inexistente")

    def test_delete_error_rejects_non_pdf_and_subdirectory(self):
        text_file = self.config.error_dir / "notas.txt"
        text_file.write_text("conservar", encoding="utf-8")
        nested_dir = self.config.error_dir / "subcarpeta"
        nested_dir.mkdir()
        nested_pdf = nested_dir / "anidado.pdf"
        nested_pdf.write_bytes(b"pdf")

        text_result = automation.eliminar_pdf_error(text_file.name)
        nested_result = automation.eliminar_pdf_error(
            str(Path("subcarpeta") / nested_pdf.name)
        )

        self.assertEqual(text_result["estado"], "invalido")
        self.assertEqual(nested_result["estado"], "invalido")
        self.assertTrue(text_file.exists())
        self.assertTrue(nested_pdf.exists())

    def test_file_operations_preserve_audit_and_history(self):
        processed = self.config.processed_dir / "procesado.pdf"
        failed = self.config.error_dir / "fallido.pdf"
        audit = self.config.log_dir / "log_cargas_smile.csv"
        history = Path(self.temp_dir.name) / "opsdesk.db"
        processed.write_bytes(b"pdf")
        failed.write_bytes(b"pdf")
        audit.write_text("auditoria", encoding="utf-8")
        history.write_bytes(b"sqlite-history")

        automation.limpiar_pdfs_procesados()
        automation.eliminar_pdf_error(failed.name)

        self.assertEqual(audit.read_text(encoding="utf-8"), "auditoria")
        self.assertEqual(history.read_bytes(), b"sqlite-history")

    def test_page_refresh_updates_counts_and_actions(self):
        (self.config.processed_dir / "procesado.PDF").write_bytes(b"pdf")
        (self.config.error_dir / "fallido.pdf").write_bytes(b"pdf")

        with patch.object(
            smile_documents_page,
            "load_config",
            return_value=self.config,
        ):
            page = smile_documents_page.SmileDocumentsPage()
            self.assertEqual(page.processed_table.rowCount(), 1)
            self.assertEqual(page.error_table.rowCount(), 1)
            self.assertTrue(page.clear_processed_button.isEnabled())
            self.assertFalse(page.error_delete_button.isEnabled())

            page.error_table.selectRow(0)
            self.assertTrue(page.error_delete_button.isEnabled())

            automation.limpiar_pdfs_procesados()
            automation.eliminar_pdf_error("fallido.pdf")
            page.refresh_status()

            self.assertEqual(page.processed_table.rowCount(), 0)
            self.assertEqual(page.error_table.rowCount(), 0)
            self.assertEqual(page.processed_label.text(), "0 documentos procesados")
            self.assertEqual(page.error_label.text(), "0 documentos con error")
            self.assertFalse(page.clear_processed_button.isEnabled())
            self.assertFalse(page.error_delete_button.isEnabled())
            page.deleteLater()


if __name__ == "__main__":
    unittest.main()
