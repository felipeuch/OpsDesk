"""Asigna pacientes a una asignatura y un alumno en SMILE Control.

Cómo funciona SMILE (revisado en el sitio; ver también smile_unassign):
  - Control → buscar código → marcar paciente → "Asignaciones".
  - En Asignaciones hay dos listas (select2):
      #CLINICA       asignatura. Al cambiarla, SMILE envía #form1 y RECARGA
                     la página; recién ahí se llena la lista de alumnos.
      #CODIGOMEDICO  alumnos de esa asignatura, en MAYÚSCULAS, primero
                     apellidos y luego nombres (con tildes).
  - Botón "Asignar" (onclick="asignar();"): valida en el servidor (máximo de
    asignaciones del alumno) y envía #form1; la página se recarga y la
    asignación nueva aparece en la tabla #table.
  - Mensajes posibles: "El paciente ya cuenta con una asignación activa en
    esta Asignatura…", "El alumno tiene el maximo de asignaciones de
    paciente en esta clínica".
"""

from __future__ import annotations

import csv
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from modules.smile_assign.automation import (
    analyze_excel,
    list_xlsx,
    normalizar_nombre,
    select_latest_file,
)
from modules.smile_assign.config import load_config
from modules.smile_students.robot import mover_sin_sobrescribir
from modules.smile_unassign.robot import (
    abrir_asignaciones,
    aceptar_mensaje_si_aparece,
    boton_por_funcion,
    buscar_paciente,
    ir_a_control,
    leer_asignaciones,
    login_si_es_necesario,
    reabrir_asignaciones,
    seleccionar_paciente,
)


ASIGNADO = "ASIGNADO"
YA_ASIGNADO = "YA_ASIGNADO"
NO_ENCONTRADO = "NO_ENCONTRADO"
OMITIDO = "OMITIDO"
ERROR = "ERROR"
ALUMNO_NO_ENCONTRADO = "ALUMNO_NO_ENCONTRADO"
ALUMNO_AMBIGUO = "ALUMNO_AMBIGUO"


class AlumnoNoEncontrado(RuntimeError):
    """El alumno no está en la lista de alumnos de esa asignatura (clínica)."""


class AlumnoAmbiguo(RuntimeError):
    """El nombre coincide con más de un alumno de la asignatura."""

OPCIONES_JS = "sel => [...sel.options].map(o => ({value: o.value, text: o.text.trim()}))"


# ============================================================
# COINCIDENCIAS
# ============================================================


def coincide_alumno(nombre_excel: str, opcion: str) -> bool:
    """El nombre del Excel coincide con la opción de SMILE.

    Reglas: se ignoran tildes y mayúsculas; la primera palabra (primer
    apellido) debe ser igual, y todas las palabras del Excel deben estar en
    la opción, en el mismo orden. Así "SILVA FELIPE" coincide con
    "SILVA FRAILE FELIPE ANDRÉS".
    """
    buscadas = normalizar_nombre(nombre_excel).split()
    palabras = normalizar_nombre(opcion).split()
    if not buscadas or not palabras or buscadas[0] != palabras[0]:
        return False
    posicion = 0
    for palabra in buscadas:
        try:
            posicion = palabras.index(palabra, posicion) + 1
        except ValueError:
            return False
    return True


def elegir_alumno(nombre_excel: str, opciones: list[dict]):
    """Devuelve (opción elegida o None, lista de candidatos)."""
    candidatos = [
        opcion for opcion in opciones
        if opcion["value"] and coincide_alumno(nombre_excel, opcion["text"])
    ]
    exactos = [
        opcion for opcion in candidatos
        if normalizar_nombre(opcion["text"]) == normalizar_nombre(nombre_excel)
    ]
    if len(exactos) == 1:
        return exactos[0], candidatos
    if len(candidatos) == 1:
        return candidatos[0], candidatos
    return None, candidatos


def misma_asignatura(a: str, b: str) -> bool:
    return normalizar_nombre(a) == normalizar_nombre(b)


# ============================================================
# LOG
# ============================================================

LOG_HEADERS = [
    "fecha",
    "archivo",
    "fila_excel",
    "codigo_paciente",
    "asignatura",
    "alumno_excel",
    "alumno_smile",
    "estado",
    "observacion",
]


def crear_log(config=None) -> Path:
    config = config or load_config()
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"asignacion_pacientes_{marca}.csv"


def escribir_log(log_path, archivo, fila, codigo, asignatura, alumno_excel, alumno_smile, estado, observacion):
    existe = log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")
        if not existe:
            writer.writerow(LOG_HEADERS)
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            archivo, fila, codigo, asignatura, alumno_excel, alumno_smile, estado, observacion,
        ])


# ============================================================
# ASIGNACIÓN
# ============================================================


def opciones_de(page: Page, selector: str) -> list[dict]:
    return page.locator(selector).evaluate(OPCIONES_JS)


def valor_de(page: Page, selector: str) -> str:
    return page.locator(selector).evaluate("sel => sel.value")


def elegir_asignatura(page: Page, asignatura: str) -> None:
    opciones = [o for o in opciones_de(page, "#CLINICA") if o["value"]]
    elegida = [o for o in opciones if misma_asignatura(o["text"], asignatura)]
    if not elegida:
        raise RuntimeError(f"La asignatura «{asignatura}» no está en la lista de SMILE.")
    valor = elegida[0]["value"]
    if valor_de(page, "#CLINICA") == valor and len(opciones_de(page, "#CODIGOMEDICO")) > 1:
        return
    # Igual que elegirla a mano: SMILE recarga la página con los alumnos.
    with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
        page.evaluate(
            "v => { const $ = window.jQuery; $('#CLINICA').val(v).trigger('change'); }",
            valor,
        )
    page.locator("#CLINICA").wait_for(state="attached", timeout=15000)
    if valor_de(page, "#CLINICA") != valor:
        raise RuntimeError("SMILE no dejó seleccionada la asignatura.")


def asignar(page: Page, asignatura: str, nombre_excel: str) -> tuple[str, str, str]:
    """Asigna en la página de Asignaciones abierta. Devuelve (estado, alumno_smile, obs)."""
    # ¿Ya tiene una asignación activa en esa asignatura?
    for fila in leer_asignaciones(page):
        if misma_asignatura(fila["asignatura"], asignatura) and fila["estatus"] != "0":
            if coincide_alumno(nombre_excel, fila["alumno"]):
                return YA_ASIGNADO, fila["alumno"], "Ya estaba asignado a este alumno en esa asignatura."
            raise RuntimeError(
                "El paciente ya tiene una asignación activa en esa asignatura "
                f"con otro alumno ({fila['alumno'] or 'sin alumno'}). No se cambió nada."
            )

    elegir_asignatura(page, asignatura)

    elegido, candidatos = elegir_alumno(nombre_excel, opciones_de(page, "#CODIGOMEDICO"))
    if elegido is None:
        if not candidatos:
            raise AlumnoNoEncontrado(
                f"No se encontró al alumno «{nombre_excel}» en la clínica «{asignatura}»."
            )
        nombres = "; ".join(o["text"] for o in candidatos[:5])
        raise AlumnoAmbiguo(
            f"«{nombre_excel}» coincide con varios alumnos ({nombres}). "
            "Escribe el nombre más completo en el Excel."
        )

    page.evaluate(
        "v => { const $ = window.jQuery; $('#CODIGOMEDICO').val(v).trigger('change'); }",
        elegido["value"],
    )
    if valor_de(page, "#CODIGOMEDICO") != elegido["value"]:
        raise RuntimeError("SMILE no dejó seleccionado al alumno.")

    antes = len(leer_asignaciones(page))
    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
            boton_por_funcion(page, "asignar").click(timeout=5000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        if "ya cuenta con una asign" in mensaje.lower():
            return YA_ASIGNADO, elegido["text"], mensaje
        raise RuntimeError(f"SMILE no asignó. {mensaje}".strip())

    page.locator("#table").wait_for(state="attached", timeout=15000)
    mensaje = aceptar_mensaje_si_aparece(page, timeout=800)
    filas = leer_asignaciones(page)
    nueva = [
        fila for fila in filas
        if misma_asignatura(fila["asignatura"], asignatura)
        and normalizar_nombre(fila["alumno"]) == normalizar_nombre(elegido["text"])
    ]
    if not nueva or len(filas) <= antes:
        raise RuntimeError(
            f"Después de Asignar, la asignación no aparece en la tabla. {mensaje}".strip()
        )
    return ASIGNADO, elegido["text"], "Asignado."


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_asignaciones(
    username: str,
    password: str,
    asignaturas: list[str],
    excel_path=None,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_config()

    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE.")
    asignaturas = [a for a in (asignaturas or []) if a]
    if not asignaturas:
        raise ValueError("Selecciona al menos una asignatura.")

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
        raise ValueError("El Excel no tiene filas válidas (CODIGO + ALUMNO).")

    log_path = crear_log(config)
    for problema in analisis["issues"]:
        escribir_log(log_path, excel_path.name, problema["row"], problema["code"], "",
                     problema["student"], "", OMITIDO, problema["problem"])

    total = len(registros)
    totales = {"asignados": 0, "ya_asignados": 0, "no_encontrados": 0, "errores": 0}
    # Para avisar al final: qué alumnos no se encontraron (o son ambiguos) y dónde.
    alumnos_no_encontrados = []
    alumnos_ambiguos = []

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback({"actual": actual, "total": total, **totales, "mensaje": mensaje})

    print(f"\nArchivo: {excel_path.name}")
    print(f"Filas a asignar: {total} · Asignaturas: {', '.join(asignaturas)}")
    reportar(0, "Iniciando sesión en SMILE...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(page, username, password, config)

            for indice, registro in enumerate(registros, start=1):
                codigo = registro["code"]
                alumno = registro["student"]
                fila_excel = registro["row"]
                reportar(indice - 1, f"Asignando paciente {indice} de {total} ({codigo})")
                print(f"\nProcesando {indice} de {total}: paciente {codigo} → {alumno}")

                def registrar(asignatura, alumno_smile, estado, observacion):
                    escribir_log(log_path, excel_path.name, fila_excel, codigo, asignatura,
                                 alumno, alumno_smile, estado, observacion)

                try:
                    ir_a_control(page, config)
                    if not buscar_paciente(page, codigo):
                        totales["no_encontrados"] += 1
                        registrar("", "", NO_ENCONTRADO, "No aparece en Control (no existe o no está activo).")
                        continue
                    estatus = seleccionar_paciente(page, codigo)
                    if estatus != "1":
                        raise RuntimeError(
                            f"El paciente no está activo (estatus {estatus or 'desconocido'})."
                        )
                    abrir_asignaciones(page, codigo)
                except Exception as error:
                    totales["errores"] += 1
                    registrar("", "", ERROR, str(error).replace("\n", " ").strip())
                    _captura(page, config, codigo)
                    _volver(page, username, password, config)
                    reportar(indice, f"Procesado {indice} de {total}")
                    continue

                for asignatura in asignaturas:
                    try:
                        estado, alumno_smile, observacion = asignar(page, asignatura, alumno)
                        if estado == ASIGNADO:
                            totales["asignados"] += 1
                        else:
                            totales["ya_asignados"] += 1
                        registrar(asignatura, alumno_smile, estado, observacion)
                        print(f"  {asignatura}: {estado} ({alumno_smile})")
                    except (AlumnoNoEncontrado, AlumnoAmbiguo) as error:
                        # No se tocó SMILE: solo falta corregir el nombre.
                        mensaje = str(error).replace("\n", " ").strip()
                        detalle = {"codigo": codigo, "alumno": alumno, "asignatura": asignatura, "detalle": mensaje}
                        if isinstance(error, AlumnoNoEncontrado):
                            alumnos_no_encontrados.append(detalle)
                            estado = ALUMNO_NO_ENCONTRADO
                        else:
                            alumnos_ambiguos.append(detalle)
                            estado = ALUMNO_AMBIGUO
                        print(f"  {asignatura}: {estado} {mensaje}")
                        registrar(asignatura, "", estado, mensaje)
                        try:
                            reabrir_asignaciones(page, config, codigo)
                        except Exception:
                            break
                    except Exception as error:
                        totales["errores"] += 1
                        mensaje = str(error).replace("\n", " ").strip()
                        print(f"  {asignatura}: ERROR {mensaje}")
                        registrar(asignatura, "", ERROR, mensaje)
                        _captura(page, config, codigo)
                        try:
                            reabrir_asignaciones(page, config, codigo)
                        except Exception:
                            break
                reportar(indice, f"Procesado {indice} de {total}")
        finally:
            browser.close()

    archivo_procesado = None
    pendientes_de_revisar = len(alumnos_no_encontrados) + len(alumnos_ambiguos)
    if totales["errores"] == 0 and pendientes_de_revisar == 0:
        archivo_procesado = mover_sin_sobrescribir(excel_path, config.processed_dir)
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print("El Excel se mantiene en Entrada porque hubo errores o alumnos por revisar.")

    return {
        "total": total,
        "asignaturas": asignaturas,
        **totales,
        "alumnos_no_encontrados": alumnos_no_encontrados,
        "alumnos_ambiguos": alumnos_ambiguos,
        "omitidos": len(analisis["issues"]),
        "archivo": str(excel_path),
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }


def _captura(page, config, codigo):
    try:
        page.screenshot(
            path=str(config.error_dir / f"error_asignar_{codigo}_{int(time.time())}.png"),
            full_page=True,
        )
    except Exception:
        pass


def _volver(page, username, password, config):
    try:
        page.goto(config.control_url, wait_until="domcontentloaded", timeout=30000)
    except Exception:
        try:
            login_si_es_necesario(page, username, password, config)
        except Exception:
            pass
