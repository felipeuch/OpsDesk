"""Lectura y validación del Excel para inactivar alumnos en SMILE.

El Excel solo necesita una columna RUT (se aceptan alias como RUN o
"RUT ALUMNO"). Antes de inactivar se descartan:
  - filas sin RUT,
  - RUT con dígito verificador inválido,
  - RUT repetidos (se procesan una sola vez).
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
from modules.smile_students.robot import clave_normalizada
from modules.smile_students_delete.config import load_config


LISTO = "LISTO"
INCOMPATIBLE = "INCOMPATIBLE"

RUT_ALIASES = {
    "RUT", "RUN", "RUT ALUMNO", "RUT ESTUDIANTE",
    "RUN ALUMNO", "RUN ESTUDIANTE", "CLAVE", "CLAVE USUARIO",
    "CLAVEUSUARIO",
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
    "rut_valido",
    "select_latest_file",
]


def rut_valido(rut):
    """Valida un RUT ya normalizado (solo dígitos y K, sin puntos ni guion)."""
    rut = str(rut or "").upper()
    if not re.fullmatch(r"\d{1,9}[0-9K]", rut):
        return False
    cuerpo, dv = rut[:-1], rut[-1]
    suma = 0
    factor = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else "K" if resto == 10 else str(resto)
    return dv == esperado


def _find_rut_column(sheet):
    for row in range(1, min(sheet.max_row, 30) + 1):
        columns = [
            column
            for column in range(1, min(sheet.max_column, 40) + 1)
            if normalize_header(sheet.cell(row, column).value) in RUT_ALIASES
        ]
        if columns:
            return row, columns
    return None, []


def analyze_excel(path):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "students": 0,
        "ruts": [],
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
        header_row, columns = _find_rut_column(sheet)
        if not header_row:
            result["error"] = (
                "No se encontró una columna RUT dentro de las primeras 30 filas."
            )
            return result
        if len(columns) > 1:
            result["error"] = "Hay más de una columna que parece RUT."
            return result

        column = columns[0]
        result["header_row"] = header_row
        seen = {}
        for row in range(header_row + 1, sheet.max_row + 1):
            raw = sheet.cell(row, column).value
            original = "" if raw is None else str(raw).strip()
            rut = clave_normalizada(raw)
            if not original:
                continue
            if not rut:
                result["issues"].append(
                    {"row": row, "rut": original, "problem": "RUT vacío o inválido"}
                )
                continue
            if not rut_valido(rut):
                result["issues"].append(
                    {
                        "row": row,
                        "rut": original,
                        "problem": "Dígito verificador inválido; no se inactivará",
                    }
                )
                continue
            if rut in seen:
                result["issues"].append(
                    {
                        "row": row,
                        "rut": original,
                        "problem": f"RUT repetido (ya está en la fila {seen[rut]}); se procesa una vez",
                    }
                )
                continue
            seen[rut] = row
            result["records"].append({"row": row, "rut": rut, "original": original})

        result["ruts"] = [record["rut"] for record in result["records"]]
        result["students"] = len(result["records"])
        result["classification"] = LISTO
        result["status"] = "Listo" if result["students"] else "Sin RUT válidos"
        return result
    except Exception as exc:
        result["error"] = f"No fue posible analizar el Excel: {exc}"
        return result
    finally:
        workbook.close()


def inspect_excel(path):
    result = analyze_excel(path)
    result["valid"] = bool(
        result["classification"] == LISTO and result["students"] > 0
    )
    if result["classification"] == LISTO and not result["students"]:
        result["error"] = "El Excel no contiene RUT válidos para inactivar."
    return result


def create_template(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Inactivar"
        sheet.append(["RUT"])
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
        "inactivated": 0,
        "not_found": 0,
        "errors": 0,
    }
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "INACTIVADO":
                    summary["inactivated"] += 1
                elif status == "NO_ENCONTRADO":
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
