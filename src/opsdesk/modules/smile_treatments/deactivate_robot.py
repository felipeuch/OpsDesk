"""Inactiva tratamientos en SMILE Administrador (ambiente fijado en config.py).

Por cada fila del Excel:
  1. Busca el tratamiento entre los ACTIVOS: por CODIGO exacto (si la fila
     trae DESCRIPCION, debe coincidir) o, si no hay código / no existe, por
     DESCRIPCION exacta única. Mismo criterio que «Modificar».
  2. Si no está entre los activos pero sí entre los inactivos → YA_INACTIVO.
  3. Marca la fila, "Modificar", comprueba el CODIGO oculto del formulario,
     quita el check «Activo» (#ACTIVO, se hace clic en su cuadro azul) y
     "Guardar".
  4. Comprueba en SMILE que el código ya no aparece entre los activos y sí
     entre los inactivos (casilla «Inactivos» del listado).
"""

from __future__ import annotations

import csv
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from modules.smile_students.robot import mover_sin_sobrescribir
from modules.smile_students_delete.robot import seleccionar_fila
from modules.smile_treatments.config import load_deactivate_config
from modules.smile_treatments.deactivate_automation import (
    analyze_excel,
    list_xlsx,
    select_latest_file,
)
from modules.smile_treatments.robot import ir_al_listado, login_si_es_necesario, misma_descripcion
from modules.smile_treatments.update_robot import ModificarError, NoEncontrado, ubicar_tratamiento
from modules.smile_unassign.robot import aceptar_mensaje_si_aparece, boton_por_funcion


INACTIVADO = "INACTIVADO"
YA_INACTIVO = "YA_INACTIVO"
NO_ENCONTRADO = "NO_ENCONTRADO"
OMITIDO = "OMITIDO"
ERROR = "ERROR"


class InactivarError(ModificarError):
    pass


LOG_HEADERS = [
    "fecha", "archivo", "fila_excel", "codigo_excel", "codigo_smile",
    "descripcion", "estado", "observacion",
]


def crear_log(config) -> Path:
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"inactivacion_tratamientos_{marca}.csv"


def escribir_log(log_path, archivo, fila, codigo_excel, codigo_smile, descripcion, estado, observacion):
    existe = log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")
        if not existe:
            writer.writerow(LOG_HEADERS)
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), archivo, fila, codigo_excel,
            codigo_smile, descripcion, estado, observacion,
        ])


# Consulta de solo lectura al mismo servicio que usa el listado de SMILE
# (trabajos/fetch_trabajos/S). actives=1 → activos, actives=0 → inactivos.
CONSULTA_JS = """
async ([url, texto, activos]) => {
    const params = new URLSearchParams({
        page: 0, match: texto, show: 50, actives: activos,
        order_by: '', asc: 1, count: 0,
    });
    const respuesta = await fetch(url + '?' + params.toString(), {credentials: 'same-origin'});
    const datos = JSON.parse(await respuesta.text());
    return (datos.rows || []).map(r => ({
        codigo: String(r.CODIGOTRABAJO ?? '').trim(),
        descripcion: String(r.DESCRIPCION ?? '').trim(),
        activo: String(r.ACTIVO ?? ''),
    }));
}
"""


def url_consulta(config) -> str:
    return config.list_url.replace("/trabajos/tratamientos", "/trabajos/fetch_trabajos/S")


def consultar(page: Page, config, texto: str, activos: bool) -> list[dict]:
    return page.evaluate(CONSULTA_JS, [url_consulta(config), str(texto), 1 if activos else 0])


def buscar_inactivo(page: Page, config, registro: dict) -> dict | None:
    """Devuelve el tratamiento si ya está inactivo (por código o descripción)."""
    if registro["code"]:
        for fila in consultar(page, config, registro["code"], activos=False):
            if fila["codigo"] == registro["code"]:
                return fila
    if registro["description"]:
        filas = [
            f for f in consultar(page, config, registro["description"], activos=False)
            if misma_descripcion(f["descripcion"], registro["description"])
        ]
        if len(filas) == 1:
            return filas[0]
    return None


def desmarcar_activo(page: Page) -> None:
    casilla = page.locator("#ACTIVO")
    casilla.wait_for(state="attached", timeout=10000)
    if not casilla.is_checked():
        return
    etiqueta = page.locator('label[for="ACTIVO"]')
    try:
        if etiqueta.count():
            etiqueta.first.click(timeout=5000)
    except Exception:
        pass
    if casilla.is_checked():
        casilla.dispatch_event("click")
    if casilla.is_checked():
        raise InactivarError("No se pudo quitar el check «Activo». No se guardó nada.")


def inactivar(page: Page, fila: dict) -> str:
    codigo = fila["codigo"]
    seleccionar_fila(page, codigo)
    seleccion = page.evaluate("() => typeof seleccion === 'undefined' ? '' : String(seleccion)")
    if seleccion != codigo:
        raise InactivarError(f"SMILE no quedó con el tratamiento {codigo} seleccionado.")

    boton_por_funcion(page, "modificar").click(timeout=5000)
    page.wait_for_url(re.compile(rf"/trabajos/modificar/{codigo}(/|$)"), timeout=15000)
    page.locator("#editar").wait_for(state="visible", timeout=15000)

    codigo_form = page.locator('#editar input[name="CODIGO"]').input_value().strip()
    if codigo_form != codigo:
        raise InactivarError(
            f"Se abrió el tratamiento {codigo_form}, no el {codigo}. No se guardó nada."
        )

    desmarcar_activo(page)
    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
            boton_por_funcion(page, "guardar").click(timeout=5000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        raise InactivarError(f"SMILE no guardó el cambio. {mensaje}".strip())
    mensaje = aceptar_mensaje_si_aparece(page, timeout=1500)
    if "ERROR" in mensaje.upper():
        raise InactivarError(f"SMILE respondió: {mensaje}")
    return mensaje


def verificar_inactivo(page: Page, config, codigo: str) -> None:
    activos = [f for f in consultar(page, config, codigo, activos=True) if f["codigo"] == codigo]
    inactivos = [f for f in consultar(page, config, codigo, activos=False) if f["codigo"] == codigo]
    if activos or not inactivos:
        raise InactivarError(
            f"Después de Guardar, el tratamiento {codigo} sigue apareciendo como activo."
        )


def procesar_inactivaciones(
    username: str,
    password: str,
    excel_path=None,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_deactivate_config()
    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE Administrador.")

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
        raise ValueError("El Excel no tiene tratamientos válidos.")

    log_path = crear_log(config)
    for problema in analisis["issues"]:
        escribir_log(log_path, excel_path.name, problema["row"], problema["code"], "",
                     problema["description"], OMITIDO, problema["problem"])

    total = len(registros)
    totales = {"inactivados": 0, "ya_inactivos": 0, "no_encontrados": 0, "errores": 0}
    por_descripcion = []

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback({"actual": actual, "total": total, **totales, "mensaje": mensaje})

    print(f"\nArchivo: {excel_path.name}")
    print(f"Tratamientos a inactivar: {total}")
    reportar(0, "Iniciando sesión en SMILE Administrador...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(page, username, password, config)
            for indice, registro in enumerate(registros, start=1):
                reportar(indice - 1, f"Inactivando tratamiento {indice} de {total}")
                print(f"\nProcesando {indice} de {total}: {registro['code']} {registro['description']}")
                codigo_smile = ""

                def registrar(estado, observacion, descripcion=None):
                    escribir_log(log_path, excel_path.name, registro["row"], registro["code"],
                                 codigo_smile, descripcion or registro["description"],
                                 estado, observacion)

                try:
                    ir_al_listado(page, config)
                    try:
                        fila, como = ubicar_tratamiento(page, registro)
                    except NoEncontrado:
                        ya = buscar_inactivo(page, config, registro)
                        if not ya:
                            raise
                        codigo_smile = ya["codigo"]
                        totales["ya_inactivos"] += 1
                        registrar(YA_INACTIVO, "Ya estaba inactivo.", ya["descripcion"])
                        print(f"  {codigo_smile}: ya estaba inactivo")
                        continue

                    codigo_smile = fila["codigo"]
                    if como != "por código":
                        por_descripcion.append(
                            {"codigo_excel": registro["code"], "codigo": codigo_smile,
                             "descripcion": fila["descripcion"]}
                        )
                    mensaje = inactivar(page, fila)
                    ir_al_listado(page, config)
                    verificar_inactivo(page, config, codigo_smile)
                    totales["inactivados"] += 1
                    registrar(INACTIVADO, f"Encontrado {como}. {mensaje}".strip(), fila["descripcion"])
                    print(f"  {codigo_smile}: inactivado")
                except NoEncontrado as error:
                    totales["no_encontrados"] += 1
                    registrar(NO_ENCONTRADO, str(error))
                    print(f"  NO ENCONTRADO: {error}")
                except Exception as error:
                    totales["errores"] += 1
                    mensaje = str(error).replace("\n", " ").strip()
                    registrar(ERROR, mensaje)
                    print(f"  ERROR: {mensaje}")
                    try:
                        page.screenshot(
                            path=str(config.error_dir / f"error_inactivar_fila{registro['row']}_{int(time.time())}.png"),
                            full_page=True,
                        )
                    except Exception:
                        pass
                    try:
                        page.goto(config.list_url, wait_until="domcontentloaded", timeout=30000)
                    except Exception:
                        pass
                finally:
                    reportar(indice, f"Procesado {indice} de {total}")
        finally:
            browser.close()

    archivo_procesado = None
    if totales["errores"] == 0 and totales["no_encontrados"] == 0:
        archivo_procesado = mover_sin_sobrescribir(excel_path, config.processed_dir)
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print("El Excel se mantiene en Entrada porque hubo errores o tratamientos no encontrados.")

    return {
        "total": total,
        **totales,
        "por_descripcion": por_descripcion,
        "omitidos": len(analisis["issues"]),
        "archivo": str(excel_path),
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }
