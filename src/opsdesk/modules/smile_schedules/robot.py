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
    BrowserContext,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from modules.smile_schedules.config import ADMIN_URL, load_config


# ============================================================
# ASIGNATURAS DISPONIBLES
# ============================================================

ASIGNATURAS = [
    "CESP ENDODONCIA",
    "CESP FONOAUDIOLOGIA",
    "CESP KINESIOLOGÍA",
    "CESP ODONTOLOGIA GENERAL",
    "CESP ORTODONCIA",
    "CESP PERIODONCIA",
    "CESP REHABILITACION INTEGRAL",
    "CESP TTM DOF",
    "CLINICA CIRUGIA ORAL I",
    "CLINICA DE ADMISION Y MANTENCION DE PACIENTES",
    "CLINICA DESASIGNADOS",
    "CLINICA INTEGRAL ADULTOS I",
    "CLINICA INTEGRAL NIÑOS Y ADOLESCENTES I",
    "CLINICA MANTENCION IOI",
    "CLINICA MANTENCION PERIODONCIA",
    "CLINICA RECONTACTADOS",
    "CLINICA SIMULADA PERIODONCIA",
    "DAÑO EQUIPOS CUDD",
    "DIPLOMADO CIRUGIA PLASTICA PERIODONTAL",
    "DIPLOMADO DE ENDODONCIA",
    "DIPLOMADO DE ORTOPEDIA Y ORTODONCIA",
    "DIPLOMADO EMOPIT",
    "DIPLOMADO IMPLANTOLOGIA QUIRURGICA",
    "DIPLOMADO ODONTOLOGIA DEPORTIVA",
    "DIPLOMADO PROTESIS FIJA CADCAM",
    "ENDODONCIA PREGRADO",
    "ESPECIALIDAD DE TTM Y DOF",
    "FORMACION CLINICA ODONTOLOGICA",
    "INTRODUCCION A LA CLINICA - CARIOLOGIA Y OPERATORIA",
    "INTRODUCCION A LA CLINICA - ENDODONCIA",
    "INTRODUCCION A LA CLINICA - PERIODONCIA",
    "KINESIOLOGIA",
    "MANTENIMIENTO ESPECIALIDAD REHABILITACION ORAL",
    "OPERACIONES CLINICAS",
    "PASANTIA CLINICA EN URGENCIA BUCOMAXILOFACIAL",
    "PERIODONCIA PREGRADO",
    "POST TITULO DE CIRUGIA MAXILOFACIAL",
    "POST TITULO IMPLANTOLOGIA",
    "POST TITULO ORTODONCIA",
    "POST TITULO PERIODONCIA",
    "POST TITULO REHABILITACION ORAL",
    "PRE CIRUGIA 4to",
    "PRE CIRUGIA 5to",
    "PRE FONOAUDIOLOGÍA",
    "PRE INTEGRAL ADULTO 4to",
    "PRE INTEGRAL ADULTO 5to",
    "PRE ODONTOPEDIATRIA",
    "PRECLINICO - IMAGENOLOGÍA 3ER AÑO",
    "PRECLINICO DE REHABILITACION ORAL",
    "PRODUCTOS BIOLOGICOS PABELLON",
    "SERV. PABELLON",
    "SERV. RADIOLOGIA",
    "SERVICIO DE LABORATORIO",
    "SERVICIO LABORATORIO PRE INTEGRAL",
]

ALIAS_ASIGNATURAS = {
    "POST TITULO ORTODONCIA": [
        "POST. ORTODONCIA",
        "POST TITULO DE ORTODONCIA",
    ],
    "SERV. RADIOLOGIA": [
        "SERV RADIOLOGIA",
        "SERVICIO RADIOLOGIA",
        "SERVICIO DE RADIOLOGIA",
    ],
    "SERVICIO DE LABORATORIO": [
        "SERV. LABORATORIO",
        "SERVICIO LABORATORIO",
    ],
    "DAÑO EQUIPOS CUDD": [
        "DAÑO DE EQUIPOS CUDD",
        "DAÑO EQUIPOS",
    ],
}


