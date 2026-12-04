import os
from dataclasses import dataclass
from pathlib import Path

from infrastructure.smile_site import resolve_smile_url


ADMIN_URL = resolve_smile_url(
    "https://smileclinica.udd.cl/ADMINISTRADOR/index.php/alumnos"
)
LOGIN_URL = resolve_smile_url(
    "https://smileclinica.udd.cl/ADMINISTRADOR/"
    "index.php/autentificacion/login/"
)


@dataclass(frozen=True)
class SmileSchedulesConfig:
    admin_url: str
    login_url: str
    input_dir: Path
    processed_dir: Path
    error_dir: Path
    log_dir: Path


def get_default_config(program_data_root=None):
    program_data_root = Path(
        program_data_root
        or os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    )
    automation_dir = (
        program_data_root
        / "OpsDesk"
        / "automations"
        / "smile_schedules"
    )
    return SmileSchedulesConfig(
        admin_url=ADMIN_URL,
        login_url=LOGIN_URL,
        input_dir=automation_dir / "Entrada",
        processed_dir=automation_dir / "Procesados",
        error_dir=automation_dir / "Error",
        log_dir=automation_dir / "Logs",
    )


def load_config():
    return get_default_config()
