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

from modules.smile_subjects import automation, config, robot
from ui.pages import smile_subjects_page
from ui.workers import smile_subjects_worker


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


class SmileSubjectsTests(unittest.TestCase):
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

    def test_config_uses_isolated_programdata_layout_without_credentials(self):
        base = self.root / "OpsDesk" / "automations" / "smile_subjects"
        self.assertEqual(self.config.input_dir, base / "Entrada")
        self.assertEqual(self.config.processed_dir, base / "Procesados")
        self.assertEqual(self.config.error_dir, base / "Error")
        self.assertEqual(self.config.log_dir, base / "Logs")
        self.assertFalse(hasattr(self.config, "password"))

    def test_normalizers_headers_and_multisheet_excel(self):
        self.assertEqual(robot.normalizar_texto(" Ana   María "), "Ana María")
        self.assertEqual(robot.normalizar_comparacion("Clínica-TTM"), "CLINICA TTM")
        self.assertEqual(robot.clave_normalizada("12.345.678-k"), "12345678K")
        path = self.root / "varias.xlsx"
        workbook = Workbook()
        workbook.active.title = "Portada"
        workbook.active.append(["Sin", "Datos"])
        sheet = workbook.create_sheet("Carga válida")
        sheet.append(["RUT", "NOMBRE", "PATERNO", "MATERNO"])
        sheet.append(["1-9", "Ana", "Pérez", "Soto"])
        workbook.save(path)
        workbook.close()
        students, sheet_name = robot.leer_alumnos(path)
        self.assertEqual(sheet_name, "Carga válida")
        self.assertEqual(students[0]["rut"], "19")

    def test_header_search_and_first_sheet_are_supported(self):
        path = self.root / "primera.xlsx"
        self.create_excel(
            path, rows=[["12.345.678-K", "Ana", "Pérez", "Soto"]],
            header_row=4,
        )
        students, sheet_name = robot.leer_alumnos(path)
        self.assertEqual(sheet_name, "Alumnos")
        self.assertEqual(students[0]["rut"], "12345678K")

        from openpyxl import load_workbook
        workbook = load_workbook(path)
        row, columns = robot.buscar_encabezados(workbook.active)
        workbook.close()
        self.assertEqual(row, 4)
        self.assertEqual(set(columns), {"RUT", "NOMBRE", "PATERNO", "MATERNO"})

    def test_excel_without_compatible_sheet_is_rejected(self):
        path = self.root / "invalido.xlsx"
        self.create_excel(path, headers=["RUT", "NOMBRE"])
        with self.assertRaisesRegex(ValueError, "ninguna hoja"):
            robot.leer_alumnos(path)

    def test_missing_required_data_is_reported_per_student(self):
        path = self.root / "faltantes.xlsx"
        self.create_excel(
            path, rows=[[None, "Ana", "P", "M"], ["1-9", None, "P", "M"]]
        )
        students, _ = robot.leer_alumnos(path)
        self.assertTrue(all(item["error_previo"] for item in students))
        inspection = automation.inspect_excel(path)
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

    def test_clinics_aliases_and_usual_group_are_exact(self):
        self.assertEqual(len(robot.CLINICAS), 54)
        self.assertEqual(robot.ALIAS_CLINICAS, EXPECTED_ALIASES)
        self.assertEqual(robot.PRESELECCION_ACTUAL, [11, 18, 39, 52, 53])
        self.assertEqual(
            [robot.CLINICAS[index - 1] for index in robot.PRESELECCION_ACTUAL],
            [
                "CLINICA DESASIGNADOS", "DAÑO EQUIPOS CUDD",
                "POST TITULO ORTODONCIA", "SERV. RADIOLOGIA",
                "SERVICIO DE LABORATORIO",
            ],
        )

    def test_message_classification_distinguishes_known_duplicates(self):
        for message in (
            "Ya está asignado", "Ya se encuentra asignado",
            "Alumno ya asignado", "Ya está registrado",
        ):
            self.assertEqual(robot.clasificar_mensaje(message), "YA_ASIGNADO")
        self.assertEqual(robot.clasificar_mensaje("Error desconocido"), "MENSAJE_SMILE")

    def test_clinic_resolution_uses_exact_names_aliases_and_unique_partial(self):
        options = [
            {
                "texto": "POST. ORTODONCIA", "valor": "10",
                "normalizado": robot.normalizar_comparacion("POST. ORTODONCIA"),
            },
            {
                "texto": "CLINICA DESASIGNADOS", "valor": "11",
                "normalizado": robot.normalizar_comparacion("CLINICA DESASIGNADOS"),
            },
        ]
        self.assertEqual(
            robot.resolver_opcion_clinica("POST TITULO ORTODONCIA", options),
            options[0],
        )
        self.assertEqual(
            robot.resolver_opcion_clinica("CLINICA DESASIGNADOS", options),
            options[1],
        )
        self.assertIsNone(robot.resolver_opcion_clinica("INEXISTENTE", options))

    def test_add_files_copies_and_rejects_invalid_inputs(self):
        source = self.root / "fuente.xlsx"
        self.create_excel(source)
        invalid = self.root / "datos.pdf"
        invalid.write_bytes(b"pdf")
        temporary = self.root / "~$fuente.xlsx"
        temporary.write_bytes(b"temp")
        first = automation.add_input_files(
            [source, invalid, temporary], self.config
        )
        second = automation.add_input_files([source], self.config)
        self.assertEqual(first["added"], 1)
        self.assertEqual(first["invalid"], 2)
        self.assertEqual(second["duplicates"], 1)
        self.assertTrue(source.is_file())

    def test_cleanup_is_scoped_and_preserves_audit(self):
        processed = self.config.processed_dir / "ok.XLSX"
        processed.write_bytes(b"xlsx")
        text = self.config.processed_dir / "keep.txt"
        text.write_bytes(b"keep")
        folder = self.config.processed_dir / "folder.xlsx"
        folder.mkdir()
        audit = self.config.log_dir / "audit.csv"
        audit.write_bytes(b"audit")
        result = automation.clean_xlsx_files(self.config.processed_dir)
        self.assertEqual(result["deleted"], 1)
        self.assertTrue(text.is_file())
        self.assertTrue(folder.is_dir())
        self.assertEqual(audit.read_bytes(), b"audit")

    def test_capture_listing_and_cleanup_are_isolated(self):
        png = self.config.error_dir / "error.png"
        jpg = self.config.error_dir / "error.JPG"
        excel = self.config.error_dir / "keep.xlsx"
        folder = self.config.error_dir / "folder.jpeg"
        png.write_bytes(b"png")
        jpg.write_bytes(b"jpg")
        excel.write_bytes(b"excel")
        folder.mkdir()
        self.assertEqual(set(automation.list_captures(self.config.error_dir)), {png, jpg})
        result = automation.clean_captures(self.config.error_dir)
        self.assertEqual(result["deleted"], 2)
        self.assertTrue(excel.is_file())
        self.assertTrue(folder.is_dir())

    def test_audit_summary_treats_already_assigned_as_success(self):
        path = self.config.log_dir / "asignaturas.csv"
        path.write_text(
            "fecha;estado\n2026;ASIGNADO\n2026;YA_ASIGNADO\n"
            "2026;NO_ENCONTRADO\n2026;MENSAJE_SMILE\n2026;ERROR\n",
            encoding="utf-8-sig",
        )
        summary = automation.read_audit_summary(path)
        self.assertEqual(summary["records"], 5)
        self.assertEqual(summary["assigned"], 1)
        self.assertEqual(summary["already_assigned"], 1)
        self.assertEqual(summary["pending"], 3)

    def test_page_selection_filter_usual_group_and_all(self):
        excel = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(excel, rows=[["1-9", "Ana", "P", "M"]])
        with (
            patch.object(smile_subjects_page, "load_config", return_value=self.config),
            patch.object(smile_subjects_page, "is_automation_available", return_value=True),
        ):
            page = smile_subjects_page.SmileSubjectsPage()
            self.assertEqual(page.selected_subjects(), [])
            page.select_usual_group()
            self.assertEqual(
                page.selected_subjects(),
                [robot.CLINICAS[index - 1] for index in robot.PRESELECCION_ACTUAL],
            )
            page.subject_search.setText("ORTODONCIA")
            QApplication.processEvents()
            self.assertEqual(len(page.selected_subjects()), 5)
            page.set_all_subjects(True)
            self.assertEqual(len(page.selected_subjects()), 54)
            self.assertEqual(page.operation_count.text(), "Operaciones máximas: 54")
            page.set_all_subjects(False)
            self.assertEqual(page.selected_subjects(), [])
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
            patch.object(smile_subjects_page, "load_config", return_value=self.config),
            patch.object(smile_subjects_page, "is_automation_available", return_value=True),
            patch.object(smile_subjects_page, "add_input_files", shared_add),
            patch.object(smile_subjects_page.QMessageBox, "information"),
            patch.object(smile_subjects_page.QMessageBox, "warning"),
        ):
            page = smile_subjects_page.SmileSubjectsPage()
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
        page.deleteLater()

    def test_worker_releases_and_redacts_password(self):
        failures = []
        worker = smile_subjects_worker.SmileSubjectsWorker(
            "admin", "secret-value", [robot.CLINICAS[0]]
        )
        worker.failed.connect(failures.append)
        with (
            patch.object(
                smile_subjects_worker, "procesar_asignaturas_alumnos",
                side_effect=RuntimeError("fallo secret-value"),
            ),
            patch.object(smile_subjects_worker, "load_config", return_value=self.config),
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

    def run_mocked_robot(self, statuses, filename="alumnos.xlsx"):
        excel = self.config.input_dir / filename
        self.create_excel(
            excel,
            rows=[
                [str(index + 1), f"Alumno {index + 1}", "P", "M"]
                for index in range(len(statuses))
            ],
        )
        assignment = robot.CLINICAS[0]
        option = {
            "texto": assignment, "valor": "1",
            "normalizado": robot.normalizar_comparacion(assignment),
        }
        manager = MagicMock()
        manager.__enter__.return_value = MagicMock()
        results = iter((status, status, "busqueda") for status in statuses)
        with (
            patch.object(robot, "sync_playwright", return_value=manager),
            patch.object(robot, "login_si_es_necesario"),
            patch.object(robot, "obtener_opciones_clinicas", return_value=[option]),
            patch.object(robot, "seleccionar_clinica", return_value=assignment),
            patch.object(robot, "cerrar_modal_visible"),
            patch.object(robot, "asignar_alumno", side_effect=results),
        ):
            result = robot.procesar_asignaturas_alumnos(
                "admin", "secret", [assignment], config=self.config
            )
        return excel, result

    def test_mocked_robot_moves_excel_for_assigned_and_already_assigned(self):
        excel, result = self.run_mocked_robot(["ASIGNADO", "YA_ASIGNADO"])
        self.assertEqual(result["asignados"], 1)
        self.assertEqual(result["ya_asignados"], 1)
        self.assertTrue(Path(result["archivo_procesado"]).is_file())
        self.assertFalse(excel.exists())

    def test_mocked_robot_keeps_excel_for_each_real_failure(self):
        for index, status in enumerate(
            ("NO_ENCONTRADO", "MENSAJE_SMILE", "ERROR")
        ):
            with self.subTest(status=status):
                excel, result = self.run_mocked_robot(
                    [status], f"pendiente_{index}.xlsx"
                )
                self.assertIsNone(result["archivo_procesado"])
                self.assertTrue(excel.is_file())

    def test_main_window_and_history_mapping(self):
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
            patch.object(smile_subjects_page, "is_automation_available", return_value=True),
            patch.dict(os.environ, {"PROGRAMDATA": str(self.root)}),
            patch.object(main_window, "save_execution") as save,
            patch.object(main_window.QMessageBox, "exec", return_value=0),
        ):
            database.initialize_database()
            window = main_window.MainWindow()
            self.assertIsNotNone(window.smile_subjects_page)
            window.smile_subjects_progress = MagicMock()
            window.smile_subjects_worker = MagicMock()
            window.smile_subjects_started_at = datetime.now()
            window.smile_subjects_username = "admin"
            window.smile_subjects_finished(
                {
                    "total_alumnos": 5, "total_asignaturas": 3,
                    "total_operaciones": 15, "asignados": 9,
                    "ya_asignados": 2, "no_encontrados": 1,
                    "mensajes_smile": 2, "errores": 1,
                    "log_path": "audit.csv",
                }
            )
        kwargs = save.call_args.kwargs
        self.assertEqual(kwargs["module_id"], "smile_subjects")
        self.assertEqual(kwargs["total"], 15)
        self.assertEqual(kwargs["processed"], 9)
        self.assertEqual(kwargs["skipped"], 2)
        self.assertEqual(kwargs["errors"], 4)
        self.assertEqual(kwargs["status"], "completed_with_errors")
        self.assertNotIn("password", kwargs)
        window.close()
        window.deleteLater()


if __name__ == "__main__":
    unittest.main()