# ============================================================
# HORARIO FIJO PARA TODOS LOS ALUMNOS
# ============================================================

HORARIO = {
    "lunes": ("08:30", "19:00"),
    "martes": ("08:30", "19:00"),
    "miercoles": ("08:30", "19:00"),
    "jueves": ("08:30", "19:00"),
    "viernes": ("08:30", "20:30"),
    "sabado": ("08:30", "14:00"),
    "domingo": ("", ""),
}


# ============================================================
# UTILIDADES GENERALES
# ============================================================


def normalizar_texto(valor: object) -> str:
    if valor is None:
        return ""

    texto = str(valor).strip()
    if texto.upper() in {".", "-", "--", "N/A", "NA", "NONE", "NULL"}:
        return ""

    return re.sub(r"\s+", " ", texto).strip()


def texto_sin_tildes(valor: str) -> str:
    normalizado = unicodedata.normalize("NFD", valor)
    return "".join(
        caracter
        for caracter in normalizado
        if unicodedata.category(caracter) != "Mn"
    )


def normalizar_comparacion(valor: object) -> str:
    texto = texto_sin_tildes(normalizar_texto(valor)).upper()
    texto = re.sub(r"[^A-Z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def clave_normalizada(rut: object) -> str:
    texto = normalizar_texto(rut).upper()
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return re.sub(r"[^0-9K]", "", texto)


def nombre_mostrado(alumno: dict[str, object]) -> str:
    partes = [
        str(alumno.get("paterno", "")),
        str(alumno.get("materno", "")),
        str(alumno.get("nombre", "")),
    ]
    return " ".join(parte for parte in partes if parte).strip()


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
        key=lambda ruta: (ruta.stat().st_mtime_ns, ruta.name.lower()),
        reverse=True,
    )
    return archivos[0] if archivos else None


def buscar_encabezados(hoja) -> tuple[int, dict[str, int]]:
    requeridos = {"RUT", "NOMBRE", "PATERNO", "MATERNO"}

    for fila in range(1, min(hoja.max_row, 30) + 1):
        encontrados: dict[str, int] = {}

        for columna in range(1, min(hoja.max_column, 40) + 1):
            valor = normalizar_comparacion(hoja.cell(fila, columna).value)
            if valor in requeridos:
                encontrados[valor] = columna

        if requeridos.issubset(encontrados):
            return fila, encontrados

    raise ValueError(
        "No se encontraron las columnas RUT, NOMBRE, PATERNO y MATERNO."
    )


def leer_alumnos(excel_path: Path) -> tuple[list[dict[str, object]], str]:
    libro = load_workbook(excel_path, read_only=True, data_only=True)

    try:
        hoja_elegida = None
        encabezados = None

        for hoja in libro.worksheets:
            try:
                encabezados = buscar_encabezados(hoja)
                hoja_elegida = hoja
                break
            except ValueError:
                continue

        if hoja_elegida is None or encabezados is None:
            raise ValueError(
                "No se encontró ninguna hoja con RUT, NOMBRE, PATERNO y MATERNO."
            )

        fila_encabezado, columnas = encabezados
        alumnos: list[dict[str, object]] = []

        for fila in range(fila_encabezado + 1, hoja_elegida.max_row + 1):
            rut = clave_normalizada(
                hoja_elegida.cell(fila, columnas["RUT"]).value
            )
            nombre = normalizar_texto(
                hoja_elegida.cell(fila, columnas["NOMBRE"]).value
            )
            paterno = normalizar_texto(
                hoja_elegida.cell(fila, columnas["PATERNO"]).value
            )
            materno = normalizar_texto(
                hoja_elegida.cell(fila, columnas["MATERNO"]).value
            )

            if not rut and not nombre and not paterno and not materno:
                continue

            error_previo = ""
            if not rut or not nombre:
                error_previo = "Falta RUT o NOMBRE en el Excel"

            alumnos.append(
                {
                    "fila": fila,
                    "rut": rut,
                    "nombre": nombre,
                    "paterno": paterno,
                    "materno": materno,
                    "error_previo": error_previo,
                }
            )

        return alumnos, hoja_elegida.title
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
    return config.log_dir / f"horarios_alumnos_{marca}.csv"


