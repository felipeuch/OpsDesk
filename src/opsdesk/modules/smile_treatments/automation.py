"""Lectura y validación del Excel para crear tratamientos en SMILE.

Columnas (la fila de encabezados puede estar en cualquiera de las primeras
30 filas):
  - ASIGNATURA            obligatoria
  - DESCRIPCION           obligatoria
  - COSTO                 obligatoria (acepta "COSTO 2026", "COSTO ESTANDAR",
                          "PRECIO", "VALOR"). Se guarda como entero, sin
                          puntos ni comas.
  - APLICACION            opcional (CARA, GENERAL, PIEZA, SECCION,
                          ENTRE DIENTES); se usa si en OpsDesk se elige
                          "Según el Excel".
  - TRABAJO LABORATORIO   opcional. Con asignatura SERVICIO DE LABORATORIO:
                          si viene, se marca "Lleva laboratorio" y se agrega
                          ese trabajo; si no viene, se crea SIN el check,
                          porque SMILE no guarda "Lleva laboratorio" sin al
                          menos un trabajo de laboratorio.
"""

import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from modules.smile_assign.automation import normalizar_nombre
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
from modules.smile_treatments.config import load_config
from modules.smile_unassign.automation import delete_audit_file, delete_audit_files


LISTO = "LISTO"
INCOMPATIBLE = "INCOMPATIBLE"

# Aplicación: texto → (id del radio en SMILE, valor)
APLICACIONES = {
    "CARA": ("CARA", "C"),
    "GENERAL": ("GENERAL", "G"),
    "PIEZA": ("PIEZA", "P"),
    "SECCION": ("SECCION", "S"),
    "ENTRE DIENTES": ("INTERSECCION", "I"),
}
SEGUN_EXCEL = "SEGUN_EXCEL"

LAB_SUBJECT = "SERVICIO DE LABORATORIO"


def es_asignatura_laboratorio(asignatura):
    return normalizar_nombre(asignatura) == normalizar_nombre(LAB_SUBJECT)


def normalizar_aplicacion(value):
    text = normalizar_nombre(value)
    if text in ("INTERSECCION", "ENTREDIENTES"):
        text = "ENTRE DIENTES"
    return text if text in APLICACIONES else ""


def normalizar_costo(value):
    """10300 / 10300.0 / "10.300" / "$ 10.300" → 10300. None si no es válido."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = Decimal(str(value))
    else:
        text = re.sub(r"[^\d,.\-]", "", str(value))
        if not text:
            return None
        # En Chile "10.300" o "10.300,50": el punto separa miles.
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
        try:
            number = Decimal(text)
        except InvalidOperation:
            return None
    if number < 0 or number != number.to_integral_value():
        return None
    return int(number)


def _column_kind(header):
    h = normalize_header(header)
    if not h:
        return None
    if h in ("ASIGNATURA", "CLINICA", "ASIGNATURA CLINICA"):
        return "subject"
    if h in ("DESCRIPCION", "TRATAMIENTO", "NOMBRE TRATAMIENTO", "SERVICIO"):
        return "description"
    if h in ("APLICACION", "TIPO", "TIPO TRABAJO"):
        return "application"
    if h.startswith("COSTO") or h in ("PRECIO", "VALOR", "ARANCEL"):
        return "cost"
    if h.startswith("TRABAJO LAB") or h in ("TRABAJO DE LABORATORIO", "LABORATORIO"):
        return "lab_work"
    return None


def _find_columns(sheet):
    for row in range(1, min(sheet.max_row, 30) + 1):
        columns = {}
        duplicated = set()
        for column in range(1, min(sheet.max_column, 40) + 1):
            kind = _column_kind(sheet.cell(row, column).value)
            if kind:
                if kind in columns:
                    duplicated.add(kind)
                columns.setdefault(kind, column)
        if {"subject", "description", "cost"} <= set(columns):
            return row, columns, duplicated
    return None, {}, set()


def analyze_excel(path):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "treatments": 0,
        "records": [],
        "issues": [],
        "has_application": False,
        "lab_rows_without_work": 0,
        "error": None,
    }
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        result["error"] = f"No fue posible leer el Excel: {exc}"
        return result

    try:
        sheet = workbook.active
        header_row, columns, duplicated = _find_columns(sheet)
        if not header_row:
            result["error"] = (
                "El Excel necesita las columnas ASIGNATURA, DESCRIPCION y COSTO."
            )
            return result
        if duplicated:
            result["error"] = "Hay columnas repetidas: " + ", ".join(sorted(duplicated))
            return result
        result["has_application"] = "application" in columns

        def cell(row, kind):
            column = columns.get(kind)
            return sheet.cell(row, column).value if column else None

        seen = {}
        for row in range(header_row + 1, sheet.max_row + 1):
            subject = " ".join(str(cell(row, "subject") or "").split())
            description = " ".join(str(cell(row, "description") or "").split())
            raw_cost = cell(row, "cost")
            raw_app = cell(row, "application")
            lab_work = " ".join(str(cell(row, "lab_work") or "").split())
            if not subject and not description and raw_cost in (None, ""):
                continue

            problem = None
            cost = normalizar_costo(raw_cost)
            application = normalizar_aplicacion(raw_app)
            if not description:
                problem = "Falta la DESCRIPCION"
            elif not subject:
                problem = "Falta la ASIGNATURA"
            elif cost is None:
                problem = f"COSTO inválido ({raw_cost!r}); debe ser un número entero"
            elif raw_app not in (None, "") and not application:
                problem = f"APLICACION desconocida ({raw_app})"
            key = normalizar_nombre(description)
            if not problem and key in seen:
                problem = f"DESCRIPCION repetida (igual a la fila {seen[key]}); se procesa una vez"
            if problem:
                result["issues"].append(
                    {"row": row, "description": description, "problem": problem}
                )
                continue
            seen[key] = row
            if es_asignatura_laboratorio(subject) and not lab_work:
                result["lab_rows_without_work"] += 1
            result["records"].append(
                {
                    "row": row,
                    "subject": subject.upper(),
                    "description": description,
                    "cost": cost,
                    "application": application,
                    "lab_work": lab_work,
                }
            )

        result["treatments"] = len(result["records"])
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
        sheet.title = "Tratamientos"
        sheet.append(["ASIGNATURA", "DESCRIPCION", "APLICACION", "COSTO", "TRABAJO LABORATORIO"])
        sheet.append(["SERV. RADIOLOGIA", "EJEMPLO RADIOGRAFIA", "GENERAL", 10300, None])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABCDE", (34, 50, 16, 12, 40)):
            sheet.column_dimensions[column].width = width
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
    summary = {"records": 0, "created": 0, "existing": 0, "errors": 0}
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "CREADO":
                    summary["created"] += 1
                elif status == "YA_EXISTE":
                    summary["existing"] += 1
                elif status == "ERROR":
                    summary["errors"] += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        summary["error"] = str(exc)
    return summary


__all__ = [
    "APLICACIONES", "INCOMPATIBLE", "LAB_SUBJECT", "LISTO", "SEGUN_EXCEL",
    "add_input_files", "analyze_excel", "clean_xlsx_files", "create_template",
    "delete_audit_file", "delete_audit_files", "delete_xlsx_file",
    "es_asignatura_laboratorio", "format_modified", "inspect_excel",
    "is_automation_available", "list_audit_logs", "list_xlsx",
    "normalizar_aplicacion", "normalizar_costo", "open_path",
    "prepare_directories", "read_audit_summary", "select_latest_file",
]
