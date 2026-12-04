"""Excel para INACTIVAR tratamientos en SMILE.

Columnas: CODIGO y/o DESCRIPCION (basta una de las dos por fila). Si vienen
ambas, la descripción sirve para comprobar que el código es el correcto.
Las demás columnas (ASIGNATURA, COSTO…) se ignoran.
"""

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from modules.smile_students.automation import (
    add_input_files as _add_input_files,
    clean_xlsx_files,
    delete_xlsx_file,
    format_modified,
    is_automation_available,
    list_audit_logs,
    list_xlsx,
    open_path,
    select_latest_file,
)
from modules.smile_treatments.config import load_deactivate_config
from modules.smile_treatments.update_automation import (
    INCOMPATIBLE,
    LISTO,
    analyze_excel as _analyze_excel,
)
from modules.smile_unassign.automation import delete_audit_file, delete_audit_files


load_config = load_deactivate_config


def analyze_excel(path):
    return _analyze_excel(path, require_cost=False)


def inspect_excel(path):
    result = analyze_excel(path)
    result["valid"] = bool(result["classification"] == LISTO and result["treatments"] > 0)
    if result["classification"] == LISTO and not result["treatments"]:
        result["error"] = "El Excel no tiene tratamientos válidos."
    return result


def create_template(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Inactivar"
        sheet.append(["CODIGO", "DESCRIPCION"])
        sheet.append([1885, "TRATAMIENTO DE COMPLICACIONES POST EXODONCIA"])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.column_dimensions["A"].width = 12
        sheet.column_dimensions["B"].width = 55
        sheet.freeze_panes = "A2"
        workbook.save(path)
    finally:
        workbook.close()
    return path


def prepare_directories(config=None):
    config = config or load_deactivate_config()
    for directory in (config.input_dir, config.processed_dir, config.error_dir, config.log_dir):
        directory.mkdir(parents=True, exist_ok=True)


def add_input_files(files, config=None):
    config = config or load_deactivate_config()
    prepare_directories(config)
    return _add_input_files(files, config)


def read_audit_summary(path):
    summary = {"records": 0, "deactivated": 0, "already": 0, "errors": 0}
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "INACTIVADO":
                    summary["deactivated"] += 1
                elif status == "YA_INACTIVO":
                    summary["already"] += 1
                elif status in ("ERROR", "NO_ENCONTRADO"):
                    summary["errors"] += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        summary["error"] = str(exc)
    return summary


__all__ = [
    "INCOMPATIBLE", "LISTO", "add_input_files", "analyze_excel", "clean_xlsx_files",
    "create_template", "delete_audit_file", "delete_audit_files", "delete_xlsx_file",
    "format_modified", "inspect_excel", "is_automation_available", "list_audit_logs",
    "list_xlsx", "load_config", "open_path", "prepare_directories",
    "read_audit_summary", "select_latest_file",
]
