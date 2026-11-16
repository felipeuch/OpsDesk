from __future__ import annotations

from datetime import datetime
from pathlib import Path
import csv
import re
import shutil
import time
import unicodedata

from openpyxl import load_workbook
from playwright.sync_api import (
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from modules.smile_students.config import load_config

NIVELES = ("Pregrado", "Postgrado", "Otros")


# ============================================================
# NOMBRES PARA INFERIR GÉNERO
# ============================================================

NOMBRES_FEMENINOS = {
    "AGUSTINA", "ALEJANDRA", "ANA", "ANDREA", "ANTONIA", "BEATRIZ",
    "CAMILA", "CARLA", "CAROLINA", "CATALINA", "CLAUDIA", "CONSTANZA",
    "DANIELA", "EMILIA", "FIORELLA", "FLORENCIA", "FRANCISCA",
    "GABRIELA", "IGNACIA", "ISABEL", "ISABELA", "JAVIERA", "JOSEFA",
    "MACARENA", "MARIA", "MARTINA", "NATALIA", "NICOLE", "PAULA",
    "PAZ", "PILAR", "RENATA", "ROCIO", "SOFIA", "TERESA", "VALENTINA",
    "VALERIA", "VERONICA",
}

NOMBRES_MASCULINOS = {
    "ALEJANDRO", "ALVARO", "ANDRES", "BENJAMIN", "BRUNO", "CAMILO",
    "CARLOS", "CLAUDIO", "CRISTIAN", "CRISTOBAL", "DIEGO", "EDUARDO",
    "ESTEBAN", "FELIPE", "FERNANDO", "FRANCISCO", "GONZALO", "HUGO",
    "IGNACIO", "JOAQUIN", "JORGE", "JOSE", "JUAN", "LEONEL", "LUIS",
    "MARCELO", "MARTIN", "MATIAS", "MAURICIO", "MAXIMILIANO", "MIGUEL",
    "NICOLAS", "PABLO", "PEDRO", "RENATO", "ROBERTO", "RODRIGO",
    "SAMUEL", "SEBASTIAN", "SERGIO", "TOMAS", "VICENTE",
}


# ============================================================
# UTILIDADES GENERALES
# ============================================================


def normalizar_texto(valor: object) -> str:
    if valor is None:
        return ""

    texto = str(valor).strip()
    if texto in {".", "-", "--", "N/A", "NA", "NONE", "NULL"}:
        return ""

    return re.sub(r"\s+", " ", texto).strip()


def texto_sin_tildes(valor: str) -> str:
    normalizado = unicodedata.normalize("NFD", valor)
    return "".join(
        caracter
        for caracter in normalizado
        if unicodedata.category(caracter) != "Mn"
    )


def clave_normalizada(rut: object) -> str:
    texto = normalizar_texto(rut).upper()

    # Evita valores numéricos de Excel representados con .0.
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]

    return re.sub(r"[^0-9K]", "", texto)


def inferir_genero(nombre_completo: str) -> str:
    """
    Retorna F o M. La inferencia es aproximada y nunca detiene el proceso.
    """
    nombre_limpio = texto_sin_tildes(nombre_completo).upper().strip()
    primer_nombre = nombre_limpio.split()[0] if nombre_limpio else ""

    if primer_nombre in NOMBRES_FEMENINOS:
        return "F"
    if primer_nombre in NOMBRES_MASCULINOS:
        return "M"

    # Regla de respaldo solicitada: estimación automática por el nombre.
    if primer_nombre.endswith(("A", "IA", "NA", "ELA", "INA")):
        return "F"

    return "M"


def obtener_excel_entrada(config=None) -> Path | None:
    config = config or load_config()
    archivos = sorted(
        [
            ruta
            for ruta in config.input_dir.iterdir()
            if (
                ruta.is_file()
                and not ruta.is_symlink()
                and ruta.suffix.lower() == ".xlsx"
                and not ruta.name.startswith("~$")
            )
        ],
        key=lambda ruta: (
            ruta.stat().st_mtime_ns,
            ruta.name.lower(),
        ),
        reverse=True,
    )
    return archivos[0] if archivos else None


def buscar_encabezados(hoja) -> tuple[int, dict[str, int]]:
    requeridos = {"RUT", "NOMBRE", "PATERNO", "MATERNO"}

    for fila in range(1, min(hoja.max_row, 30) + 1):
        encontrados: dict[str, int] = {}

        for columna in range(1, min(hoja.max_column, 40) + 1):
            valor = normalizar_texto(hoja.cell(fila, columna).value)
            valor_normalizado = texto_sin_tildes(valor).upper()

            if valor_normalizado in requeridos:
                encontrados[valor_normalizado] = columna

        if requeridos.issubset(encontrados):
            return fila, encontrados

    raise ValueError(
        "No se encontraron las columnas RUT, NOMBRE, PATERNO y MATERNO."
    )


