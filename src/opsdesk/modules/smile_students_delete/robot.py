"""Inactiva alumnos en SMILE Administrador (Seguridad → Alumnos).

(El módulo conserva el nombre interno smile_students_delete, pero NO
elimina: desmarca "Activo" en la ficha del alumno.)

Cómo funciona la página de SMILE (revisado en el sitio):
  - Listado: buscador input#_txtBuscar (busca en el servidor vía
    fetch_alumnos, solo al teclear). Cada fila es tr#fila_<CODIGO>, con un
    radio input#seleccion_<CODIGO> y la celda .claveusuario (RUT sin puntos
    ni guion). El listado muestra solo alumnos activos.
  - "Modificar" abre alumnos/modificar/<CODIGO>: formulario #editar con
    input#ACTIVO (checkbox oculto, se marca con label[for=ACTIVO]),
    input[name=CLAVEUSUARIO] (solo lectura) y botón "Guardar" que envía el
    formulario.

Por seguridad solo se modifica cuando hay exactamente UNA fila activa cuyo
RUT coincide exactamente, y la ficha abierta tiene esa misma CLAVE. Después
se vuelve a buscar: si el alumno sigue entre los activos, se marca ERROR.
"""

from __future__ import annotations

import csv
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from modules.smile_students.robot import (
    clave_normalizada,
    login_si_es_necesario,
    mover_sin_sobrescribir,
    volver_al_listado,
)
from modules.smile_students_delete.automation import (
    analyze_excel,
    select_latest_file,
    list_xlsx,
)
from modules.smile_students_delete.config import load_config


INACTIVADO = "INACTIVADO"
NO_ENCONTRADO = "NO_ENCONTRADO"
OMITIDO = "OMITIDO"
ERROR = "ERROR"

FILAS_JS = """
rows => rows.map(row => {
    const cells = [...row.querySelectorAll('td')].map(td => td.innerText.trim());
    const clave = row.querySelector('.claveusuario');
    return {
        id: row.id,
        clave: clave ? clave.innerText.trim() : '',
        paterno: cells[2] || '',
        materno: cells[3] || '',
        nombre: cells[4] || '',
    };
})
"""


BUSQUEDA_LISTA_JS = """
rut => {
    const input = document.querySelector('#_txtBuscar');
    if (!input || input.value.trim().toUpperCase() !== rut) return false;
    const rows = [...document.querySelectorAll("tr[id^='fila_']")];
    return rows.every(row => row.innerText.toUpperCase().includes(rut));
}
"""


# ============================================================
# LOG
# ============================================================

LOG_HEADERS = [
    "fecha",
    "archivo",
    "fila_excel",
    "rut",
    "codigo_smile",
    "nombre_en_smile",
    "estado",
    "observacion",
]


def crear_log(config=None) -> Path:
    config = config or load_config()
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"inactivacion_alumnos_{marca}.csv"


def escribir_log(
    log_path: Path,
    archivo: str,
    fila: int,
    rut: str,
    codigo: str,
    nombre: str,
    estado: str,
    observacion: str,
) -> None:
    existe = log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")
        if not existe:
            writer.writerow(LOG_HEADERS)
        writer.writerow(
            [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                archivo,
                fila,
                rut,
                codigo,
                nombre,
                estado,
                observacion,
            ]
        )


# ============================================================
# BÚSQUEDA E INACTIVACIÓN
# ============================================================


def nombre_desde_fila(fila: dict) -> str:
    partes = (fila.get("nombre", ""), fila.get("paterno", ""), fila.get("materno", ""))
    return " ".join(parte for parte in partes if parte).strip()


def filas_por_rut(filas: list[dict], rut: str) -> list[dict]:
    """Filas cuyo RUT (celda .claveusuario) coincide exactamente."""
    return [
        fila
        for fila in filas
        if fila.get("id", "").startswith("fila_")
        and clave_normalizada(fila.get("clave", "")) == rut
    ]


def leer_filas(page: Page) -> list[dict]:
    return page.locator("tr[id^='fila_']").evaluate_all(FILAS_JS)


