import gc
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from PySide6.QtWidgets import QApplication, QDialog

from infrastructure.database import database
from ui.pages import history_page


class HistoryCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        directory = Path(self.temp_dir.name) / "database"
        self.patches = [
            patch.object(database, "DATABASE_DIR", directory),
            patch.object(database, "DATABASE_PATH", directory / "opsdesk.db"),
        ]
        for item in self.patches:
            item.start()
        database.initialize_database()
        now = datetime.now()
        for days in (0, 10, 40, 100):
            started = now - timedelta(days=days)
            database.save_execution(
                module_id="test", module_name=f"Prueba {days}",
                started_at=started, finished_at=started,
                status="completed", username=None,
                total=1, processed=1, errors=0, skipped=0,
            )

    def tearDown(self):
        for item in self.patches:
            item.stop()
        QApplication.processEvents()
        gc.collect()
        self.temp_dir.cleanup()

    def test_clear_older_than_keeps_recent_records(self):
        removed = database.clear_executions(datetime.now() - timedelta(days=30))
        self.assertEqual(removed, 2)
        self.assertEqual(database.count_executions(), 2)

    def test_delete_and_clear_all(self):
        ids = [row["id"] for row in database.get_executions()]
        self.assertEqual(database.delete_executions(ids[:1]), 1)
        self.assertEqual(database.count_executions(), 3)
        self.assertEqual(database.clear_executions(), 3)
        self.assertEqual(database.count_executions(), 0)

    def test_page_clear_history_with_confirmation(self):
        page = history_page.HistoryPage()
        self.assertTrue(page.clear_button.isEnabled())
        with (
            patch.object(history_page.ClearHistoryDialog, "exec", return_value=QDialog.DialogCode.Accepted),
            patch.object(history_page.ClearHistoryDialog, "selected_cutoff", return_value=None),
            patch.object(page, "confirm", return_value=False),
        ):
            page.clear_history()
        self.assertEqual(database.count_executions(), 4)
        with (
            patch.object(history_page.ClearHistoryDialog, "exec", return_value=QDialog.DialogCode.Accepted),
            patch.object(history_page.ClearHistoryDialog, "selected_cutoff", return_value=None),
            patch.object(page, "confirm", return_value=True),
            patch.object(history_page.QMessageBox, "information"),
        ):
            page.clear_history()
        self.assertEqual(database.count_executions(), 0)
        self.assertFalse(page.clear_button.isEnabled())
        page.deleteLater()

    def test_page_deletes_single_record(self):
        page = history_page.HistoryPage()
        execution = database.get_executions()[0]
        with patch.object(page, "confirm", return_value=True):
            page.delete_execution(execution)
        self.assertEqual(database.count_executions(), 3)
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