def leer_alumnos(excel_path: Path) -> list[dict[str, object]]:
    libro = load_workbook(excel_path, read_only=True, data_only=True)

    try:
        hoja = libro.active
        fila_encabezado, columnas = buscar_encabezados(hoja)
        alumnos: list[dict[str, object]] = []

        for fila in range(fila_encabezado + 1, hoja.max_row + 1):
            rut = clave_normalizada(hoja.cell(fila, columnas["RUT"]).value)
            nombre = normalizar_texto(hoja.cell(fila, columnas["NOMBRE"]).value)
            paterno = normalizar_texto(hoja.cell(fila, columnas["PATERNO"]).value)
            materno = normalizar_texto(hoja.cell(fila, columnas["MATERNO"]).value)

            if not rut and not nombre and not paterno and not materno:
                continue

            if not rut or not nombre:
                alumnos.append(
                    {
                        "fila": fila,
                        "rut": rut,
                        "nombre": nombre,
                        "paterno": paterno,
                        "materno": materno,
                        "error_previo": "Falta RUT o NOMBRE en el Excel",
                    }
                )
                continue

            alumnos.append(
                {
                    "fila": fila,
                    "rut": rut,
                    "nombre": nombre,
                    "paterno": paterno,
                    "materno": materno,
                    "genero": inferir_genero(nombre),
                    "error_previo": "",
                }
            )

        return alumnos
    finally:
        libro.close()


def mover_sin_sobrescribir(origen: Path, destino_dir: Path) -> Path:
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / origen.name

    if destino.exists():
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = destino_dir / f"{origen.stem}_{marca}{origen.suffix}"

    shutil.move(str(origen), str(destino))
    return destino


# ============================================================
# LOG
# ============================================================


def crear_log(config=None) -> Path:
    config = config or load_config()
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"creacion_alumnos_{marca}.csv"


def escribir_log(
    log_path: Path,
    archivo: str,
    fila: int,
    rut: str,
    nombre: str,
    paterno: str,
    materno: str,
    genero: str,
    nivel: str,
    estado: str,
    observacion: str,
) -> None:
    existe = log_path.exists()

    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")

        if not existe:
            writer.writerow(
                [
                    "fecha",
                    "archivo",
                    "fila_excel",
                    "rut_clave",
                    "nombre",
                    "apellido_paterno",
                    "apellido_materno",
                    "genero_inferido",
                    "nivel",
                    "estado",
                    "observacion",
                ]
            )

        writer.writerow(
            [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                archivo,
                fila,
                rut,
                nombre,
                paterno,
                materno,
                "Femenino" if genero == "F" else "Masculino",
                nivel,
                estado,
                observacion,
            ]
        )


# ============================================================
# NAVEGACIÓN Y LOGIN
# ============================================================


def boton_agregar(page: Page):
    return page.get_by_role("button", name=re.compile(r"\+\s*Agregar", re.I))


def esta_en_listado(page: Page) -> bool:
    try:
        return boton_agregar(page).is_visible(timeout=1000)
    except Exception:
        return False


def aceptar_mensaje_login_si_aparece(page: Page) -> None:
    try:
        page.get_by_role(
            "button", name=re.compile("Aceptar", re.IGNORECASE)
        ).click(timeout=2500)
    except Exception:
        pass


def login_si_es_necesario(
    page: Page,
    username: str,
    password: str,
    admin_url: str,
    login_url: str,
) -> None:
    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE Administrador.")

    page.goto(admin_url, wait_until="domcontentloaded")

    if esta_en_listado(page):
        print("Sesión de Administrador activa.")
        return

    login_input = page.locator('input[name="login"]')

    if not login_input.is_visible(timeout=3000):
        page.goto(login_url, wait_until="domcontentloaded")

    print("Iniciando sesión en SMILE Administrador...")
    page.locator('input[name="login"]').fill(username)
    page.locator("#password").fill(password)

    try:
        page.get_by_role("button", name=re.compile("Entrar", re.I)).last.click(
            timeout=5000
        )
    except Exception:
        page.locator("#password").press("Enter")

    aceptar_mensaje_login_si_aparece(page)

    page.goto(admin_url, wait_until="domcontentloaded")

    if not esta_en_listado(page):
        # Respaldo usando el menú grabado con Codegen.
        page.get_by_text("Seguridad", exact=True).click(timeout=8000)
        page.get_by_role("link", name="Alumnos", exact=True).click(timeout=8000)

    boton_agregar(page).wait_for(state="visible", timeout=15000)
    print("Login correcto.")


def volver_al_listado(page: Page, admin_url: str) -> None:
    if esta_en_listado(page):
        return

    try:
        regresar = page.get_by_role(
            "button", name=re.compile("regresar", re.IGNORECASE)
        )
        if regresar.is_visible(timeout=1500):
            regresar.click(timeout=5000)
    except Exception:
        pass

    if esta_en_listado(page):
        return

    page.goto(admin_url, wait_until="domcontentloaded")
    boton_agregar(page).wait_for(state="visible", timeout=15000)


def abrir_formulario(page: Page, admin_url: str) -> None:
    volver_al_listado(page, admin_url)
    boton_agregar(page).click(timeout=8000)
    page.get_by_role("textbox", name="NOMBRE", exact=True).wait_for(
        state="visible", timeout=12000
    )


# ============================================================
# FORMULARIO Y RESULTADO
# ============================================================


def seleccionar_genero(page: Page, genero: str) -> None:
    # SMILE abre el formulario con Masculino marcado por defecto.
    # Solo cambiamos cuando la inferencia es Femenino.
    if genero == "F":
        page.get_by_text("Femenino", exact=True).click(timeout=5000)


def seleccionar_nivel(page: Page, nivel: str) -> None:
    # SMILE abre el formulario con Pregrado marcado por defecto.
    if nivel == "Postgrado":
        page.get_by_text("Postgrado", exact=True).click(timeout=5000)
    elif nivel == "Otros":
        page.get_by_text("Otros", exact=True).click(timeout=5000)


def obtener_texto_mensaje(page: Page) -> str:
    selectores = [
        ".modal:visible",
        ".bootbox:visible",
        ".ui-dialog:visible",
    ]

    for selector in selectores:
        try:
            modal = page.locator(selector).last
            if modal.is_visible(timeout=500):
                texto = modal.inner_text(timeout=2000).strip()
                if texto:
                    return texto
        except Exception:
            continue

    try:
        return page.locator("body").inner_text(timeout=2000)
    except Exception:
        return ""


def guardar_y_clasificar_resultado(
    page: Page,
    admin_url: str,
) -> tuple[str, str]:
    page.get_by_role("button", name=re.compile("Guardar", re.I)).click(
        timeout=8000
    )

    aceptar = page.get_by_role(
        "button", name=re.compile("Aceptar", re.IGNORECASE)
    ).last
    aceptar.wait_for(state="visible", timeout=12000)

    mensaje = obtener_texto_mensaje(page)
    mensaje_normalizado = texto_sin_tildes(mensaje).upper()
    es_duplicado = (
        "YA ESTA REGISTRADA" in mensaje_normalizado
        or "YA ESTA REGISTRADO" in mensaje_normalizado
    )

    aceptar.click(timeout=5000)
    page.wait_for_timeout(700)

    if es_duplicado:
        volver_al_listado(page, admin_url)
        return "DUPLICADO", mensaje.replace("\n", " ").strip()

    volver_al_listado(page, admin_url)
    return "CREADO", mensaje.replace("\n", " ").strip()


