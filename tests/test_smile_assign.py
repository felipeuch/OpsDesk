import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from openpyxl import Workbook, load_workbook
from PySide6.QtWidgets import QApplication, QDialog

from modules.smile_assign import automation, config, robot
from ui.pages import smile_assign_page


OPCIONES = [
    {"value": "", "text": "::seleccione::"},
    {"value": "1", "text": "SILVA FRAILE FELIPE ANDRÉS"},
    {"value": "2", "text": "SILVA ROJAS FELIPE"},
    {"value": "3", "text": "PÉREZ SOTO ANA MARÍA"},
    {"value": "4", "text": "FELIPE SILVA JUAN"},
]


class SmileAssignTests(unittest.TestCase):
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

    def create_excel(self, path, rows, headers=("CODIGO", "ALUMNO")):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(list(headers))
        for row in rows:
            sheet.append(list(row))
        workbook.save(path)
        workbook.close()

    # --- coincidencia de alumnos -----------------------------------------

    def test_coincide_alumno_rules(self):
        self.assertTrue(robot.coincide_alumno("SILVA FELIPE", "SILVA FRAILE FELIPE ANDRÉS"))
        self.assertTrue(robot.coincide_alumno("silva fraile felipe andres", "SILVA FRAILE FELIPE ANDRÉS"))
        self.assertFalse(robot.coincide_alumno("FELIPE SILVA", "SILVA FRAILE FELIPE ANDRÉS"))
        self.assertFalse(robot.coincide_alumno("SILVA JUAN", "SILVA FRAILE FELIPE ANDRÉS"))

    def test_elegir_alumno_unique_ambiguous_missing(self):
        elegido, _ = robot.elegir_alumno("SILVA FRAILE FELIPE", OPCIONES)
        self.assertEqual(elegido["value"], "1")
        elegido, candidatos = robot.elegir_alumno("SILVA FELIPE", OPCIONES)
        self.assertIsNone(elegido)
        self.assertEqual(len(candidatos), 2)
        elegido, _ = robot.elegir_alumno("PEREZ ANA", OPCIONES)
        self.assertEqual(elegido["value"], "3")
        elegido, candidatos = robot.elegir_alumno("GONZALEZ JUAN", OPCIONES)
        self.assertIsNone(elegido)
        self.assertEqual(candidatos, [])

    def test_exact_name_wins_over_partial(self):
        opciones = OPCIONES + [{"value": "5", "text": "SILVA ROJAS FELIPE IGNACIO"}]
        elegido, _ = robot.elegir_alumno("SILVA ROJAS FELIPE", opciones)
        self.assertEqual(elegido["value"], "2")

    # --- Excel -----------------------------------------------------------

    def test_analyze_excel(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, [
            (116540, "Silva Fraile Felipe"),
            ("116541", "SILVA FELIPE"),
            ("abc", "X Y"),
            (116542, ""),
            (116540, "SILVA FRAILE FELIPE"),
        ], headers=("Codigo Paciente", "Nombre Alumno"))
        info = automation.inspect_excel(path)
        self.assertTrue(info["valid"])
        self.assertEqual([r["code"] for r in info["records"]], ["116540", "116541"])
        # "abc" inválido y la fila repetida; la fila sin alumno se ignora sin reclamo.
        self.assertEqual(len(info["issues"]), 2)
        self.assertEqual(info["without_student"], 1)

    def test_excel_needs_both_columns(self):
        path = self.config.input_dir / "b.xlsx"
        self.create_excel(path, [(116540,)], headers=("CODIGO",))
        self.assertFalse(automation.inspect_excel(path)["valid"])

    def test_template_has_test_patients(self):
        path = automation.create_template(self.root / "p.xlsx")
        workbook = load_workbook(path)
        sheet = workbook.active
        self.assertEqual([c.value for c in sheet[1]], ["CODIGO", "ALUMNO", "NOMBRE PACIENTE"])
        self.assertEqual(sheet["A2"].value, 116540)
        self.assertEqual(sheet["C2"].value, "UDD PACIENTE PRUEBA - UNO")
        self.assertIsNone(sheet["B2"].value)
        self.assertEqual(sheet.max_row - 1, len(automation.PACIENTES_PRUEBA))
        workbook.close()
        # Sin completar ALUMNO no hay nada que asignar.
        info = automation.inspect_excel(path)
        self.assertFalse(info["valid"])
        self.assertEqual(info["without_student"], len(automation.PACIENTES_PRUEBA))

    def test_accents_and_enie_match_both_ways(self):
        opciones = [
            {"value": "1", "text": "MUÑOZ PÉREZ JOSÉ"},
            {"value": "2", "text": "NUNEZ ROJAS ANA"},
        ]
        self.assertEqual(robot.elegir_alumno("MUNOZ PEREZ JOSE", opciones)[0]["value"], "1")
        self.assertEqual(robot.elegir_alumno("Muñoz José", opciones)[0]["value"], "1")
        self.assertEqual(robot.elegir_alumno("NÚÑEZ ANA", opciones)[0]["value"], "2")
        self.assertEqual(robot.elegir_alumno("nunez rojas ana", opciones)[0]["value"], "2")

    def test_robot_requires_subjects(self):
        with self.assertRaises(ValueError):
            robot.procesar_asignaciones("u", "p", [], config=self.config)

    # --- Interfaz --------------------------------------------------------

    def test_page_requires_subject_and_confirms(self):
        path = self.config.input_dir / "a.xlsx"
        self.create_excel(path, [(116540, "SILVA FELIPE")])
        with (
            patch.object(smile_assign_page, "load_config", return_value=self.config),
            patch.object(smile_assign_page, "is_automation_available", return_value=True),
        ):
            page = smile_assign_page.SmileAssignPage()
            self.assertFalse(page.execute_button.isEnabled())
            page.subject_list.item(0).setCheckState(Qt.CheckState.Checked)
            self.assertTrue(page.execute_button.isEnabled())
            emitted = []
            page.execute_requested.connect(lambda p, s: emitted.append((p, s)))
            with patch.object(
                smile_assign_page.ConfirmListDialog, "exec",
                return_value=QDialog.DialogCode.Accepted,
            ):
                page.request_execution()
            self.assertEqual(emitted, [(str(path), [page.subject_list.item(0).text()])])
        page.deleteLater()

    def test_summary_lists_students_not_found(self):
        from ui.main_window import MainWindow
        missing = [{"codigo": "116544", "alumno": "GONZALEZ JUAN", "asignatura": "CLINICA X"}]
        text = MainWindow.students_to_review_text(missing, [])
        self.assertIn("No se encontró al alumno GONZALEZ JUAN en la clínica CLINICA X", text)
        many = missing * 20
        self.assertIn("y 8 más", MainWindow.students_to_review_text(many, []))
        self.assertEqual(MainWindow.students_to_review_text([], []), "")

    def test_audit_counts_students_not_found_as_problems(self):
        path = self.config.log_dir / "a.csv"
        path.write_text(
            "fecha;estado\n1;ASIGNADO\n2;ALUMNO_NO_ENCONTRADO\n3;ALUMNO_AMBIGUO\n4;YA_ASIGNADO\n",
            encoding="utf-8-sig",
        )
        summary = automation.read_audit_summary(path)
        self.assertEqual((summary["assigned"], summary["already"], summary["errors"]), (1, 1, 2))


if __name__ == "__main__":
    unittest.main()
