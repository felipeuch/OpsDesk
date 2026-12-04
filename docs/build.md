# Build de OpsDesk

La versión 0.5.0 de la aplicación se define en `src/opsdesk/version.py`.
Incluye Documentos SMILE, Horarios de Salas, Crear Alumnos SMILE, Asignar
Horarios a Alumnos y Asignar Asignaturas a Alumnos.

## Preparar el entorno

Desde la raíz del proyecto, crea la `.venv` e instala las dependencias:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

El build requiere Inno Setup 6 y una instalación hermética de Chromium dentro
de Playwright. Solo si Chromium no está disponible, instálalo así:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "0"
.\.venv\Scripts\python.exe -m playwright install chromium
```

## Ejecutar tests

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v
```

## Generar la release

```powershell
.\scripts\build.ps1
```

El script detiene el build si los tests fallan. Para omitirlos de forma
excepcional:

```powershell
.\scripts\build.ps1 -SkipTests
```

## Artefactos

- Aplicación: `dist/OpsDesk/OpsDesk.exe`
- Instalador: `dist/installer/OpsDesk-Setup.exe`

El proceso de build no modifica `C:\ProgramData\OpsDesk`.
También incluye el script y la plantilla requeridos por Horarios de Salas.

OpsDesk debe ejecutarse como usuario normal para permitir Drag & Drop desde
Windows Explorer. El instalador puede solicitar privilegios administrativos.
La aplicación utiliza Single Instance: una segunda apertura activa la ventana
existente en vez de crear otra instancia.
