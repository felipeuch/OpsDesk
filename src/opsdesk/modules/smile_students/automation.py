import csv
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import playwright
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from modules.smile_students.config import load_config
from modules.smile_students.robot import (
    clave_normalizada,
    normalizar_texto,
    texto_sin_tildes,
)


LISTO = "LISTO"
REQUIERE_PREPARACION = "REQUIERE_PREPARACION"
INCOMPATIBLE = "INCOMPATIBLE"
STANDARD_HEADERS = ("RUT", "NOMBRE", "PATERNO", "MATERNO")
HEADER_ALIASES = {
    "RUT": {
        "RUT", "RUN", "RUT ALUMNO", "RUT ESTUDIANTE",
        "RUN ALUMNO", "RUN ESTUDIANTE",
    },
    "NOMBRE": {
        "NOMBRE", "NOMBRES", "NOMBRE ALUMNO", "NOMBRE ESTUDIANTE",
        "NOMBRES ALUMNO", "NOMBRES ESTUDIANTE",
    },
    "PATERNO": {
        "PATERNO", "APELLIDO PATERNO", "APELLIDO PATERNO ALUMNO",
        "APELLIDO PATERNO ESTUDIANTE",
    },
    "MATERNO": {
        "MATERNO", "APELLIDO MATERNO", "APELLIDO MATERNO ALUMNO",
        "APELLIDO MATERNO ESTUDIANTE",
    },
}


def normalize_header(value):
    text = normalizar_texto(value).replace("_", " ")
    text = texto_sin_tildes(text).upper()
    return re.sub(r"\s+", " ", text).strip()


def _robot_header(value):
    return texto_sin_tildes(normalizar_texto(value)).upper()


def _find_header_mapping(sheet):
    for row in range(1, min(sheet.max_row, 30) + 1):
        candidates = {header: [] for header in STANDARD_HEADERS}
        for column in range(1, min(sheet.max_column, 40) + 1):
            original = normalizar_texto(sheet.cell(row, column).value)
            normalized = normalize_header(original)
            if not normalized:
                continue
            for target, aliases in HEADER_ALIASES.items():
                if normalized in aliases:
                    candidates[target].append(
                        {
                            "column": column,
                            "source": original,
                            "robot_ready": _robot_header(original) == target,
                        }
                    )

        if all(candidates.values()):
            ambiguous = {
                target: items
                for target, items in candidates.items()
                if len(items) > 1
            }
            return row, candidates, ambiguous
    return None, None, {}


def analyze_excel(path):
    path = Path(path)
    result = {
        "classification": INCOMPATIBLE,
        "status": "Formato incompatible",
        "students": 0,
        "issues": [],
        "mapping": {},
        "header_row": None,
        "records": [],
        "error": None,
    }
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        result["error"] = f"No fue posible leer el Excel: {exc}"
        return result

    try:
        sheet = workbook.active
        header_row, candidates, ambiguous = _find_header_mapping(sheet)
        if not header_row or not candidates:
            result["error"] = (
                "No se encontraron columnas compatibles para RUT, NOMBRE, "
                "PATERNO y MATERNO dentro de las primeras 30 filas."
            )
            return result
        if ambiguous:
            names = ", ".join(sorted(ambiguous))
            result["error"] = f"Hay columnas ambiguas para: {names}."
            return result

        mapping = {
            target: items[0]
            for target, items in candidates.items()
        }
        result["mapping"] = mapping
        result["header_row"] = header_row

        for row in range(header_row + 1, sheet.max_row + 1):
            raw = {
                target: sheet.cell(row, info["column"]).value
                for target, info in mapping.items()
            }
            values = {
                "RUT": clave_normalizada(raw["RUT"]),
                "NOMBRE": normalizar_texto(raw["NOMBRE"]),
                "PATERNO": normalizar_texto(raw["PATERNO"]),
                "MATERNO": normalizar_texto(raw["MATERNO"]),
            }
            if not any(values.values()):
                continue
            result["records"].append(values)
            if not values["RUT"]:
                result["issues"].append(
                    {"row": row, "problem": "Falta RUT"}
                )
            if not values["NOMBRE"]:
                result["issues"].append(
                    {"row": row, "problem": "Falta NOMBRE"}
                )

        result["students"] = len(result["records"])
        robot_ready = all(
            info["robot_ready"] for info in mapping.values()
        )
        result["classification"] = (
            LISTO if robot_ready else REQUIERE_PREPARACION
        )
        result["status"] = (
            "Listo" if robot_ready else "Requiere preparación"
        )
        return result
    except Exception as exc:
        result["error"] = f"No fue posible analizar el Excel: {exc}"
        return result
    finally:
        workbook.close()


def _available_prepared_path(source, output_dir):
    output_dir = Path(output_dir)
    base = f"{Path(source).stem}_PREPARADO"
    candidate = output_dir / f"{base}.xlsx"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{base}_{counter}.xlsx"
        counter += 1
    return candidate


