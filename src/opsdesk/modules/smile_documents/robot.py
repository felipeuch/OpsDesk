from pathlib import Path
from datetime import datetime
import csv
import re
import shutil
import base64

from playwright.sync_api import (
    sync_playwright,
    TimeoutError as PlaywrightTimeoutError,
)

from modules.smile_documents.config import load_config

def extraer_codigo(nombre_archivo: str) -> str | None:
    """
    91865.pdf        -> 91865
    91865-33.pdf     -> 91865
    91865_33.pdf     -> 91865
    91865 prueba.pdf -> 91865
    """
    nombre = Path(nombre_archivo).stem.strip()
    match = re.match(r"^(\d+)", nombre)
    return match.group(1) if match else None


def escribir_log(
    archivo: str,
    codigo: str,
    estado: str,
    observacion: str,
):
    config = load_config()

    config.log_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    log_file = (
        config.log_dir
        / "log_cargas_smile.csv"
    )

    existe = log_file.exists()

    with open(
        log_file,
        "a",
        newline="",
        encoding="utf-8-sig",
    ) as f:
        writer = csv.writer(
            f,
            delimiter=";",
        )

        if not existe:
            writer.writerow(
                [
                    "fecha",
                    "archivo",
                    "codigo_smile",
                    "carpeta_destino",
                    "estado",
                    "observacion",
                ]
            )

        writer.writerow(
            [
                datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                archivo,
                codigo,
                config.target_folder,
                estado,
                observacion,
            ]
        )

def obtener_pdfs_pendientes():
    config = load_config()

    config.pending_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    return sorted(
        config.pending_dir.glob("*.pdf")
    )

def mover_archivo(origen: Path, destino_dir: Path):
    destino_dir.mkdir(exist_ok=True)
    destino = destino_dir / origen.name

    if destino.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = destino_dir / f"{origen.stem}_{timestamp}{origen.suffix}"

    shutil.move(str(origen), str(destino))
    print(f"Archivo movido a: {destino}")


def aceptar_mensaje_si_aparece(page):
    try:
        page.get_by_role("button", name=" Aceptar").click(timeout=3000)
        print("Mensaje aceptado.")
    except Exception:
        pass


def login_si_es_necesario(
    page,
    username: str,
    password: str,
):
    """
    Inicia sesión en SMILE usando las credenciales ingresadas
    por el usuario en OpsDesk.

    No utiliza .env ni auth.json.
    """
    config = load_config()

    if not config.smile_url:
        raise ValueError("La URL de SMILE no está configurada.")

    if not username or not password:
        raise ValueError(
            "Debes ingresar usuario y contraseña de SMILE."
        )

    page.goto(
        # Documentos SMILE no usa OPSDESK_SMILE_BASE_URL: siempre va a la
        # dirección configurada (producción).
        config.smile_url,
        wait_until="domcontentloaded",
        timeout=30000,
    )

    if page.locator('a:has-text("Control")').count() > 0:
        print("Sesión activa.")
        return

    print("Iniciando sesión...")

    page.locator('input[name="login"]').fill(username)
    page.locator("#password").fill(password)
    page.locator("#password").press("Enter")

    try:
        page.get_by_role(
            "button",
            name=" Entrar",
        ).nth(1).click(timeout=4000)
    except Exception:
        pass

    aceptar_mensaje_si_aparece(page)

    page.locator(
        'a:has-text("Control")'
    ).first.wait_for(timeout=15000)

    print("Login correcto.")

def obtener_carpeta_visible(page, nombre_carpeta: str):
    """
    Devuelve el locator de la carpeta visible en el área principal de elFinder.
    Si no la encuentra, devuelve None.
    """
    candidatos = [
        page.locator(f'.elfinder-cwd-filename[title="{nombre_carpeta}"]').filter(has_text=nombre_carpeta),
        page.locator(".elfinder-cwd-filename").filter(has_text=nombre_carpeta),
    ]

    for locator in candidatos:
        try:
            cantidad = locator.count()

            for i in range(cantidad):
                item = locator.nth(i)

                if item.is_visible():
                    return item

        except Exception:
            continue

    return None


def existe_carpeta(page, nombre_carpeta: str) -> bool:
    return obtener_carpeta_visible(page, nombre_carpeta) is not None

def esperar_carpeta_visible(page, nombre_carpeta: str, timeout_ms: int = 10000):
    """
    Espera hasta que la carpeta exista y esté visible.
    """
    tiempo_total = 0
    intervalo = 500

    while tiempo_total < timeout_ms:
        if existe_carpeta(page, nombre_carpeta):
            return

        page.wait_for_timeout(intervalo)
        tiempo_total += intervalo

    raise Exception(f"La carpeta {nombre_carpeta} no apareció visible dentro del tiempo esperado.")

def renombrar_carpeta_default(page, nombre_actual: str, nombre_nuevo: str):
    """
    Renombra una carpeta creada por defecto, por ejemplo:
    'Nueva carpeta' -> 'PRUEBA'
    """

    print(f"Intentando renombrar '{nombre_actual}' a '{nombre_nuevo}'...")

    # Seleccionar la carpeta creada por defecto
    try:
        page.get_by_title(nombre_actual).click(timeout=5000)
    except Exception:
        page.locator(".elfinder-cwd-filename").filter(has_text=nombre_actual).first.click(timeout=5000)

    page.wait_for_timeout(500)

    # En elFinder normalmente F2 activa renombrar
    page.keyboard.press("F2")
    page.wait_for_timeout(800)

    page.keyboard.press("Control+A")
    page.keyboard.type(nombre_nuevo)
    page.keyboard.press("Enter")

    page.wait_for_timeout(3000)

    if existe_carpeta(page, nombre_nuevo):
        print(f"Carpeta renombrada correctamente a {nombre_nuevo}.")
        return

    raise Exception(f"No se pudo renombrar '{nombre_actual}' a '{nombre_nuevo}'.")


def crear_carpeta_destino(page, nombre_carpeta: str):
    print(f"No existe {nombre_carpeta}. Creando carpeta...")

    page.locator(".elfinder-button-icon-mkdir").first.click(timeout=5000)

    page.wait_for_timeout(2500)

    # Primer intento: escribir directo si el nombre queda editable
    page.keyboard.press("Control+A")
    page.keyboard.type(nombre_carpeta)
    page.keyboard.press("Enter")

    page.wait_for_timeout(3000)

    if existe_carpeta(page, nombre_carpeta):
        print(f"Carpeta {nombre_carpeta} creada correctamente.")
        return

    # Segundo intento: si quedó como 'Nueva carpeta', renombrarla con F2
    posibles_nombres_default = [
        "Nueva carpeta",
        "NuevaCarpeta",
        "New folder",
    ]

    for nombre_default in posibles_nombres_default:
        carpeta_default = obtener_carpeta_visible(page, nombre_default)

        if carpeta_default is not None:
            print(f"Intentando renombrar '{nombre_default}' a '{nombre_carpeta}'...")

            carpeta_default.click(timeout=5000)
            page.wait_for_timeout(500)

            page.keyboard.press("F2")
            page.wait_for_timeout(800)

            page.keyboard.press("Control+A")
            page.keyboard.type(nombre_carpeta)
            page.keyboard.press("Enter")

            page.wait_for_timeout(3000)

            if existe_carpeta(page, nombre_carpeta):
                print(f"Carpeta {nombre_carpeta} creada y renombrada correctamente.")
                return

    raise Exception(f"No se pudo crear la carpeta {nombre_carpeta}")



def cerrar_dialogos_subida(page):
    """
    Cierra ventanas/modales de subida que hayan quedado abiertos.
    """
    try:
        cierres = page.locator(".ui-dialog-titlebar-close:visible")
        cantidad = cierres.count()

        for i in range(cantidad - 1, -1, -1):
            try:
                cierres.nth(i).click(timeout=1500)
                page.wait_for_timeout(500)
            except Exception:
                pass

    except Exception:
        pass


def abrir_ventana_subida(page):
    """
    Abre la ventana de subida de elFinder si no está abierta.
    """
    try:
        if page.locator(".ui-dialog:visible").filter(has_text="Subir archivos").count() > 0:
            return
    except Exception:
        pass

    print("Abriendo ventana de subida...")
    page.locator(".elfinder-button-icon-upload").first.click(timeout=5000)
    page.wait_for_timeout(1000)


def obtener_titulo_ventana_subida(page) -> str:
    """
    Intenta leer el título de la ventana de subida.
    Ejemplo esperado:
    'Subir archivos - PRUEBA'
    """

    posibles_selectores = [
        ".ui-dialog-title",
        ".elfinder-dialog-title",
        ".ui-dialog-titlebar",
        'div:has-text("Subir archivos")',
        'span:has-text("Subir archivos")',
    ]

    textos = []

    for selector in posibles_selectores:
        try:
            elementos = page.locator(selector)
            cantidad = elementos.count()

            for i in range(cantidad):
                item = elementos.nth(i)

                try:
                    if item.is_visible():
                        texto = item.inner_text(timeout=1000).strip()
                        if texto:
                            textos.append(texto)
                except Exception:
                    pass

        except Exception:
            pass

    texto_final = " | ".join(textos)
    return texto_final


def esperar_documentos_cargado(page):
    """
    Espera a que cargue realmente el módulo Documentos/elFinder.
    Evita que el robot revise mientras todavía está en Datos Generales.
    """

    print("Esperando carga de Documentos...")

    page.locator(".elfinder:visible").first.wait_for(timeout=20000)
    page.locator(".elfinder-button-icon-upload").first.wait_for(timeout=20000)

    page.wait_for_timeout(1500)

    print("Documentos cargado correctamente.")

def obtener_texto_documentos(page) -> str:
    """
    Lee solo el texto visible del administrador de Documentos/elFinder,
    no todo el body de la ficha.
    """

    textos = []

    try:
        texto_elfinder = page.locator(".elfinder:visible").first.inner_text(timeout=3000)
        textos.append(texto_elfinder)
    except Exception:
        pass

    try:
        textos.append(page.url)
    except Exception:
        pass

    return "\n".join(textos)

def ya_estoy_dentro_de_carpeta_destino(page, nombre_carpeta: str) -> bool:
    """
    Detecta si ya estamos dentro de la carpeta destino.

    Usa dos señales:
    1. Texto visible tipo: 114591\\PRUEBA
    2. URL hash de elFinder, por ejemplo PRUEBA codificado como UFJVRUJB
    """

    texto = obtener_texto_documentos(page)
    texto_resumen = texto.replace("\n", " | ")

    print(f"Texto/ruta detectada en documentos: {texto_resumen[-500:]}")

    patron_ruta = rf"\\\s*{re.escape(nombre_carpeta)}\b"

    if re.search(patron_ruta, texto, re.IGNORECASE):
        print(f"Ya estoy dentro de la carpeta {nombre_carpeta}.")
        return True

    try:
        nombre_codificado = base64.b64encode(nombre_carpeta.encode("utf-8")).decode("utf-8")

        if nombre_codificado in page.url:
            print(f"Ya estoy dentro de la carpeta {nombre_carpeta} según la URL.")
            return True
    except Exception:
        pass

    return False

def abrir_o_crear_carpeta_destino(page, nombre_carpeta: str) -> bool:
    """
    Deja al robot dentro de la carpeta destino.

    Casos:
    1. Si Documentos ya abrió dentro de PRUEBA, no crea nada.
    2. Si está en raíz y ve PRUEBA, la abre.
    3. Si está en raíz y no existe PRUEBA, la crea y la abre.

    Retorna False para que la función de subida abra la ventana de subida normalmente.
    """

    print(f"Verificando carpeta destino {nombre_carpeta}...")

    # Caso 1: ya estamos dentro de PRUEBA
    if ya_estoy_dentro_de_carpeta_destino(page, nombre_carpeta):
        return False

    # Caso 2: estamos en raíz y la carpeta PRUEBA está visible
    carpeta = obtener_carpeta_visible(page, nombre_carpeta)

    if carpeta is not None:
        print(f"Abriendo carpeta {nombre_carpeta}...")
        carpeta.dblclick(timeout=10000)
        page.wait_for_timeout(1500)
        print(f"Dentro de carpeta {nombre_carpeta}.")
        return False

    # Caso 3: no existe visible, crear carpeta
    crear_carpeta_destino(page, nombre_carpeta)

    carpeta = obtener_carpeta_visible(page, nombre_carpeta)

    if carpeta is None:
        raise Exception(f"No se encontró la carpeta {nombre_carpeta} después de crearla.")

    print(f"Abriendo carpeta {nombre_carpeta}...")
    carpeta.dblclick(timeout=10000)
    page.wait_for_timeout(1500)
    print(f"Dentro de carpeta {nombre_carpeta}.")
    return False


def resolver_conflicto_nombre_si_aparece(page):
    try:
        page.get_by_text("Existe un archivo llamado").wait_for(timeout=4000)

        print("Archivo repetido detectado. Usando Copia de seguridad...")

        page.locator("button:visible").filter(has_text="Copia de seguridad").first.click(timeout=5000)

        page.wait_for_timeout(4000)
        print("Copia de seguridad seleccionada.")
        return True

    except Exception:
        return False


def subir_pdf_en_carpeta_actual(page, archivo_pdf: Path, ventana_subida_abierta: bool = False):
    print(f"Subiendo archivo: {archivo_pdf.name}")

    if not ventana_subida_abierta:
        abrir_ventana_subida(page)

    inputs = page.locator('input[type="file"]')
    cantidad_inputs = inputs.count()

    if cantidad_inputs == 0:
        raise Exception("No se encontró input para subir archivo.")

    for i in range(cantidad_inputs):
        input_actual = inputs.nth(i)

        webkitdirectory = input_actual.get_attribute("webkitdirectory")
        directory = input_actual.get_attribute("directory")

        if webkitdirectory is not None or directory is not None:
            continue

        input_actual.set_input_files(str(archivo_pdf))
        print("Archivo seleccionado.")

        page.wait_for_timeout(2500)
        resolver_conflicto_nombre_si_aparece(page)
        page.wait_for_timeout(6000)

        print("Archivo enviado a SMILE.")
        return

    raise Exception("No se encontró input válido para subir PDF.")


def volver_inicio(page):
    """
    Vuelve al inicio de SMILE después de procesar un documento.
    Intenta cerrar modales y luego presionar el botón Inicio visible.
    """

    print("Volviendo a Inicio...")

    # Cerrar ventanas/modales si quedaron abiertas
    for _ in range(3):
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
        except Exception:
            pass

    try:
        cierres = page.locator(".ui-dialog-titlebar-close:visible")
        cantidad = cierres.count()

        for i in range(cantidad - 1, -1, -1):
            try:
                cierres.nth(i).click(timeout=1500)
                page.wait_for_timeout(500)
            except Exception:
                pass
    except Exception:
        pass

    # Intentar hacer clic en Inicio visible. Usamos last/visible porque hay más de un "Inicio".
    selectores_inicio = [
        'a.btn:has-text("Inicio")',
        'a:has-text("Inicio")',
        'button:has-text("Inicio")',
        'text=Inicio',
    ]

    for selector in selectores_inicio:
        try:
            elementos = page.locator(selector)
            cantidad = elementos.count()

            for i in range(cantidad - 1, -1, -1):
                elemento = elementos.nth(i)

                if elemento.is_visible():
                    elemento.click(timeout=5000)
                    page.wait_for_timeout(1500)

                    page.locator('a:has-text("Control")').first.wait_for(timeout=10000)

                    print("Volví al inicio correctamente.")
                    return

        except Exception:
            continue

    raise Exception("No se pudo volver a Inicio con los selectores disponibles.")


