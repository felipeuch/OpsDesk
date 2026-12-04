"""Lectura y validación del Excel para asignar pacientes en SMILE.

El Excel necesita dos columnas:
  - CODIGO  (código del paciente; alias CODIGO PACIENTE, FICHA…)
  - ALUMNO  (apellidos y luego nombres; alias NOMBRE ALUMNO, ESTUDIANTE…)
Se descartan filas sin código o sin alumno, códigos no numéricos y filas
repetidas (mismo código y mismo alumno).
"""

import csv
import re
import unicodedata
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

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
from modules.smile_unassign.automation import (
    delete_audit_file,
    delete_audit_files,
    normalizar_codigo,
)
from modules.smile_assign.config import load_config
from modules.smile_assign.test_patients import PACIENTES_PRUEBA


LISTO = "LISTO"
INCOMPATIBLE = "INCOMPATIBLE"

CODE_ALIASES = {
    "CODIGO", "CODIGO PACIENTE", "CODIGOPACIENTE", "COD PACIENTE",
    "FICHA", "N FICHA", "NRO FICHA", "EXPEDIENTE",
}
STUDENT_ALIASES = {
    "ALUMNO", "NOMBRE ALUMNO", "ALUMNO NOMBRE", "ESTUDIANTE",
    "NOMBRE ESTUDIANTE", "ALUMNO ASIGNADO",
}


def normalizar_nombre(texto):
    """Mayúsculas, sin tildes y con un solo espacio entre palabras."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^A-Za-z0-9 ]+", " ", texto.upper())
    return " ".join(texto.split())


def _find_columns(sheet):
    for row in range(1, min(sheet.max_row, 30) + 1):
        code_cols, student_cols = [], []
        for column in range(1, min(sheet.max_column, 40) + 1):
            header = normalize_header(sheet.cell(row, column).value)
            if header in CODE_ALIASES:
                code_cols.append(column)
            elif header in STUDENT_ALIASES:
                student_cols.append(column)
        if code_cols or student_cols:
            return row, code_cols, student_cols
    return None, [], []


def analyze_excel(path):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "assignments": 0,
        "without_student": 0,
        "records": [],
        "issues": [],
        "error": None,
    }
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        result["error"] = f"No fue posible leer el Excel: {exc}"
        return result

    try:
        sheet = workbook.active
        header_row, code_cols, student_cols = _find_columns(sheet)
        if not header_row or not code_cols or not student_cols:
            result["error"] = "El Excel necesita las columnas CODIGO y ALUMNO."
            return result
        if len(code_cols) > 1 or len(student_cols) > 1:
            result["error"] = "Hay más de una columna CODIGO o ALUMNO."
            return result

        seen = {}
        for row in range(header_row + 1, sheet.max_row + 1):
            raw_code = sheet.cell(row, code_cols[0]).value
            raw_student = sheet.cell(row, student_cols[0]).value
            original_code = "" if raw_code is None else str(raw_code).strip()
            student = " ".join(str(raw_student or "").split()).upper()
            if not original_code and not student:
                continue
            code = normalizar_codigo(raw_code)
            if not code:
                result["issues"].append(
                    {"row": row, "code": original_code, "student": student,
                     "problem": "Código inválido (debe ser solo números)"}
                )
                continue
            if not student:
                # Fila de la plantilla sin alumno: se ignora sin reclamar.
                result["without_student"] += 1
                continue
            if len(normalizar_nombre(student).split()) < 2:
                result["issues"].append(
                    {"row": row, "code": code, "student": student,
                     "problem": "Alumno incompleto (al menos un apellido y un nombre)"}
                )
                continue
            key = (code, normalizar_nombre(student))
            if key in seen:
                result["issues"].append(
                    {"row": row, "code": code, "student": student,
                     "problem": f"Fila repetida (igual a la fila {seen[key]}); se procesa una vez"}
                )
                continue
            seen[key] = row
            result["records"].append({"row": row, "code": code, "student": student})

        result["assignments"] = len(result["records"])
        result["classification"] = LISTO
        result["status"] = "Listo" if result["records"] else "Sin filas válidas"
        return result
    except Exception as exc:
        result["error"] = f"No fue posible analizar el Excel: {exc}"
        return result
    finally:
        workbook.close()


def inspect_excel(path):
    result = analyze_excel(path)
    result["valid"] = bool(result["classification"] == LISTO and result["assignments"] > 0)
    if result["classification"] == LISTO and not result["assignments"]:
        result["error"] = "El Excel no tiene filas válidas (CODIGO + ALUMNO)."
    return result


def create_template(path):
    """Plantilla con los pacientes de prueba; solo falta completar ALUMNO."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Asignar"
        sheet.append(["CODIGO", "ALUMNO", "NOMBRE PACIENTE"])
        for codigo, nombre in PACIENTES_PRUEBA:
            sheet.append([codigo, None, nombre])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        relleno = PatternFill("solid", fgColor="FFF2CC")
        for (cell,) in sheet.iter_rows(min_row=2, min_col=2, max_col=2):
            cell.fill = relleno
        sheet.column_dimensions["A"].width = 12
        sheet.column_dimensions["B"].width = 42
        sheet.column_dimensions["C"].width = 44
        sheet.freeze_panes = "A2"
        workbook.save(path)
    finally:
        workbook.close()
    return path


def prepare_directories(config=None):
    config = config or load_config()
    for directory in (config.input_dir, config.processed_dir, config.error_dir, config.log_dir):
        directory.mkdir(parents=True, exist_ok=True)


def add_input_files(files, config=None):
    config = config or load_config()
    prepare_directories(config)
    return _add_input_files(files, config)


def read_audit_summary(path):
    summary = {"records": 0, "assigned": 0, "already": 0, "errors": 0}
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "ASIGNADO":
                    summary["assigned"] += 1
                elif status == "YA_ASIGNADO":
                    summary["already"] += 1
                elif status in ("ERROR", "ALUMNO_NO_ENCONTRADO", "ALUMNO_AMBIGUO"):
                    summary["errors"] += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        summary["error"] = str(exc)
    return summary


__all__ = [
    "LISTO", "INCOMPATIBLE", "add_input_files", "analyze_excel", "clean_xlsx_files",
    "create_template", "delete_audit_file", "delete_audit_files", "delete_xlsx_file",
    "format_modified", "inspect_excel", "is_automation_available", "list_audit_logs",
    "list_xlsx", "normalizar_codigo", "normalizar_nombre", "open_path",
    "prepare_directories", "read_audit_summary", "select_latest_file",
]
