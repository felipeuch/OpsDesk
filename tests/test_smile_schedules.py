import gc
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from openpyxl import Workbook
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QLabel

from modules.smile_schedules import automation, config, robot
from ui.pages import smile_schedules_page
from ui.workers import smile_schedules_worker


EXPECTED_ALIASES = {
    "POST TITULO ORTODONCIA": [
        "POST. ORTODONCIA", "POST TITULO DE ORTODONCIA"
    ],
    "SERV. RADIOLOGIA": [
        "SERV RADIOLOGIA", "SERVICIO RADIOLOGIA",
        "SERVICIO DE RADIOLOGIA",
    ],
    "SERVICIO DE LABORATORIO": [
        "SERV. LABORATORIO", "SERVICIO LABORATORIO"
    ],
    "DAÑO EQUIPOS CUDD": ["DAÑO DE EQUIPOS CUDD", "DAÑO EQUIPOS"],
}


class SmileSchedulesTests(unittest.TestCase):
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

    def create_excel(
        self, path, sheet_index=0, sheet_name="Alumnos",
        headers=None, rows=None, header_row=1,
    ):
        workbook = Workbook()
        while len(workbook.worksheets) <= sheet_index:
            workbook.create_sheet()
        sheet = workbook.worksheets[sheet_index]
        sheet.title = sheet_name
        headers = headers or ["RUT", "NOMBRE", "PATERNO", "MATERNO"]
        for column, value in enumerate(headers, start=1):
            sheet.cell(header_row, column, value)
        for offset, values in enumerate(rows or [], start=header_row + 1):
            for column, value in enumerate(values, start=1):
                sheet.cell(offset, column, value)
        workbook.save(path)
        workbook.close()

    def test_config_uses_programdata_layout_without_credentials(self):
        base = self.root / "OpsDesk" / "automations" / "smile_schedules"
        self.assertEqual(self.config.input_dir, base / "Entrada")
        self.assertEqual(self.config.processed_dir, base / "Procesados")
        self.assertEqual(self.config.error_dir, base / "Error")
        self.assertEqual(self.config.log_dir, base / "Logs")
        self.assertFalse(hasattr(self.config, "password"))

    def test_original_normalizers_and_rut(self):
        self.assertEqual(robot.normalizar_texto(" Ana   María "), "Ana María")
        self.assertEqual(robot.normalizar_comparacion("Clínica-TTM"), "CLINICA TTM")
        self.assertEqual(robot.clave_normalizada("12.345.678-k"), "12345678K")

    def test_headers_and_students_in_first_sheet(self):
        path = self.root / "primera.xlsx"
        self.create_excel(
            path,
            rows=[["12.345.678-K", "Ana", "Pérez", "Soto"]],
            header_row=4,
        )
        students, sheet = robot.leer_alumnos(path)
        self.assertEqual(sheet, "Alumnos")
        self.assertEqual(len(students), 1)
        self.assertEqual(students[0]["rut"], "12345678K")

    def test_uses_first_compatible_sheet_among_all_sheets(self):
        path = self.root / "tercera.xlsx"
        workbook = Workbook()
        workbook.active.title = "Portada"
        workbook.active.append(["Sin", "Datos"])
        workbook.create_sheet("Notas").append(["Texto"])
        sheet = workbook.create_sheet("Carga válida")
        sheet.append(["RUT", "NOMBRE", "PATERNO", "MATERNO"])
        sheet.append(["1-9", "Ana", "Pérez", "Soto"])
        workbook.save(path)
        workbook.close()

        students, sheet_name = robot.leer_alumnos(path)

        self.assertEqual(sheet_name, "Carga válida")
        self.assertEqual(len(students), 1)

    def test_no_valid_sheet_and_missing_required_data(self):
        invalid = self.root / "invalido.xlsx"
        self.create_excel(invalid, headers=["RUT", "NOMBRE"])
        with self.assertRaisesRegex(ValueError, "ninguna hoja"):
            robot.leer_alumnos(invalid)

        missing = self.root / "faltantes.xlsx"
        self.create_excel(
            missing,
            rows=[[None, "Ana", "P", "M"], ["1-9", None, "P", "M"]],
        )
        students, _ = robot.leer_alumnos(missing)
        self.assertTrue(all(item["error_previo"] for item in students))
        inspection = automation.inspect_excel(missing)
        self.assertTrue(inspection["valid"])
        self.assertEqual(inspection["issues"], 2)

    def test_latest_file_and_temporary_rejection(self):
        older = self.config.input_dir / "anterior.xlsx"
        newer = self.config.input_dir / "reciente.XLSX"
        temporary = self.config.input_dir / "~$reciente.xlsx"
        older.write_bytes(b"old")
        time.sleep(0.01)
        newer.write_bytes(b"new")
        temporary.write_bytes(b"temp")
        files = automation.list_xlsx(self.config.input_dir)
        self.assertEqual(set(files), {older, newer})
        self.assertEqual(automation.select_latest_file(files), newer)

    def test_subjects_aliases_and_fixed_schedule_are_exact(self):
        self.assertEqual(len(robot.ASIGNATURAS), 54)
        self.assertEqual(robot.ALIAS_ASIGNATURAS, EXPECTED_ALIASES)
        self.assertEqual(
            robot.HORARIO,
            {
                "lunes": ("08:30", "19:00"),
                "martes": ("08:30", "19:00"),
                "miercoles": ("08:30", "19:00"),
                "jueves": ("08:30", "19:00"),
                "viernes": ("08:30", "20:30"),
                "sabado": ("08:30", "14:00"),
                "domingo": ("", ""),
            },
        )

    def test_operation_calculation(self):
        self.assertEqual(
            automation.calculate_operations(35, ["A", "B", "C"]), 105
        )

    def test_add_files_copies_and_rejects_invalid_inputs(self):
        source = self.root / "fuente.xlsx"
        self.create_excel(source)
        uppercase = self.root / "otra.XLSX"
        self.create_excel(uppercase)
        invalid = self.root / "datos.csv"
        invalid.write_text("x", encoding="utf-8")
        folder = self.root / "carpeta.xlsx"
        folder.mkdir()
        temporary = self.root / "~$fuente.xlsx"
        temporary.write_bytes(b"temp")

        first = automation.add_input_files(
            [source, uppercase, invalid, folder, temporary], self.config
        )
        second = automation.add_input_files([source], self.config)

        self.assertEqual(first["added"], 2)
        self.assertEqual(first["invalid"], 3)
        self.assertEqual(second["duplicates"], 1)
        self.assertTrue(source.is_file())
        self.assertTrue((self.config.input_dir / source.name).is_file())

    def test_processed_cleanup_and_captures_are_isolated(self):
        processed = self.config.processed_dir / "ok.xlsx"
        processed.write_bytes(b"xlsx")
        processed_text = self.config.processed_dir / "keep.txt"
        processed_text.write_bytes(b"keep")
        capture = self.config.error_dir / "error.png"
        capture.write_bytes(b"png")
        capture_jpg = self.config.error_dir / "error.JPG"
        capture_jpg.write_bytes(b"jpg")
        error_excel = self.config.error_dir / "keep.xlsx"
        error_excel.write_bytes(b"keep")
        subfolder = self.config.error_dir / "folder.png"
        subfolder.mkdir()
        audit = self.config.log_dir / "audit.csv"
        audit.write_bytes(b"keep")

        processed_result = automation.clean_xlsx_files(
            self.config.processed_dir
        )
        capture_result = automation.clean_captures(self.config.error_dir)

        self.assertEqual(processed_result["deleted"], 1)
        self.assertEqual(capture_result["deleted"], 2)
        self.assertTrue(processed_text.is_file())
        self.assertTrue(error_excel.is_file())
        self.assertTrue(subfolder.is_dir())
        self.assertEqual(audit.read_bytes(), b"keep")

    def test_audit_summary(self):
        path = self.config.log_dir / "horarios.csv"
        path.write_text(
            "fecha;estado\n2026;GRABADO\n2026;NO_ENCONTRADO\n"
            "2026;AMBIGUO\n2026;MENSAJE_SMILE\n2026;ERROR\n",
            encoding="utf-8-sig",
        )
        summary = automation.read_audit_summary(path)
        self.assertEqual(summary["records"], 5)
        self.assertEqual(summary["grabbed"], 1)
        self.assertEqual(summary["pending"], 4)

    def test_page_multi_selection_filter_counter_and_enablement(self):
        excel = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(excel, rows=[["1-9", "Ana", "P", "M"]])
        with (
            patch.object(smile_schedules_page, "load_config", return_value=self.config),
            patch.object(smile_schedules_page, "is_automation_available", return_value=True),
        ):
            page = smile_schedules_page.SmileSchedulesPage()
            self.assertEqual(page.selected_subjects(), [])
            self.assertFalse(page.execute_button.isEnabled())
            page.subject_list.item(0).setCheckState(Qt.CheckState.Checked)
            page.subject_list.item(38).setCheckState(Qt.CheckState.Checked)
            page.subject_search.setText("ORTODONCIA")
            QApplication.processEvents()

        self.assertEqual(len(page.selected_subjects()), 2)
        self.assertEqual(page.subject_count.text(), "Seleccionadas: 2")
        self.assertEqual(page.operation_count.text(), "Operaciones máximas: 2")
        self.assertTrue(page.execute_button.isEnabled())
        self.assertEqual(page.pending_table.item(0, 2).text(), "Alumnos")
        page.deleteLater()

    def test_drop_zone_qt_events_use_shared_add_flow(self):
        source = self.root / "drop.Xlsx"
        self.create_excel(source, rows=[["1-9", "Ana", "P", "M"]])
        pdf = self.root / "drop.pdf"
        pdf.write_bytes(b"pdf")
        valid_mime = QMimeData()
        valid_mime.setUrls([QUrl.fromLocalFile(str(source))])
        invalid_mime = QMimeData()
        invalid_mime.setUrls([QUrl.fromLocalFile(str(pdf))])
        web_mime = QMimeData()
        web_mime.setUrls([QUrl("https://example.com/file.xlsx")])
        shared_add = MagicMock(
            side_effect=lambda files: automation.add_input_files(files, self.config)
        )
        with (
            patch.object(smile_schedules_page, "load_config", return_value=self.config),
            patch.object(smile_schedules_page, "is_automation_available", return_value=True),
            patch.object(smile_schedules_page, "add_input_files", shared_add),
            patch.object(smile_schedules_page.QMessageBox, "information"),
            patch.object(smile_schedules_page.QMessageBox, "warning"),
        ):
            page = smile_schedules_page.SmileSchedulesPage()
            zone = page.drop_zone
            zone.resize(600, 100)
            zone.show()
            QApplication.processEvents()
            self.assertTrue(all(
                label.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                for label in zone.findChildren(QLabel)
            ))
            enter = QDragEnterEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, valid_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, enter)
            self.assertTrue(enter.isAccepted())
            self.assertEqual(enter.dropAction(), Qt.DropAction.CopyAction)
            move = QDragMoveEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, valid_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, move)
            self.assertTrue(move.isAccepted())
            drop = QDropEvent(
                QPointF(20, 20), Qt.DropAction.CopyAction, valid_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, drop)
            self.assertTrue(drop.isAccepted())
            local_pdf = QDragEnterEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, invalid_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, local_pdf)
            self.assertTrue(local_pdf.isAccepted())
            rejected = QDragEnterEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, web_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, rejected)
            self.assertFalse(rejected.isAccepted())
        shared_add.assert_called_once()
        self.assertTrue((self.config.input_dir / source.name).is_file())
        self.assertTrue(source.is_file())
        page.deleteLater()

    def test_worker_releases_and_redacts_password(self):
        failures = []
        worker = smile_schedules_worker.SmileSchedulesWorker(
            "admin", "secret-value", [robot.ASIGNATURAS[0]]
        )
        worker.failed.connect(failures.append)
        with (
            patch.object(
                smile_schedules_worker,
                "procesar_horarios_alumnos",
                side_effect=RuntimeError("fallo secret-value"),
            ),
            patch.object(
                smile_schedules_worker, "load_config", return_value=self.config
            ),
        ):
            worker.run()
        self.assertNotIn("secret-value", failures[0]["error"])
        self.assertNotIn(
            "secret-value",
            Path(failures[0]["log_path"]).read_text(encoding="utf-8"),
        )
        self.assertIsNone(worker.password)
        worker.deleteLater()

    def test_robot_has_no_persistent_credentials_or_console_input(self):
        source = Path(robot.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "load_dotenv", "SMILE_PASS", "auth_admin.json",
            "storage_state", "input(",
        ):
            self.assertNotIn(forbidden, source)

    def test_mocked_robot_moves_only_when_every_operation_is_grabbed(self):
        excel = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(
            excel,
            rows=[
                ["1-9", "Ana", "Pérez", "Soto"],
                ["2-7", "Felipe", "Rojas", "Díaz"],
            ],
        )
        assignment = robot.ASIGNATURAS[0]
        option = {
            "texto": assignment, "valor": "1",
            "normalizado": robot.normalizar_comparacion(assignment),
        }
        manager = MagicMock()
        manager.__enter__.return_value = MagicMock()
        progress = []
        with (
            patch.object(robot, "sync_playwright", return_value=manager),
            patch.object(robot, "login_si_es_necesario"),
            patch.object(robot, "leer_opciones", return_value=[option]),
            patch.object(robot, "preparar_formulario_para_alumno"),
            patch.object(
                robot, "grabar_horario",
                return_value=("GRABADO", "Se ha grabado el horario", "Alumno"),
            ),
        ):
            result = robot.procesar_horarios_alumnos(
                "admin", "secret", [assignment], progress.append, self.config
            )
        self.assertEqual(result["total_operaciones"], 2)
        self.assertEqual(result["grabados"], 2)
        self.assertTrue(Path(result["archivo_procesado"]).is_file())
        self.assertFalse(excel.exists())
        self.assertEqual(progress[-1]["actual"], 2)

    def test_mocked_robot_keeps_excel_for_pending_result(self):
        excel = self.config.input_dir / "pendiente.xlsx"
        self.create_excel(excel, rows=[["1-9", "Ana", "P", "M"]])
        assignment = robot.ASIGNATURAS[0]
        option = {
            "texto": assignment, "valor": "1",
            "normalizado": robot.normalizar_comparacion(assignment),
        }
        manager = MagicMock()
        manager.__enter__.return_value = MagicMock()
        with (
            patch.object(robot, "sync_playwright", return_value=manager),
            patch.object(robot, "login_si_es_necesario"),
            patch.object(robot, "leer_opciones", return_value=[option]),
            patch.object(robot, "preparar_formulario_para_alumno"),
            patch.object(
                robot, "grabar_horario",
                return_value=("NO_ENCONTRADO", "No aparece", ""),
            ),
        ):
            result = robot.procesar_horarios_alumnos(
                "admin", "secret", [assignment], config=self.config
            )
        self.assertEqual(result["no_encontrados"], 1)
        self.assertIsNone(result["archivo_procesado"])
        self.assertTrue(excel.is_file())

    def test_main_window_can_be_constructed_with_schedules_page(self):
        from infrastructure.database import database
        from modules.smile_documents import config as smile_config
        from ui.main_window import MainWindow

        database_dir = self.root / "database"
        smile_root = self.root / "OpsDesk"
        with (
            patch.object(database, "DATABASE_DIR", database_dir),
            patch.object(database, "DATABASE_PATH", database_dir / "opsdesk.db"),
            patch.object(smile_config, "PROGRAM_DATA_ROOT", smile_root),
            patch.object(
                smile_config, "MODULE_CONFIG_DIR", smile_root / "config" / "modules"
            ),
            patch.object(
                smile_config, "CONFIG_PATH",
                smile_root / "config" / "modules" / "smile_documents.json",
            ),
            patch.object(
                smile_config, "DEFAULT_AUTOMATION_DIR",
                smile_root / "automations" / "smile_documents",
            ),
            patch.object(
                smile_schedules_page, "is_automation_available", return_value=True
            ),
            patch.dict(os.environ, {"PROGRAMDATA": str(self.root)}),
        ):
            database.initialize_database()
            window = MainWindow()
        self.assertIsNotNone(window.smile_schedules_page)
        window.close()
        window.deleteLater()

    def test_history_mapping_uses_operations_and_all_pending_states(self):
        from infrastructure.database import database
        from modules.smile_documents import config as smile_config
        from ui import main_window

        database_dir = self.root / "database"
        smile_root = self.root / "OpsDesk"
        with (
            patch.object(database, "DATABASE_DIR", database_dir),
            patch.object(database, "DATABASE_PATH", database_dir / "opsdesk.db"),
            patch.object(smile_config, "PROGRAM_DATA_ROOT", smile_root),
            patch.object(
                smile_config, "MODULE_CONFIG_DIR", smile_root / "config" / "modules"
            ),
            patch.object(
                smile_config, "CONFIG_PATH",
                smile_root / "config" / "modules" / "smile_documents.json",
            ),
            patch.object(
                smile_config, "DEFAULT_AUTOMATION_DIR",
                smile_root / "automations" / "smile_documents",
            ),
            patch.object(
                smile_schedules_page, "is_automation_available", return_value=True
            ),
            patch.dict(os.environ, {"PROGRAMDATA": str(self.root)}),
            patch.object(main_window, "save_execution") as save,
            patch.object(main_window.QMessageBox, "exec", return_value=0),
        ):
            database.initialize_database()
            window = main_window.MainWindow()
            window.smile_schedules_progress = MagicMock()
            window.smile_schedules_worker = MagicMock()
            window.smile_schedules_started_at = datetime.now()
            window.smile_schedules_username = "admin"
            window.smile_schedules_finished(
                {
                    "total_alumnos": 5,
                    "total_asignaturas": 3,
                    "total_operaciones": 15,
                    "grabados": 11,
                    "no_encontrados": 1,
                    "ambiguos": 1,
                    "mensajes_smile": 1,
                    "errores": 1,
                    "log_path": "audit.csv",
                }
            )

        kwargs = save.call_args.kwargs
        self.assertEqual(kwargs["module_id"], "smile_schedules")
        self.assertEqual(kwargs["total"], 15)
        self.assertEqual(kwargs["processed"], 11)
        self.assertEqual(kwargs["errors"], 4)
        self.assertEqual(kwargs["skipped"], 0)
        self.assertEqual(kwargs["status"], "completed_with_errors")
        self.assertNotIn("password", kwargs)
        window.close()
        window.deleteLater()


if __name__ == "__main__":
    unittest.main()
