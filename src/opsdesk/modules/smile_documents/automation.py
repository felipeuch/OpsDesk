import csv
import re
from datetime import datetime
from pathlib import Path

from modules.smile_documents.config import (
    load_config,
)


AUDIT_FIELDS = (
    "fecha",
    "archivo",
    "codigo_smile",
    "carpeta_destino",
    "estado",
    "observacion",
)


def preparar_directorios():
    config = load_config()

    for directory in (
        config.pending_dir,
        config.processed_dir,
        config.error_dir,
        config.log_dir,
    ):
        directory.mkdir(
            parents=True,
            exist_ok=True,
        )


def extraer_codigo(
    nombre_archivo: str,
) -> str | None:
    """
    Ejemplos:

    91865.pdf        -> 91865
    91865-33.pdf     -> 91865
    91865_33.pdf     -> 91865
    91865 prueba.pdf -> 91865
    """
    nombre = Path(
        nombre_archivo
    ).stem.strip()

    match = re.match(
        r"^(\d+)",
        nombre,
    )

    return (
        match.group(1)
        if match
        else None
    )


def obtener_pdfs_pendientes():
    preparar_directorios()

    config = load_config()

    return sorted(
        config.pending_dir.glob("*.pdf")
    )


def listar_pdfs_directos(directory):
    directory.mkdir(parents=True, exist_ok=True)

    return sorted(
        (
            path
            for path in directory.iterdir()
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() == ".pdf"
            )
        ),
        key=lambda path: path.name.lower(),
    )


def limpiar_pdfs_procesados():
    config = load_config()
    processed_dir = config.processed_dir
    archivos = listar_pdfs_directos(processed_dir)
    eliminados = 0
    errores = []

    for archivo in archivos:
        try:
            if archivo.parent.resolve() != processed_dir.resolve():
                continue

            archivo.unlink()
            eliminados += 1
        except OSError as exc:
            errores.append((archivo.name, str(exc)))

    return {
        "encontrados": len(archivos),
        "eliminados": eliminados,
        "fallidos": len(errores),
        "errores": errores,
    }


def eliminar_pdf_error(nombre_archivo):
    config = load_config()
    error_dir = config.error_dir
    error_dir.mkdir(parents=True, exist_ok=True)

    nombre = str(nombre_archivo)
    if (
        Path(nombre).name != nombre
        or Path(nombre).suffix.lower() != ".pdf"
    ):
        return {"estado": "invalido", "error": None}

    archivo = error_dir / nombre

    try:
        if archivo.parent.resolve() != error_dir.resolve():
            return {"estado": "invalido", "error": None}

        if not archivo.exists():
            return {"estado": "inexistente", "error": None}

        if not archivo.is_file() or archivo.is_symlink():
            return {"estado": "invalido", "error": None}

        archivo.unlink()
        return {"estado": "eliminado", "error": None}

    except OSError as exc:
        return {"estado": "error", "error": str(exc)}


def obtener_resumen_pendientes():
    archivos = obtener_pdfs_pendientes()

    validos = []
    invalidos = []

    for archivo in archivos:
        codigo = extraer_codigo(
            archivo.name
        )

        if codigo:
            validos.append(
                {
                    "archivo": archivo.name,
                    "codigo": codigo,
                }
            )

        else:
            invalidos.append(
                {
                    "archivo": archivo.name,
                    "motivo": (
                        "No se pudo obtener "
                        "el código SMILE."
                    ),
                }
            )

    return {
        "total": len(archivos),
        "validos": validos,
        "invalidos": invalidos,
    }


def obtener_ultimos_registros_archivos(
    nombres_archivo,
):
    nombres = set(nombres_archivo)

    if not nombres:
        return {}

    config = load_config()
    log_file = (
        config.log_dir
        / "log_cargas_smile.csv"
    )

    seleccionados = {}

    try:
        with open(
            log_file,
            "r",
            newline="",
            encoding="utf-8-sig",
        ) as file:
            reader = csv.DictReader(
                file,
                delimiter=";",
            )

            for order, row in enumerate(reader):
                archivo = str(
                    row.get("archivo") or ""
                ).strip()

                if archivo not in nombres:
                    continue

                registro = {
                    field: str(
                        row.get(field) or ""
                    ).strip()
                    for field in AUDIT_FIELDS
                }

                fecha = None
                try:
                    fecha = datetime.strptime(
                        registro["fecha"],
                        "%Y-%m-%d %H:%M:%S",
                    )
                except ValueError:
                    pass

                sort_key = (
                    registro["estado"].upper() == "ERROR",
                    fecha is not None,
                    fecha or datetime.min,
                    order,
                )

                current = seleccionados.get(archivo)
                if (
                    current is None
                    or sort_key > current[0]
                ):
                    seleccionados[archivo] = (
                        sort_key,
                        registro,
                    )

    except FileNotFoundError:
        pass
    except (
        OSError,
        UnicodeError,
        csv.Error,
    ) as exc:
        print(
            "No se pudo leer la auditoría de "
            f"Documentos SMILE: {exc}"
        )

    return {
        archivo: data[1]
        for archivo, data in seleccionados.items()
    }


def obtener_ultimo_registro_archivo(
    nombre_archivo,
):
    return obtener_ultimos_registros_archivos(
        [nombre_archivo]
    ).get(nombre_archivo)
