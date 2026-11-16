import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path


PROGRAM_DATA_ROOT = (
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    / "OpsDesk"
)

MODULE_CONFIG_DIR = PROGRAM_DATA_ROOT / "config" / "modules"
CONFIG_PATH = MODULE_CONFIG_DIR / "smile_documents.json"

DEFAULT_AUTOMATION_DIR = (
    PROGRAM_DATA_ROOT
    / "automations"
    / "smile_documents"
)

DEFAULT_SMILE_URL = (
    "https://smileclinica.udd.cl/"
    "index.php/autentificacion/login/"
)

DEFAULT_TARGET_FOLDER = "ADITAMENTOS"


@dataclass(frozen=True)
class SmileConfig:
    smile_url: str
    target_folder: str
    pending_dir: Path
    processed_dir: Path
    error_dir: Path
    log_dir: Path


def get_default_config() -> SmileConfig:
    return SmileConfig(
        smile_url=DEFAULT_SMILE_URL,
        target_folder=DEFAULT_TARGET_FOLDER,
        pending_dir=DEFAULT_AUTOMATION_DIR / "Pendientes",
        processed_dir=DEFAULT_AUTOMATION_DIR / "Procesados",
        error_dir=DEFAULT_AUTOMATION_DIR / "Error",
        log_dir=DEFAULT_AUTOMATION_DIR / "Logs",
    )


def _config_to_json(config: SmileConfig) -> dict:
    data = asdict(config)

    for key in (
        "pending_dir",
        "processed_dir",
        "error_dir",
        "log_dir",
    ):
        data[key] = str(data[key])

    return data


def save_config(config: SmileConfig) -> None:
    MODULE_CONFIG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = _config_to_json(config)

    temp_path = CONFIG_PATH.with_suffix(".json.tmp")

    with open(
        temp_path,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4,
        )

    temp_path.replace(CONFIG_PATH)


def load_config() -> SmileConfig:
    default = get_default_config()

    if not CONFIG_PATH.exists():
        save_config(default)
        return default

    try:
        with open(
            CONFIG_PATH,
            "r",
            encoding="utf-8",
        ) as file:
            data = json.load(file)

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return default

    smile_url = (
        str(data.get("smile_url", "")).strip()
        or default.smile_url
    )

    target_folder = (
        str(data.get("target_folder", "")).strip()
        or default.target_folder
    )

    return SmileConfig(
        smile_url=smile_url,
        target_folder=target_folder,
        pending_dir=Path(
            data.get(
                "pending_dir",
                str(default.pending_dir),
            )
        ),
        processed_dir=Path(
            data.get(
                "processed_dir",
                str(default.processed_dir),
            )
        ),
        error_dir=Path(
            data.get(
                "error_dir",
                str(default.error_dir),
            )
        ),
        log_dir=Path(
            data.get(
                "log_dir",
                str(default.log_dir),
            )
        ),
    )


def reset_config() -> SmileConfig:
    config = get_default_config()
    save_config(config)
    return config
