import csv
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

from modules.smile_treatments import config, update_automation as automation, update_robot as robot
from ui.pages import smile_treatments_update_page as page_module


# Igual al ARANCEL_2026_PREGRADO.xlsx
HEADERS = ["ASIGNATURA", "CODIGO", "DESCRIPCION", "APLICACION", "COSTO 2026"]



class SmileTreatmentsUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.config = config.get_update_config(self.root)
        automation.prepare_directories(self.config)

    def tearDown(self):
        QApplication.processEvents()
        gc.collect()
        self.temp_dir.cleanup()

    def create_excel(self, path, rows, headers=HEADERS):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers)
        for row in rows:
            sheet.append(list(row))
        workbook.save(path)
        workbook.close()

    def test_config_is_separate(self):
        self.assertIn("smile_treatments_update", str(self.config.input_dir))
        self.assertTrue(self.config.list_url.endswith("/trabajos/tratamientos"))

    def test_analyze_excel_like_arancel(self):
        path = self.root / "a.xlsx"
        self.create_excel(path, [
            ("PRE CIRUGIA 4to", 1003, "EXODONCIA SIMPLE 1 DIENTE (INCLUYE CONTROL Y 1 RX)", "PIEZA", 2),
            ("PRE CIRUGIA 4to", "14757", "TOMA DE BIOPSIA", "GENERAL", "90.500"),
            ("PRE CIRUGIA 4to", 1883, "TRATAMIENTO DE ABSCESOS", "GENERAL", None),
            ("PRE CIRUGIA 4to", 1003, "EXODONCIA SIMPLE 1 DIENTE (INCLUYE CONTROL Y 1 RX)", "PIEZA", 3),
            ("X", None, "SOLO DESCRIPCION", "GENERAL", 100),
            ("X", None, None, "GENERAL", 100),
            (None, None, None, None, None),
        ])
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual(
            [(r["code"], r["cost"]) for r in info["records"]],
            [("1003", 2), ("14757", 90500), ("", 100)],
        )
        problems = {issue["row"]: issue["problem"] for issue in info["issues"]}
        self.assertIn("COSTO inválido", problems[4])
        self.assertIn("repetido", problems[5])
        self.assertIn("Falta CODIGO", problems[7])

    def test_excel_requires_cost_and_identifier(self):
        path = self.root / "a.xlsx"
        self.create_excel(path, [("A", "B")], headers=["ASIGNATURA", "DESCRIPCION"])
        self.assertFalse(automation.inspect_excel(path)["valid"])
        self.create_excel(path, [("A", 1)], headers=["ASIGNATURA", "COSTO"])
        self.assertFalse(automation.inspect_excel(path)["valid"])

    def test_template_is_valid(self):
        path = automation.create_template(self.root / "p.xlsx")
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        workbook = load_workbook(path)
        self.assertEqual(
            [c.value for c in workbook.active[1]], ["CODIGO", "DESCRIPCION", "COSTO"]
        )
        workbook.close()

    def test_audit_summary(self):
        path = self.config.log_dir / "modificacion_tratamientos_1.csv"
        for estado in ("MODIFICADO", "MODIFICADO", "SIN_CAMBIO", "NO_ENCONTRADO", "ERROR", "OMITIDO"):
            robot.escribir_log(path, "a.xlsx", 2, "1", "1", "d", 1, 2, estado, "")
        summary = automation.read_audit_summary(path)
        self.assertEqual(
            (summary["records"], summary["modified"], summary["unchanged"], summary["errors"]),
            (6, 2, 1, 2),
        )
        with path.open(encoding="utf-8-sig") as file:
            self.assertEqual(next(csv.reader(file, delimiter=";")), robot.LOG_HEADERS)

    def run_locate(self, registro, by_code, by_description):
        with (
            patch.object(robot, "buscar", return_value=by_code),
            patch.object(robot, "existentes_por_descripcion", return_value=by_description),
        ):
            return robot.ubicar_tratamiento(object(), registro)

    def test_locate_by_exact_code_only(self):
        rows = [
            {"codigo": "11883", "descripcion": "OTRA", "estandar": "1.00"},
            {"codigo": "1883", "descripcion": "TRATAMIENTO DE ABSCESOS", "estandar": "10,600.00"},
        ]
        fila, como = self.run_locate(
            {"code": "1883", "description": "Tratamiento de abscesos", "cost": 1}, rows, []
        )
        self.assertEqual((fila["codigo"], como), ("1883", "por código"))

    def test_locate_rejects_code_with_other_description(self):
        rows = [{"codigo": "1883", "descripcion": "TRATAMIENTO DE ABSCESOS", "estandar": "1"}]
        with self.assertRaises(robot.ModificarError):
            self.run_locate({"code": "1883", "description": "OTRA COSA", "cost": 1}, rows, [])

    def test_locate_falls_back_to_unique_description(self):
        fila, como = self.run_locate(
            {"code": "14757", "description": "TOMA DE BIOPSIA", "cost": 1},
            [],
            [{"codigo": "11576", "descripcion": "TOMA DE BIOPSIA", "estandar": "83,700.00"}],
        )
        self.assertEqual(fila["codigo"], "11576")
        self.assertIn("14757 no existe", como)

    def test_locate_ambiguous_or_missing(self):
        twins = [{"codigo": "1", "descripcion": "X"}, {"codigo": "2", "descripcion": "X"}]
        with self.assertRaises(robot.ModificarError):
            self.run_locate({"code": "", "description": "X", "cost": 1}, [], twins)
        with self.assertRaises(robot.NoEncontrado):
            self.run_locate({"code": "9", "description": "X", "cost": 1}, [], [])

    def test_robot_validates_inputs(self):
        with self.assertRaises(ValueError):
            robot.procesar_modificaciones("", "", config=self.config)
        with self.assertRaises(ValueError):
            robot.procesar_modificaciones("u", "p", config=self.config)

    def test_page_confirms_and_emits_path(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, [("PRE", 1885, "TRATAMIENTO DE COMPLICACIONES POST EXODONCIA", "GENERAL", 11600)])
        with (
            patch.object(page_module, "load_config", return_value=self.config),
            patch.object(page_module, "is_automation_available", return_value=True),
        ):
            page = page_module.SmileTreatmentsUpdatePage()
            self.assertTrue(page.execute_button.isEnabled())
            emitted = []
            page.execute_requested.connect(lambda *args: emitted.append(args))
            captured = {}

            def fake_exec(dialog):
                captured["items"] = [
                    dialog.item_list.item(i).text() for i in range(dialog.item_list.count())
                ]
                return QDialog.DialogCode.Accepted

            with patch.object(page_module.ConfirmListDialog, "exec", fake_exec):
                page.request_execution()
            self.assertEqual(emitted, [(str(path),)])
            self.assertIn("1885", captured["items"][0])
            self.assertIn("$11.600", captured["items"][0])
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
