"""Modifica el Costo Estándar de tratamientos en SMILE Administrador.

Mismo listado que Crear (Trabajos → Tratamientos, ambiente fijado en
config.py). Por cada fila:
  1. Busca el CODIGO. Si la fila trae DESCRIPCION, comprueba que el código
     corresponda a esa descripción (si no, no toca nada).
  2. Si el código no aparece (o la fila no lo trae), busca por DESCRIPCION
     exacta; debe haber un único resultado.
  3. Si el costo ya es el del Excel → SIN_CAMBIO.
  4. Marca la fila (cuadro azul = label del radio oculto), "Modificar"
     (abre trabajos/modificar/<CODIGO>/S), comprueba el CODIGO oculto del
     formulario, cambia input[name=COSTO] y "Guardar".
  5. Vuelve a buscar el código y comprueba que ESTANDAR quedó con el costo
     nuevo.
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
from modules.smile_treatments.config import load_update_config
from modules.smile_treatments.robot import (
    buscar,
    costo_desde_lista,
    existentes_por_descripcion,
    ir_al_listado,
    login_si_es_necesario,
    misma_descripcion,
)
from modules.smile_treatments.update_automation import (
    analyze_excel,
    list_xlsx,
    select_latest_file,
)
from modules.smile_unassign.robot import aceptar_mensaje_si_aparece, boton_por_funcion


MODIFICADO = "MODIFICADO"
SIN_CAMBIO = "SIN_CAMBIO"
NO_ENCONTRADO = "NO_ENCONTRADO"
OMITIDO = "OMITIDO"
ERROR = "ERROR"


class ModificarError(RuntimeError):
    pass


class NoEncontrado(RuntimeError):
    pass


LOG_HEADERS = [
    "fecha", "archivo", "fila_excel", "codigo_excel", "codigo_smile",
    "descripcion", "costo_anterior", "costo_nuevo", "estado", "observacion",
]


def crear_log(config) -> Path:
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"modificacion_tratamientos_{marca}.csv"


def escribir_log(log_path, archivo, fila, codigo_excel, codigo_smile, descripcion, anterior, nuevo, estado, observacion):
    existe = log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")
        if not existe:
            writer.writerow(LOG_HEADERS)
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), archivo, fila, codigo_excel,
            codigo_smile, descripcion, anterior, nuevo, estado, observacion,
        ])


def ubicar_tratamiento(page: Page, registro: dict) -> tuple[dict, str]:
    """Devuelve (fila del listado, cómo se encontró)."""
    codigo = registro["code"]
    descripcion = registro["description"]
    if codigo:
        filas = [f for f in buscar(page, codigo) if f["codigo"] == codigo]
        if filas:
            fila = filas[0]
            if descripcion and not misma_descripcion(fila["descripcion"], descripcion):
                raise ModificarError(
                    f"El código {codigo} en SMILE es «{fila['descripcion']}», pero el "
                    f"Excel dice «{descripcion}». No se modificó nada."
                )
            return fila, "por código"
    if descripcion:
        filas = existentes_por_descripcion(page, descripcion)
        if len(filas) == 1:
            como = (
                f"por descripción (el código {codigo} no existe)" if codigo else "por descripción"
            )
            return filas[0], como
        if len(filas) > 1:
            codigos = ", ".join(f["codigo"] for f in filas)
            raise ModificarError(
                f"La descripción aparece en varios tratamientos ({codigos}); "
                "indica el CODIGO correcto. No se modificó nada."
            )
    raise NoEncontrado(
        f"No existe el código {codigo}" + (" ni la descripción" if descripcion else "") + " en SMILE."
    )


def modificar_costo(page: Page, fila: dict, costo: int) -> str:
    codigo = fila["codigo"]
    seleccionar_fila(page, codigo)
    seleccion = page.evaluate("() => typeof seleccion === 'undefined' ? '' : String(seleccion)")
    if seleccion != codigo:
        raise ModificarError(f"SMILE no quedó con el tratamiento {codigo} seleccionado.")

    boton_por_funcion(page, "modificar").click(timeout=5000)
    page.wait_for_url(re.compile(rf"/trabajos/modificar/{codigo}(/|$)"), timeout=15000)
    page.locator('input[name="COSTO"]').wait_for(state="visible", timeout=15000)

    codigo_form = page.locator('#editar input[name="CODIGO"]').input_value().strip()
    if codigo_form != codigo:
        raise ModificarError(
            f"Se abrió el tratamiento {codigo_form}, no el {codigo}. No se guardó nada."
        )

    page.locator('input[name="COSTO"]').fill(str(costo))
    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
            boton_por_funcion(page, "guardar").click(timeout=5000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        raise ModificarError(f"SMILE no guardó el cambio. {mensaje}".strip())
    mensaje = aceptar_mensaje_si_aparece(page, timeout=1500)
    if "ERROR" in mensaje.upper():
        raise ModificarError(f"SMILE respondió: {mensaje}")
    return mensaje


def procesar_modificaciones(
    username: str,
    password: str,
    excel_path=None,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_update_config()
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
                     problema["description"], "", "", OMITIDO, problema["problem"])

    total = len(registros)
    totales = {"modificados": 0, "sin_cambio": 0, "no_encontrados": 0, "errores": 0}
    por_descripcion = []

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback({"actual": actual, "total": total, **totales, "mensaje": mensaje})

    print(f"\nArchivo: {excel_path.name}")
    print(f"Tratamientos a modificar: {total}")
    reportar(0, "Iniciando sesión en SMILE Administrador...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(page, username, password, config)
            for indice, registro in enumerate(registros, start=1):
                reportar(indice - 1, f"Modificando tratamiento {indice} de {total}")
                print(f"\nProcesando {indice} de {total}: {registro['code']} {registro['description']}")
                codigo_smile, anterior = "", ""

                def registrar(estado, observacion):
                    escribir_log(log_path, excel_path.name, registro["row"], registro["code"],
                                 codigo_smile, registro["description"], anterior,
                                 registro["cost"], estado, observacion)

                try:
                    ir_al_listado(page, config)
                    fila, como = ubicar_tratamiento(page, registro)
                    codigo_smile = fila["codigo"]
                    anterior = costo_desde_lista(fila["estandar"])
                    if como != "por código":
                        por_descripcion.append(
                            {"codigo_excel": registro["code"], "codigo": codigo_smile,
                             "descripcion": fila["descripcion"]}
                        )
                    if anterior == registro["cost"]:
                        totales["sin_cambio"] += 1
                        registrar(SIN_CAMBIO, f"Ya tenía ese costo (encontrado {como}).")
                        continue

                    mensaje = modificar_costo(page, fila, registro["cost"])

                    ir_al_listado(page, config)
                    despues = [f for f in buscar(page, codigo_smile) if f["codigo"] == codigo_smile]
                    nuevo = costo_desde_lista(despues[0]["estandar"]) if despues else None
                    if nuevo != registro["cost"]:
                        raise ModificarError(
                            f"Después de Guardar, el costo de {codigo_smile} quedó en "
                            f"{despues[0]['estandar'] if despues else '¿?'} (se esperaba {registro['cost']})."
                        )
                    totales["modificados"] += 1
                    registrar(MODIFICADO, f"Encontrado {como}. {mensaje}".strip())
                    print(f"  {codigo_smile}: {anterior} → {registro['cost']}")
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
                            path=str(config.error_dir / f"error_modificar_fila{registro['row']}_{int(time.time())}.png"),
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
