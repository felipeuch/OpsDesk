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

from modules.smile_unassign import automation, config, robot
from ui.pages import smile_unassign_page


class SmileUnassignTests(unittest.TestCase):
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

    def create_excel(self, path, header="CODIGO", values=()):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append([header])
        for value in values:
            sheet.append([value])
        workbook.save(path)
        workbook.close()

    def test_normalizar_codigo(self):
        self.assertEqual(automation.normalizar_codigo(116540), "116540")
        self.assertEqual(automation.normalizar_codigo(116540.0), "116540")
        self.assertEqual(automation.normalizar_codigo(" 116541 "), "116541")
        self.assertEqual(automation.normalizar_codigo("12a"), "")
        self.assertEqual(automation.normalizar_codigo(None), "")

    def test_config_paths_and_urls(self):
        base = self.root / "OpsDesk" / "automations" / "smile_unassign"
        self.assertEqual(self.config.input_dir, base / "Entrada")
        self.assertTrue(self.config.control_url.endswith("/index.php/control"))
        self.assertNotIn("ADMINISTRADOR", self.config.login_url)

    def test_analyze_excel_codes_and_problems(self):
        path = self.config.input_dir / "pacientes.xlsx"
        self.create_excel(
            path, header="Codigo Paciente", values=[116540, "116541", "12a", 116540, None]
        )
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual(info["codes"], ["116540", "116541"])
        self.assertEqual(len(info["issues"]), 2)

    def test_excel_without_code_column(self):
        path = self.config.input_dir / "x.xlsx"
        self.create_excel(path, header="RUT", values=["1-9"])
        self.assertFalse(automation.inspect_excel(path)["valid"])

    def test_template(self):
        path = automation.create_template(self.root / "p.xlsx")
        workbook = load_workbook(path)
        self.assertEqual(workbook.active["A1"].value, "CODIGO")
        workbook.close()

    def test_audit_summary(self):
        path = self.config.log_dir / "a.csv"
        path.write_text(
            "fecha;estado\n1;DESASIGNADO\n2;DESASIGNADO\n3;SIN_ASIGNACIONES\n"
            "4;NO_ENCONTRADO\n5;ERROR\n6;EN_ALTA\n",
            encoding="utf-8-sig",
        )
        summary = automation.read_audit_summary(path)
        self.assertEqual(summary["unassigned"], 2)
        self.assertEqual(summary["not_found"], 2)
        self.assertEqual(summary["errors"], 1)

    def test_firma_identifies_assignment(self):
        a = {"grupo": "223", "alumno_codigo": "0", "asignatura": "TTM", "fecha": "21-08"}
        b = dict(a, fecha="22-08")
        self.assertNotEqual(robot.firma(a), robot.firma(b))

    def test_robot_requires_credentials(self):
        with self.assertRaises(ValueError):
            robot.procesar_desasignaciones("", "", config=self.config)

    def test_page_confirms_before_execution(self):
        path = self.config.input_dir / "pacientes.xlsx"
        self.create_excel(path, values=[116540, 116541])
        with (
            patch.object(smile_unassign_page, "load_config", return_value=self.config),
            patch.object(smile_unassign_page, "is_automation_available", return_value=True),
        ):
            page = smile_unassign_page.SmileUnassignPage()
            self.assertTrue(page.execute_button.isEnabled())
            emitted = []
            page.execute_requested.connect(emitted.append)
            with patch.object(
                smile_unassign_page.ConfirmListDialog, "exec",
                return_value=QDialog.DialogCode.Rejected,
            ):
                page.request_execution()
            self.assertEqual(emitted, [])
            with patch.object(
                smile_unassign_page.ConfirmListDialog, "exec",
                return_value=QDialog.DialogCode.Accepted,
            ):
                page.request_execution()
            self.assertEqual(emitted, [str(path)])
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