def volver_a_raiz_documentos(page, nombre_carpeta: str):
    """
    Después de subir el PDF, vuelve desde la carpeta destino a la raíz
    del administrador de documentos del paciente.
    Ejemplo:
    114591\\PRUEBA -> 114591
    """

    print("Volviendo a la raíz de Documentos...")

    # Cerrar ventana de subida si quedó abierta
    cerrar_dialogos_subida(page)

    page.wait_for_timeout(800)

    texto = obtener_texto_documentos(page)

    # Si no estamos dentro de la carpeta destino, no hacemos nada.
    patron_ruta = rf"\\\s*{re.escape(nombre_carpeta)}\b"

    if not re.search(patron_ruta, texto, re.IGNORECASE):
        print("Ya estoy en raíz o fuera de la carpeta destino.")
        return

    # Botón subir nivel / carpeta padre de elFinder
    posibles_botones_subir_nivel = [
        ".elfinder-button-icon-up",
        '[title="Subir nivel"]',
        '[title="Carpeta padre"]',
        '[title="Parent folder"]',
        '[title="Up"]',
    ]

    for selector in posibles_botones_subir_nivel:
        try:
            print(f"Probando volver a raíz con: {selector}")
            page.locator(selector).first.click(timeout=5000)
            page.wait_for_timeout(1500)

            texto_despues = obtener_texto_documentos(page)

            if not re.search(patron_ruta, texto_despues, re.IGNORECASE):
                print("Volví a la raíz de Documentos correctamente.")
                return

        except Exception:
            continue

    raise Exception("No se pudo volver a la raíz de Documentos.")


def ir_a_documentos_y_subir_pdf(page, context, codigo: str, archivo_pdf: Path):
    print("Entrando a Control...")
    page.locator('a:has-text("Control")').first.click(timeout=15000)

    print("Buscando paciente:", codigo)
    page.locator("#codigopaciente").fill(codigo)
    page.get_by_role("button", name="Buscar").click()

    print("Entrando a ficha...")
    page.locator("td:nth-child(10)").click(timeout=12000)

    try:
        page.locator("button:visible").filter(has_text="Enterado").first.click(timeout=2500)
        print("Enterado presionado.")
    except Exception:
        pass

    print("Entrando a Documentos...")
    page.locator("a").filter(has_text="Documentos").nth(1).click(timeout=12000)

    esperar_documentos_cargado(page)

    config = load_config()

    ventana_subida_abierta = abrir_o_crear_carpeta_destino(
        page,
        config.target_folder,
    )

    subir_pdf_en_carpeta_actual(
        page,
        archivo_pdf,
        ventana_subida_abierta,
    )

    volver_a_raiz_documentos(
        page,
        config.target_folder,
    )


def procesar_documentos(
    username: str,
    password: str,
    progress_callback=None,
):
    """
    Ejecuta la automatización completa de documentos SMILE.

    Las credenciales son entregadas por OpsDesk y se utilizan
    solamente durante esta ejecución.

    progress_callback, si se entrega, recibe diccionarios con:
        mensaje
        actual
        total
        procesados
        errores
        omitidos

    Retorna un resumen de la ejecución.
    """
    config = load_config()

    config.pending_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    config.processed_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    config.error_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    config.log_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    archivos_pdf = obtener_pdfs_pendientes()

    resultado = {
        "total": len(archivos_pdf),
        "procesados": 0,
        "errores": 0,
        "omitidos": 0,
    }

    def informar(mensaje: str, actual: int = 0):
        print(mensaje)

        if progress_callback is not None:
            progress_callback(
                {
                    "mensaje": mensaje,
                    "actual": actual,
                    "total": len(archivos_pdf),
                    "procesados": resultado["procesados"],
                    "errores": resultado["errores"],
                    "omitidos": resultado["omitidos"],
                }
            )

    if not archivos_pdf:
        informar("No hay archivos PDF en Pendientes.")
        return resultado

    informar(
        f"Archivos encontrados en Pendientes: {len(archivos_pdf)}"
    )
    informar(f"Carpeta destino: {config.target_folder}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        try:
            # Sesión nueva en cada ejecución.
            # No se reutiliza auth.json.
            context = browser.new_context()
            page = context.new_page()

            login_si_es_necesario(
                page,
                username,
                password,
            )

            for index, archivo_pdf in enumerate(
                archivos_pdf,
                start=1,
            ):
                informar(
                    (
                        f"Procesando archivo {index} de "
                        f"{len(archivos_pdf)}: "
                        f"{archivo_pdf.name}"
                    ),
                    index,
                )

                if not archivo_pdf.exists():
                    resultado["omitidos"] += 1
                    informar(
                        (
                            f"El archivo {archivo_pdf.name} "
                            "ya no existe. Se omite."
                        ),
                        index,
                    )
                    continue

                codigo = extraer_codigo(
                    archivo_pdf.name
                )

                if not codigo:
                    escribir_log(
                        archivo=archivo_pdf.name,
                        codigo="",
                        estado="ERROR",
                        observacion=(
                            "No se pudo extraer código "
                            "desde el nombre"
                        ),
                    )

                    mover_archivo(
                        archivo_pdf,
                        config.error_dir,
                    )

                    resultado["errores"] += 1

                    informar(
                        (
                            "No se pudo extraer código desde: "
                            f"{archivo_pdf.name}"
                        ),
                        index,
                    )
                    continue

                informar(
                    f"Código detectado: {codigo}",
                    index,
                )

                try:
                    # Se conserva el recorrido funcional del robot original:
                    # Control -> ficha -> Documentos -> ADITAMENTOS ->
                    # subida -> resolución de duplicados -> raíz.
                    ir_a_documentos_y_subir_pdf(
                        page,
                        context,
                        codigo,
                        archivo_pdf,
                    )

                    escribir_log(
                        archivo=archivo_pdf.name,
                        codigo=codigo,
                        estado="OK",
                        observacion=(
                            "PDF cargado automáticamente en SMILE"
                        ),
                    )

                    mover_archivo(
                        archivo_pdf,
                        config.processed_dir,
                    )

                    resultado["procesados"] += 1

                    try:
                        volver_inicio(page)
                    except Exception:
                        informar(
                            (
                                "El PDF se cargó, pero no se pudo "
                                "volver a Inicio automáticamente."
                            ),
                            index,
                        )

                    informar(
                        (
                            f"Archivo {archivo_pdf.name} "
                            "procesado correctamente."
                        ),
                        index,
                    )

                except PlaywrightTimeoutError as exc:
                    print(exc)

                    escribir_log(
                        archivo=archivo_pdf.name,
                        codigo=codigo,
                        estado="ERROR",
                        observacion="Timeout esperando elemento",
                    )

                    if archivo_pdf.exists():
                        mover_archivo(
                            archivo_pdf,
                            config.error_dir,
                        )

                    resultado["errores"] += 1

                    try:
                        volver_inicio(page)
                    except Exception:
                        pass

                    informar(
                        (
                            "Error de espera en SMILE procesando "
                            f"{archivo_pdf.name}."
                        ),
                        index,
                    )

                except Exception as exc:
                    print(exc)

                    escribir_log(
                        archivo=archivo_pdf.name,
                        codigo=codigo,
                        estado="ERROR",
                        observacion=str(exc),
                    )

                    if archivo_pdf.exists():
                        mover_archivo(
                            archivo_pdf,
                            config.error_dir,
                        )

                    resultado["errores"] += 1

                    try:
                        volver_inicio(page)
                    except Exception:
                        pass

                    informar(
                        (
                            f"Error procesando "
                            f"{archivo_pdf.name}: {exc}"
                        ),
                        index,
                    )

        finally:
            browser.close()

    informar("Proceso terminado.")

    return resultado
