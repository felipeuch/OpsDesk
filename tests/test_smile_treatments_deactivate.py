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

from modules.smile_treatments import config, deactivate_automation as automation
from modules.smile_treatments import deactivate_robot as robot
from ui.pages import smile_treatments_deactivate_page as page_module


class SmileTreatmentsDeactivateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.config = config.get_deactivate_config(self.root)
        automation.prepare_directories(self.config)

    def tearDown(self):
        QApplication.processEvents()
        gc.collect()
        self.temp_dir.cleanup()

    def create_excel(self, path, headers, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers)
        for row in rows:
            sheet.append(list(row))
        workbook.save(path)
        workbook.close()

    def test_config_is_separate(self):
        self.assertIn("smile_treatments_deactivate", str(self.config.input_dir))
        self.assertEqual(
            robot.url_consulta(self.config),
            self.config.list_url.replace("/trabajos/tratamientos", "/trabajos/fetch_trabajos/S"),
        )
        self.assertTrue(robot.url_consulta(self.config).endswith(
            "/ADMINISTRADOR/index.php/trabajos/fetch_trabajos/S"))

    def test_code_only_description_only_and_arancel(self):
        path = self.root / "a.xlsx"
        self.create_excel(path, ["CODIGO"], [(1003,), (1883,), (1003,), (None,)])
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual([r["code"] for r in info["records"]], ["1003", "1883"])
        self.assertIn("repetido", info["issues"][0]["problem"])

        self.create_excel(path, ["DESCRIPCION"], [("TRATAMIENTO DE ABSCESOS",)])
        self.assertEqual(automation.inspect_excel(path)["records"][0]["description"],
                         "TRATAMIENTO DE ABSCESOS")

        # El Excel de aranceles (con COSTO 2026) también sirve: el costo se ignora.
        self.create_excel(
            path, ["ASIGNATURA", "CODIGO", "DESCRIPCION", "APLICACION", "COSTO 2026"],
            [("PRE", 1885, "TRATAMIENTO DE COMPLICACIONES POST EXODONCIA", "GENERAL", None)],
        )
        self.assertEqual(automation.inspect_excel(path)["treatments"], 1)

    def test_excel_without_identifier_is_incompatible(self):
        path = self.root / "a.xlsx"
        self.create_excel(path, ["ASIGNATURA", "COSTO"], [("A", 1)])
        self.assertFalse(automation.inspect_excel(path)["valid"])

    def test_template_is_valid(self):
        path = automation.create_template(self.root / "p.xlsx")
        self.assertTrue(automation.inspect_excel(path)["valid"])
        workbook = load_workbook(path)
        self.assertEqual([c.value for c in workbook.active[1]], ["CODIGO", "DESCRIPCION"])
        workbook.close()

    def test_audit_summary(self):
        path = robot.crear_log(self.config)
        for estado in ("INACTIVADO", "INACTIVADO", "YA_INACTIVO", "NO_ENCONTRADO", "ERROR", "OMITIDO"):
            robot.escribir_log(path, "a.xlsx", 2, "1", "1", "d", estado, "")
        summary = automation.read_audit_summary(path)
        self.assertEqual(
            (summary["records"], summary["deactivated"], summary["already"], summary["errors"]),
            (6, 2, 1, 2),
        )

    def test_already_inactive_lookup(self):
        inactivos = {
            "1883": [{"codigo": "11883", "descripcion": "X"}, {"codigo": "1883", "descripcion": "ABSCESOS"}],
            "ABSCESOS": [{"codigo": "1883", "descripcion": "ABSCESOS"}],
        }
        with patch.object(robot, "consultar", side_effect=lambda p, c, t, activos: inactivos.get(t, [])):
            self.assertEqual(
                robot.buscar_inactivo(None, self.config, {"code": "1883", "description": ""})["codigo"],
                "1883",
            )
            self.assertEqual(
                robot.buscar_inactivo(None, self.config, {"code": "", "description": "ABSCESOS"})["codigo"],
                "1883",
            )
            self.assertIsNone(
                robot.buscar_inactivo(None, self.config, {"code": "188", "description": ""})
            )

    def test_verify_requires_inactive_and_not_active(self):
        def fake(estado):
            return lambda p, c, t, activos: (
                [{"codigo": "1883"}] if activos == estado else []
            )
        with patch.object(robot, "consultar", side_effect=fake(False)):
            robot.verificar_inactivo(None, self.config, "1883")
        with patch.object(robot, "consultar", side_effect=fake(True)):
            with self.assertRaises(robot.InactivarError):
                robot.verificar_inactivo(None, self.config, "1883")

    def test_robot_validates_inputs(self):
        with self.assertRaises(ValueError):
            robot.procesar_inactivaciones("", "", config=self.config)
        with self.assertRaises(ValueError):
            robot.procesar_inactivaciones("u", "p", config=self.config)

    def test_page_confirms_and_emits_path(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, ["CODIGO"], [(1885,)])
        with (
            patch.object(page_module, "load_config", return_value=self.config),
            patch.object(page_module, "is_automation_available", return_value=True),
        ):
            page = page_module.SmileTreatmentsDeactivatePage()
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
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