def crear_alumno(
    page: Page,
    alumno: dict[str, object],
    nivel: str,
    admin_url: str,
) -> tuple[str, str]:
    abrir_formulario(page, admin_url)

    nombre = str(alumno["nombre"])
    paterno = str(alumno["paterno"])
    materno = str(alumno["materno"])
    rut = str(alumno["rut"])
    genero = str(alumno["genero"])

    page.get_by_role("textbox", name="NOMBRE", exact=True).fill(nombre)
    page.get_by_role("textbox", name="APELLIDO PATERNO", exact=True).fill(paterno)
    page.get_by_role("textbox", name="APELLIDO MATERNO", exact=True).fill(materno)

    seleccionar_genero(page, genero)
    seleccionar_nivel(page, nivel)

    page.locator('input[name="CLAVEUSUARIO"]').fill(rut)

    return guardar_y_clasificar_resultado(page, admin_url)


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_alumnos(
    username: str,
    password: str,
    nivel: str,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_config()

    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE Administrador.")
    if nivel not in NIVELES:
        raise ValueError("El nivel seleccionado no es válido.")

    for directorio in (
        config.input_dir,
        config.processed_dir,
        config.error_dir,
        config.log_dir,
    ):
        directorio.mkdir(parents=True, exist_ok=True)

    excel_path = obtener_excel_entrada(config)

    if excel_path is None:
        raise ValueError("No hay archivos Excel pendientes en Entrada.")

    alumnos = leer_alumnos(excel_path)
    log_path = crear_log(config)

    if not alumnos:
        raise ValueError("El Excel no contiene alumnos para procesar.")

    print(f"\nArchivo: {excel_path.name}")
    print(f"Alumnos encontrados: {len(alumnos)}")
    print(f"Nivel seleccionado: {nivel}")

    creados = 0
    duplicados = 0
    errores = 0
    archivo_procesado = None

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback(
                {
                    "actual": actual,
                    "total": len(alumnos),
                    "creados": creados,
                    "duplicados": duplicados,
                    "errores": errores,
                    "mensaje": mensaje,
                }
            )

    reportar(0, "Iniciando sesión en SMILE Administrador...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        try:
            login_si_es_necesario(
                page,
                username,
                password,
                config.admin_url,
                config.login_url,
            )

            for indice, alumno in enumerate(alumnos, start=1):
                fila = int(alumno["fila"])
                rut = str(alumno.get("rut", ""))
                nombre = str(alumno.get("nombre", ""))
                paterno = str(alumno.get("paterno", ""))
                materno = str(alumno.get("materno", ""))
                genero = str(alumno.get("genero", "M"))

                print("\n========================================")
                print(f"Procesando {indice} de {len(alumnos)}")
                reportar(
                    indice - 1,
                    f"Procesando alumno {indice} de {len(alumnos)}",
                )

                error_previo = str(alumno.get("error_previo", ""))
                if error_previo:
                    errores += 1
                    print(f"ERROR: {error_previo}")
                    escribir_log(
                        log_path,
                        excel_path.name,
                        fila,
                        rut,
                        nombre,
                        paterno,
                        materno,
                        genero,
                        nivel,
                        "ERROR",
                        error_previo,
                    )
                    reportar(
                        indice,
                        f"Procesado {indice} de {len(alumnos)}",
                    )
                    continue

                try:
                    estado, observacion = crear_alumno(
                        page,
                        alumno,
                        nivel,
                        config.admin_url,
                    )

                    if estado == "CREADO":
                        creados += 1
                        print("Alumno creado correctamente.")
                    else:
                        duplicados += 1
                        print("Alumno duplicado. Se continúa con el siguiente.")

                    escribir_log(
                        log_path,
                        excel_path.name,
                        fila,
                        rut,
                        nombre,
                        paterno,
                        materno,
                        genero,
                        nivel,
                        estado,
                        observacion,
                    )

                except (PlaywrightTimeoutError, Exception) as error:
                    errores += 1
                    mensaje_error = str(error)
                    print(f"ERROR procesando alumno: {mensaje_error}")

                    captura = (
                        config.error_dir
                        / f"error_{rut or fila}_{int(time.time())}.png"
                    )
                    try:
                        page.screenshot(path=str(captura), full_page=True)
                    except Exception:
                        pass

                    escribir_log(
                        log_path,
                        excel_path.name,
                        fila,
                        rut,
                        nombre,
                        paterno,
                        materno,
                        genero,
                        nivel,
                        "ERROR",
                        mensaje_error,
                    )

                    try:
                        volver_al_listado(page, config.admin_url)
                    except Exception:
                        try:
                            login_si_es_necesario(
                                page,
                                username,
                                password,
                                config.admin_url,
                                config.login_url,
                            )
                        except Exception:
                            pass

                reportar(
                    indice,
                    f"Procesado {indice} de {len(alumnos)}",
                )

        finally:
            browser.close()

    print("\n========================================")
    print("Proceso terminado.")
    print(f"Creados: {creados}")
    print(f"Duplicados: {duplicados}")
    print(f"Errores: {errores}")
    print(f"Log: {log_path}")

    if errores == 0:
        archivo_procesado = mover_sin_sobrescribir(
            excel_path,
            config.processed_dir,
        )
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print(
            "El Excel se mantiene en Entrada porque hubo errores. "
            "Al repetirlo, los ya creados serán detectados como duplicados."
        )

    return {
        "total": len(alumnos),
        "creados": creados,
        "duplicados": duplicados,
        "errores": errores,
        "archivo": str(excel_path),
        "archivo_procesado": (
            str(archivo_procesado) if archivo_procesado else None
        ),
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }
