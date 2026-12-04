"""Desasigna pacientes en SMILE Control: elimina todas sus asignaciones.

Cómo funciona SMILE (revisado en el sitio):
  - Control (index.php/control): formulario #consulta con input#codigopaciente
    y botón "Buscar" (envía el formulario y recarga la página).
  - Cada paciente encontrado tiene un radio oculto input[name=lista]
    con id PAC_<CODIGO> y value <CODIGO>; lo que se ve es su
    label[for=PAC_<CODIGO>] (cuadro azul). Al marcarlo SMILE fija la
    variable `estatus` ("1" = activo).
  - Botón "Asignaciones" (onclick="asignaciones();") → solo con el
    paciente activo → control/ir/asignaciones/<CODIGO>.
  - Asignaciones: tabla #table, cada fila tr.draggable-element con
    data-codigopaciente / data-codigoalumno / data-codigogrupo /
    data-consecutivo y, en una columna oculta, un checkbox con
    data-estatus ("0" = ALTA, no se puede eliminar).
    Al hacer clic en la fila queda gris (clase row-selected) y se marca
    su checkbox. "Eliminar" (onclick="eliminar();") envía #form1 y la
    página se recarga, sin mensaje de éxito.

Por eso, después de cada Eliminar el robot comprueba en la página
recargada que esa asignación ya no está.
"""

from __future__ import annotations

import csv
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from modules.smile_students.robot import mover_sin_sobrescribir
from modules.smile_unassign.automation import analyze_excel, list_xlsx, select_latest_file
from modules.smile_unassign.config import load_config


DESASIGNADO = "DESASIGNADO"
SIN_ASIGNACIONES = "SIN_ASIGNACIONES"
NO_ENCONTRADO = "NO_ENCONTRADO"
EN_ALTA = "EN_ALTA"
OMITIDO = "OMITIDO"
ERROR = "ERROR"

FILAS_ASIGNACIONES_JS = """
rows => rows.map(row => {
    const cells = [...row.children].map(td => td.innerText.trim());
    const check = row.querySelector('input[type=checkbox]');
    return {
        id: row.id,
        paciente: row.dataset.codigopaciente || '',
        alumno_codigo: row.dataset.codigoalumno || '',
        grupo: row.dataset.codigogrupo || '',
        consecutivo: row.dataset.consecutivo || '',
        asignatura: (cells[1] || '').replace(/\\s+/g, ' '),
        alumno: (cells[2] || '').replace(/\\s+/g, ' '),
        estado: cells[5] || '',
        fecha: cells[6] || '',
        estatus: check ? (check.getAttribute('data-estatus') || '') : '',
        tiene_check: !!check,
    };
})
"""


# ============================================================
# LOG
# ============================================================

LOG_HEADERS = [
    "fecha",
    "archivo",
    "fila_excel",
    "codigo_paciente",
    "asignatura",
    "alumno",
    "fecha_asignacion",
    "estado",
    "observacion",
]


def crear_log(config=None) -> Path:
    config = config or load_config()
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"desasignacion_pacientes_{marca}.csv"


def escribir_log(log_path, archivo, fila, codigo, asignatura, alumno, fecha_asig, estado, observacion):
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
                codigo,
                asignatura,
                alumno,
                fecha_asig,
                estado,
                observacion,
            ]
        )


# ============================================================
# NAVEGACIÓN
# ============================================================


def aceptar_mensaje_si_aparece(page: Page, timeout: int = 1500) -> str:
    """Lee y cierra un mensaje modal de SMILE si hay uno visible."""
    try:
        modal = page.locator(".modal:visible").last
        modal.wait_for(state="visible", timeout=timeout)
    except Exception:
        return ""
    texto = ""
    try:
        texto = modal.inner_text(timeout=2000).replace("\n", " ").strip()
        botones = modal.locator("button:visible")
        for nombre in ("Aceptar", "Enterado", "Cerrar"):
            boton = botones.filter(has_text=nombre)
            if boton.count():
                boton.first.click(timeout=3000)
                break
        page.wait_for_timeout(400)
    except Exception:
        pass
    return texto


def login_si_es_necesario(page: Page, username: str, password: str, config) -> None:
    page.goto(config.login_url, wait_until="domcontentloaded", timeout=30000)
    if page.locator('a:has-text("Control")').count() > 0:
        print("Sesión activa.")
        return

    print("Iniciando sesión en SMILE...")
    page.locator('input[name="login"]').fill(username)
    page.locator("#password").fill(password)
    page.locator("#password").press("Enter")
    try:
        page.get_by_role("button", name=re.compile("Entrar")).nth(1).click(timeout=4000)
    except Exception:
        pass
    aceptar_mensaje_si_aparece(page, timeout=2500)
    try:
        page.locator('a:has-text("Control")').first.wait_for(timeout=15000)
    except Exception:
        raise RuntimeError(
            "No fue posible iniciar sesión en SMILE. Revisa usuario y contraseña."
        )
    print("Login correcto.")


def boton_por_funcion(page: Page, funcion: str):
    return page.locator(f'button[onclick^="{funcion}("]:visible').first


def ir_a_control(page: Page, config) -> None:
    enlace = page.locator('a:has-text("Control")')
    if enlace.count():
        enlace.first.click(timeout=15000)
    else:
        page.goto(config.control_url, wait_until="domcontentloaded", timeout=30000)
    page.locator("#codigopaciente").wait_for(state="visible", timeout=15000)


def buscar_paciente(page: Page, codigo: str) -> bool:
    """Busca por código. True si aparece exactamente ese paciente."""
    page.locator("#codigopaciente").fill(codigo)
    with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
        page.locator("form#consulta").get_by_role(
            "button", name=re.compile(r"Buscar")
        ).first.click(timeout=5000)
    page.wait_for_timeout(300)
    return page.locator(f'input[name="lista"][value="{codigo}"]').count() == 1


def seleccionar_paciente(page: Page, codigo: str) -> str:
    """Marca el cuadro azul del paciente. Devuelve el estatus ("1" = activo)."""
    radio = page.locator(f'input[name="lista"][value="{codigo}"]')
    etiqueta = page.locator(f'label[for="PAC_{codigo}"]')
    if etiqueta.count():
        etiqueta.first.click(timeout=5000)
    if not radio.is_checked():
        radio.dispatch_event("click")
    if not radio.is_checked():
        raise RuntimeError("No se pudo marcar al paciente en Control.")
    return page.evaluate("() => typeof estatus === 'undefined' ? '' : String(estatus)")