def escribir_log(
    log_path: Path,
    archivo_excel: str,
    hoja_excel: str,
    alumno: dict[str, object],
    asignatura_solicitada: str,
    asignatura_smile: str,
    alumno_smile: str,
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
                    "hoja_excel",
                    "fila_excel",
                    "rut",
                    "alumno_excel",
                    "asignatura_solicitada",
                    "asignatura_smile",
                    "alumno_smile",
                    "estado",
                    "observacion",
                ]
            )

        writer.writerow(
            [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                archivo_excel,
                hoja_excel,
                alumno.get("fila", ""),
                alumno.get("rut", ""),
                nombre_mostrado(alumno),
                asignatura_solicitada,
                asignatura_smile,
                alumno_smile,
                estado,
                observacion,
            ]
        )


# ============================================================
# MODALES DE SMILE
# ============================================================


def limpiar_backdrop_residual(page: Page) -> None:
    try:
        if page.locator(
            ".modal:visible, .bootbox:visible, .ui-dialog:visible"
        ).count() > 0:
            return

        page.evaluate(
            """() => {
                document.querySelectorAll('.modal-backdrop').forEach(
                    elemento => elemento.remove()
                );
                document.body.classList.remove('modal-open');
                document.body.style.removeProperty('padding-right');
            }"""
        )
    except Exception:
        pass


def obtener_modal_visible(page: Page) -> Locator | None:
    selectores = [
        "#dlg_alerta_invent:visible",
        ".modal:visible",
        ".bootbox:visible",
        ".ui-dialog:visible",
    ]

    for selector in selectores:
        candidato = page.locator(selector).last
        try:
            if candidato.is_visible(timeout=100):
                return candidato
        except Exception:
            continue

    return None


def aceptar_modal(page: Page, timeout_ms: int = 5000) -> str:
    limite = time.monotonic() + max(timeout_ms, 0) / 1000
    modal = None

    while time.monotonic() <= limite:
        modal = obtener_modal_visible(page)
        if modal is not None:
            break
        page.wait_for_timeout(80)

    if modal is None:
        limpiar_backdrop_residual(page)
        return ""

    try:
        mensaje = normalizar_texto(modal.inner_text(timeout=1500))
    except Exception:
        mensaje = ""

    boton = modal.locator("button:visible").filter(
        has_text=re.compile("Aceptar", re.IGNORECASE)
    ).last

    try:
        boton.click(timeout=2500)
    except Exception:
        boton.click(timeout=1500, force=True)

    try:
        modal.wait_for(state="hidden", timeout=3500)
    except Exception:
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

    limpiar_backdrop_residual(page)
    page.wait_for_timeout(100)
    return mensaje.replace("\n", " ").strip()


# ============================================================
# LOGIN Y NAVEGACIÓN
# ============================================================


def esta_en_modulo_horarios(page: Page) -> bool:
    try:
        return (
            page.locator("#clinica").is_visible(timeout=800)
            and page.locator("#medicos").is_visible(timeout=800)
            and page.locator("#busca").is_visible(timeout=800)
        )
    except Exception:
        return False


def abrir_modulo_horarios(page: Page) -> None:
    if esta_en_modulo_horarios(page):
        return

    try:
        page.get_by_text("Agenda", exact=True).click(timeout=8000)
    except Exception:
        page.get_by_text("Agenda", exact=True).hover(timeout=5000)

    page.get_by_role(
        "link", name="Horarios alumno", exact=True
    ).click(timeout=10000)

    page.locator("#clinica").wait_for(state="visible", timeout=15000)
    page.locator("#medicos").wait_for(state="visible", timeout=10000)
    page.locator("#busca").wait_for(state="visible", timeout=10000)


def login_si_es_necesario(
    page: Page,
    context: BrowserContext,
    username: str,
    password: str,
    config=None,
) -> None:
    config = config or load_config()
    if not username or not password:
        raise ValueError("Las credenciales de SMILE Administrador son obligatorias.")

    page.goto(config.admin_url, wait_until="domcontentloaded")

    login_input = page.locator('input[name="login"]')
    try:
        necesita_login = login_input.is_visible(timeout=2500)
    except Exception:
        necesita_login = False

    if necesita_login:
        print("Iniciando sesión en SMILE Administrador...")
        login_input.fill(username)
        page.locator("#password").fill(password)

        try:
            page.get_by_role(
                "button", name=re.compile("Entrar", re.I)
            ).last.click(timeout=5000)
        except Exception:
            page.locator("#password").press("Enter")

        aceptar_modal(page, timeout_ms=3000)
        page.goto(config.admin_url, wait_until="domcontentloaded")

    abrir_modulo_horarios(page)
    print("Sesión de Administrador activa.")


# ============================================================
# ASIGNATURAS Y ALUMNOS EN LOS DESPLEGABLES
# ============================================================


def leer_opciones(select: Locator) -> list[dict[str, str]]:
    opciones: list[dict[str, str]] = []
    locator = select.locator("option")

    for indice in range(locator.count()):
        opcion = locator.nth(indice)
        texto = normalizar_texto(opcion.inner_text())
        valor = normalizar_texto(opcion.get_attribute("value"))

        if not texto or not valor:
            continue
        if "SELECCIONE" in normalizar_comparacion(texto):
            continue

        opciones.append(
            {
                "texto": texto,
                "valor": valor,
                "normalizado": normalizar_comparacion(texto),
            }
        )

    return opciones


def resolver_opcion_asignatura(
    asignatura_solicitada: str,
    opciones: list[dict[str, str]],
) -> dict[str, str] | None:
    candidatos = [asignatura_solicitada]
    candidatos.extend(ALIAS_ASIGNATURAS.get(asignatura_solicitada, []))
    normalizados = {
        normalizar_comparacion(candidato) for candidato in candidatos
    }

    for opcion in opciones:
        if opcion["normalizado"] in normalizados:
            return opcion

    parciales: list[dict[str, str]] = []
    for opcion in opciones:
        for candidato in normalizados:
            if candidato and (
                candidato in opcion["normalizado"]
                or opcion["normalizado"] in candidato
            ):
                parciales.append(opcion)
                break

    if len(parciales) == 1:
        return parciales[0]

    return None


def seleccionar_asignatura(
    page: Page,
    asignatura_solicitada: str,
    opciones: list[dict[str, str]],
) -> str:
    opcion = resolver_opcion_asignatura(asignatura_solicitada, opciones)
    if opcion is None:
        raise ValueError(
            f"No se encontró '{asignatura_solicitada}' en el desplegable de SMILE"
        )

    select = page.locator("#clinica")
    select.select_option(value=opcion["valor"])

    # Espera solo lo necesario para que SMILE recargue el listado de alumnos.
    limite = time.monotonic() + 8
    while time.monotonic() < limite:
        try:
            if len(leer_opciones(page.locator("#medicos"))) > 0:
                break
        except Exception:
            pass
        page.wait_for_timeout(150)

    return opcion["texto"]


def preparar_formulario_para_alumno(
    page: Page,
    opcion_asignatura: dict[str, str],
) -> int:
    """
    Reinicia completamente la pantalla antes de cada alumno.

    SMILE deja el formulario amarrado al alumno recién grabado. Por eso no
    basta con intentar cambiar solo el alumno: hay que volver a cargar
    Horarios alumno, seleccionar otra vez la asignatura y esperar que el
    desplegable #medicos sea repoblado.
    """
    aceptar_modal(page, timeout_ms=120)

    try:
        page.reload(wait_until="domcontentloaded", timeout=15000)
    except Exception:
        page.goto(ADMIN_URL, wait_until="domcontentloaded", timeout=15000)

    if not esta_en_modulo_horarios(page):
        abrir_modulo_horarios(page)

    select_asignatura = page.locator("#clinica")
    select_alumno = page.locator("#medicos")

    select_asignatura.wait_for(state="visible", timeout=12000)
    select_alumno.wait_for(state="visible", timeout=12000)
    page.locator("#busca").wait_for(state="visible", timeout=12000)

    # Obliga a SMILE a ejecutar nuevamente el cambio de asignatura, incluso
    # cuando se está usando la misma asignatura que en el alumno anterior.
    try:
        select_asignatura.select_option(index=0)
        page.wait_for_timeout(120)
    except Exception:
        pass

    select_asignatura.select_option(value=opcion_asignatura["valor"])

    # Espera a que la lista de alumnos termine de cargarse y se mantenga
    # estable durante varias lecturas consecutivas.
    limite = time.monotonic() + 12
    firma_anterior: tuple[str, ...] = ()
    lecturas_estables = 0

    while time.monotonic() < limite:
        try:
            valor_actual = select_asignatura.input_value()
            opciones_alumnos = leer_opciones(select_alumno)
            firma_actual = tuple(
                opcion["valor"] for opcion in opciones_alumnos
            )

            if valor_actual == opcion_asignatura["valor"] and firma_actual:
                if firma_actual == firma_anterior:
                    lecturas_estables += 1
                else:
                    lecturas_estables = 0

                if lecturas_estables >= 2:
                    return len(opciones_alumnos)
            else:
                lecturas_estables = 0

            firma_anterior = firma_actual
        except Exception:
            lecturas_estables = 0

        page.wait_for_timeout(180)

    raise RuntimeError(
        "SMILE no recargó la lista de alumnos después de volver a filtrar "
        f"la asignatura {opcion_asignatura['texto']}"
    )


def tokens_alumno(alumno: dict[str, object]) -> list[str]:
    nombre = normalizar_texto(alumno.get("nombre", ""))
    partes_nombre = [
        normalizar_comparacion(parte)
        for parte in nombre.split()
        if normalizar_comparacion(parte)
    ]

    tokens = [
        normalizar_comparacion(alumno.get("paterno", "")),
        normalizar_comparacion(alumno.get("materno", "")),
        *partes_nombre,
    ]
    return [token for token in tokens if token]


def resolver_opcion_alumno(
    alumno: dict[str, object],
    opciones: list[dict[str, str]],
) -> tuple[dict[str, str] | None, str]:
    objetivo = normalizar_comparacion(nombre_mostrado(alumno))

    for opcion in opciones:
        if opcion["normalizado"] == objetivo:
            return opcion, "COINCIDENCIA_EXACTA"

    paterno = normalizar_comparacion(alumno.get("paterno", ""))
    materno = normalizar_comparacion(alumno.get("materno", ""))
    nombre = normalizar_texto(alumno.get("nombre", ""))
    primer_nombre = normalizar_comparacion(nombre.split()[0] if nombre else "")
    todos_tokens = tokens_alumno(alumno)

    candidatos: list[tuple[int, dict[str, str]]] = []

    for opcion in opciones:
        texto = opcion["normalizado"]

        if paterno and paterno not in texto:
            continue
        if primer_nombre and primer_nombre not in texto:
            continue
        if materno and materno not in texto:
            continue

        puntaje = sum(token in texto for token in todos_tokens)
        candidatos.append((puntaje, opcion))

    if not candidatos:
        # Respaldo para casos sin apellido materno o diferencias menores.
        for opcion in opciones:
            texto = opcion["normalizado"]
            if paterno and paterno not in texto:
                continue
            if primer_nombre and primer_nombre not in texto:
                continue
            puntaje = sum(token in texto for token in todos_tokens)
            candidatos.append((puntaje, opcion))

    if not candidatos:
        return None, "NO_ENCONTRADO"

    candidatos.sort(key=lambda item: item[0], reverse=True)
    mejor_puntaje = candidatos[0][0]
    mejores = [opcion for puntaje, opcion in candidatos if puntaje == mejor_puntaje]

    if len(mejores) == 1:
        return mejores[0], "COINCIDENCIA_POR_NOMBRE"

    return None, "AMBIGUO"


def seleccionar_alumno(
    page: Page,
    alumno: dict[str, object],
) -> tuple[str, str]:
    select = page.locator("#medicos")
    opciones = leer_opciones(select)
    opcion, tipo = resolver_opcion_alumno(alumno, opciones)

    if opcion is None:
        return "", tipo

    select.select_option(value=opcion["valor"])
    return opcion["texto"], tipo


