import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from openpyxl import Workbook, load_workbook
from PySide6.QtWidgets import QApplication, QDialog

from modules.smile_students_delete import automation, config, robot
from ui.dialogs.confirm_delete_students_dialog import (
    ConfirmDeleteStudentsDialog,
    formatear_rut,
)
from ui.pages import smile_students_delete_page


class SmileStudentsDeleteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.config = config.get_default_config(self.root)
        automation.prepare_directories(self.config)

    def tearDown(self):
        QApplication.processEvents()
        gc.collect()
        self.temp_dir.cleanup()

    def create_excel(self, path, header="RUT", values=(), header_row=1):
        workbook = Workbook()
        sheet = workbook.active
        sheet.cell(header_row, 1, header)
        for offset, value in enumerate(values, start=header_row + 1):
            sheet.cell(offset, 1, value)
        workbook.save(path)
        workbook.close()

    # --- RUT y Excel -----------------------------------------------------

    def test_rut_valido_checks_verifier_digit(self):
        self.assertTrue(automation.rut_valido("123456785"))
        self.assertTrue(automation.rut_valido("51266633"))
        self.assertTrue(automation.rut_valido("111111111"))
        self.assertFalse(automation.rut_valido("123456789"))
        self.assertFalse(automation.rut_valido("11111111K"))
        self.assertFalse(automation.rut_valido(""))
        self.assertFalse(automation.rut_valido("ABC"))

    def test_config_uses_own_programdata_folder(self):
        base = self.root / "OpsDesk" / "automations" / "smile_students_deactivate"
        self.assertEqual(self.config.input_dir, base / "Entrada")
        self.assertEqual(self.config.log_dir, base / "Logs")

    def test_analyze_excel_reads_ruts_and_reports_problems(self):
        path = self.config.input_dir / "bajas.xlsx"
        self.create_excel(
            path,
            header="Run Alumno",
            values=["12.345.678-5", "12345678-9", "12.345.678-5", None, "5.126.663-3"],
            header_row=3,
        )
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual(info["ruts"], ["123456785", "51266633"])
        problems = [issue["problem"] for issue in info["issues"]]
        self.assertEqual(len(problems), 2)
        self.assertIn("Dígito verificador", problems[0])
        self.assertIn("repetido", problems[1])

    def test_excel_without_rut_column_is_incompatible(self):
        path = self.config.input_dir / "otro.xlsx"
        self.create_excel(path, header="NOMBRE", values=["Ana"])
        info = automation.inspect_excel(path)
        self.assertEqual(info["classification"], automation.INCOMPATIBLE)
        self.assertFalse(info["valid"])

    def test_template_has_only_rut_column(self):
        path = automation.create_template(self.root / "plantilla.xlsx")
        workbook = load_workbook(path)
        self.assertEqual(workbook.active["A1"].value, "RUT")
        self.assertIsNone(workbook.active["B1"].value)
        workbook.close()

    def test_audit_summary_counts_states(self):
        path = self.config.log_dir / "a.csv"
        path.write_text(
            "fecha;estado\n1;INACTIVADO\n2;NO_ENCONTRADO\n3;ERROR\n4;OMITIDO\n",
            encoding="utf-8-sig",
        )
        summary = automation.read_audit_summary(path)
        self.assertEqual(summary["records"], 4)
        self.assertEqual(summary["inactivated"], 1)
        self.assertEqual(summary["not_found"], 1)
        self.assertEqual(summary["errors"], 1)

    # --- Robot -----------------------------------------------------------

    def test_filas_por_rut_requires_exact_rut(self):
        filas = [
            {"id": "fila_1", "clave": "123456785"},
            {"id": "fila_2", "clave": "1234567850"},
            {"id": "fila_3", "clave": "12.345.678-5"},
            {"id": "otra", "clave": "123456785"},
        ]
        encontrados = robot.filas_por_rut(filas, "123456785")
        self.assertEqual([fila["id"] for fila in encontrados], ["fila_1", "fila_3"])

    def test_robot_requires_credentials(self):
        with self.assertRaises(ValueError):
            robot.procesar_inactivaciones("", "", config=self.config)

    # --- Interfaz --------------------------------------------------------

    def test_format_rut(self):
        self.assertEqual(formatear_rut("123456785"), "12.345.678-5")
        self.assertEqual(formatear_rut("51266633"), "5.126.663-3")

    def test_confirmation_dialog_lists_every_rut(self):
        dialog = ConfirmDeleteStudentsDialog("bajas.xlsx", ["123456785", "51266633"])
        self.assertEqual(dialog.rut_list.count(), 2)
        self.assertIn("Inactivar 2", dialog.delete_button.text())
        dialog.deleteLater()

    def test_page_confirms_before_emitting_execution(self):
        path = self.config.input_dir / "bajas.xlsx"
        self.create_excel(path, values=["12.345.678-5"])
        with (
            patch.object(smile_students_delete_page, "load_config", return_value=self.config),
            patch.object(smile_students_delete_page, "is_automation_available", return_value=True),
        ):
            page = smile_students_delete_page.SmileStudentsDeletePage()
            self.assertTrue(page.execute_button.isEnabled())
            emitted = []
            page.execute_requested.connect(emitted.append)

            with patch.object(
                smile_students_delete_page.ConfirmDeleteStudentsDialog,
                "exec",
                return_value=QDialog.DialogCode.Rejected,
            ):
                page.request_execution()
            self.assertEqual(emitted, [])

            with patch.object(
                smile_students_delete_page.ConfirmDeleteStudentsDialog,
                "exec",
                return_value=QDialog.DialogCode.Accepted,
            ):
                page.request_execution()
            self.assertEqual(emitted, [str(path)])
        page.deleteLater()

    def test_page_disables_execution_without_valid_excel(self):
        with (
            patch.object(smile_students_delete_page, "load_config", return_value=self.config),
            patch.object(smile_students_delete_page, "is_automation_available", return_value=True),
        ):
            page = smile_students_delete_page.SmileStudentsDeletePage()
        self.assertFalse(page.execute_button.isEnabled())
        page.deleteLater()

    # --- Auditorías ------------------------------------------------------

    def test_delete_audit_files_only_inside_log_dir(self):
        inside = self.config.log_dir / "a.csv"
        inside.write_text("x", encoding="utf-8")
        outside = self.root / "fuera.csv"
        outside.write_text("x", encoding="utf-8")
        not_csv = self.config.log_dir / "b.xlsx"
        not_csv.write_bytes(b"x")
        result = automation.delete_audit_files(
            [inside, outside, not_csv], self.config.log_dir
        )
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["failed"], 2)
        self.assertFalse(inside.exists())
        self.assertTrue(outside.exists())
        self.assertTrue(not_csv.exists())

    def test_page_deletes_selected_and_cleans_audits(self):
        for name in ("a.csv", "b.csv", "c.csv"):
            (self.config.log_dir / name).write_text(
                "fecha;estado\n1;INACTIVADO\n", encoding="utf-8-sig"
            )
        with (
            patch.object(smile_students_delete_page, "load_config", return_value=self.config),
            patch.object(smile_students_delete_page, "is_automation_available", return_value=True),
            patch.object(smile_students_delete_page.QMessageBox, "information"),
        ):
            page = smile_students_delete_page.SmileStudentsDeletePage()
            self.assertEqual(page.audit_table.rowCount(), 3)
            page.audit_table.selectRow(0)
            page.audit_table.selectionModel().select(
                page.audit_table.model().index(1, 0),
                page.audit_table.selectionModel().SelectionFlag.Select
                | page.audit_table.selectionModel().SelectionFlag.Rows,
            )
            QApplication.processEvents()
            self.assertTrue(page.audit_delete_button.isEnabled())
            self.assertFalse(page.audit_open_button.isEnabled())
            with patch.object(page, "confirm", return_value=True):
                page.delete_selected_audits()
            self.assertEqual(page.audit_table.rowCount(), 1)
            with patch.object(page, "confirm", return_value=False):
                page.clean_audits()
            self.assertEqual(page.audit_table.rowCount(), 1)
            with patch.object(page, "confirm", return_value=True):
                page.clean_audits()
            self.assertEqual(page.audit_table.rowCount(), 0)
            self.assertFalse(page.audit_clean_button.isEnabled())
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
