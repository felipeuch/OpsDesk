import csv
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from modules.smile_documents import automation


class SmileDocumentsAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_dir = Path(self.temp_dir.name)
        self.config = SimpleNamespace(log_dir=self.log_dir)
        self.config_patch = patch.object(
            automation,
            "load_config",
            return_value=self.config,
        )
        self.config_patch.start()

    def tearDown(self):
        self.config_patch.stop()
        self.temp_dir.cleanup()

    @property
    def log_path(self):
        return self.log_dir / "log_cargas_smile.csv"

    def write_rows(self, rows, headers=None):
        headers = headers or [
            "fecha",
            "archivo",
            "codigo_smile",
            "carpeta_destino",
            "estado",
            "observacion",
        ]
        with open(
            self.log_path,
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as file:
            writer = csv.writer(file, delimiter=";")
            writer.writerow(headers)
            writer.writerows(rows)

    def test_returns_single_error(self):
        self.write_rows(
            [[
                "2026-09-22 10:00:00",
                "82455.pdf",
                "82455",
                "ADITAMENTOS",
                "ERROR",
                "Paciente no encontrado",
            ]]
        )

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertEqual(
            record["observacion"],
            "Paciente no encontrado",
        )

    def test_prefers_latest_error(self):
        self.write_rows(
            [
                [
                    "2026-09-22 10:00:00",
                    "82455.pdf",
                    "82455",
                    "ADITAMENTOS",
                    "ERROR",
                    "Primer error",
                ],
                [
                    "2026-09-22 13:00:00",
                    "82455.pdf",
                    "82455",
                    "ADITAMENTOS",
                    "OK",
                    "Carga posterior",
                ],
                [
                    "2026-09-22 12:00:00",
                    "82455.pdf",
                    "82455",
                    "ADITAMENTOS",
                    "ERROR",
                    "Último error",
                ],
            ]
        )

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertEqual(record["observacion"], "Último error")

    def test_returns_none_for_unknown_file(self):
        self.write_rows(
            [[
                "2026-09-22 10:00:00",
                "82455-otro.pdf",
                "82455",
                "ADITAMENTOS",
                "ERROR",
                "Otro archivo",
            ]]
        )

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertIsNone(record)

    def test_returns_none_when_csv_does_not_exist(self):
        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertIsNone(record)

    def test_returns_none_for_empty_csv(self):
        self.log_path.write_text("", encoding="utf-8-sig")

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertIsNone(record)

    def test_returns_none_for_invalid_encoding(self):
        self.log_path.write_bytes(b"\xff\xfe\x00")

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertIsNone(record)

    def test_handles_incomplete_row(self):
        self.write_rows(
            [["2026-09-22 10:00:00", "82455.pdf"]]
        )

        record = automation.obtener_ultimo_registro_archivo(
            "82455.pdf"
        )

        self.assertIsNotNone(record)
        self.assertEqual(record["observacion"], "")
        self.assertEqual(record["estado"], "")

    def test_batch_lookup_keeps_exact_names_separate(self):
        self.write_rows(
            [
                [
                    "2026-09-22 10:00:00",
                    "82455.pdf",
                    "82455",
                    "ADITAMENTOS",
                    "ERROR",
                    "Archivo principal",
                ],
                [
                    "2026-09-22 11:00:00",
                    "82455-copia.pdf",
                    "82455",
                    "ADITAMENTOS",
                    "ERROR",
                    "Archivo distinto",
                ],
            ]
        )

        records = automation.obtener_ultimos_registros_archivos(
            ["82455.pdf", "82455-copia.pdf"]
        )

        self.assertEqual(
            records["82455.pdf"]["observacion"],
            "Archivo principal",
        )
        self.assertEqual(
            records["82455-copia.pdf"]["observacion"],
            "Archivo distinto",
        )


if __name__ == "__main__":
    unittest.main()
