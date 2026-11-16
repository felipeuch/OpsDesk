import gc
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from openpyxl import Workbook, load_workbook
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QLabel

from modules.smile_students import automation, config, robot
from ui.dialogs.smile_admin_credentials_dialog import (
    SmileAdminCredentialsDialog,
)
from ui.pages import smile_students_page
from ui.workers import smile_students_worker


class SmileStudentsTests(unittest.TestCase):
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

    def create_excel(self, path, headers=None, rows=None, header_row=1):
        workbook = Workbook()
        sheet = workbook.active
        headers = headers or ["RUT", "NOMBRE", "PATERNO", "MATERNO"]
        rows = rows or []
        for column, value in enumerate(headers, start=1):
            sheet.cell(header_row, column, value)
        for row_offset, values in enumerate(rows, start=header_row + 1):
            for column, value in enumerate(values, start=1):
                sheet.cell(row_offset, column, value)
        workbook.save(path)
        workbook.close()

    def test_config_uses_programdata_layout_without_credentials(self):
        base = self.root / "OpsDesk" / "automations" / "smile_students"
        self.assertEqual(self.config.input_dir, base / "Entrada")
        self.assertEqual(self.config.processed_dir, base / "Procesados")
        self.assertEqual(self.config.error_dir, base / "Error")
        self.assertEqual(self.config.log_dir, base / "Logs")
        self.assertFalse(hasattr(self.config, "username"))
        self.assertFalse(hasattr(self.config, "password"))

    def test_text_and_rut_normalization(self):
        self.assertEqual(robot.normalizar_texto("  Ana   María  "), "Ana María")
        self.assertEqual(robot.normalizar_texto("N/A"), "")
        self.assertEqual(robot.clave_normalizada("12.345.678-k"), "12345678K")
        self.assertEqual(robot.clave_normalizada(12345678.0), "12345678")

    def test_gender_inference_preserves_original_rules(self):
        self.assertEqual(robot.inferir_genero("María José"), "F")
        self.assertEqual(robot.inferir_genero("Felipe Andrés"), "M")
        self.assertEqual(robot.inferir_genero("Lorena"), "F")
        self.assertEqual(robot.inferir_genero("Alex"), "M")

    def test_header_search_within_first_rows(self):
        workbook = Workbook()
        sheet = workbook.active
        headers = ["RUT", "NOMBRE", "PATERNO", "MATERNO"]
        for column, value in enumerate(headers, start=2):
            sheet.cell(5, column, value)

        row, columns = robot.buscar_encabezados(sheet)

        self.assertEqual(row, 5)
        self.assertEqual(columns["RUT"], 2)
        workbook.close()

    def test_valid_excel_and_empty_rows(self):
        path = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(
            path,
            rows=[
                ["12.345.678-K", "María", "Pérez", "Soto"],
                [None, None, None, None],
                ["9.876.543-2", "Felipe", "Rojas", "Díaz"],
            ],
            header_row=3,
        )

        students = robot.leer_alumnos(path)
        inspection = automation.inspect_excel(path)

        self.assertEqual(len(students), 2)
        self.assertEqual(students[0]["rut"], "12345678K")
        self.assertTrue(inspection["valid"])
        self.assertEqual(inspection["students"], 2)
        self.assertEqual(inspection["status"], "Listo")

    def test_analysis_classifies_exact_headers_as_ready(self):
        path = self.root / "exacto.xlsx"
        self.create_excel(
            path,
            rows=[["12.345.678-K", "Ana", "Pérez", "Soto"]],
        )

        result = automation.analyze_excel(path)

        self.assertEqual(result["classification"], automation.LISTO)
        self.assertEqual(result["students"], 1)
        self.assertEqual(result["records"][0]["RUT"], "12345678K")

    def test_analysis_recognizes_safe_aliases_and_header_variations(self):
        variants = (
            ["RUN", "Nombres", "Apellido Paterno", "Apellido Materno"],
            [" rut alumno ", " nombres_estudiante ", "apellido   páterno", "APELLIDO MATERNO"],
        )
        for index, headers in enumerate(variants):
            with self.subTest(headers=headers):
                path = self.root / f"alias_{index}.xlsx"
                self.create_excel(
                    path,
                    headers=headers,
                    rows=[["1-9", "Ana", "Pérez", "Soto"]],
                    header_row=6,
                )
                result = automation.analyze_excel(path)
                self.assertEqual(
                    result["classification"],
                    automation.REQUIERE_PREPARACION,
                )
                self.assertEqual(result["header_row"], 6)

    def test_lowercase_standard_headers_are_already_robot_ready(self):
        path = self.root / "minusculas.xlsx"
        self.create_excel(
            path,
            headers=["rut", "nombre", "paterno", "materno"],
            rows=[["1-9", "Ana", "Pérez", "Soto"]],
        )

        result = automation.analyze_excel(path)

        self.assertEqual(result["classification"], automation.LISTO)

    def test_headers_after_row_30_are_incompatible(self):
        path = self.root / "fuera_rango.xlsx"
        self.create_excel(path, rows=[["1-9", "Ana", "P", "S"]], header_row=31)

        result = automation.analyze_excel(path)

        self.assertEqual(result["classification"], automation.INCOMPATIBLE)

    def test_ambiguous_or_missing_headers_are_incompatible(self):
        cases = (
            ["RUT", "RUN", "NOMBRE", "PATERNO", "MATERNO"],
            ["RUT", "NOMBRE", "MATERNO"],
            ["RUT", "NOMBRE", "PATERNO"],
            ["NOMBRE", "PATERNO", "MATERNO"],
            ["RUT", "NOMBRE", "APELLIDO", "MATERNO"],
        )
        for index, headers in enumerate(cases):
            with self.subTest(headers=headers):
                path = self.root / f"incompatible_{index}.xlsx"
                self.create_excel(path, headers=headers)
                result = automation.analyze_excel(path)
                self.assertEqual(
                    result["classification"], automation.INCOMPATIBLE
                )

    def test_empty_workbook_is_incompatible(self):
        path = self.root / "vacio.xlsx"
        workbook = Workbook()
        workbook.save(path)
        workbook.close()

        result = automation.analyze_excel(path)

        self.assertEqual(result["classification"], automation.INCOMPATIBLE)

    def test_excel_without_required_columns(self):
        path = self.config.input_dir / "invalido.xlsx"
        self.create_excel(path, headers=["RUT", "NOMBRE"])

        with self.assertRaisesRegex(ValueError, "PATERNO"):
            robot.leer_alumnos(path)

        inspection = automation.inspect_excel(path)
        self.assertFalse(inspection["valid"])
        self.assertEqual(inspection["status"], "Formato incompatible")

    def test_missing_rut_or_name_is_preserved_as_row_error(self):
        path = self.config.input_dir / "advertencias.xlsx"
        self.create_excel(
            path,
            rows=[
                [None, "Ana", "Pérez", "Soto"],
                ["1-9", None, "Rojas", "Díaz"],
            ],
        )

        students = robot.leer_alumnos(path)
        inspection = automation.inspect_excel(path)

        self.assertEqual(len(students), 2)
        self.assertTrue(all(item["error_previo"] for item in students))
        self.assertTrue(inspection["valid"])
        self.assertEqual(inspection["status"], "Listo")
        self.assertEqual(
            inspection["issues"],
            [
                {"row": 2, "problem": "Falta RUT"},
                {"row": 3, "problem": "Falta NOMBRE"},
            ],
        )

    def test_preparation_creates_standard_copy_and_preserves_source(self):
        source = self.root / "listado.xlsx"
        self.create_excel(
            source,
            headers=["RUN", "Nombres", "Apellido Paterno", "Apellido Materno"],
            rows=[
                ["12.345.678-K", "Ana María", "Pérez", "Soto"],
                [None, None, None, None],
                ["9.876.543-2", "Felipe", "Rojas", "Díaz"],
            ],
        )
        original = source.read_bytes()

        result = automation.prepare_excel(source, self.config.input_dir)

        self.assertEqual(result["analysis"]["classification"], automation.LISTO)
        self.assertEqual(result["analysis"]["students"], 2)
        self.assertEqual(source.read_bytes(), original)
        workbook = load_workbook(result["path"], read_only=True)
        try:
            self.assertEqual(
                [workbook.active.cell(1, column).value for column in range(1, 5)],
                list(automation.STANDARD_HEADERS),
            )
            self.assertEqual(workbook.active.cell(2, 1).value, "12345678K")
        finally:
            workbook.close()

    def test_preparation_does_not_overwrite_existing_prepared_file(self):
        source = self.root / "alumnos.xlsx"
        self.create_excel(
            source,
            headers=["RUN", "Nombres", "Apellido Paterno", "Apellido Materno"],
            rows=[["1-9", "Ana", "P", "M"]],
        )
        existing = self.config.input_dir / "alumnos_PREPARADO.xlsx"
        existing.write_bytes(b"keep")

        result = automation.prepare_excel(source, self.config.input_dir)

        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertEqual(result["path"].name, "alumnos_PREPARADO_2.xlsx")

    def test_preparation_write_failure_preserves_source(self):
        source = self.root / "fallo.xlsx"
        self.create_excel(
            source,
            headers=["RUN", "Nombres", "Apellido Paterno", "Apellido Materno"],
            rows=[["1-9", "Ana", "P", "M"]],
        )
        original = source.read_bytes()

        with patch.object(automation.Workbook, "save", side_effect=OSError("sin espacio")):
            with self.assertRaises(OSError):
                automation.prepare_excel(source, self.config.input_dir)

        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(list(self.config.input_dir.glob("*.tmp.xlsx")), [])

    def test_template_has_exact_headers_and_is_structurally_ready(self):
        path = self.root / "Plantilla_Alumnos_SMILE.xlsx"

        automation.create_template(path)
        result = automation.analyze_excel(path)

        self.assertTrue(path.is_file())
        self.assertEqual(result["classification"], automation.LISTO)
        self.assertEqual(result["students"], 0)

    def test_latest_selection_and_temporary_rejection(self):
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

    def test_add_excel_copies_rejects_and_does_not_overwrite(self):
        source_dir = self.root / "source"
        source_dir.mkdir()
        source = source_dir / "alumnos.xlsx"
        source.write_bytes(b"original")
        invalid = source_dir / "alumnos.csv"
        invalid.write_bytes(b"invalid")
        folder = source_dir / "carpeta.xlsx"
        folder.mkdir()
        uppercase = source_dir / "OTRO.XLSX"
        uppercase.write_bytes(b"uppercase")
        pdf = source_dir / "archivo.pdf"
        pdf.write_bytes(b"pdf")
        temporary = source_dir / "~$temporal.xlsx"
        temporary.write_bytes(b"temp")

        first = automation.add_input_files(
            [source, uppercase, invalid, pdf, folder, temporary], self.config
        )
        source.write_bytes(b"changed")
        second = automation.add_input_files([source], self.config)

        destination = self.config.input_dir / source.name
        self.assertEqual(first["added"], 2)
        self.assertEqual(first["invalid"], 4)
        self.assertEqual(second["duplicates"], 1)
        self.assertEqual(destination.read_bytes(), b"original")
        self.assertEqual(uppercase.read_bytes(), b"uppercase")

    def test_drop_zone_handles_real_qt_events_and_shared_add_flow(self):
        valid = self.root / "arrastre.Xlsx"
        self.create_excel(
            valid,
            rows=[["1-9", "Ana", "Pérez", "Soto"]],
        )
        invalid = self.root / "arrastre.pdf"
        invalid.write_bytes(b"pdf")
        valid_mime = QMimeData()
        valid_mime.setUrls([QUrl.fromLocalFile(str(valid))])
        pdf_mime = QMimeData()
        pdf_mime.setUrls([QUrl.fromLocalFile(str(invalid))])
        web_mime = QMimeData()
        web_mime.setUrls([QUrl("https://example.com/a.xlsx")])

        shared_add = MagicMock(
            side_effect=lambda files: automation.add_input_files(
                files, self.config
            )
        )
        with (
            patch.object(
                smile_students_page, "load_config", return_value=self.config
            ),
            patch.object(
                smile_students_page,
                "is_automation_available",
                return_value=True,
            ),
            patch.object(
                smile_students_page, "add_input_files", shared_add
            ),
            patch.object(smile_students_page.QMessageBox, "information"),
            patch.object(smile_students_page.QMessageBox, "warning"),
        ):
            page = smile_students_page.SmileStudentsPage()
            zone = page.drop_zone
            zone.resize(600, 100)
            zone.show()
            QApplication.processEvents()

            for label in zone.findChildren(QLabel):
                self.assertTrue(
                    label.testAttribute(
                        Qt.WidgetAttribute.WA_TransparentForMouseEvents
                    )
                )

            enter = QDragEnterEvent(
                QPoint(20, 20),
                Qt.DropAction.CopyAction,
                valid_mime,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, enter)
            self.assertTrue(enter.isAccepted())
            self.assertEqual(enter.dropAction(), Qt.DropAction.CopyAction)

            move = QDragMoveEvent(
                QPoint(30, 30),
                Qt.DropAction.CopyAction,
                valid_mime,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, move)
            self.assertTrue(move.isAccepted())

            drop = QDropEvent(
                QPointF(30, 30),
                Qt.DropAction.CopyAction,
                valid_mime,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, drop)
            self.assertTrue(drop.isAccepted())

            local_pdf = QDragEnterEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, pdf_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, local_pdf)
            self.assertTrue(local_pdf.isAccepted())
            pdf_drop = QDropEvent(
                QPointF(20, 20), Qt.DropAction.CopyAction, pdf_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, pdf_drop)
            self.assertTrue(pdf_drop.isAccepted())

            rejected = QDragEnterEvent(
                QPoint(20, 20), Qt.DropAction.CopyAction, web_mime,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(zone, rejected)
            self.assertFalse(rejected.isAccepted())

        self.assertEqual(shared_add.call_count, 2)
        dropped_paths = shared_add.call_args_list[0].args[0]
        self.assertEqual([Path(path) for path in dropped_paths], [valid])
        self.assertTrue((self.config.input_dir / valid.name).is_file())
        self.assertFalse((self.config.input_dir / invalid.name).exists())
        self.assertTrue(valid.is_file())
        self.assertEqual(page.pending_table.rowCount(), 1)
        page.deleteLater()

    def test_processed_listing_and_safe_cleanup(self):
        one = self.config.processed_dir / "uno.xlsx"
        two = self.config.processed_dir / "dos.XLSX"
        text = self.config.processed_dir / "notas.txt"
        folder = self.config.processed_dir / "subcarpeta.xlsx"
        one.write_bytes(b"one")
        two.write_bytes(b"two")
        text.write_bytes(b"keep")
        folder.mkdir()
        log = self.config.log_dir / "auditoria.csv"
        log.write_bytes(b"keep-log")

        self.assertEqual(set(automation.list_xlsx(self.config.processed_dir)), {one, two})
        result = automation.clean_xlsx_files(self.config.processed_dir)

        self.assertEqual(result["deleted"], 2)
        self.assertTrue(text.is_file())
        self.assertTrue(folder.is_dir())
        self.assertEqual(log.read_bytes(), b"keep-log")

    def test_audit_summary(self):
        path = self.config.log_dir / "creacion_alumnos.csv"
        path.write_text(
            "fecha;estado\n"
            "2026-09-24;CREADO\n"
            "2026-09-24;DUPLICADO\n"
            "2026-09-24;ERROR\n",
            encoding="utf-8-sig",
        )

        summary = automation.read_audit_summary(path)

        self.assertEqual(summary["records"], 3)
        self.assertEqual(summary["created"], 1)
        self.assertEqual(summary["duplicates"], 1)
        self.assertEqual(summary["errors"], 1)

    def test_robot_has_no_persistent_credentials_or_console_input(self):
        source = Path(robot.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "load_dotenv",
            "SMILE_PASS",
            "auth_admin.json",
            "storage_state",
            "input(",
        ):
            self.assertNotIn(forbidden, source)

    def test_admin_dialog_clears_password_when_credentials_are_taken(self):
        dialog = SmileAdminCredentialsDialog()
        dialog.username_input.setText("admin")
        dialog.password_input.setText("secret")

        credentials = dialog.take_credentials()

        self.assertEqual(credentials["username"], "admin")
        self.assertEqual(credentials["password"], "secret")
        self.assertEqual(dialog.password_input.text(), "")
        dialog.deleteLater()

    def test_worker_releases_credentials(self):
        result = {
            "total": 1,
            "creados": 1,
            "duplicados": 0,
            "errores": 0,
            "log_path": "audit.csv",
        }
        worker = smile_students_worker.SmileStudentsWorker(
            "admin", "secret", "Pregrado"
        )
        with patch.object(
            smile_students_worker,
            "procesar_alumnos",
            return_value=result,
        ):
            worker.run()

        self.assertIsNone(worker.username)
        self.assertIsNone(worker.password)
        worker.deleteLater()

    def test_worker_redacts_password_from_failure_and_technical_log(self):
        failures = []
        worker = smile_students_worker.SmileStudentsWorker(
            "admin", "secret-value", "Pregrado"
        )
        worker.failed.connect(failures.append)
        with (
            patch.object(
                smile_students_worker,
                "procesar_alumnos",
                side_effect=RuntimeError("fallo secret-value"),
            ),
            patch.object(
                smile_students_worker,
                "load_config",
                return_value=self.config,
            ),
        ):
            worker.run()

        self.assertEqual(len(failures), 1)
        self.assertNotIn("secret-value", failures[0]["error"])
        technical_log = Path(failures[0]["log_path"])
        self.assertNotIn(
            "secret-value",
            technical_log.read_text(encoding="utf-8"),
        )
        self.assertIsNone(worker.password)
        worker.deleteLater()

    def test_process_moves_excel_when_created_and_duplicates_have_no_errors(self):
        excel = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(
            excel,
            rows=[
                ["12.345.678-K", "Ana", "Pérez", "Soto"],
                ["9.876.543-2", "Felipe", "Rojas", "Díaz"],
            ],
        )
        playwright_manager = MagicMock()
        playwright_manager.__enter__.return_value = MagicMock()
        progress = []

        with (
            patch.object(
                robot,
                "sync_playwright",
                return_value=playwright_manager,
            ),
            patch.object(robot, "login_si_es_necesario"),
            patch.object(
                robot,
                "crear_alumno",
                side_effect=[
                    ("CREADO", "creado"),
                    ("DUPLICADO", "ya registrado"),
                ],
            ),
        ):
            result = robot.procesar_alumnos(
                "admin",
                "secret",
                "Pregrado",
                progress.append,
                self.config,
            )

        self.assertEqual(result["total"], 2)
        self.assertEqual(result["creados"], 1)
        self.assertEqual(result["duplicados"], 1)
        self.assertEqual(result["errores"], 0)
        self.assertFalse(excel.exists())
        self.assertTrue(Path(result["archivo_procesado"]).is_file())
        self.assertTrue(Path(result["log_path"]).is_file())
        self.assertEqual(progress[-1]["actual"], 2)

    def test_process_keeps_excel_in_input_when_row_has_error(self):
        excel = self.config.input_dir / "alumnos_error.xlsx"
        self.create_excel(
            excel,
            rows=[[None, "Ana", "Pérez", "Soto"]],
        )
        playwright_manager = MagicMock()
        playwright_manager.__enter__.return_value = MagicMock()

        with (
            patch.object(
                robot,
                "sync_playwright",
                return_value=playwright_manager,
            ),
            patch.object(robot, "login_si_es_necesario"),
            patch.object(robot, "crear_alumno") as create_student,
        ):
            result = robot.procesar_alumnos(
                "admin",
                "secret",
                "Postgrado",
                config=self.config,
            )

        self.assertEqual(result["errores"], 1)
        self.assertIsNone(result["archivo_procesado"])
        self.assertTrue(excel.is_file())
        create_student.assert_not_called()

    def test_page_can_be_constructed(self):
        excel = self.config.input_dir / "alumnos.xlsx"
        self.create_excel(
            excel,
            rows=[["12.345.678-K", "Ana", "Pérez", "Soto"]],
        )
        (self.config.processed_dir / "procesado.xlsx").write_bytes(b"xlsx")
        (self.config.log_dir / "auditoria.csv").write_text(
            "fecha;estado\n2026-09-24;CREADO\n",
            encoding="utf-8-sig",
        )

        with (
            patch.object(
                smile_students_page,
                "load_config",
                return_value=self.config,
            ),
            patch.object(
                smile_students_page,
                "is_automation_available",
                return_value=True,
            ),
        ):
            page = smile_students_page.SmileStudentsPage()

        self.assertEqual(page.pending_table.rowCount(), 1)
        self.assertEqual(page.processed_table.rowCount(), 1)
        self.assertEqual(page.audit_table.rowCount(), 1)
        self.assertEqual(
            [page.level_combo.itemText(index) for index in range(3)],
            ["Pregrado", "Postgrado", "Otros"],
        )
        self.assertTrue(page.execute_button.isEnabled())
        page.deleteLater()

    def test_page_enables_prepare_only_for_alias_file(self):
        alias = self.config.input_dir / "alias.xlsx"
        self.create_excel(
            alias,
            headers=["RUN", "Nombres", "Apellido Paterno", "Apellido Materno"],
            rows=[["1-9", "Ana", "Pérez", "Soto"]],
        )
        with (
            patch.object(smile_students_page, "load_config", return_value=self.config),
            patch.object(smile_students_page, "is_automation_available", return_value=True),
        ):
            page = smile_students_page.SmileStudentsPage()
            page.pending_table.selectRow(0)
            QApplication.processEvents()

        self.assertTrue(page.prepare_button.isEnabled())
        self.assertFalse(page.execute_button.isEnabled())
        page.deleteLater()

    def test_main_window_can_be_constructed_with_students_page(self):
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
                smile_config,
                "MODULE_CONFIG_DIR",
                smile_root / "config" / "modules",
            ),
            patch.object(
                smile_config,
                "CONFIG_PATH",
                smile_root / "config" / "modules" / "smile_documents.json",
            ),
            patch.object(
                smile_config,
                "DEFAULT_AUTOMATION_DIR",
                smile_root / "automations" / "smile_documents",
            ),
            patch.object(
                smile_students_page,
                "is_automation_available",
                return_value=True,
            ),
            patch.dict(os.environ, {"PROGRAMDATA": str(self.root)}),
        ):
            database.initialize_database()
            window = MainWindow()

        self.assertIsNotNone(window.smile_students_page)
        window.close()
        window.deleteLater()
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