def abrir_asignaciones(page: Page, codigo: str) -> None:
    boton_por_funcion(page, "asignaciones").click(timeout=5000)
    try:
        page.wait_for_url(re.compile(r"/asignaciones"), timeout=15000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        raise RuntimeError(
            f"No se abrió Asignaciones. {mensaje}".strip()
        )
    page.locator("#table").wait_for(state="attached", timeout=15000)
    if f"/{codigo}" not in page.url and f"={codigo}" not in page.url:
        raise RuntimeError(f"Se abrió Asignaciones de otro paciente ({page.url}).")


def reabrir_asignaciones(page: Page, config, codigo: str) -> None:
    """Vuelve a abrir Asignaciones con una dirección normal (GET).

    Nunca se usa page.reload(): si lo último fue Asignar o Eliminar (un
    formulario enviado), recargar lo REENVÍA y repetiría la acción.
    """
    page.goto(
        f"{config.control_url.rstrip('/')}/ir/asignaciones/{codigo}",
        wait_until="domcontentloaded",
        timeout=30000,
    )
    page.locator("#table").wait_for(state="attached", timeout=15000)


def leer_asignaciones(page: Page) -> list[dict]:
    return page.locator("#table tbody tr.draggable-element").evaluate_all(
        FILAS_ASIGNACIONES_JS
    )


def firma(fila: dict) -> tuple:
    return (fila["grupo"], fila["alumno_codigo"], fila["asignatura"], fila["fecha"])


def eliminar_asignacion(page: Page, fila: dict) -> None:
    """Selecciona la fila (queda gris) y presiona Eliminar."""
    selector_fila = f'#table tbody tr.draggable-element[id="{fila["id"]}"]'
    fila_loc = page.locator(selector_fila)
    if fila_loc.count() != 1:
        raise RuntimeError("No se encontró la fila de la asignación en la tabla.")

    # Clic en la celda ASIGNATURA (no en el botón VER).
    fila_loc.locator("td").nth(1).click(timeout=5000)
    page.wait_for_timeout(300)

    marcada = fila_loc.locator("input[type=checkbox]")
    if not marcada.is_checked():
        etiqueta = fila_loc.locator("label").first
        if etiqueta.count():
            etiqueta.dispatch_event("click")
            page.wait_for_timeout(300)
    if not marcada.is_checked():
        raise RuntimeError("No se pudo seleccionar la asignación.")

    marcadas = page.locator("#table tbody input[type=checkbox]:checked").count()
    if marcadas != 1:
        raise RuntimeError(
            f"Hay {marcadas} asignaciones marcadas; se esperaba solo una. No se eliminó nada."
        )

    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=20000):
            boton_por_funcion(page, "eliminar").click(timeout=5000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        raise RuntimeError(
            f"SMILE no eliminó la asignación. {mensaje}".strip()
        )
    page.locator("#table").wait_for(state="attached", timeout=15000)
    aceptar_mensaje_si_aparece(page, timeout=800)


def desasignar_paciente(page: Page, codigo: str, registrar, config) -> dict:
    """Elimina todas las asignaciones posibles del paciente abierto."""
    resultado = {"eliminadas": 0, "en_alta": 0, "errores": 0}
    filas = leer_asignaciones(page)
    if not filas:
        registrar("", "", "", SIN_ASIGNACIONES, "El paciente no tiene asignaciones.")
        return resultado

    omitidas = set()
    for _ in range(len(filas) + 3):
        filas = leer_asignaciones(page)
        pendientes = [
            fila for fila in filas
            if fila["tiene_check"] and fila["estatus"] != "0" and firma(fila) not in omitidas
        ]
        if not pendientes:
            break
        fila = pendientes[0]
        antes = sum(1 for f in filas if firma(f) == firma(fila))
        try:
            eliminar_asignacion(page, fila)
            despues = sum(1 for f in leer_asignaciones(page) if firma(f) == firma(fila))
            if despues >= antes:
                raise RuntimeError(
                    "Después de Eliminar, la asignación sigue en la tabla."
                )
            resultado["eliminadas"] += 1
            registrar(fila["asignatura"], fila["alumno"], fila["fecha"], DESASIGNADO, "Eliminada.")
        except Exception as error:
            resultado["errores"] += 1
            omitidas.add(firma(fila))
            registrar(
                fila["asignatura"], fila["alumno"], fila["fecha"], ERROR,
                str(error).replace("\n", " ").strip(),
            )
            reabrir_asignaciones(page, config, codigo)

    for fila in leer_asignaciones(page):
        if fila["estatus"] == "0":
            resultado["en_alta"] += 1
            registrar(
                fila["asignatura"], fila["alumno"], fila["fecha"], EN_ALTA,
                "Asignación en estado ALTA: SMILE no permite eliminarla.",
            )
    return resultado


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_desasignaciones(
    username: str,
    password: str,
    excel_path=None,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_config()

    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE.")

    for directorio in (config.input_dir, config.processed_dir, config.error_dir, config.log_dir):
        directorio.mkdir(parents=True, exist_ok=True)

    excel_path = Path(excel_path) if excel_path else select_latest_file(list_xlsx(config.input_dir))
    if excel_path is None or not excel_path.is_file():
        raise ValueError("No hay archivos Excel pendientes en Entrada.")

    analisis = analyze_excel(excel_path)
    if analisis.get("error") and not analisis["records"]:
        raise ValueError(analisis["error"])
    registros = analisis["records"]
    if not registros:
        raise ValueError("El Excel no contiene códigos de paciente válidos.")

    log_path = crear_log(config)
    for problema in analisis["issues"]:
        escribir_log(log_path, excel_path.name, problema["row"], problema["code"], "", "", "", OMITIDO, problema["problem"])

    total = len(registros)
    totales = {
        "pacientes_ok": 0,
        "asignaciones_eliminadas": 0,
        "en_alta": 0,
        "no_encontrados": 0,
        "errores": 0,
    }

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback({"actual": actual, "total": total, **totales, "mensaje": mensaje})

    print(f"\nArchivo: {excel_path.name}")
    print(f"Pacientes a desasignar: {total}")
    reportar(0, "Iniciando sesión en SMILE...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(page, username, password, config)

            for indice, registro in enumerate(registros, start=1):
                codigo = registro["code"]
                fila_excel = registro["row"]
                reportar(indice - 1, f"Desasignando paciente {indice} de {total} ({codigo})")
                print(f"\nProcesando {indice} de {total}: paciente {codigo}")

                def registrar(asignatura, alumno, fecha_asig, estado, observacion):
                    escribir_log(log_path, excel_path.name, fila_excel, codigo, asignatura, alumno, fecha_asig, estado, observacion)

                try:
                    ir_a_control(page, config)
                    if not buscar_paciente(page, codigo):
                        totales["no_encontrados"] += 1
                        registrar("", "", "", NO_ENCONTRADO, "No aparece en Control (no existe o no está activo).")
                        continue
                    estatus = seleccionar_paciente(page, codigo)
                    if estatus != "1":
                        raise RuntimeError(
                            f"El paciente no está activo (estatus {estatus or 'desconocido'}); SMILE no permite abrir sus asignaciones."
                        )
                    abrir_asignaciones(page, codigo)
                    resultado = desasignar_paciente(page, codigo, registrar, config)
                    totales["asignaciones_eliminadas"] += resultado["eliminadas"]
                    totales["en_alta"] += resultado["en_alta"]
                    totales["errores"] += resultado["errores"]
                    if not resultado["errores"]:
                        totales["pacientes_ok"] += 1
                    print(
                        f"Paciente {codigo}: {resultado['eliminadas']} eliminadas, "
                        f"{resultado['en_alta']} en ALTA, {resultado['errores']} errores."
                    )
                except Exception as error:
                    totales["errores"] += 1
                    mensaje_error = str(error).replace("\n", " ").strip()
                    print(f"ERROR con paciente {codigo}: {mensaje_error}")
                    try:
                        page.screenshot(
                            path=str(config.error_dir / f"error_desasignar_{codigo}_{int(time.time())}.png"),
                            full_page=True,
                        )
                    except Exception:
                        pass
                    registrar("", "", "", ERROR, mensaje_error)
                    try:
                        page.goto(config.control_url, wait_until="domcontentloaded", timeout=30000)
                    except Exception:
                        try:
                            login_si_es_necesario(page, username, password, config)
                        except Exception:
                            pass
                finally:
                    reportar(indice, f"Procesado {indice} de {total}")
        finally:
            browser.close()

    archivo_procesado = None
    if totales["errores"] == 0:
        archivo_procesado = mover_sin_sobrescribir(excel_path, config.processed_dir)
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print("El Excel se mantiene en Entrada porque hubo errores.")

    return {
        "total": total,
        **totales,
        "omitidos": len(analisis["issues"]),
        "archivo": str(excel_path),
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }
