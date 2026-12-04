"""Crea tratamientos (Servicios de atención) en SMILE Administrador.

Cómo funciona SMILE (revisado en el ambiente de pruebas):
  - Listado: Trabajos → Tratamientos (index.php/trabajos/tratamientos).
    Buscador input#_txtBuscar que consulta al servidor (fetch_trabajos) solo
    al teclear. Filas tr#fila_<CODIGO>: columnas CODIGO, DESCRIPCION,
    APLICACION, ESTANDAR…
  - "Agregar" (onclick="agregar();") abre trabajos/agregar/S, formulario
    #editar (POST normal):
        input[name=CODIGO]            lo propone SMILE (siguiente código)
        #descripcion                  DESCRIPCION
        select[name=GRUPOFACTURA]     Asignatura
        select[name=GRUPO]            Disciplina (mismo nombre que la asignatura)
        radios name=TIPOTRABAJO       ocultos; se marcan con su label:
                                      CARA, GENERAL, PIEZA, SECCION, INTERSECCION
        #LLEVA_LABORATORIO            checkbox oculto (label). Si está marcado,
                                      SMILE exige agregar al menos un trabajo
                                      de laboratorio (#TRABAJOSLAB +
                                      agregar_trabajolab()).
        input[name=COSTO]             Costo Estándar
    "Guardar" (onclick="guardar();") envía el formulario.

Antes de crear, el robot busca la DESCRIPCION: si ya existe un tratamiento
con la misma descripción, no lo crea (salvo que se pida crear duplicados).
Después de Guardar, busca el CODIGO nuevo y comprueba descripción y costo.
"""

from __future__ import annotations

import csv
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from modules.smile_assign.automation import normalizar_nombre
from modules.smile_students.robot import mover_sin_sobrescribir
from modules.smile_treatments.automation import (
    APLICACIONES,
    SEGUN_EXCEL,
    analyze_excel,
    es_asignatura_laboratorio,
    list_xlsx,
    select_latest_file,
)
from modules.smile_treatments.config import load_config
from modules.smile_unassign.robot import aceptar_mensaje_si_aparece, boton_por_funcion


CREADO = "CREADO"
YA_EXISTE = "YA_EXISTE"
OMITIDO = "OMITIDO"
ERROR = "ERROR"

FILAS_JS = """
rows => rows.map(row => {
    const c = [...row.children].map(td => td.innerText.trim());
    return {id: row.id, codigo: c[1] || '', descripcion: c[2] || '',
            aplicacion: c[3] || '', estandar: c[4] || ''};
})
"""

BUSQUEDA_LISTA_JS = """
query => {
    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '')
        .toUpperCase().replace(/\\s+/g, ' ').trim();
    const input = document.querySelector('#_txtBuscar');
    if (!input || norm(input.value) !== norm(query)) return false;
    // SMILE también busca dentro de los costos sin formato (buscar "1003"
    // trae un tratamiento de 100,300.00), por eso se compara también sin
    // separadores de miles.
    const q = norm(query);
    const rows = [...document.querySelectorAll("tr[id^='fila_']")];
    return rows.every(row => {
        const text = norm(row.innerText);
        return text.includes(q) || text.replace(/[.,]/g, '').includes(q.replace(/[.,]/g, ''));
    });
}
"""

OPCIONES_JS = "sel => [...sel.options].map(o => ({value: o.value, text: o.text.trim()}))"


class CrearError(RuntimeError):
    pass


# ============================================================
# UTILIDADES
# ============================================================


def costo_desde_lista(texto: str):
    """"9,400.00" → 9400 (formato del listado de SMILE)."""
    limpio = re.sub(r"[^\d.]", "", str(texto or "").replace(",", ""))
    try:
        return int(round(float(limpio)))
    except ValueError:
        return None


def misma_descripcion(a: str, b: str) -> bool:
    return normalizar_nombre(a) == normalizar_nombre(b)


def aplicacion_para(registro: dict, aplicacion_elegida: str) -> str:
    if aplicacion_elegida == SEGUN_EXCEL:
        return registro.get("application") or ""
    return aplicacion_elegida


# ============================================================
# LOG
# ============================================================

LOG_HEADERS = [
    "fecha", "archivo", "fila_excel", "codigo", "asignatura", "descripcion",
    "aplicacion", "costo", "estado", "observacion",
]


def crear_log(config=None) -> Path:
    config = config or load_config()
    config.log_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    return config.log_dir / f"creacion_tratamientos_{marca}.csv"


def escribir_log(log_path, archivo, fila, codigo, asignatura, descripcion, aplicacion, costo, estado, observacion):
    existe = log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8-sig") as archivo_log:
        writer = csv.writer(archivo_log, delimiter=";")
        if not existe:
            writer.writerow(LOG_HEADERS)
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"), archivo, fila, codigo,
            asignatura, descripcion, aplicacion, costo, estado, observacion,
        ])


# ============================================================
# NAVEGACIÓN
# ============================================================


def en_listado(page: Page) -> bool:
    try:
        return page.locator('button[onclick^="agregar("]').first.is_visible(timeout=1500)
    except Exception:
        return False


def login_si_es_necesario(page: Page, username: str, password: str, config) -> None:
    page.goto(config.list_url, wait_until="domcontentloaded", timeout=30000)
    if en_listado(page):
        print("Sesión de Administrador activa.")
        return
    if not page.locator('input[name="login"]').is_visible(timeout=3000):
        page.goto(config.login_url, wait_until="domcontentloaded", timeout=30000)
    print("Iniciando sesión en SMILE Administrador...")
    page.locator('input[name="login"]').fill(username)
    page.locator("#password").fill(password)
    try:
        page.get_by_role("button", name=re.compile("Entrar", re.I)).last.click(timeout=5000)
    except Exception:
        page.locator("#password").press("Enter")
    aceptar_mensaje_si_aparece(page, timeout=2500)
    page.goto(config.list_url, wait_until="domcontentloaded", timeout=30000)
    try:
        page.locator('button[onclick^="agregar("]').first.wait_for(state="visible", timeout=15000)
    except Exception:
        raise RuntimeError(
            "No fue posible entrar a Trabajos → Tratamientos. Revisa usuario y contraseña."
        )
    print("Login correcto.")


def ir_al_listado(page: Page, config) -> None:
    if not en_listado(page):
        page.goto(config.list_url, wait_until="domcontentloaded", timeout=30000)
    page.locator("#_txtBuscar").wait_for(state="visible", timeout=15000)


def buscar(page: Page, texto: str) -> list[dict]:
    """Busca en el listado (SMILE solo busca al teclear)."""
    texto = " ".join(str(texto).split())
    buscador = page.locator("#_txtBuscar")
    buscador.wait_for(state="visible", timeout=15000)
    es_busqueda = lambda respuesta: "fetch_trabajos" in respuesta.url
    ultimo = texto[-1]
    buscador.click(timeout=5000)
    try:
        if re.fullmatch(r"[A-Za-z0-9]", ultimo):
            buscador.fill(texto[:-1])
            with page.expect_response(es_busqueda, timeout=8000):
                buscador.press(ultimo)
        else:
            buscador.fill(texto)
            with page.expect_response(es_busqueda, timeout=8000):
                buscador.press("End")
        page.wait_for_timeout(500)
    except Exception:
        with page.expect_response(es_busqueda, timeout=15000):
            buscador.press("Space")
            page.wait_for_timeout(150)
            buscador.press("Backspace")
        page.wait_for_timeout(2500)
    try:
        page.wait_for_function(BUSQUEDA_LISTA_JS, arg=texto, timeout=10000)
    except Exception:
        raise RuntimeError("La búsqueda en Tratamientos no terminó.")
    return page.locator("tr[id^='fila_']").evaluate_all(FILAS_JS)


def existentes_por_descripcion(page: Page, descripcion: str) -> list[dict]:
    return [f for f in buscar(page, descripcion) if misma_descripcion(f["descripcion"], descripcion)]


def elegir_opcion(page: Page, selector: str, texto: str, que: str) -> str:
    opciones = page.locator(selector).evaluate(OPCIONES_JS)
    elegidas = [o for o in opciones if o["value"] and misma_descripcion(o["text"], texto)]
    if not elegidas:
        raise CrearError(f"No existe {que} «{texto}» en SMILE.")
    page.locator(selector).select_option(value=elegidas[0]["value"])
    if page.locator(selector).input_value() != elegidas[0]["value"]:
        raise CrearError(f"SMILE no dejó seleccionada la {que}.")
    return elegidas[0]["text"]


def marcar_por_label(page: Page, input_id: str) -> None:
    casilla = page.locator(f"#{input_id}")
    if casilla.is_checked():
        return
    etiqueta = page.locator(f'label[for="{input_id}"]')
    if etiqueta.count():
        etiqueta.first.click(timeout=5000)
    if not casilla.is_checked():
        casilla.dispatch_event("click")
    if not casilla.is_checked():
        raise CrearError(f"No se pudo marcar «{input_id}».")


def crear_tratamiento(page: Page, registro: dict, aplicacion: str, config) -> tuple[str, str]:
    """Llena el formulario y guarda. Devuelve (codigo, mensaje de SMILE)."""
    ir_al_listado(page, config)
    boton_por_funcion(page, "agregar").click(timeout=5000)
    page.wait_for_url(re.compile(r"/trabajos/agregar/"), timeout=15000)
    page.locator("#descripcion").wait_for(state="visible", timeout=15000)

    codigo = page.locator('input[name="CODIGO"]').input_value().strip()
    page.locator("#descripcion").fill(registro["description"])

    elegir_opcion(page, 'select[name="GRUPOFACTURA"]', registro["subject"], "asignatura")
    # La disciplina siempre tiene el mismo nombre que la asignatura.
    elegir_opcion(page, 'select[name="GRUPO"]', registro["subject"], "disciplina")

    radio_id = APLICACIONES[aplicacion][0]
    marcar_por_label(page, radio_id)

    # «Lleva laboratorio» solo si hay un trabajo de laboratorio que agregar:
    # SMILE no guarda el check sin al menos un trabajo.
    if es_asignatura_laboratorio(registro["subject"]) and registro["lab_work"]:
        marcar_por_label(page, "LLEVA_LABORATORIO")
        page.locator("#TRABAJOSLAB").wait_for(state="attached", timeout=5000)
        elegir_opcion(page, "#TRABAJOSLAB", registro["lab_work"], "trabajo de laboratorio")
        boton_por_funcion(page, "agregar_trabajolab").click(timeout=5000)
        page.wait_for_timeout(300)
        if page.locator("#trabajoslab_agregados input").count() < 1:
            raise CrearError("SMILE no agregó el trabajo de laboratorio.")

    page.locator('input[name="COSTO"]').fill(str(registro["cost"]))

    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
            boton_por_funcion(page, "guardar").click(timeout=5000)
    except Exception:
        mensaje = aceptar_mensaje_si_aparece(page)
        raise CrearError(f"SMILE no guardó el tratamiento. {mensaje}".strip())
    mensaje = aceptar_mensaje_si_aparece(page, timeout=1500)
    if "ERROR" in mensaje.upper() or "NO SE" in mensaje.upper():
        raise CrearError(f"SMILE respondió: {mensaje}")
    return codigo, mensaje


def verificar_creado(page: Page, registro: dict, codigo: str, config) -> str:
    """Comprueba en el listado que el tratamiento existe. Devuelve su código."""
    ir_al_listado(page, config)
    candidatos = []
    if codigo:
        candidatos = [f for f in buscar(page, codigo) if f["codigo"] == codigo]
    if not candidatos or not misma_descripcion(candidatos[0]["descripcion"], registro["description"]):
        candidatos = existentes_por_descripcion(page, registro["description"])
        if not candidatos:
            raise CrearError("Después de Guardar, el tratamiento no aparece en el listado.")
        candidatos.sort(key=lambda f: int(f["codigo"]) if f["codigo"].isdigit() else 0)
    fila = candidatos[-1]
    costo = costo_desde_lista(fila["estandar"])
    if costo != registro["cost"]:
        raise CrearError(
            f"Se creó con código {fila['codigo']}, pero el costo quedó en "
            f"{fila['estandar']} (se esperaba {registro['cost']})."
        )
    return fila["codigo"]


# ============================================================
# PROCESO PRINCIPAL
# ============================================================


