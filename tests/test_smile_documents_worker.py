import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from PySide6.QtCore import QCoreApplication
from ui.workers.smile_documents_worker import (
    SmileDocumentsWorker,
)


class SmileDocumentsWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = (
            QCoreApplication.instance()
            or QCoreApplication([])
        )

    def test_execution_log_uses_configured_log_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            log_dir = Path(temp_dir) / "Logs configurados"
            config = SimpleNamespace(log_dir=log_dir)
            worker = SmileDocumentsWorker(
                username="operador",
                password="clave-no-registrada",
            )

            with patch(
                "ui.workers.smile_documents_worker.load_config",
                return_value=config,
            ):
                worker.create_log_file()

            relative_path = worker.log_path.relative_to(log_dir)
            self.assertEqual(relative_path.parts[0], "executions")
            self.assertTrue(worker.log_path.exists())

            content = worker.log_path.read_text(encoding="utf-8")
            self.assertIn(
                "Inicio de ejecución Documentos SMILE",
                content,
            )
            self.assertIn("Usuario SMILE: operador", content)
            self.assertNotIn("clave-no-registrada", content)


if __name__ == "__main__":
    unittest.main()
