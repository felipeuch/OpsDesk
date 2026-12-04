[CmdletBinding()]
param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Stop-Build {
    param([string]$Message)

    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Invoke-Checked {
    param(
        [string]$Description,
        [scriptblock]$Command
    )

    Write-Host "`n==> $Description" -ForegroundColor Cyan
    & $Command

    if ($LASTEXITCODE -ne 0) {
        Stop-Build "$Description fallo con codigo $LASTEXITCODE."
    }
}

function Remove-BuildOutput {
    param([string]$Path)

    $fullPath = [System.IO.Path]::GetFullPath($Path)
    $rootPrefix = $script:ProjectRoot.TrimEnd("\") + "\"

    if (-not $fullPath.StartsWith(
        $rootPrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        Stop-Build "Se rechazo limpiar una ruta fuera del proyecto: $fullPath"
    }

    if (Test-Path -LiteralPath $fullPath) {
        Write-Host "Limpiando $fullPath"
        Remove-Item -LiteralPath $fullPath -Recurse -Force
    }
}

if ([System.Environment]::OSVersion.Platform -ne [System.PlatformID]::Win32NT) {
    Stop-Build "OpsDesk solo puede compilarse en Windows."
}

$script:ProjectRoot = [System.IO.Path]::GetFullPath(
    (Join-Path $PSScriptRoot "..")
)
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$SpecPath = Join-Path $ProjectRoot "packaging\OpsDesk.spec"
$IssPath = Join-Path $ProjectRoot "installer\OpsDesk.iss"
$VersionPath = Join-Path $ProjectRoot "src\opsdesk\version.py"
$RequirementsPath = Join-Path $ProjectRoot "requirements.txt"
$ExePath = Join-Path $ProjectRoot "dist\OpsDesk\OpsDesk.exe"
$InstallerPath = Join-Path $ProjectRoot "dist\installer\OpsDesk-Setup.exe"
$RoomResourcesSource = Join-Path $ProjectRoot (
    "src\opsdesk\modules\room_schedules\resources"
)
$RoomScriptSource = Join-Path $RoomResourcesSource "procesar_horarios.ps1"
$RoomTemplateSource = Join-Path $RoomResourcesSource "Plantilla_Horarios.xlsx"
$RoomResourcesBundled = Join-Path $ProjectRoot (
    "dist\OpsDesk\_internal\modules\room_schedules\resources"
)
$RoomScriptBundled = Join-Path $RoomResourcesBundled "procesar_horarios.ps1"
$RoomTemplateBundled = Join-Path $RoomResourcesBundled "Plantilla_Horarios.xlsx"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    Stop-Build "No se encontro .venv. Crea el entorno virtual del proyecto primero."
}

foreach ($requiredFile in @(
    $SpecPath,
    $IssPath,
    $VersionPath,
    $RequirementsPath,
    $RoomScriptSource,
    $RoomTemplateSource
)) {
    if (-not (Test-Path -LiteralPath $requiredFile -PathType Leaf)) {
        Stop-Build "Falta el archivo requerido: $requiredFile"
    }
}

$versionMatch = Select-String -LiteralPath $VersionPath -Pattern (
    '^__version__\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$'
)

if (-not $versionMatch) {
    Stop-Build "No se pudo leer una version valida desde $VersionPath"
}

$Version = $versionMatch.Matches[0].Groups[1].Value
Write-Host "Preparando OpsDesk $Version" -ForegroundColor Green

Invoke-Checked "Comprobar PyInstaller" {
    & $Python -B -c "import PyInstaller"
}

Invoke-Checked "Comprobar Playwright" {
    & $Python -B -c "import playwright"
}

Invoke-Checked "Comprobar dependencias instaladas" {
    & $Python -m pip check
}

Push-Location (Join-Path $ProjectRoot "src\opsdesk")
try {
    Invoke-Checked "Comprobar imports de OpsDesk" {
        & $Python -B -c (
            "import openpyxl; " +
            "import modules.smile_documents.automation; " +
            "import modules.room_schedules.automation; " +
            "import modules.smile_students.robot; " +
            "import modules.smile_students.automation; " +
            "import modules.smile_students.config; " +
            "import modules.smile_students_delete.robot; " +
            "import modules.smile_students_delete.automation; " +
            "import modules.smile_students_delete.config; " +
            "import modules.smile_unassign.robot; " +
            "import modules.smile_unassign.automation; " +
            "import modules.smile_unassign.config; " +
            "import modules.smile_assign.robot; " +
            "import modules.smile_assign.automation; " +
            "import modules.smile_assign.config; " +
            "import modules.smile_treatments.robot; " +
            "import modules.smile_treatments.automation; " +
            "import modules.smile_treatments.config; " +
            "from ui.pages.smile_treatments_create_page import SmileTreatmentsCreatePage; " +
            "from ui.workers.smile_treatments_create_worker import SmileTreatmentsCreateWorker; " +
            "import modules.smile_treatments.update_robot; " +
            "import modules.smile_treatments.update_automation; " +
            "from ui.pages.smile_treatments_update_page import SmileTreatmentsUpdatePage; " +
            "from ui.workers.smile_treatments_update_worker import SmileTreatmentsUpdateWorker; " +
            "import modules.smile_treatments.deactivate_robot; " +
            "import modules.smile_treatments.deactivate_automation; " +
            "from ui.pages.smile_treatments_deactivate_page import SmileTreatmentsDeactivatePage; " +
            "from ui.workers.smile_treatments_deactivate_worker import SmileTreatmentsDeactivateWorker; " +
            "from ui.pages.smile_assign_page import SmileAssignPage; " +
            "from ui.workers.smile_assign_worker import SmileAssignWorker; " +
            "from ui.pages.smile_unassign_page import SmileUnassignPage; " +
            "from ui.workers.smile_unassign_worker import SmileUnassignWorker; " +
            "import modules.smile_schedules.robot; " +
            "import modules.smile_schedules.automation; " +
            "import modules.smile_schedules.config; " +
            "import modules.smile_subjects.robot; " +
            "import modules.smile_subjects.automation; " +
            "import modules.smile_subjects.config; " +
            "from infrastructure.single_instance import SingleInstance; " +
            "from ui.theme import apply_theme; " +
            "from ui.widgets.excel_drop_zone import ExcelDropZone; " +
            "from ui.dialogs.message_dialogs import show_info; " +
            "from ui.pages.smile_students_page import SmileStudentsPage; " +
            "from ui.pages.smile_students_delete_page import SmileStudentsDeletePage; " +
            "from ui.pages.smile_schedules_page import SmileSchedulesPage; " +
            "from ui.pages.smile_subjects_page import SmileSubjectsPage; " +
            "from ui.workers.smile_students_worker import SmileStudentsWorker; " +
            "from ui.workers.smile_students_delete_worker import SmileStudentsDeleteWorker; " +
            "from ui.workers.smile_schedules_worker import SmileSchedulesWorker; " +
            "from ui.workers.smile_subjects_worker import SmileSubjectsWorker; " +
            "from ui.dialogs.smile_admin_credentials_dialog import " +
            "SmileAdminCredentialsDialog"
        )
    }
} finally {
    Pop-Location
}

$BrowserRoot = & $Python -B -c (
    "from pathlib import Path; import playwright; " +
    "print(Path(playwright.__file__).resolve().parent / " +
    "'driver' / 'package' / '.local-browsers')"
)

if ($LASTEXITCODE -ne 0 -or -not $BrowserRoot) {
    Stop-Build "No se pudo localizar la instalacion hermetica de Chromium."
}

$BrowserRoot = $BrowserRoot.Trim()
$Chromium = Get-ChildItem -LiteralPath $BrowserRoot -Directory `
    -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^chromium-[0-9]+$' } |
    Select-Object -First 1

if (-not $Chromium) {
    Stop-Build (
        "No se encontro Chromium dentro de Playwright. " +
        "Instalalo en la .venv con PLAYWRIGHT_BROWSERS_PATH=0 " +
        "antes de generar el build."
    )
}

$isccCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)

$Iscc = $null
$isccCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($isccCommand) {
    $Iscc = $isccCommand.Source
} else {
    $Iscc = $isccCandidates |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}

if (-not $Iscc) {
    Stop-Build "No se encontro ISCC.exe. Instala Inno Setup 6 antes de continuar."
}

if (-not $SkipTests) {
    Push-Location $ProjectRoot
    try {
        Invoke-Checked "Ejecutar tests" {
            & $Python -B -m unittest discover -s tests -p "test_*.py" -v
        }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "Tests omitidos mediante -SkipTests." -ForegroundColor Yellow
}

Remove-BuildOutput (Join-Path $ProjectRoot "build\OpsDesk")
Remove-BuildOutput (Join-Path $ProjectRoot "dist\OpsDesk")
Remove-BuildOutput (Join-Path $ProjectRoot "dist\installer")

Push-Location $ProjectRoot
try {
    $pyInstallerArgs = @(
        "-B",
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--workpath",
        (Join-Path $ProjectRoot "build"),
        "--distpath",
        (Join-Path $ProjectRoot "dist"),
        $SpecPath
    )
    $originalPath = $env:PATH
    $machinePath = [System.Environment]::GetEnvironmentVariable(
        "Path",
        "Machine"
    )
    $userPath = [System.Environment]::GetEnvironmentVariable(
        "Path",
        "User"
    )
    $env:PATH = (@($machinePath, $userPath) | Where-Object { $_ }) -join ";"

    try {
        Invoke-Checked "Generar aplicacion con PyInstaller" {
            & $Python @pyInstallerArgs
        }
    } finally {
        $env:PATH = $originalPath
    }
} finally {
    Pop-Location
}

if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    Stop-Build "PyInstaller termino sin generar $ExePath"
}

foreach ($bundledResource in @($RoomScriptBundled, $RoomTemplateBundled)) {
    if (-not (Test-Path -LiteralPath $bundledResource -PathType Leaf)) {
        Stop-Build (
            "El build no incluyo el recurso de Horarios de Salas: " +
            $bundledResource
        )
    }
}

$SourceTemplateHash = (Get-FileHash `
    -Algorithm SHA256 `
    -LiteralPath $RoomTemplateSource
).Hash
$BundledTemplateHash = (Get-FileHash `
    -Algorithm SHA256 `
    -LiteralPath $RoomTemplateBundled
).Hash

if ($SourceTemplateHash -ne $BundledTemplateHash) {
    Stop-Build (
        "La plantilla empaquetada no coincide con la plantilla fuente. " +
        "Fuente: $SourceTemplateHash. Build: $BundledTemplateHash."
    )
}

Write-Host (
    "Recursos de Horarios de Salas verificados. " +
    "SHA-256 plantilla: $SourceTemplateHash"
) -ForegroundColor Green

$BundledChromium = Get-ChildItem `
    -LiteralPath (Join-Path $ProjectRoot "dist\OpsDesk") `
    -Filter "chrome.exe" -File -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match '\.local-browsers' } |
    Select-Object -First 1

if (-not $BundledChromium) {
    Stop-Build "El EXE fue generado, pero Chromium no quedo incluido."
}

Write-Host "`n==> Verificar arranque de OpsDesk" -ForegroundColor Cyan
$smokeData = Join-Path $ProjectRoot (
    "build\smoke-programdata-" + [guid]::NewGuid().ToString("N")
)
New-Item -ItemType Directory -Path $smokeData -Force | Out-Null
$originalProgramData = $env:PROGRAMDATA
$originalSessionName = $env:SESSIONNAME
$env:SESSIONNAME = "OpsDeskBuild-" + [guid]::NewGuid().ToString("N")
$smokeProcess = $null
$secondProcess = $null

try {
    $env:PROGRAMDATA = $smokeData
    $smokeProcess = Start-Process `
        -FilePath $ExePath `
        -PassThru `
        -WindowStyle Hidden
    Start-Sleep -Seconds 5

    if ($smokeProcess.HasExited) {
        Stop-Build (
            "OpsDesk termino durante la prueba de arranque " +
            "con codigo $($smokeProcess.ExitCode)."
        )
    }

    Write-Host "`n==> Verificar Single Instance" -ForegroundColor Cyan
    $secondProcess = Start-Process `
        -FilePath $ExePath `
        -PassThru `
        -WindowStyle Hidden

    if (-not $secondProcess.WaitForExit(8000)) {
        Stop-Build (
            "La segunda instancia de OpsDesk no termino dentro de 8 segundos."
        )
    }

    Start-Sleep -Milliseconds 500
    if ($smokeProcess.HasExited) {
        Stop-Build (
            "La instancia principal termino durante la prueba de Single Instance."
        )
    }

    $packagedProcesses = @(
        Get-Process -Name "OpsDesk" -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Path -and [System.IO.Path]::GetFullPath($_.Path) -eq $ExePath
        }
    )
    if ($packagedProcesses.Count -ne 1) {
        Stop-Build (
            "Single Instance dejo $($packagedProcesses.Count) procesos " +
            "activos para el EXE empaquetado."
        )
    }
} finally {
    $env:PROGRAMDATA = $originalProgramData
    $env:SESSIONNAME = $originalSessionName
    if ($secondProcess -and -not $secondProcess.HasExited) {
        Stop-Process -Id $secondProcess.Id -Force
        $secondProcess.WaitForExit()
    }
    if ($smokeProcess -and -not $smokeProcess.HasExited) {
        Stop-Process -Id $smokeProcess.Id -Force
        $smokeProcess.WaitForExit()
    }
    try {
        Remove-Item -LiteralPath $smokeData -Recurse -Force -ErrorAction Stop
    } catch {
        Write-Warning (
            "Windows mantuvo una cache temporal de la prueba de arranque: " +
            $smokeData
        )
    }
}

Write-Host (
    "OpsDesk permanecio abierto y la segunda instancia termino correctamente."
) -ForegroundColor Green

Invoke-Checked "Generar instalador con Inno Setup" {
    & $Iscc "/DMyAppVersion=$Version" $IssPath
}

if (-not (Test-Path -LiteralPath $InstallerPath -PathType Leaf)) {
    Stop-Build "Inno Setup termino sin generar $InstallerPath"
}

Write-Host "`nBuild de OpsDesk $Version completado." -ForegroundColor Green
Write-Host "Aplicacion: $ExePath"
Write-Host "Instalador: $InstallerPath"
