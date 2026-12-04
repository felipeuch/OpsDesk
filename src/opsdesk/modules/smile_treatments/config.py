import os
from dataclasses import dataclass
from pathlib import Path

from infrastructure.smile_site import resolve_smile_url


# Igual que los demás módulos SMILE: producción (smileclinica.udd.cl) por
# defecto; OPSDESK_SMILE_BASE_URL la cambia (p. ej. .net por VPN).
LIST_URL = resolve_smile_url(
    "https://smileclinica.udd.cl/ADMINISTRADOR/index.php/trabajos/tratamientos"
)
ADD_URL = resolve_smile_url(
    "https://smileclinica.udd.cl/ADMINISTRADOR/index.php/trabajos/agregar/S"
)
LOGIN_URL = resolve_smile_url(
    "https://smileclinica.udd.cl/ADMINISTRADOR/index.php/autentificacion/login/"
)


@dataclass(frozen=True)
class SmileTreatmentsConfig:
    list_url: str
    add_url: str
    login_url: str
    input_dir: Path
    processed_dir: Path
    error_dir: Path
    log_dir: Path


def get_default_config(program_data_root=None):
    program_data_root = Path(
        program_data_root or os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    )
    automation_dir = (
        program_data_root / "OpsDesk" / "automations" / "smile_treatments_create"
    )
    return SmileTreatmentsConfig(
        list_url=LIST_URL,
        add_url=ADD_URL,
        login_url=LOGIN_URL,
        input_dir=automation_dir / "Entrada",
        processed_dir=automation_dir / "Procesados",
        error_dir=automation_dir / "Error",
        log_dir=automation_dir / "Logs",
    )


def load_config():
    return get_default_config()


def get_update_config(program_data_root=None):
    """Carpetas de «Modificar Tratamientos SMILE» (mismas URLs de PRUEBAS)."""
    base = get_default_config(program_data_root)
    automation_dir = base.input_dir.parent.parent / "smile_treatments_update"
    return SmileTreatmentsConfig(
        list_url=base.list_url,
        add_url=base.add_url,
        login_url=base.login_url,
        input_dir=automation_dir / "Entrada",
        processed_dir=automation_dir / "Procesados",
        error_dir=automation_dir / "Error",
        log_dir=automation_dir / "Logs",
    )


def load_update_config():
    return get_update_config()


def get_deactivate_config(program_data_root=None):
    """Carpetas de «Inactivar Tratamientos SMILE» (mismas URLs de PRUEBAS)."""
    base = get_default_config(program_data_root)
    automation_dir = base.input_dir.parent.parent / "smile_treatments_deactivate"
    return SmileTreatmentsConfig(
        list_url=base.list_url,
        add_url=base.add_url,
        login_url=base.login_url,
        input_dir=automation_dir / "Entrada",
        processed_dir=automation_dir / "Procesados",
        error_dir=automation_dir / "Error",
        log_dir=automation_dir / "Logs",
    )


def load_deactivate_config():
    return get_deactivate_config()
