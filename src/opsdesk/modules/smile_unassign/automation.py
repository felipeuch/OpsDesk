"""Lectura y validación del Excel para desasignar pacientes en SMILE.

El Excel solo necesita una columna CODIGO con el código de paciente
(se aceptan alias como "CODIGO PACIENTE" o "FICHA"). Se descartan:
  - filas vacías,
  - códigos que no son solo números,
  - códigos repetidos (se procesan una sola vez).
"""

import csv
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from modules.smile_students.automation import (
    add_input_files as _add_input_files,
    clean_xlsx_files,
    delete_xlsx_file,
    format_modified,
    is_automation_available,
    list_audit_logs,
    list_xlsx,
    normalize_header,
    open_path,
    select_latest_file,
)
from modules.smile_unassign.config import load_config


LISTO = "LISTO"
INCOMPATIBLE = "INCOMPATIBLE"

CODE_ALIASES = {
    "CODIGO", "CODIGO PACIENTE", "CODIGOPACIENTE", "COD PACIENTE",
    "FICHA", "N FICHA", "NRO FICHA", "EXPEDIENTE",
}

__all__ = [
    "LISTO",
    "INCOMPATIBLE",
    "add_input_files",
    "analyze_excel",
    "clean_xlsx_files",
    "create_template",
    "delete_audit_file",
    "delete_audit_files",
    "delete_xlsx_file",
    "format_modified",
    "inspect_excel",
    "is_automation_available",
    "list_audit_logs",
    "list_xlsx",
    "open_path",
    "prepare_directories",
    "read_audit_summary",
    "normalizar_codigo",
    "select_latest_file",
]


def normalizar_codigo(value):
    """116540, "116540", 116540.0 → "116540". Devuelve "" si no es numérico."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip().replace(".", "").replace(" ", "")
    return text if text.isdigit() else ""


def _find_code_column(sheet):
    for row in range(1, min(sheet.max_row, 30) + 1):
        columns = [
            column
            for column in range(1, min(sheet.max_column, 40) + 1)
            if normalize_header(sheet.cell(row, column).value) in CODE_ALIASES
        ]
        if columns:
            return row, columns
    return None, []


def analyze_excel(path):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "patients": 0,
        "codes": [],
        "records": [],
        "issues": [],
        "header_row": None,
        "error": None,
    }
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        result["error"] = f"No fue posible leer el Excel: {exc}"
        return result

    try:
        sheet = workbook.active
        header_row, columns = _find_code_column(sheet)
        if not header_row:
            result["error"] = (
                "No se encontró una columna CODIGO dentro de las primeras 30 filas."
            )
            return result
        if len(columns) > 1:
            result["error"] = "Hay más de una columna que parece CODIGO."
            return result

        column = columns[0]
        result["header_row"] = header_row
        seen = {}
        for row in range(header_row + 1, sheet.max_row + 1):
            raw = sheet.cell(row, column).value
            original = "" if raw is None else str(raw).strip()
            codigo = normalizar_codigo(raw)
            if not original:
                continue
            if not codigo:
                result["issues"].append(
                    {"row": row, "code": original, "problem": "Código inválido (debe ser solo números)"}
                )
                continue
            if codigo in seen:
                result["issues"].append(
                    {
                        "row": row,
                        "code": original,
                        "problem": f"Código repetido (ya está en la fila {seen[codigo]}); se procesa una vez",
                    }
                )
                continue
            seen[codigo] = row
            result["records"].append({"row": row, "code": codigo, "original": original})

        result["codes"] = [record["code"] for record in result["records"]]
        result["patients"] = len(result["records"])
        result["classification"] = LISTO
        result["status"] = "Listo" if result["patients"] else "Sin códigos válidos"
        return result
    except Exception as exc:
        result["error"] = f"No fue posible analizar el Excel: {exc}"
        return result
    finally:
        workbook.close()


def inspect_excel(path):
    result = analyze_excel(path)
    result["valid"] = bool(
        result["classification"] == LISTO and result["patients"] > 0
    )
    if result["classification"] == LISTO and not result["patients"]:
        result["error"] = "El Excel no contiene códigos de paciente válidos."
    return result


def create_template(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Desasignar"
        sheet.append(["CODIGO"])
        sheet["A1"].font = Font(bold=True)
        sheet.column_dimensions["A"].width = 20
        sheet.freeze_panes = "A2"
        workbook.save(path)
    finally:
        workbook.close()
    return path


def prepare_directories(config=None):
    config = config or load_config()
    for directory in (
        config.input_dir,
        config.processed_dir,
        config.error_dir,
        config.log_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def add_input_files(files, config=None):
    config = config or load_config()
    prepare_directories(config)
    return _add_input_files(files, config)


def read_audit_summary(path):
    summary = {
        "records": 0,
        "unassigned": 0,
        "not_found": 0,
        "errors": 0,
    }
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "DESASIGNADO":
                    summary["unassigned"] += 1
                elif status in ("NO_ENCONTRADO", "SIN_ASIGNACIONES"):
                    summary["not_found"] += 1
                elif status == "ERROR":
                    summary["errors"] += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        summary["error"] = str(exc)
    return summary


def delete_audit_file(path, directory):
    """Borra un CSV de auditoría solo si está directamente en la carpeta Logs."""
    path = Path(path)
    directory = Path(directory)
    result = {"path": str(path), "deleted": False, "status": "invalid", "error": None}
    try:
        belongs = path.parent.resolve() == directory.resolve()
    except OSError as exc:
        result["error"] = str(exc)
        return result
    if not belongs or path.suffix.lower() != ".csv" or path.is_symlink():
        return result
    try:
        if not path.exists():
            result["status"] = "missing"
            return result
        if not path.is_file():
            return result
        path.unlink()
    except FileNotFoundError:
        result["status"] = "missing"
        return result
    except OSError as exc:
        result["status"] = "error"
        result["error"] = str(exc)
        return result
    result["deleted"] = True
    result["status"] = "deleted"
    return result


def delete_audit_files(paths, directory):
    result = {"found": 0, "deleted": 0, "failed": 0, "failures": []}
    for path in paths:
        result["found"] += 1
        deletion = delete_audit_file(path, directory)
        if deletion["deleted"] or deletion["status"] == "missing":
            result["deleted"] += int(deletion["deleted"])
        else:
            result["failed"] += 1
            result["failures"].append(deletion)
    return result