# ============================================================
# CARGA Y GRABACIÓN DEL HORARIO
# ============================================================


def completar_horario(page: Page) -> None:
    for dia, (inicio, fin) in HORARIO.items():
        campo_inicio = page.locator(f'input[name="{dia}hinicial"]')
        campo_final = page.locator(f'input[name="{dia}hfinal"]')

        campo_inicio.wait_for(state="visible", timeout=6000)
        campo_inicio.fill(inicio)
        campo_final.fill(fin)


def obtener_boton_grabar(page: Page) -> Locator:
    boton = page.get_by_role(
        "button", name=re.compile(r"Grabar\s*$", re.IGNORECASE)
    ).first
    boton.wait_for(state="visible", timeout=6000)
    return boton


def grabar_horario(
    page: Page,
    alumno: dict[str, object],
) -> tuple[str, str, str]:
    alumno_smile, tipo_coincidencia = seleccionar_alumno(page, alumno)

    if not alumno_smile:
        estado = "AMBIGUO" if tipo_coincidencia == "AMBIGUO" else "NO_ENCONTRADO"
        observacion = (
            "Más de un alumno coincide en el desplegable"
            if estado == "AMBIGUO"
            else "El alumno no aparece asignado a esta asignatura"
        )
        return estado, observacion, ""

    page.locator("#busca").click(timeout=6000)

    page.locator('input[name="luneshinicial"]').wait_for(
        state="visible", timeout=10000
    )

    completar_horario(page)
    obtener_boton_grabar(page).click(timeout=7000)

    # SMILE sí confirma la grabación. Se espera con sondeo rápido y se acepta
    # inmediatamente cuando aparece, sin tiempos muertos fijos.
    mensaje = aceptar_modal(page, timeout_ms=5000)
    mensaje_normalizado = normalizar_comparacion(mensaje)

    if "SE HA GRABADO EL HORARIO" in mensaje_normalizado:
        return "GRABADO", mensaje, alumno_smile

    if mensaje:
        return "MENSAJE_SMILE", mensaje, alumno_smile

    return (
        "ERROR",
        "SMILE no mostró la confirmación 'Se ha grabado el horario'",
        alumno_smile,
    )


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_horarios_alumnos(
    username: str,
    password: str,
    asignaturas: list[str],
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    inicio = time.monotonic()
    config = config or load_config()
    for directorio in (
        config.input_dir,
        config.processed_dir,
        config.error_dir,
        config.log_dir,
    ):
        directorio.mkdir(parents=True, exist_ok=True)

    asignaturas = list(dict.fromkeys(asignaturas))
    if not asignaturas:
        raise ValueError("Selecciona al menos una asignatura.")
    invalidas = [item for item in asignaturas if item not in ASIGNATURAS]
    if invalidas:
        raise ValueError("La selección contiene asignaturas no reconocidas.")

    excel_path = obtener_excel_entrada(config)
    if excel_path is None:
        raise FileNotFoundError("No hay archivos .xlsx pendientes.")

    alumnos, hoja_excel = leer_alumnos(excel_path)
    if not alumnos:
        raise ValueError("El Excel no contiene alumnos para procesar.")
    log_path = crear_log(config)
    total_operaciones = len(alumnos) * len(asignaturas)
    actual = 0
    resumen = {
        "GRABADO": 0,
        "NO_ENCONTRADO": 0,
        "AMBIGUO": 0,
        "MENSAJE_SMILE": 0,
        "ERROR": 0,
    }

    def reportar(indice_asignatura, indice_alumno, asignatura):
        if progress_callback:
            progress_callback(
                {
                    "asignatura_actual": asignatura,
                    "indice_asignatura": indice_asignatura,
                    "total_asignaturas": len(asignaturas),
                    "indice_alumno": indice_alumno,
                    "total_alumnos": len(alumnos),
                    "actual": actual,
                    "total_operaciones": total_operaciones,
                    "grabados": resumen["GRABADO"],
                    "no_encontrados": resumen["NO_ENCONTRADO"],
                    "ambiguos": resumen["AMBIGUO"],
                    "mensajes_smile": resumen["MENSAJE_SMILE"],
                    "errores": resumen["ERROR"],
                    "mensaje": (
                        f"Procesando asignatura {indice_asignatura} de "
                        f"{len(asignaturas)} · Alumno {indice_alumno} de "
                        f"{len(alumnos)}"
                    ),
                }
            )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        try:
            login_si_es_necesario(
                page, context, username, password, config
            )
            opciones_asignaturas = leer_opciones(page.locator("#clinica"))
            if not opciones_asignaturas:
                raise RuntimeError(
                    "No se pudieron leer las asignaturas del desplegable #clinica"
                )

            for indice_asignatura, asignatura in enumerate(
                asignaturas, start=1
            ):
                try:
                    opcion_asignatura = resolver_opcion_asignatura(
                        asignatura, opciones_asignaturas
                    )
                    if opcion_asignatura is None:
                        raise ValueError(
                            f"No se encontró '{asignatura}' en el desplegable de SMILE"
                        )
                    asignatura_smile = opcion_asignatura["texto"]
                except Exception as error_asignatura:
                    mensaje = str(error_asignatura)
                    for indice_alumno, alumno in enumerate(alumnos, start=1):
                        escribir_log(
                            log_path,
                            excel_path.name,
                            hoja_excel,
                            alumno,
                            asignatura,
                            "",
                            "",
                            "ERROR",
                            mensaje,
                        )
                        resumen["ERROR"] += 1
                        actual += 1
                        reportar(indice_asignatura, indice_alumno, asignatura)
                    continue

                for indice_alumno, alumno in enumerate(alumnos, start=1):
                    rut = str(alumno.get("rut", ""))
                    error_previo = str(alumno.get("error_previo", ""))
                    alumno_smile = ""

                    if error_previo:
                        estado = "ERROR"
                        observacion = error_previo
                    else:
                        try:
                            preparar_formulario_para_alumno(
                                page, opcion_asignatura
                            )
                            estado, observacion, alumno_smile = grabar_horario(
                                page, alumno
                            )
                        except (PlaywrightTimeoutError, Exception) as error:
                            estado = "ERROR"
                            observacion = str(error)
                            captura = config.error_dir / (
                                f"error_{rut or alumno.get('fila', '')}_"
                                f"{int(time.time())}.png"
                            )
                            try:
                                page.screenshot(
                                    path=str(captura),
                                    full_page=False,
                                    timeout=3500,
                                )
                            except Exception:
                                pass

                    resumen[estado] = resumen.get(estado, 0) + 1
                    escribir_log(
                        log_path,
                        excel_path.name,
                        hoja_excel,
                        alumno,
                        asignatura,
                        asignatura_smile,
                        alumno_smile,
                        estado,
                        observacion,
                    )
                    actual += 1
                    reportar(indice_asignatura, indice_alumno, asignatura)
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass

    pendientes = sum(
        resumen.get(estado, 0)
        for estado in ("NO_ENCONTRADO", "AMBIGUO", "MENSAJE_SMILE", "ERROR")
    )
    archivo_procesado = None
    if pendientes == 0:
        archivo_procesado = mover_sin_sobrescribir(
            excel_path, config.processed_dir
        )

    return {
        "total_alumnos": len(alumnos),
        "total_asignaturas": len(asignaturas),
        "total_operaciones": total_operaciones,
        "grabados": resumen["GRABADO"],
        "no_encontrados": resumen["NO_ENCONTRADO"],
        "ambiguos": resumen["AMBIGUO"],
        "mensajes_smile": resumen["MENSAJE_SMILE"],
        "errores": resumen["ERROR"],
        "archivo": excel_path.name,
        "archivo_procesado": (
            str(archivo_procesado) if archivo_procesado else None
        ),
        "hoja_excel": hoja_excel,
        "log_path": str(log_path),
        "duration_seconds": round(time.monotonic() - inicio, 2),
    }
