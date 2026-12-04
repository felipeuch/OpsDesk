import locale
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from modules.room_schedules.config import load_config


OUTPUT_MARKER = "Archivo generado:"
ALL_MODULES_MARKER = "Archivo generado (todos los modulos):"
PROCESSED_MARKER = "Original movido a Procesados:"
ERROR_MARKER = "ERROR:"


def prepare_directories(config=None):
    config = config or load_config()

    for directory in (
        config.input_dir,
        config.output_dir,
        config.processed_dir,
        config.log_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def list_xlsx(directory):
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
        belongs_to_directory = (
            path.parent.resolve() == directory.resolve()
        )
    except OSError as exc:
        result["error"] = str(exc)
        return result

    if (
        not belongs_to_directory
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
    files = list_xlsx(Path(directory))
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


def get_input_files(config=None):
    config = config or load_config()
    prepare_directories(config)
    return list_xlsx(config.input_dir)


def select_latest_input(files):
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
    }

    for source in files:
        source_path = Path(source) if source else None

        try:
            valid = bool(
                source_path
                and source_path.is_file()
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
            print(
                "No se pudo copiar un Excel a Entrada: "
                f"{source_path}: {exc}"
            )

    return result


def find_powershell():
    executable = shutil.which("powershell.exe")
    if executable:
        return Path(executable)

    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    candidate = (
        Path(system_root)
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    return candidate if candidate.is_file() else None


def is_excel_available():
    if os.name != "nt":
        return False

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CLASSES_ROOT,
            r"Excel.Application\CLSID",
        ):
            return True
    except OSError:
        return False


def parse_powershell_output(output):
    parsed = {
        "output_path": None,
        "output_all_path": None,
        "processed_path": None,
        "error": None,
    }

    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        for marker, key in (
            (OUTPUT_MARKER, "output_path"),
            (ALL_MODULES_MARKER, "output_all_path"),
            (PROCESSED_MARKER, "processed_path"),
            (ERROR_MARKER, "error"),
        ):
            if marker in line:
                value = line.split(marker, 1)[1].strip()
                if value:
                    parsed[key] = value

    return parsed


def extract_week_from_filename(filename):
    match = re.match(
        r"^HORARIOS SEMANA "
        r"(\d{2}-\d{2}-\d{4} AL \d{2}-\d{2}-\d{4})"
        r"(?:_REPROCESO_\d{6})?"
        r"(?: \(TODOS LOS MODULOS\))?\.xlsx$",
        Path(filename).name,
        re.IGNORECASE,
    )
    return match.group(1) if match else None


def _find_execution_log(log_dir, previous_logs):
    candidates = [
        path
        for path in log_dir.glob("proceso_*.log")
        if (
            path not in previous_logs
            or path.stat().st_mtime_ns != previous_logs[path]
        )
    ]
    if not candidates:
        return None

    return max(
        candidates,
        key=lambda path: path.stat().st_mtime_ns,
    )


def run_automation(config=None):
    config = config or load_config()
    started = time.monotonic()

    def result(success, **values):
        return {
            "success": success,
            "output_path": values.get("output_path"),
            "output_all_path": values.get("output_all_path"),
            "processed_path": values.get("processed_path"),
            "week": values.get("week"),
            "log_path": values.get("log_path"),
            "error": values.get("error"),
            "stdout": values.get("stdout", ""),
            "stderr": values.get("stderr", ""),
            "returncode": values.get("returncode"),
            "duration": time.monotonic() - started,
        }

    prepare_directories(config)

    if not is_excel_available():
        return result(
            False,
            error=(
                "Microsoft Excel debe estar instalado para utilizar "
                "esta automatización."
            ),
        )

    powershell = find_powershell()
    if not powershell:
        return result(False, error="No se encontró Windows PowerShell.")

    if not config.script_path.is_file():
        return result(
            False,
            error="No se encontró el script de Horarios de Salas.",
        )

    if not config.template_path.is_file():
        return result(
            False,
            error="No se encontró la plantilla de Horarios de Salas.",
        )

    if not get_input_files(config):
        return result(
            False,
            error="No hay archivos Excel pendientes en Entrada.",
        )

    previous_logs = {
        path: path.stat().st_mtime_ns
        for path in config.log_dir.glob("proceso_*.log")
    }
    command = [
        str(powershell),
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(config.script_path),
        "-EntradaDir",
        str(config.input_dir),
        "-SalidaDir",
        str(config.output_dir),
        "-ProcesadosDir",
        str(config.processed_dir),
        "-LogsDir",
        str(config.log_dir),
        "-PlantillaPath",
        str(config.template_path),
    ]

    try:
        completed = subprocess.run(
            command,
            shell=False,
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=(
                subprocess.CREATE_NO_WINDOW
                if os.name == "nt"
                else 0
            ),
            check=False,
        )
    except OSError as exc:
        return result(
            False,
            error=f"No fue posible iniciar Windows PowerShell: {exc}",
        )

    combined_output = "\n".join(
        value
        for value in (completed.stdout, completed.stderr)
        if value
    )
    parsed = parse_powershell_output(combined_output)
    log_path = _find_execution_log(config.log_dir, previous_logs)
    success = completed.returncode == 0
    error = parsed["error"]

    if not success and not error:
        error = (
            completed.stderr.strip()
            or "La automatización de Horarios de Salas no pudo completarse."
        )

    return result(
        success,
        output_path=parsed["output_path"],
        output_all_path=parsed["output_all_path"],
        processed_path=parsed["processed_path"],
        week=(
            extract_week_from_filename(parsed["output_path"])
            if parsed["output_path"]
            else None
        ),
        log_path=str(log_path) if log_path else None,
        error=error,
        stdout=completed.stdout,
        stderr=completed.stderr,
        returncode=completed.returncode,
    )
