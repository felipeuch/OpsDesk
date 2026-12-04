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

from modules.smile_subjects.config import load_config

# ============================================================
# CLÍNICAS DISPONIBLES
# ============================================================

CLINICAS = [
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

# Atajo para el grupo indicado durante la creación del robot.
PRESELECCION_ACTUAL = [11, 18, 39, 52, 53]

# Variantes conocidas o abreviaturas que pueden aparecer en el desplegable.
ALIAS_CLINICAS = {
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

    # Evita valores numéricos de Excel representados con .0.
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

        # Revisa todas las pestañas, no solamente la hoja activa.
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
    return config.log_dir / f"asignacion_clinicas_{marca}.csv"


def escribir_log(
    log_path: Path,
    archivo_excel: str,
    hoja_excel: str,
    alumno: dict[str, object],
    clinica_solicitada: str,
    clinica_smile: str,
    estado: str,
    observacion: str,
    busqueda_utilizada: str = "",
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
                    "alumno",
                    "clinica_solicitada",
                    "clinica_smile",
                    "estado",
                    "busqueda_utilizada",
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
                clinica_solicitada,
                clinica_smile,
                estado,
                busqueda_utilizada,
                observacion,
            ]
        )


# ============================================================
# LOGIN Y NAVEGACIÓN
# ============================================================


def esta_en_modulo_asignaturas(page: Page) -> bool:
    try:
        return page.locator("#clinica").is_visible(timeout=1000)
    except Exception:
        return False


def limpiar_backdrop_residual(page: Page) -> None:
    """
    El modal de SMILE a veces se oculta, pero deja el fondo oscuro
    (.modal-backdrop) interceptando los clics. Solo lo limpia cuando
    ya no queda ningún modal visible.
    """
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


def cerrar_modal_visible(page: Page, timeout: int = 2000) -> str:
    """
    Detecta y cierra el mensaje visible de SMILE. Da prioridad al modal
    real usado por Alumnos - Asignatura (#dlg_alerta_invent), espera su
    animación de cierre y elimina un backdrop residual si SMILE lo deja.
    """
    selectores = [
        "#dlg_alerta_invent:visible",
        ".modal:visible",
        ".bootbox:visible",
        ".ui-dialog:visible",
    ]

    modal = None
    limite = time.monotonic() + max(timeout, 0) / 1000

    while time.monotonic() <= limite:
        for selector in selectores:
            candidato = page.locator(selector).last
            try:
                if candidato.is_visible(timeout=150):
                    modal = candidato
                    break
            except Exception:
                continue
        if modal is not None:
            break
        page.wait_for_timeout(150)

    if modal is None:
        limpiar_backdrop_residual(page)
        return ""

    try:
        mensaje = modal.inner_text(timeout=2000).strip()
    except Exception:
        mensaje = obtener_texto_mensaje(page)

    boton_aceptar = modal.locator("button:visible").filter(
        has_text=re.compile("Aceptar", re.IGNORECASE)
    ).last

    try:
        boton_aceptar.click(timeout=5000)
    except Exception:
        try:
            boton_aceptar.click(timeout=3000, force=True)
        except Exception:
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass

    # Bootstrap puede tardar por la animación fade.
    try:
        modal.wait_for(state="hidden", timeout=8000)
    except Exception:
        # Último respaldo: ordenar a Bootstrap/jQuery que cierre el modal.
        try:
            page.evaluate(
                """() => {
                    const modal = document.querySelector('#dlg_alerta_invent');
                    if (modal && window.jQuery) {
                        window.jQuery(modal).modal('hide');
                    }
                }"""
            )
            page.wait_for_timeout(700)
        except Exception:
            pass

    try:
        page.locator(".modal-backdrop:visible").last.wait_for(
            state="hidden", timeout=5000
        )
    except Exception:
        pass

    limpiar_backdrop_residual(page)
    page.wait_for_timeout(350)
    return mensaje.replace("\n", " ").strip()


def aceptar_mensaje_si_aparece(page: Page, timeout: int = 2000) -> str:
    return cerrar_modal_visible(page, timeout=timeout)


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

        aceptar_mensaje_si_aparece(page, timeout=3000)
        page.goto(config.admin_url, wait_until="domcontentloaded")

    abrir_modulo_asignaturas(page)
    print("Sesión de Administrador activa.")


def abrir_modulo_asignaturas(page: Page) -> None:
    if esta_en_modulo_asignaturas(page):
        return

    try:
        page.get_by_text("Asignatura", exact=True).click(timeout=8000)
    except Exception:
        menu = page.get_by_text("Asignatura", exact=True)
        menu.hover(timeout=5000)

    page.get_by_role(
        "link", name="Alumnos - Asignatura", exact=True
    ).click(timeout=10000)

    page.locator("#clinica").wait_for(state="visible", timeout=15000)
    page.get_by_role(
        "searchbox", name=re.compile("Buscar alumno", re.I)
    ).wait_for(state="visible", timeout=10000)


# ============================================================
# CLÍNICAS EN EL DESPLEGABLE
# ============================================================


def obtener_opciones_clinicas(page: Page) -> list[dict[str, str]]:
    opciones: list[dict[str, str]] = []
    locator = page.locator("#clinica option")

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


def resolver_opcion_clinica(
    clinica_solicitada: str,
    opciones: list[dict[str, str]],
) -> dict[str, str] | None:
    candidatos = [clinica_solicitada]
    candidatos.extend(ALIAS_CLINICAS.get(clinica_solicitada, []))
    candidatos_normalizados = {
        normalizar_comparacion(candidato) for candidato in candidatos
    }

    # Primero coincidencia exacta normalizada.
    for opcion in opciones:
        if opcion["normalizado"] in candidatos_normalizados:
            return opcion

    # Respaldo para abreviaturas o pequeñas diferencias de redacción.
    parciales: list[dict[str, str]] = []
    for opcion in opciones:
        for candidato in candidatos_normalizados:
            if candidato and (
                candidato in opcion["normalizado"]
                or opcion["normalizado"] in candidato
            ):
                parciales.append(opcion)
                break

    if len(parciales) == 1:
        return parciales[0]

    return None


def seleccionar_clinica(
    page: Page,
    clinica_solicitada: str,
    opciones: list[dict[str, str]],
) -> str:
    opcion = resolver_opcion_clinica(clinica_solicitada, opciones)
    if opcion is None:
        raise ValueError(
            f"No se encontró '{clinica_solicitada}' en el desplegable de SMILE"
        )

    page.locator("#clinica").select_option(value=opcion["valor"])
    page.wait_for_timeout(1200)
    return opcion["texto"]


# ============================================================
# BÚSQUEDA Y ASIGNACIÓN
# ============================================================


def obtener_boton_asignar(page: Page) -> Locator:
    botones = page.locator("button:visible")

    for indice in range(botones.count()):
        boton = botones.nth(indice)
        try:
            texto = normalizar_comparacion(boton.inner_text(timeout=800))
            if texto == "ASIGNAR":
                return boton
        except Exception:
            continue

    # Respaldo con el nombre accesible obtenido por Playwright Codegen.
    boton = page.get_by_role(
        "button", name=re.compile(r"ASIGNAR\s*$", re.IGNORECASE)
    ).first
    boton.wait_for(state="visible", timeout=8000)
    return boton


def construir_busquedas(alumno: dict[str, object]) -> list[str]:
    nombre = normalizar_texto(alumno.get("nombre", ""))
    paterno = normalizar_texto(alumno.get("paterno", ""))
    materno = normalizar_texto(alumno.get("materno", ""))
    primer_nombre = nombre.split()[0] if nombre else ""

    posibles = [
        " ".join(x for x in [paterno, materno, nombre] if x),
        " ".join(x for x in [paterno, materno] if x),
        " ".join(x for x in [paterno, primer_nombre] if x),
        paterno,
        materno,
        primer_nombre,
    ]

    # El filtro de SMILE exige al menos 3 letras.
    for valor in [paterno, materno, primer_nombre]:
        if len(valor) >= 3:
            posibles.append(valor[:4] if len(valor) >= 4 else valor[:3])
            posibles.append(valor[:3])

    resultado: list[str] = []
    vistos: set[str] = set()

    for posible in posibles:
        limpio = normalizar_texto(posible)
        clave = normalizar_comparacion(limpio)
        if len(clave.replace(" ", "")) < 3 or clave in vistos:
            continue
        vistos.add(clave)
        resultado.append(limpio)

    return resultado


def fila_activa_por_rut(page: Page, rut: str) -> Locator:
    # Selector obtenido de Playwright Codegen: #fila_des_<RUT>.
    return page.locator(f"#fila_des_{rut}")


def coincide_nombre(texto_fila: str, alumno: dict[str, object]) -> bool:
    fila = normalizar_comparacion(texto_fila)
    tokens = [
        normalizar_comparacion(alumno.get("paterno", "")),
        normalizar_comparacion(alumno.get("materno", "")),
        normalizar_comparacion(str(alumno.get("nombre", "")).split()[0]),
    ]
    tokens = [token for token in tokens if token]

    if not tokens:
        return False

    # Exige apellido paterno y al menos otro dato cuando existe.
    if tokens[0] not in fila:
        return False
    return sum(token in fila for token in tokens) >= min(2, len(tokens))


def alumno_visible_en_tabla_asignados(
    page: Page,
    alumno: dict[str, object],
) -> bool:
    # Primero busca cualquier elemento visible cuyo id contenga el RUT,
    # excluyendo la fila de alumnos disponibles.
    rut = str(alumno.get("rut", ""))
    if rut:
        candidatos_id = page.locator(f'[id*="{rut}"]:visible')
        for indice in range(min(candidatos_id.count(), 20)):
            candidato = candidatos_id.nth(indice)
            try:
                identificador = candidato.get_attribute("id") or ""
                if identificador == f"fila_des_{rut}":
                    continue
                if coincide_nombre(candidato.inner_text(), alumno):
                    return True
            except Exception:
                continue

    # Respaldo: compara filas ubicadas a la izquierda del botón ASIGNAR.
    try:
        caja_boton = obtener_boton_asignar(page).bounding_box()
        if not caja_boton:
            return False
        centro_boton = caja_boton["x"] + caja_boton["width"] / 2
    except Exception:
        return False

    filas = page.locator("tr:visible")
    for indice in range(min(filas.count(), 150)):
        fila = filas.nth(indice)
        try:
            texto = fila.inner_text(timeout=800)
            if not coincide_nombre(texto, alumno):
                continue

            caja_fila = fila.bounding_box()
            if caja_fila and caja_fila["x"] < centro_boton:
                return True
        except Exception:
            continue

    return False


# El buscador de "Alumnos - Asignatura" filtra al soltar cada tecla (keyup):
# fill() solo no filtra. Se escribe el texto sin el último carácter y ese
# último se teclea, como en el resto de los robots de SMILE.
FILTRO_LISTO_JS = """
termino => {
    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '')
        .toUpperCase().replace(/[^A-Z0-9]+/g, ' ').trim();
    const t = norm(termino);
    const visibles = [...document.querySelectorAll("[id^='fila_des_']")]
        .filter(fila => fila.offsetParent !== null);
    return visibles.every(fila => norm(fila.innerText).includes(t));
}
"""


def escribir_busqueda(page: Page, buscador: Locator, termino: str) -> None:
    buscador.click(timeout=5000)
    if termino:
        buscador.fill(termino[:-1])
        buscador.press(termino[-1])
    else:
        # Dejar el filtro vacío: se borra con una tecla para que SMILE lo note.
        buscador.fill(" ")
        buscador.press("Backspace")
    try:
        page.wait_for_function(FILTRO_LISTO_JS, arg=termino, timeout=4000)
    except Exception:
        pass
    page.wait_for_timeout(250)


def filas_activas_visibles(page: Page) -> list[tuple[str, str]]:
    filas = page.locator("[id^='fila_des_']:visible")
    resultado = []
    for indice in range(min(filas.count(), 30)):
        fila = filas.nth(indice)
        try:
            resultado.append((fila.get_attribute("id") or "", fila.inner_text(timeout=800)))
        except Exception:
            continue
    return resultado


def buscar_alumno_activo(
    page: Page,
    alumno: dict[str, object],
) -> tuple[Locator | None, str]:
    """Busca primero por RUT y, si no aparece, por nombre.

    Por RUT: SMILE busca también por clave, y cada fila tiene el id
    fila_des_<RUT sin puntos ni guion>; si aparece, se usa esa fila.
    Por nombre: se aceptan filas cuyo texto coincide con el alumno
    (apellido paterno + otro dato); debe haber una sola.
    """
    buscador = page.get_by_role(
        "searchbox", name=re.compile("Buscar alumno", re.I)
    )
    rut = str(alumno.get("rut", ""))

    if rut:
        escribir_busqueda(page, buscador, rut)
        fila = fila_activa_por_rut(page, rut)
        try:
            fila.wait_for(state="visible", timeout=2500)
            return fila, f"RUT {rut}"
        except Exception:
            pass

    for termino in construir_busquedas(alumno):
        escribir_busqueda(page, buscador, termino)
        coincidencias = [
            identificador
            for identificador, texto in filas_activas_visibles(page)
            if identificador and coincide_nombre(texto, alumno)
        ]
        if len(coincidencias) == 1:
            return page.locator(f"#{coincidencias[0]}"), f"NOMBRE {termino}"
        if len(coincidencias) > 1:
            # Más de un alumno con ese nombre: no se elige ninguno.
            return None, f"NOMBRE {termino} (varios alumnos coinciden)"

    return None, f"RUT {rut} y nombre" if rut else "nombre"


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

    return ""


def clasificar_mensaje(mensaje: str) -> str:
    normalizado = normalizar_comparacion(mensaje)

    indicadores_duplicado = [
        "YA ESTA ASIGNADO",
        "YA SE ENCUENTRA ASIGNADO",
        "ALUMNO YA ASIGNADO",
        "YA ESTA REGISTRADO",
    ]
    if any(indicador in normalizado for indicador in indicadores_duplicado):
        return "YA_ASIGNADO"

    return "MENSAJE_SMILE"


def asignar_alumno(
    page: Page,
    alumno: dict[str, object],
) -> tuple[str, str, str]:
    # Cierra cualquier mensaje tardío que haya quedado del alumno anterior.
    cerrar_modal_visible(page, timeout=300)

    fila, busqueda = buscar_alumno_activo(page, alumno)

    if fila is None:
        if alumno_visible_en_tabla_asignados(page, alumno):
            return (
                "YA_ASIGNADO",
                "El alumno ya aparece en la tabla de asignados",
                busqueda,
            )

        return (
            "NO_ENCONTRADO",
            (
                "Varios alumnos activos coinciden con el nombre; revisa el RUT"
                if "varios" in busqueda
                else "No se encontró el alumno en alumnos activos (ni por RUT ni por nombre)"
            ),
            busqueda,
        )

    checkbox = fila.locator(".checkbox").first
    checkbox.click(timeout=6000)
    obtener_boton_asignar(page).click(timeout=8000)

    # Comportamiento real de SMILE:
    # - una asignación nueva se realiza SIN mostrar notificación;
    # - solamente aparece un mensaje cuando el alumno ya estaba asignado.
    # Por eso no esperamos una confirmación de éxito. Durante aproximadamente un segundo
    # solo vigilamos si aparece el mensaje de duplicado. Si no aparece, la
    # operación se considera ASIGNADA.
    limite = time.monotonic() + 1.2

    while time.monotonic() < limite:
        mensaje = cerrar_modal_visible(page, timeout=120)
        if mensaje:
            estado = clasificar_mensaje(mensaje)
            return (
                estado,
                mensaje or "SMILE mostró un mensaje",
                busqueda,
            )

        # Cuando SMILE actualiza la tabla rápidamente, podemos continuar antes
        # sin esperar el tiempo completo.
        try:
            if fila.is_hidden(timeout=100) or fila.count() == 0:
                page.wait_for_timeout(120)
                return (
                    "ASIGNADO",
                    "Asignación enviada; SMILE no muestra notificación",
                    busqueda,
                )
        except Exception:
            pass

        page.wait_for_timeout(100)

    # No apareció el único mensaje especial conocido (ya asignado).
    # En SMILE esto corresponde al flujo normal de una asignación nueva.
    limpiar_backdrop_residual(page)
    return (
        "ASIGNADO",
        "Asignación enviada; SMILE no muestra notificación",
        busqueda,
    )


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_asignaturas_alumnos(
    username: str,
    password: str,
    asignaturas: list[str],
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    inicio = time.monotonic()
    config = config or load_config()
    for directorio in (
        config.input_dir, config.processed_dir,
        config.error_dir, config.log_dir,
    ):
        directorio.mkdir(parents=True, exist_ok=True)

    asignaturas = list(dict.fromkeys(asignaturas))
    if not asignaturas:
        raise ValueError("Selecciona al menos una asignatura.")
    if any(item not in CLINICAS for item in asignaturas):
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
        "ASIGNADO": 0, "YA_ASIGNADO": 0, "NO_ENCONTRADO": 0,
        "MENSAJE_SMILE": 0, "ERROR": 0,
    }

    def reportar(indice_asignatura, indice_alumno, asignatura):
        if progress_callback:
            progress_callback({
                "asignatura_actual": asignatura,
                "indice_asignatura": indice_asignatura,
                "total_asignaturas": len(asignaturas),
                "indice_alumno": indice_alumno,
                "total_alumnos": len(alumnos),
                "actual": actual,
                "total_operaciones": total_operaciones,
                "asignados": resumen["ASIGNADO"],
                "ya_asignados": resumen["YA_ASIGNADO"],
                "no_encontrados": resumen["NO_ENCONTRADO"],
                "mensajes_smile": resumen["MENSAJE_SMILE"],
                "errores": resumen["ERROR"],
                "mensaje": (
                    f"Procesando asignatura {indice_asignatura} de "
                    f"{len(asignaturas)} · Alumno {indice_alumno} de "
                    f"{len(alumnos)}"
                ),
            })

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(
                page, context, username, password, config
            )
            opciones_smile = obtener_opciones_clinicas(page)
            if not opciones_smile:
                raise RuntimeError(
                    "No se pudieron leer las clínicas del desplegable #clinica"
                )
            for indice_clinica, clinica in enumerate(asignaturas, start=1):
                try:
                    clinica_smile = seleccionar_clinica(
                        page, clinica, opciones_smile
                    )
                except Exception as error_clinica:
                    mensaje = str(error_clinica)
                    for indice_alumno, alumno in enumerate(alumnos, start=1):
                        escribir_log(
                            log_path, excel_path.name, hoja_excel, alumno,
                            clinica, "", "ERROR", mensaje,
                        )
                        resumen["ERROR"] += 1
                        actual += 1
                        reportar(indice_clinica, indice_alumno, clinica)
                    continue

                for indice_alumno, alumno in enumerate(alumnos, start=1):
                    rut = str(alumno.get("rut", ""))
                    error_previo = str(alumno.get("error_previo", ""))
                    if error_previo:
                        estado, observacion, busqueda = (
                            "ERROR", error_previo, ""
                        )
                    else:
                        try:
                            cerrar_modal_visible(page, timeout=250)
                            estado, observacion, busqueda = asignar_alumno(
                                page, alumno
                            )
                        except (PlaywrightTimeoutError, Exception) as error:
                            estado, observacion, busqueda = "ERROR", str(error), ""
                            captura = config.error_dir / (
                                f"error_{rut or alumno.get('fila', '')}_"
                                f"{int(time.time())}.png"
                            )
                            try:
                                page.screenshot(
                                    path=str(captura), full_page=False, timeout=5000
                                )
                            except Exception:
                                pass
                            try:
                                abrir_modulo_asignaturas(page)
                                seleccionar_clinica(page, clinica, opciones_smile)
                            except Exception:
                                try:
                                    login_si_es_necesario(
                                        page, context, username, password, config
                                    )
                                    opciones_smile = obtener_opciones_clinicas(page)
                                    seleccionar_clinica(
                                        page, clinica, opciones_smile
                                    )
                                except Exception:
                                    pass
                    resumen[estado] = resumen.get(estado, 0) + 1
                    escribir_log(
                        log_path, excel_path.name, hoja_excel, alumno,
                        clinica, clinica_smile, estado, observacion, busqueda,
                    )
                    actual += 1
                    reportar(indice_clinica, indice_alumno, clinica)
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass

    errores_reales = (
        resumen["ERROR"] + resumen["NO_ENCONTRADO"]
        + resumen["MENSAJE_SMILE"]
    )
    archivo_procesado = None
    if errores_reales == 0:
        archivo_procesado = mover_sin_sobrescribir(
            excel_path, config.processed_dir
        )
    return {
        "total_alumnos": len(alumnos),
        "total_asignaturas": len(asignaturas),
        "total_operaciones": total_operaciones,
        "asignados": resumen["ASIGNADO"],
        "ya_asignados": resumen["YA_ASIGNADO"],
        "no_encontrados": resumen["NO_ENCONTRADO"],
        "mensajes_smile": resumen["MENSAJE_SMILE"],
        "errores": resumen["ERROR"],
        "archivo": excel_path.name,
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "hoja_excel": hoja_excel,
        "log_path": str(log_path),
        "duration_seconds": round(time.monotonic() - inicio, 2),
    }