def prepare_excel(source, output_dir):
    source = Path(source)
    output_dir = Path(output_dir)
    analysis = analyze_excel(source)
    if analysis["classification"] != REQUIERE_PREPARACION:
        raise ValueError("El archivo no requiere preparación automática.")

    output_dir.mkdir(parents=True, exist_ok=True)
    destination = _available_prepared_path(source, output_dir)
    temporary = destination.with_name(f".{destination.name}.tmp.xlsx")
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Alumnos"
        sheet.append(list(STANDARD_HEADERS))
        for record in analysis["records"]:
            sheet.append([record[header] for header in STANDARD_HEADERS])
        workbook.save(temporary)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        workbook.close()

    prepared_analysis = analyze_excel(temporary)
    if prepared_analysis["classification"] != LISTO:
        temporary.unlink(missing_ok=True)
        raise ValueError("La copia preparada no superó la validación final.")
    try:
        temporary.replace(destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return {
        "path": destination,
        "analysis": analyze_excel(destination),
        "source_analysis": analysis,
    }


def create_template(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = "Alumnos"
        sheet.append(list(STANDARD_HEADERS))
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABCD", (18, 28, 24, 24)):
            sheet.column_dimensions[column].width = width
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


def list_xlsx(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return sorted(
        (
            path
            for path in directory.iterdir()
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() == ".xlsx"
                and not path.name.startswith("~$")
            )
        ),
        key=lambda path: path.name.lower(),
    )


def select_latest_file(files):
    files = list(files)
    if not files:
        return None
    return max(
        files,
        key=lambda path: (
            path.stat().st_mtime_ns,
            path.name.lower(),
        ),
    )


def add_input_files(files, config=None):
    config = config or load_config()
    prepare_directories(config)
    result = {
        "received": len(files),
        "added": 0,
        "duplicates": 0,
        "invalid": 0,
        "errors": 0,
        "added_paths": [],
    }

    for source in files:
        source_path = Path(source) if source else None
        try:
            valid = bool(
                source_path
                and source_path.is_file()
                and not source_path.is_symlink()
                and source_path.suffix.lower() == ".xlsx"
                and not source_path.name.startswith("~$")
            )
        except OSError:
            valid = False

        if not valid:
            result["invalid"] += 1
            continue

        destination = config.input_dir / source_path.name
        if destination.exists():
            result["duplicates"] += 1
            continue

        try:
            shutil.copy2(source_path, destination)
            result["added"] += 1
            result["added_paths"].append(destination)
        except OSError as exc:
            result["errors"] += 1
            print(f"No se pudo copiar Excel de alumnos: {source_path}: {exc}")

    return result


def inspect_excel(path):
    result = analyze_excel(path)
    result["valid"] = bool(
        result["classification"] == LISTO and result["students"] > 0
    )
    if result["classification"] == LISTO and not result["students"]:
        result["error"] = "El Excel no contiene alumnos para procesar."
    return result


def delete_xlsx_file(path, directory):
    path = Path(path)
    directory = Path(directory)
    result = {
        "path": str(path),
        "deleted": False,
        "status": "invalid",
        "error": None,
    }

    try:
        belongs = path.parent.resolve() == directory.resolve()
    except OSError as exc:
        result["error"] = str(exc)
        return result

    if (
        not belongs
        or path.suffix.lower() != ".xlsx"
        or path.is_symlink()
    ):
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


def clean_xlsx_files(directory):
    files = list_xlsx(directory)
    result = {
        "found": len(files),
        "deleted": 0,
        "failed": 0,
        "failures": [],
    }
    for path in files:
        deletion = delete_xlsx_file(path, directory)
        if deletion["deleted"]:
            result["deleted"] += 1
        else:
            result["failed"] += 1
            result["failures"].append(deletion)
    return result


def list_audit_logs(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return sorted(
        (
            path
            for path in directory.iterdir()
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() == ".csv"
            )
        ),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )


def read_audit_summary(path):
    summary = {
        "records": 0,
        "created": 0,
        "duplicates": 0,
        "errors": 0,
    }
    try:
        with Path(path).open(
            "r",
            newline="",
            encoding="utf-8-sig",
        ) as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                if status == "CREADO":
                    summary["created"] += 1
                elif status == "DUPLICADO":
                    summary["duplicates"] += 1
                elif status == "ERROR":
                    summary["errors"] += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        summary["error"] = str(exc)
    return summary


def is_automation_available():
    try:
        playwright_root = Path(playwright.__file__).resolve().parent
        browser_root = (
            playwright_root / "driver" / "package" / ".local-browsers"
        )
        return any(
            path.is_file()
            for path in browser_root.glob("chromium-*/**/chrome.exe")
        )
    except OSError:
        return False


def open_path(path):
    os.startfile(path)


def format_modified(path):
    return datetime.fromtimestamp(path.stat().st_mtime).strftime(
        "%d/%m/%Y %H:%M"
    )