def procesar_creaciones(
    username: str,
    password: str,
    aplicacion: str,
    excel_path=None,
    crear_duplicados: bool = False,
    progress_callback=None,
    config=None,
) -> dict[str, object]:
    started = time.monotonic()
    config = config or load_config()

    if not username or not password:
        raise ValueError("Faltan las credenciales de SMILE Administrador.")
    if aplicacion != SEGUN_EXCEL and aplicacion not in APLICACIONES:
        raise ValueError("Elige la aplicación (CARA, GENERAL, PIEZA, SECCION, ENTRE DIENTES o Según el Excel).")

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
        escribir_log(log_path, excel_path.name, problema["row"], "", "", problema["description"],
                     "", "", OMITIDO, problema["problem"])

    total = len(registros)
    totales = {"creados": 0, "ya_existian": 0, "errores": 0}
    ya_existian = []
    sin_check_laboratorio = []

    def reportar(actual, mensaje):
        if progress_callback:
            progress_callback({"actual": actual, "total": total, **totales, "mensaje": mensaje})

    print(f"\nArchivo: {excel_path.name}")
    print(f"Tratamientos a crear: {total}")
    reportar(0, "Iniciando sesión en SMILE Administrador...")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        try:
            login_si_es_necesario(page, username, password, config)

            for indice, registro in enumerate(registros, start=1):
                aplic = aplicacion_para(registro, aplicacion)
                reportar(indice - 1, f"Creando tratamiento {indice} de {total}")
                print(f"\nProcesando {indice} de {total}: {registro['description']}")

                def registrar(codigo, estado, observacion):
                    escribir_log(log_path, excel_path.name, registro["row"], codigo,
                                 registro["subject"], registro["description"], aplic,
                                 registro["cost"], estado, observacion)

                codigo = ""
                try:
                    if not aplic:
                        raise CrearError(
                            "La fila no tiene APLICACION y se eligió «Según el Excel»."
                        )
                    ir_al_listado(page, config)
                    existentes = existentes_por_descripcion(page, registro["description"])
                    if existentes and not crear_duplicados:
                        detalle = ", ".join(
                            f"{f['codigo']} (costo {f['estandar']})" for f in existentes
                        )
                        totales["ya_existian"] += 1
                        ya_existian.append({"descripcion": registro["description"], "codigos": detalle})
                        registrar(existentes[0]["codigo"], YA_EXISTE,
                                  f"Ya existe con la misma descripción: {detalle}. No se creó.")
                        print(f"  Ya existe: {detalle}")
                        continue

                    codigo, mensaje = crear_tratamiento(page, registro, aplic, config)
                    codigo = verificar_creado(page, registro, codigo, config)
                    totales["creados"] += 1
                    nota = ""
                    if es_asignatura_laboratorio(registro["subject"]) and not registro["lab_work"]:
                        nota = (
                            " Sin «Lleva laboratorio»: no se indicó trabajo de "
                            "laboratorio y SMILE no guarda el check sin uno."
                        )
                        sin_check_laboratorio.append(
                            {"codigo": codigo, "descripcion": registro["description"]}
                        )
                    registrar(codigo, CREADO, f"Creado.{nota} {mensaje}".strip())
                    print(f"  Creado con código {codigo}")
                except Exception as error:
                    totales["errores"] += 1
                    mensaje = str(error).replace("\n", " ").strip()
                    print(f"  ERROR: {mensaje}")
                    registrar(codigo, ERROR, mensaje)
                    try:
                        page.screenshot(
                            path=str(config.error_dir / f"error_tratamiento_fila{registro['row']}_{int(time.time())}.png"),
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
    if totales["errores"] == 0:
        archivo_procesado = mover_sin_sobrescribir(excel_path, config.processed_dir)
        print(f"Excel movido a Procesados: {archivo_procesado}")
    else:
        print("El Excel se mantiene en Entrada porque hubo errores.")

    return {
        "total": total,
        **totales,
        "ya_existian_detalle": ya_existian,
        "sin_check_laboratorio": sin_check_laboratorio,
        "omitidos": len(analisis["issues"]),
        "archivo": str(excel_path),
        "archivo_procesado": str(archivo_procesado) if archivo_procesado else None,
        "log_path": str(log_path),
        "duration_seconds": time.monotonic() - started,
    }
