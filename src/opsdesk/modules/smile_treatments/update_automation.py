"""Excel para MODIFICAR el Costo Estándar de tratamientos en SMILE.

Columnas:
  - CODIGO       el ID del tratamiento (se busca primero por código).
  - DESCRIPCION  se usa para comprobar que el código es el correcto y, si
                 el código no aparece (o la fila no lo trae), para buscarlo.
  - COSTO        nuevo Costo Estándar (acepta "COSTO 2026", PRECIO…).
Cada fila necesita COSTO y al menos CODIGO o DESCRIPCION. Las demás columnas
(ASIGNATURA, APLICACION…) se ignoran.
"""

import csv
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
from modules.smile_treatments.automation import normalizar_costo
from modules.smile_treatments.config import load_update_config
from modules.smile_unassign.automation import (
    delete_audit_file,
    delete_audit_files,
    normalizar_codigo,
)


LISTO = "LISTO"
INCOMPATIBLE = "INCOMPATIBLE"
load_config = load_update_config


def _column_kind(header):
    h = normalize_header(header)
    if not h:
        return None
    if h in ("CODIGO", "COD", "ID", "CODIGO TRATAMIENTO"):
        return "code"
    if h in ("DESCRIPCION", "TRATAMIENTO", "NOMBRE TRATAMIENTO", "SERVICIO"):
        return "description"
    if h.startswith("COSTO") or h in ("PRECIO", "VALOR", "ARANCEL"):
        return "cost"
    return None


def _find_columns(sheet, require_cost=True):
    for row in range(1, min(sheet.max_row, 30) + 1):
        columns, duplicated = {}, set()
        for column in range(1, min(sheet.max_column, 40) + 1):
            kind = _column_kind(sheet.cell(row, column).value)
            if kind:
                if kind in columns:
                    duplicated.add(kind)
                columns.setdefault(kind, column)
        if ("cost" in columns or not require_cost) and (
            "code" in columns or "description" in columns
        ):
            return row, columns, duplicated
    return None, {}, set()


def analyze_excel(path, require_cost=True):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "treatments": 0,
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
        header_row, columns, duplicated = _find_columns(sheet, require_cost)
        if not header_row:
            result["error"] = (
                "El Excel necesita COSTO y CODIGO (o DESCRIPCION)."
                if require_cost
                else "El Excel necesita una columna CODIGO o DESCRIPCION."
            )
            return result
        if duplicated:
            result["error"] = "Hay columnas repetidas: " + ", ".join(sorted(duplicated))
            return result

        def cell(row, kind):
            column = columns.get(kind)
            return sheet.cell(row, column).value if column else None

        seen = {}
        for row in range(header_row + 1, sheet.max_row + 1):
            raw_code = cell(row, "code")
            description = " ".join(str(cell(row, "description") or "").split())
            raw_cost = cell(row, "cost")
            if raw_code in (None, "") and not description and (
                raw_cost in (None, "") or not require_cost
            ):
                continue
            code = normalizar_codigo(raw_code)
            cost = normalizar_costo(raw_cost)
            problem = None
            if raw_code not in (None, "") and not code:
                problem = f"CODIGO inválido ({raw_code})"
            elif not code and not description:
                problem = "Falta CODIGO y DESCRIPCION"
            elif require_cost and cost is None:
                problem = f"COSTO inválido ({raw_cost!r}); debe ser un número entero"
            key = code or "D:" + normalizar_nombre(description)
            if not problem and key in seen:
                problem = f"Tratamiento repetido (igual a la fila {seen[key]}); se procesa una vez"
            if problem:
                result["issues"].append(
                    {"row": row, "code": code or str(raw_code or ""),
                     "description": description, "problem": problem}
                )
                continue
            seen[key] = row
            result["records"].append(
                {"row": row, "code": code, "description": description, "cost": cost}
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
        sheet.title = "Modificar"
        sheet.append(["CODIGO", "DESCRIPCION", "COSTO"])
        sheet.append([1885, "TRATAMIENTO DE COMPLICACIONES POST EXODONCIA", 11600])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABC", (12, 55, 12)):
            sheet.column_dimensions[column].width = width
        sheet.freeze_panes = "A2"
        workbook.save(path)
    finally:
        workbook.close()
    return path


def prepare_directories(config=None):
    config = config or load_update_config()
    for directory in (config.input_dir, config.processed_dir, config.error_dir, config.log_dir):
        directory.mkdir(parents=True, exist_ok=True)


def add_input_files(files, config=None):
    config = config or load_update_config()
    prepare_directories(config)
    return _add_input_files(files, config)


def read_audit_summary(path):
    summary = {"records": 0, "modified": 0, "unchanged": 0, "errors": 0}
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "MODIFICADO":
                    summary["modified"] += 1
                elif status == "SIN_CAMBIO":
                    summary["unchanged"] += 1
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
