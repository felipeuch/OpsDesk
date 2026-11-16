import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RoomSchedulesConfig:
    input_dir: Path
    output_dir: Path
    processed_dir: Path
    log_dir: Path
    script_path: Path
    template_path: Path


def get_resources_dir():
    if getattr(sys, "frozen", False):
        bundle_dir = getattr(sys, "_MEIPASS", None)
        if bundle_dir:
            return (
                Path(bundle_dir)
                / "modules"
                / "room_schedules"
                / "resources"
            )

    return Path(__file__).resolve().parent / "resources"


def get_default_config(
    program_data_root=None,
    resources_dir=None,
):
    program_data_root = Path(
        program_data_root
        or os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    )
    resources_dir = Path(
        resources_dir
        or get_resources_dir()
    )
    automation_dir = (
        program_data_root
        / "OpsDesk"
        / "automations"
        / "room_schedules"
    )

    return RoomSchedulesConfig(
        input_dir=automation_dir / "Entrada",
        output_dir=automation_dir / "Salida",
        processed_dir=automation_dir / "Procesados",
        log_dir=automation_dir / "Logs",
        script_path=resources_dir / "procesar_horarios.ps1",
        template_path=resources_dir / "Plantilla_Horarios.xlsx",
    )


def load_config():
    return get_default_config()
