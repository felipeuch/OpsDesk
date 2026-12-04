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

from modules.smile_treatments import automation, config, robot
from ui.pages import smile_treatments_create_page as page_module


HEADERS = ["ASIGNATURA", None, "DESCRIPCION", "APLICACION", "COSTO 2026", "TRABAJO LABORATORIO"]


class SmileTreatmentsTests(unittest.TestCase):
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

    def create_excel(self, path, rows, headers=HEADERS):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(list(headers))
        for row in rows:
            sheet.append(list(row))
        workbook.save(path)
        workbook.close()

    def test_normalizar_costo(self):
        self.assertEqual(automation.normalizar_costo(10300), 10300)
        self.assertEqual(automation.normalizar_costo(4500.0), 4500)
        self.assertEqual(automation.normalizar_costo("10.300"), 10300)
        self.assertEqual(automation.normalizar_costo("$ 4.500"), 4500)
        self.assertIsNone(automation.normalizar_costo("4500,50"))
        self.assertIsNone(automation.normalizar_costo("abc"))
        self.assertIsNone(automation.normalizar_costo(-5))

    def test_normalizar_aplicacion(self):
        self.assertEqual(automation.normalizar_aplicacion("General"), "GENERAL")
        self.assertEqual(automation.normalizar_aplicacion("Sección"), "SECCION")
        self.assertEqual(automation.normalizar_aplicacion("entre dientes"), "ENTRE DIENTES")
        self.assertEqual(automation.normalizar_aplicacion("INTERSECCION"), "ENTRE DIENTES")
        self.assertEqual(automation.normalizar_aplicacion("OTRA"), "")

    def test_analyze_excel_like_arancel(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, [
            ("SERV. RADIOLOGIA", None, "ANALISIS CEFALOMETRICO", "GENERAL", 10300, None),
            ("SERV. RADIOLOGIA", None, "BITE-WING ADULTO", "PIEZA", "18.700", None),
            ("SERV. RADIOLOGIA", None, "ANALISIS  cefalometrico", "GENERAL", 1, None),
            ("SERVICIO DE LABORATORIO", None, "LAB SIN TRABAJO", "PIEZA", 1000, None),
            ("SERVICIO DE LABORATORIO", None, "LAB OK", "PIEZA", 1000, "CORONA X"),
            ("SERV. RADIOLOGIA", None, "SIN COSTO", "GENERAL", None, None),
            ("SERV. RADIOLOGIA", None, "APLIC MALA", "OTRA", 5, None),
        ])
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertTrue(info["has_application"])
        self.assertEqual(
            [r["description"] for r in info["records"]],
            ["ANALISIS CEFALOMETRICO", "BITE-WING ADULTO", "LAB SIN TRABAJO", "LAB OK"],
        )
        self.assertEqual(info["records"][1]["cost"], 18700)
        # Repetida, sin costo y aplicación desconocida. La de laboratorio sin
        # trabajo ya no es problema: se usa el trabajo elegido en OpsDesk.
        self.assertEqual(len(info["issues"]), 3)
        self.assertEqual(info["lab_rows_without_work"], 1)

    def test_excel_requires_main_columns(self):
        path = self.config.input_dir / "b.xlsx"
        self.create_excel(path, [("X", "Y")], headers=["ASIGNATURA", "DESCRIPCION"])
        self.assertFalse(automation.inspect_excel(path)["valid"])

    def test_template(self):
        path = automation.create_template(self.root / "t.xlsx")
        workbook = load_workbook(path)
        self.assertEqual(
            [c.value for c in workbook.active[1]],
            ["ASIGNATURA", "DESCRIPCION", "APLICACION", "COSTO", "TRABAJO LABORATORIO"],
        )
        workbook.close()

    def test_helpers(self):
        self.assertEqual(robot.costo_desde_lista("9,400.00"), 9400)
        self.assertEqual(robot.costo_desde_lista("0.00"), 0)
        self.assertTrue(robot.misma_descripcion("Bite-Wing  Pediátrico", "BITE-WING PEDIATRICO"))
        registro = {"application": "PIEZA"}
        self.assertEqual(robot.aplicacion_para(registro, automation.SEGUN_EXCEL), "PIEZA")
        self.assertEqual(robot.aplicacion_para(registro, "GENERAL"), "GENERAL")

    def test_robot_validates_inputs(self):
        with self.assertRaises(ValueError):
            robot.procesar_creaciones("", "", "GENERAL", config=self.config)
        with self.assertRaises(ValueError):
            robot.procesar_creaciones("u", "p", "OTRA", config=self.config)

    def test_page_requires_application_and_confirms(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, [("SERV. RADIOLOGIA", None, "BITE-WING, ADULTO", "GENERAL", 18700, None)])
        with (
            patch.object(page_module, "load_config", return_value=self.config),
            patch.object(page_module, "is_automation_available", return_value=True),
        ):
            page = page_module.SmileTreatmentsCreatePage()
            self.assertFalse(page.execute_button.isEnabled())
            page.application_combo.setCurrentIndex(
                page.application_combo.findData(automation.SEGUN_EXCEL)
            )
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
            self.assertEqual(emitted, [(str(path), automation.SEGUN_EXCEL, False)])
            self.assertIn("BITE-WING, ADULTO", captured["items"][0])
            self.assertIn("$18.700", captured["items"][0])
        page.deleteLater()

    def test_lab_rows_without_work_are_allowed(self):
        path = self.config.input_dir / "lab.xlsx"
        self.create_excel(
            path,
            [("servicio de laboratorio", None, " prueba 2", "general", 2000)],
            headers=["ASIGNATURA", None, "DESCRIPCION", "APLICACION", "COSTO 2026"],
        )
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual(info["issues"], [])
        self.assertEqual(info["records"][0]["description"], "prueba 2")
        self.assertEqual(info["records"][0]["lab_work"], "")
        with (
            patch.object(page_module, "load_config", return_value=self.config),
            patch.object(page_module, "is_automation_available", return_value=True),
        ):
            page = page_module.SmileTreatmentsCreatePage()
            page.application_combo.setCurrentIndex(page.application_combo.findData("GENERAL"))
            emitted = []
            page.execute_requested.connect(lambda *args: emitted.append(args))
            with patch.object(
                page_module.ConfirmListDialog, "exec", return_value=QDialog.DialogCode.Accepted
            ):
                page.request_execution()
            self.assertEqual(emitted, [(str(path), "GENERAL", False)])
        page.deleteLater()
    def test_follows_smile_environment(self):
        """Producción .cl por defecto; .net (VPN) con OPSDESK_SMILE_BASE_URL."""
        import importlib
        cases = {
            "": "https://smileclinica.udd.cl/ADMINISTRADOR/",
            "http://smileclinica.udd.net": "http://smileclinica.udd.net/ADMINISTRADOR/",
        }
        try:
            for value, prefix in cases.items():
                with patch.dict(os.environ, {"OPSDESK_SMILE_BASE_URL": value}):
                    module = importlib.reload(config)
                    for cfg in (
                        module.get_default_config(self.root),
                        module.get_update_config(self.root),
                        module.get_deactivate_config(self.root),
                    ):
                        for url in (cfg.login_url, cfg.list_url, cfg.add_url):
                            self.assertTrue(url.startswith(prefix), url)
        finally:
            with patch.dict(os.environ, {"OPSDESK_SMILE_BASE_URL": ""}):
                importlib.reload(config)

if __name__ == "__main__":
    unittest.main()
