import csv
import os
import shutil
from datetime import datetime
from pathlib import Path

import playwright

from modules.smile_subjects.config import load_config
from modules.smile_subjects.robot import leer_alumnos


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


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
        key=lambda path: (path.stat().st_mtime_ns, path.name.lower()),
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
        except OSError as exc:
            result["errors"] += 1
            print(f"No se pudo copiar Excel de asignaturas: {source_path}: {exc}")
    return result


def inspect_excel(path):
    try:
        students, sheet = leer_alumnos(Path(path))
    except Exception as exc:
        return {
            "valid": False,
            "students": 0,
            "sheet": "--",
            "status": "Formato incompatible",
            "issues": 0,
            "error": str(exc),
        }
    issues = sum(1 for item in students if item.get("error_previo"))
    return {
        "valid": bool(students),
        "students": len(students),
        "sheet": sheet,
        "status": "Listo" if students else "Sin alumnos",
        "issues": issues,
        "error": (
            f"{issues} registros no tienen RUT o NOMBRE."
            if issues
            else (
                "El Excel no contiene alumnos para procesar."
                if not students
                else None
            )
        ),
    }


def calculate_operations(students, subjects):
    return int(students) * len(subjects)


def delete_direct_file(path, directory, allowed_suffixes):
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
        or path.suffix.lower() not in allowed_suffixes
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


def delete_xlsx_file(path, directory):
    return delete_direct_file(path, directory, {".xlsx"})


def clean_xlsx_files(directory):
    return _clean_files(list_xlsx(directory), directory, {".xlsx"})


def list_captures(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return sorted(
        (
            path
            for path in directory.iterdir()
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() in IMAGE_SUFFIXES
            )
        ),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )


def delete_capture(path, directory):
    return delete_direct_file(path, directory, IMAGE_SUFFIXES)


def clean_captures(directory):
    return _clean_files(
        list_captures(directory), directory, IMAGE_SUFFIXES
    )


def _clean_files(files, directory, allowed_suffixes):
    result = {
        "found": len(files),
        "deleted": 0,
        "failed": 0,
        "failures": [],
    }
    for path in files:
        deletion = delete_direct_file(path, directory, allowed_suffixes)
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
        "assigned": 0,
        "already_assigned": 0,
        "not_found": 0,
        "smile_messages": 0,
        "errors": 0,
        "pending": 0,
    }
    try:
        with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, delimiter=";"):
                summary["records"] += 1
                status = str(row.get("estado", "")).strip().upper()
                key = {
                    "ASIGNADO": "assigned",
                    "YA_ASIGNADO": "already_assigned",
                    "NO_ENCONTRADO": "not_found",
                    "MENSAJE_SMILE": "smile_messages",
                    "ERROR": "errors",
                }.get(status)
                if key:
                    summary[key] += 1
                if status not in {"", "ASIGNADO", "YA_ASIGNADO"}:
                    summary["pending"] += 1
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
