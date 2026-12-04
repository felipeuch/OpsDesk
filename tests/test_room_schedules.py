import gc
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "opsdesk"))

from PySide6.QtWidgets import QApplication, QLabel
from modules.room_schedules import automation, config
from ui.pages import room_schedules_page
from version import __version__


class RoomSchedulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        resources = self.root / "resources"
        resources.mkdir()
        self.config = config.get_default_config(
            program_data_root=self.root,
            resources_dir=resources,
        )
        self.config.script_path.write_text("# test", encoding="utf-8")
        self.config.template_path.write_bytes(b"template")

    def tearDown(self):
        QApplication.processEvents()
        gc.collect()
        self.temp_dir.cleanup()

    def test_config_uses_programdata_layout(self):
        expected_root = (
            self.root / "OpsDesk" / "automations" / "room_schedules"
        )

        self.assertEqual(self.config.input_dir, expected_root / "Entrada")
        self.assertEqual(self.config.output_dir, expected_root / "Salida")
        self.assertEqual(
            self.config.processed_dir,
            expected_root / "Procesados",
        )
        self.assertEqual(self.config.log_dir, expected_root / "Logs")

    def test_config_resolves_resources_inside_frozen_bundle(self):
        bundle_root = self.root / "bundle"

        with (
            patch.object(config.sys, "frozen", True, create=True),
            patch.object(
                config.sys,
                "_MEIPASS",
                str(bundle_root),
                create=True,
            ),
        ):
            frozen_config = config.get_default_config(
                program_data_root=self.root,
            )

        expected = (
            bundle_root
            / "modules"
            / "room_schedules"
            / "resources"
        )
        self.assertEqual(
            frozen_config.script_path,
            expected / "procesar_horarios.ps1",
        )
        self.assertEqual(
            frozen_config.template_path,
            expected / "Plantilla_Horarios.xlsx",
        )

    def test_prepare_directories_creates_all_working_folders(self):
        automation.prepare_directories(self.config)

        for directory in (
            self.config.input_dir,
            self.config.output_dir,
            self.config.processed_dir,
            self.config.log_dir,
        ):
            self.assertTrue(directory.is_dir())

    def test_list_xlsx_rejects_other_files_and_temporaries(self):
        self.config.input_dir.mkdir(parents=True)
        valid = self.config.input_dir / "reporte.XLSX"
        valid.write_bytes(b"xlsx")
        (self.config.input_dir / "reporte.xls").write_bytes(b"xls")
        (self.config.input_dir / "documento.pdf").write_bytes(b"pdf")
        (self.config.input_dir / "~$reporte.xlsx").write_bytes(b"temp")
        (self.config.input_dir / "subcarpeta.xlsx").mkdir()

        self.assertEqual(
            automation.list_xlsx(self.config.input_dir),
            [valid],
        )

    def test_clean_empty_generated_and_processed_directories(self):
        automation.prepare_directories(self.config)

        for directory in (
            self.config.output_dir,
            self.config.processed_dir,
        ):
            with self.subTest(directory=directory.name):
                result = automation.clean_xlsx_files(directory)
                self.assertEqual(result["found"], 0)
                self.assertEqual(result["deleted"], 0)
                self.assertEqual(result["failed"], 0)

    def test_delete_selected_xlsx_keeps_other_files(self):
        automation.prepare_directories(self.config)

        for directory in (
            self.config.output_dir,
            self.config.processed_dir,
        ):
            with self.subTest(directory=directory.name):
                selected = directory / "seleccionado.XLSX"
                other = directory / "conservar.xlsx"
                selected.write_bytes(b"selected")
                other.write_bytes(b"other")

                result = automation.delete_xlsx_file(
                    selected,
                    directory,
                )

                self.assertTrue(result["deleted"])
                self.assertFalse(selected.exists())
                self.assertEqual(other.read_bytes(), b"other")
                other.unlink()

    def test_delete_rejects_missing_non_xlsx_and_subdirectory(self):
        automation.prepare_directories(self.config)

        for directory in (
            self.config.output_dir,
            self.config.processed_dir,
        ):
            with self.subTest(directory=directory.name):
                missing = directory / "inexistente.xlsx"
                text_file = directory / "notas.txt"
                xlsx_folder = directory / "subcarpeta.xlsx"
                text_file.write_text("keep", encoding="utf-8")
                xlsx_folder.mkdir()

                missing_result = automation.delete_xlsx_file(
                    missing,
                    directory,
                )
                text_result = automation.delete_xlsx_file(
                    text_file,
                    directory,
                )
                folder_result = automation.delete_xlsx_file(
                    xlsx_folder,
                    directory,
                )

                self.assertEqual(missing_result["status"], "missing")
                self.assertEqual(text_result["status"], "invalid")
                self.assertEqual(folder_result["status"], "invalid")
                self.assertTrue(text_file.is_file())
                self.assertTrue(xlsx_folder.is_dir())
                text_file.unlink()
                xlsx_folder.rmdir()

    def test_delete_rejects_xlsx_outside_expected_directory(self):
        automation.prepare_directories(self.config)
        outside = self.root / "arbitrario.xlsx"
        outside.write_bytes(b"keep")

        result = automation.delete_xlsx_file(
            outside,
            self.config.output_dir,
        )

        self.assertEqual(result["status"], "invalid")
        self.assertTrue(outside.is_file())

    def test_clean_generated_deletes_only_direct_xlsx(self):
        automation.prepare_directories(self.config)
        generated = self.config.output_dir
        processed = self.config.processed_dir / "procesado.xlsx"
        processed.write_bytes(b"processed")
        (generated / "uno.xlsx").write_bytes(b"one")
        (generated / "dos.XLSX").write_bytes(b"two")
        text_file = generated / "notas.txt"
        text_file.write_text("keep", encoding="utf-8")
        folder = generated / "archivo.xlsx"
        folder.mkdir()
        nested = folder / "interno.xlsx"
        nested.write_bytes(b"nested")

        result = automation.clean_xlsx_files(generated)

        self.assertEqual(result["found"], 2)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["failed"], 0)
        self.assertTrue(text_file.is_file())
        self.assertTrue(folder.is_dir())
        self.assertTrue(nested.is_file())
        self.assertTrue(processed.is_file())

    def test_clean_processed_deletes_only_direct_xlsx(self):
        automation.prepare_directories(self.config)
        processed = self.config.processed_dir
        generated = self.config.output_dir / "generado.xlsx"
        generated.write_bytes(b"generated")
        (processed / "uno.xlsx").write_bytes(b"one")
        (processed / "dos.Xlsx").write_bytes(b"two")
        text_file = processed / "notas.txt"
        text_file.write_text("keep", encoding="utf-8")
        folder = processed / "archivo.xlsx"
        folder.mkdir()
        nested = folder / "interno.xlsx"
        nested.write_bytes(b"nested")

        result = automation.clean_xlsx_files(processed)

        self.assertEqual(result["found"], 2)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["failed"], 0)
        self.assertTrue(text_file.is_file())
        self.assertTrue(folder.is_dir())
        self.assertTrue(nested.is_file())
        self.assertTrue(generated.is_file())

    def test_clean_preserves_logs_and_history_database(self):
        automation.prepare_directories(self.config)
        (self.config.output_dir / "generado.xlsx").write_bytes(b"generated")
        (self.config.processed_dir / "procesado.xlsx").write_bytes(
            b"processed"
        )
        log = self.config.log_dir / "proceso.log"
        log.write_bytes(b"log-data")
        database = self.root / "opsdesk.db"
        database.write_bytes(b"sqlite-history")

        automation.clean_xlsx_files(self.config.output_dir)
        automation.clean_xlsx_files(self.config.processed_dir)

        self.assertEqual(log.read_bytes(), b"log-data")
        self.assertEqual(database.read_bytes(), b"sqlite-history")

    def test_clean_continues_after_deletion_error(self):
        automation.prepare_directories(self.config)
        removable = self.config.output_dir / "eliminar.xlsx"
        blocked = self.config.output_dir / "bloqueado.xlsx"
        removable.write_bytes(b"remove")
        blocked.write_bytes(b"blocked")
        original_unlink = Path.unlink

        def selective_unlink(path, *args, **kwargs):
            if path.name == blocked.name:
                raise PermissionError("archivo bloqueado")
            return original_unlink(path, *args, **kwargs)

        with patch.object(
            Path,
            "unlink",
            autospec=True,
            side_effect=selective_unlink,
        ):
            result = automation.clean_xlsx_files(
                self.config.output_dir
            )

        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertFalse(removable.exists())
        self.assertTrue(blocked.exists())

    def test_add_files_copies_and_does_not_overwrite_duplicates(self):
        source_dir = self.root / "source"
        source_dir.mkdir()
        source = source_dir / "reporte.xlsx"
        source.write_bytes(b"original")
        invalid = source_dir / "reporte.xls"
        invalid.write_bytes(b"invalid")

        first = automation.add_input_files(
            [source, invalid],
            self.config,
        )
        source.write_bytes(b"changed")
        second = automation.add_input_files([source], self.config)
        destination = self.config.input_dir / source.name

        self.assertEqual(first["added"], 1)
        self.assertEqual(first["invalid"], 1)
        self.assertEqual(second["duplicates"], 1)
        self.assertEqual(destination.read_bytes(), b"original")

    def test_select_latest_input_uses_modification_time(self):
        self.config.input_dir.mkdir(parents=True)
        older = self.config.input_dir / "anterior.xlsx"
        newer = self.config.input_dir / "reciente.xlsx"
        older.write_bytes(b"old")
        time.sleep(0.01)
        newer.write_bytes(b"new")

        selected = automation.select_latest_input([newer, older])

        self.assertEqual(selected, newer)

    def test_parse_powershell_output(self):
        output = (
            "[2026-09-23 10:00:00] Archivo generado: C:\\Salida\\horario.xlsx\n"
            "[2026-09-23 10:00:01] Original movido a Procesados: "
            "C:\\Procesados\\reporte.xlsx"
        )

        result = automation.parse_powershell_output(output)

        self.assertEqual(result["output_path"], r"C:\Salida\horario.xlsx")
        self.assertEqual(
            result["processed_path"],
            r"C:\Procesados\reporte.xlsx",
        )

    def test_parse_powershell_output_with_all_modules_file(self):
        output = (
            "[x] Archivo generado (todos los modulos): "
            "C:\\Salida\\HORARIOS SEMANA 28-09-2026 AL 04-10-2026 (TODOS LOS MODULOS).xlsx\n"
            "[x] Archivo generado: C:\\Salida\\HORARIOS SEMANA 28-09-2026 AL 04-10-2026.xlsx\n"
        )
        result = automation.parse_powershell_output(output)
        self.assertEqual(
            result["output_path"],
            r"C:\Salida\HORARIOS SEMANA 28-09-2026 AL 04-10-2026.xlsx",
        )
        self.assertEqual(
            result["output_all_path"],
            r"C:\Salida\HORARIOS SEMANA 28-09-2026 AL 04-10-2026 (TODOS LOS MODULOS).xlsx",
        )
        self.assertEqual(
            automation.extract_week_from_filename(result["output_all_path"].split("\\")[-1]),
            "28-09-2026 AL 04-10-2026",
        )

    def test_script_saves_all_modules_copy_before_hiding(self):
        script = (
            Path(__file__).resolve().parents[1]
            / "src" / "opsdesk" / "modules" / "room_schedules"
            / "resources" / "procesar_horarios.ps1"
        ).read_text(encoding="utf-8-sig")
        copy_at = script.index("$outputWb.SaveCopyAs($outputPathTodos)")
        hide_at = script.index("Hide-EmptyModules -Worksheet $ws -Events")
        save_at = script.rindex("$outputWb.Save()")
        self.assertLess(copy_at, hide_at)
        self.assertLess(hide_at, save_at)
        self.assertIn("(TODOS LOS MODULOS).xlsx", script)

    def test_extract_week_from_regular_and_reprocessed_names(self):
        regular = "HORARIOS SEMANA 28-09-2026 AL 04-10-2026.xlsx"
        reprocessed = (
            "HORARIOS SEMANA 28-09-2026 AL 04-10-2026_"
            "REPROCESO_104530.xlsx"
        )

        self.assertEqual(
            automation.extract_week_from_filename(regular),
            "28-09-2026 AL 04-10-2026",
        )
        self.assertEqual(
            automation.extract_week_from_filename(reprocessed),
            "28-09-2026 AL 04-10-2026",
        )

    def test_missing_excel_stops_before_powershell(self):
        with (
            patch.object(automation, "is_excel_available", return_value=False),
            patch.object(automation.subprocess, "run") as run,
        ):
            result = automation.run_automation(self.config)

        self.assertFalse(result["success"])
        self.assertIn("Microsoft Excel", result["error"])
        run.assert_not_called()

    def test_run_automation_uses_safe_arguments_and_parses_result(self):
        automation.prepare_directories(self.config)
        input_path = self.config.input_dir / "reporte.xlsx"
        input_path.write_bytes(b"xlsx")
        output_path = (
            self.config.output_dir
            / "HORARIOS SEMANA 28-09-2026 AL 04-10-2026.xlsx"
        )
        processed_path = self.config.processed_dir / input_path.name
        powershell = self.root / "powershell.exe"
        powershell.write_bytes(b"")

        def simulate_powershell(command, **kwargs):
            (self.config.log_dir / "proceso_20260923_100000.log").write_text(
                "Proceso completado",
                encoding="utf-8",
            )
            return SimpleNamespace(
                returncode=0,
                stdout=(
                    f"Archivo generado: {output_path}\n"
                    "Original movido a Procesados: "
                    f"{processed_path}"
                ),
                stderr="",
            )

        with (
            patch.object(automation, "is_excel_available", return_value=True),
            patch.object(
                automation,
                "find_powershell",
                return_value=powershell,
            ),
            patch.object(
                automation.subprocess,
                "run",
                side_effect=simulate_powershell,
            ) as run,
        ):
            result = automation.run_automation(self.config)

        command = run.call_args.args[0]
        options = run.call_args.kwargs
        self.assertTrue(result["success"])
        self.assertEqual(result["output_path"], str(output_path))
        self.assertEqual(result["processed_path"], str(processed_path))
        self.assertEqual(result["week"], "28-09-2026 AL 04-10-2026")
        self.assertTrue(result["log_path"].endswith(".log"))
        self.assertIsInstance(command, list)
        self.assertIn("-NoProfile", command)
        self.assertIn("-ExecutionPolicy", command)
        self.assertIn("-EntradaDir", command)
        self.assertIn(str(self.config.input_dir), command)
        self.assertIn("-PlantillaPath", command)
        self.assertIn(str(self.config.template_path), command)
        self.assertFalse(options["shell"])

    def test_page_can_be_constructed_and_refreshes_counts(self):
        automation.prepare_directories(self.config)
        (self.config.input_dir / "uno.xlsx").write_bytes(b"xlsx")
        (self.config.input_dir / "dos.xlsx").write_bytes(b"xlsx")
        (self.config.output_dir / "generado.xlsx").write_bytes(b"xlsx")
        (self.config.processed_dir / "procesado.xlsx").write_bytes(b"xlsx")

        with (
            patch.object(
                room_schedules_page,
                "load_config",
                return_value=self.config,
            ),
            patch.object(
                room_schedules_page,
                "is_excel_available",
                return_value=True,
            ),
        ):
            page = room_schedules_page.RoomSchedulesPage()

        self.assertEqual(page.pending_table.rowCount(), 2)
        self.assertEqual(page.generated_table.rowCount(), 1)
        self.assertEqual(page.processed_table.rowCount(), 1)
        self.assertFalse(page.multiple_files_warning.isHidden())
        self.assertTrue(page.generate_button.isEnabled())
        self.assertTrue(page.generated_clean_button.isEnabled())
        self.assertTrue(page.processed_clean_button.isEnabled())
        self.assertFalse(page.generated_delete_button.isEnabled())
        self.assertFalse(page.processed_delete_button.isEnabled())
        page.generated_table.selectRow(0)
        page.processed_table.selectRow(0)
        self.assertTrue(page.generated_delete_button.isEnabled())
        self.assertTrue(page.processed_delete_button.isEnabled())
        page.set_execution_active(True)
        self.assertFalse(page.generate_button.isEnabled())
        self.assertFalse(page.generated_delete_button.isEnabled())
        self.assertFalse(page.generated_clean_button.isEnabled())
        self.assertFalse(page.processed_delete_button.isEnabled())
        self.assertFalse(page.processed_clean_button.isEnabled())
        page.deleteLater()

    def test_page_refresh_updates_cleanup_counts_and_buttons(self):
        automation.prepare_directories(self.config)
        (self.config.output_dir / "generado.xlsx").write_bytes(b"xlsx")
        (self.config.processed_dir / "procesado.xlsx").write_bytes(b"xlsx")

        with (
            patch.object(
                room_schedules_page,
                "load_config",
                return_value=self.config,
            ),
            patch.object(
                room_schedules_page,
                "is_excel_available",
                return_value=True,
            ),
        ):
            page = room_schedules_page.RoomSchedulesPage()
            automation.clean_xlsx_files(self.config.output_dir)
            automation.clean_xlsx_files(self.config.processed_dir)
            page.refresh_status()

        self.assertEqual(page.generated_table.rowCount(), 0)
        self.assertEqual(page.processed_table.rowCount(), 0)
        self.assertEqual(page.tabs.tabText(1), "Generados (0)")
        self.assertEqual(page.tabs.tabText(2), "Procesados (0)")
        self.assertFalse(page.generated_clean_button.isEnabled())
        self.assertFalse(page.processed_clean_button.isEnabled())
        page.deleteLater()

    def test_page_delete_actions_respect_cancel_and_refresh(self):
        automation.prepare_directories(self.config)
        generated = self.config.output_dir / "generado.xlsx"
        processed = self.config.processed_dir / "procesado.xlsx"
        generated.write_bytes(b"generated")
        processed.write_bytes(b"processed")

        with (
            patch.object(
                room_schedules_page,
                "load_config",
                return_value=self.config,
            ),
            patch.object(
                room_schedules_page,
                "is_excel_available",
                return_value=True,
            ),
            patch.object(
                room_schedules_page.QMessageBox,
                "information",
            ),
        ):
            page = room_schedules_page.RoomSchedulesPage()
            page.generated_table.selectRow(0)
            with patch.object(
                page,
                "confirm_destructive_action",
                return_value=False,
            ):
                page.delete_generated()
            self.assertTrue(generated.is_file())

            with patch.object(
                page,
                "confirm_destructive_action",
                return_value=True,
            ):
                page.delete_generated()
            self.assertFalse(generated.exists())
            self.assertEqual(page.generated_table.rowCount(), 0)
            self.assertFalse(page.generated_clean_button.isEnabled())

            page.processed_table.selectRow(0)
            with patch.object(
                page,
                "confirm_destructive_action",
                return_value=True,
            ):
                page.delete_processed()
            self.assertFalse(processed.exists())
            self.assertEqual(page.processed_table.rowCount(), 0)
            self.assertFalse(page.processed_clean_button.isEnabled())

        page.deleteLater()

    def test_main_window_can_be_constructed(self):
        from infrastructure.database import database
        from modules.smile_documents import config as smile_config
        from ui.main_window import MainWindow

        database_dir = self.root / "database"
        smile_root = self.root / "OpsDesk"
        with (
            patch.object(database, "DATABASE_DIR", database_dir),
            patch.object(
                database,
                "DATABASE_PATH",
                database_dir / "opsdesk.db",
            ),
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
            patch.dict(os.environ, {"PROGRAMDATA": str(self.root)}),
        ):
            database.initialize_database()
            window = MainWindow()

        self.assertIsNotNone(window.room_schedules_page)
        self.assertEqual(window.windowTitle(), "OpsDesk")
        self.assertEqual(__version__, "0.5.0")
        sidebar_texts = {
            label.text()
            for label in window.findChildren(QLabel)
        }
        self.assertIn("OpsDesk 0.5.0", sidebar_texts)
        window.close()
        window.deleteLater()
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