def buscar_por_rut(page: Page, rut: str) -> list[dict]:
    buscador = page.locator("#_txtBuscar")
    buscador.wait_for(state="visible", timeout=15000)

    # SMILE no filtra cuando el texto se pega de una vez (fill); solo busca
    # al soltar una tecla. A mano se arregla con un espacio y borrándolo,
    # pero eso dispara DOS búsquedas ("RUT " y "RUT") y la más lenta puede
    # pisar a la otra. Por eso se pega el RUT sin el último carácter y ese
    # último se teclea: una sola búsqueda, con el RUT completo.
    es_busqueda = lambda respuesta: "fetch_alumnos" in respuesta.url
    buscador.click(timeout=5000)
    buscador.fill(rut[:-1])
    try:
        with page.expect_response(es_busqueda, timeout=8000):
            buscador.press(rut[-1])
        page.wait_for_timeout(500)
    except Exception:
        # Respaldo: el truco manual del espacio. Se espera más para que la
        # búsqueda con espacio no pise a la buena.
        with page.expect_response(es_busqueda, timeout=15000):
            buscador.press("Space")
            page.wait_for_timeout(150)
            buscador.press("Backspace")
        page.wait_for_timeout(2500)

    # Espera a que la tabla muestre el resultado de ESTA búsqueda.
    try:
        page.wait_for_function(
            BUSQUEDA_LISTA_JS,
            arg=rut,
            timeout=10000,
        )
    except Exception:
        raise RuntimeError(
            "La búsqueda en SMILE no terminó; no se modificó nada para este RUT."
        )
    return filas_por_rut(leer_filas(page), rut)


def cerrar_mensaje_si_aparece(page: Page, timeout: int = 2500) -> str:
    """Si SMILE muestra un mensaje modal, lo lee y presiona Aceptar."""
    try:
        modal = page.locator(".modal:visible").last
        modal.wait_for(state="visible", timeout=timeout)
    except Exception:
        return ""
    texto = ""
    try:
        texto = modal.inner_text(timeout=2000).replace("\n", " ").strip()
        modal.locator("button:visible").filter(has_text="Aceptar").first.click(
            timeout=3000
        )
        page.wait_for_timeout(500)
    except Exception:
        pass
    return texto


def boton_smile(page: Page, funcion: str, texto: str):
    """Botón de SMILE por la función que ejecuta (onclick="modificar();").

    Los botones azules llevan un ícono antes del texto, por lo que buscar
    el nombre exacto ("Modificar") falla. La función del onclick no cambia.
    """
    por_funcion = page.locator(f'button[onclick^="{funcion}("]:visible')
    if por_funcion.count():
        return por_funcion.first
    return page.get_by_role("button", name=re.compile(texto, re.I)).first


def seleccionar_fila(page: Page, codigo: str) -> None:
    """Marca el botón azul de la fila.

    SMILE oculta el radio real (input#seleccion_<CODIGO>) y dibuja encima
    un cuadro azul que es su <label>. Se hace clic en ese cuadro, como una
    persona; si no existe, se dispara el clic directamente sobre el radio.
    """
    leer = "() => String(window.seleccion || '')"
    etiqueta = page.locator(f'label[for="seleccion_{codigo}"]')
    try:
        if etiqueta.count():
            etiqueta.first.click(timeout=5000)
            if page.evaluate(leer) == codigo:
                return
    except Exception:
        pass
    page.locator(f"#seleccion_{codigo}").dispatch_event("click")


def inactivar_alumno(page: Page, codigo: str, rut: str) -> str:
    """Selecciona la fila, abre Modificar, desmarca Activo y guarda."""
    seleccionar_fila(page, codigo)
    seleccion = page.evaluate("() => String(window.seleccion || '')")
    if seleccion != codigo:
        raise RuntimeError(
            f"SMILE no quedó con el alumno {codigo} seleccionado "
            f"(seleccionado: {seleccion or 'ninguno'})."
        )

    boton_smile(page, "modificar", "Modificar").click(timeout=5000)
    page.wait_for_url(f"**/modificar/{codigo}", timeout=15000)
    page.locator("form#editar").wait_for(state="visible", timeout=15000)

    clave = page.locator('input[name="CLAVEUSUARIO"]').input_value(timeout=5000)
    if clave_normalizada(clave) != rut:
        raise RuntimeError(
            f"La ficha abierta tiene la clave {clave}, no {rut}; no se guardó nada."
        )

    activo = page.locator("#ACTIVO")
    if not activo.is_checked():
        raise RuntimeError("La ficha ya figura como inactiva; no se guardó nada.")

    page.locator('label[for="ACTIVO"]').click(timeout=5000)
    if activo.is_checked():
        raise RuntimeError("No se pudo desmarcar la casilla Activo; no se guardó nada.")

    with page.expect_navigation(wait_until="domcontentloaded", timeout=20000):
        boton_smile(page, "guardar", "Guardar").click(timeout=5000)

    mensaje = cerrar_mensaje_si_aparece(page)
    if "ERROR" in mensaje.upper():
        raise RuntimeError(f"SMILE respondió: {mensaje}")
    return f"Inactivado. Mensaje SMILE: {mensaje}" if mensaje else "Inactivado."


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_inactivaciones(
    username: str,
    password: str,
    excel_path=None,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_config()

    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE Administrador.")

    for directorio in (
        config.input_dir,
        config.processed_dir,
        config.error_dir,
        config.log_dir,
    ):
        directorio.mkdir(parents=True, exist_ok=True)

    excel_path = Path(excel_path) if excel_path else select_latest_file(
        list_xlsx(config.input_dir)
    )
    if excel_path is None or not excel_path.is_file():
        raise ValueError("No hay archivos Excel pendientes en Entrada.")

    analisis = analyze_excel(excel_path)
    if analisis.get("error") and not analisis["records"]:
        raise ValueError(analisis["error"])
    registros = analisis["records"]
    if not registros:
        raise ValueError("El Excel no contiene RUT válidos para inactivar.")

    log_path = crear_log(config)
    for problema in analisis["issues"]:
        escribir_log(
            log_path,
            excel_path.name,
            problema["row"],
            problema["rut"],
            "",
            "",
            OMITIDO,
            problema["problem"],
        )

    total = len(registros)
    inactivados = 0
    no_encontrados = 0
    errores = 0
    omitidos = len(analisis["issues"])

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback(
                {
                    "actual": actual,
                    "total": total,
                    "inactivados": inactivados,
                    "no_encontrados": no_encontrados,
                    "errores": errores,
                    "mensaje": mensaje,
                }
            )

    print(f"\nArchivo: {excel_path.name}")
    print(f"RUT a inactivar: {total}")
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

            for indice, registro in enumerate(registros, start=1):
                rut = registro["rut"]
                fila_excel = registro["row"]
                codigo = ""
                nombre = ""
                reportar(indice - 1, f"Inactivando alumno {indice} de {total}")
                print(f"\nProcesando {indice} de {total}: {rut}")

                try:
                    volver_al_listado(page, config.admin_url)
                    coincidencias = buscar_por_rut(page, rut)

                    if not coincidencias:
                        no_encontrados += 1
                        escribir_log(
                            log_path, excel_path.name, fila_excel, rut, "", "",
                            NO_ENCONTRADO,
                            "No hay un alumno activo con ese RUT en SMILE (no existe o ya está inactivo).",
                        )
                    elif len(coincidencias) > 1:
                        errores += 1
                        codigos = ", ".join(
                            fila["id"].removeprefix("fila_") for fila in coincidencias
                        )
                        escribir_log(
                            log_path, excel_path.name, fila_excel, rut, codigos, "",
                            ERROR,
                            f"El RUT aparece {len(coincidencias)} veces en SMILE; "
                            "no se modificó ninguno. Revísalo a mano.",
                        )
                    else:
                        fila = coincidencias[0]
                        codigo = fila["id"].removeprefix("fila_")
                        nombre = nombre_desde_fila(fila)
                        observacion = inactivar_alumno(page, codigo, rut)

                        # Comprobación: ya no debe aparecer entre los activos.
                        page.goto(config.admin_url, wait_until="domcontentloaded")
                        if any(
                            fila["id"] == f"fila_{codigo}"
                            for fila in buscar_por_rut(page, rut)
                        ):
                            raise RuntimeError(
                                "Después de guardar, SMILE sigue mostrando al "
                                "alumno como activo."
                            )
                        inactivados += 1
                        print(f"Inactivado: {nombre} ({codigo})")
                        escribir_log(
                            log_path, excel_path.name, fila_excel, rut, codigo,
                            nombre, INACTIVADO, observacion,
                        )

                except Exception as error:
                    errores += 1
                    mensaje_error = str(error).replace("\n", " ").strip()
                    print(f"ERROR inactivando {rut}: {mensaje_error}")
                    captura = (
                        config.error_dir
                        / f"error_inactivar_{rut}_{int(time.time())}.png"
                    )
                    try:
                        page.screenshot(path=str(captura), full_page=True)
                    except Exception:
                        pass
                    escribir_log(
                        log_path, excel_path.name, fila_excel, rut, codigo,
                        nombre, ERROR, mensaje_error,
                    )
                    try:
                        page.goto(config.admin_url, wait_until="domcontentloaded")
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

                reportar(indice, f"Procesado {indice} de {total}")

        finally:
            browser.close()

    archivo_procesado = None
    if errores == 0:
        archivo_procesado = mover_sin_sobrescribir(excel_path, config.processed_dir)
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print(
            "El Excel se mantiene en Entrada porque hubo errores. "
            "Al repetirlo, los ya inactivados aparecerán como no encontrados."
        )

    return {
        "total": total,
        "inactivados": inactivados,
        "no_encontrados": no_encontrados,
        "omitidos": omitidos,
        "errores": errores,
        "archivo": str(excel_path),
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }
