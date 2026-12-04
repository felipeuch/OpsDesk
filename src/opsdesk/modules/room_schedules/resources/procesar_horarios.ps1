[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$EntradaDir,

    [Parameter(Mandatory = $true)]
    [string]$SalidaDir,

    [Parameter(Mandatory = $true)]
    [string]$ProcesadosDir,

    [Parameter(Mandatory = $true)]
    [string]$LogsDir,

    [Parameter(Mandatory = $true)]
    [string]$PlantillaPath
)

$ErrorActionPreference = "Stop"

# ============================================================
# AUTOMATIZACION DE HORARIOS DE SALAS
# Version estable: horas correctas y modulos vacios ocultos.
# Genera DOS archivos:
#   - HORARIOS SEMANA ... .xlsx                      solo modulos con horario
#   - HORARIOS SEMANA ... (TODOS LOS MODULOS).xlsx   los 8 modulos visibles
# Requiere Microsoft Excel instalado en Windows.
# ============================================================

New-Item -ItemType Directory -Force -Path $EntradaDir, $SalidaDir, $ProcesadosDir, $LogsDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$logPath = Join-Path $LogsDir "proceso_$timestamp.log"

function Write-Log {
    param([string]$Mensaje)
    $linea = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Mensaje
    Write-Host $linea
    Add-Content -Path $logPath -Value $linea -Encoding UTF8
}

function Release-ComObject {
    param($Objeto)
    if ($null -ne $Objeto) {
        try {
            [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($Objeto)
        }
        catch {}
    }
}

function Get-NextWeekDates {
    $hoy = (Get-Date).Date
    $diaSemana = [int]$hoy.DayOfWeek  # Domingo=0, Lunes=1, ..., Sabado=6

    if ($diaSemana -eq 0) {
        $diasHastaLunes = 1
    }
    else {
        $diasHastaLunes = 8 - $diaSemana
    }

    $lunes = $hoy.AddDays($diasHastaLunes)
    $domingo = $lunes.AddDays(6)

    return [PSCustomObject]@{
        Lunes = $lunes
        Domingo = $domingo
    }
}

# Horarios oficiales de los modulos del reporte SMILE.
# Se aplican en todas las hojas para que la grilla coincida con la hoja principal.
$script:ModuleSchedule = @{
    1 = "08:30 - 09:40"
    2 = "09:50 - 11:00"
    3 = "11:10 - 12:20"
    4 = "12:30 - 13:40"
    5 = "13:50 - 15:00"
    6 = "15:10 - 16:20"
    7 = "16:30 - 17:40"
    8 = "17:50 - 19:00"
}

$script:ModuleEndMinutes = @{
    1 = 580   # 09:40
    2 = 660   # 11:00
    3 = 740   # 12:20
    4 = 820   # 13:40
    5 = 900   # 15:00
    6 = 980   # 16:20
    7 = 1060  # 17:40
    8 = 1140  # 19:00
}

function Normalize-Text {
    param([string]$Texto)
    if ([string]::IsNullOrWhiteSpace($Texto)) { return "" }

    $normalizado = $Texto.Trim().Normalize([Text.NormalizationForm]::FormD)
    $builder = New-Object Text.StringBuilder

    foreach ($caracter in $normalizado.ToCharArray()) {
        $categoria = [Globalization.CharUnicodeInfo]::GetUnicodeCategory($caracter)
        if ($categoria -ne [Globalization.UnicodeCategory]::NonSpacingMark) {
            [void]$builder.Append($caracter)
        }
    }

    return (($builder.ToString() -replace '\s+', ' ').ToUpperInvariant())
}

function Get-RoomKey {
    param([string]$RoomName)

    $normalized = Normalize-Text $RoomName
    if ($normalized -match '^FLORIDA\(S\)8(?:\s|$)') {
        return "FLORIDA(S)8"
    }
    if ($normalized -match '^(LFAA[123]|LFS5[ABC])(?:\s|$)') {
        return $Matches[1]
    }

    return $normalized
}

function Find-MainSheet {
    param($Workbook)

    # Primero intenta por nombre aproximado.
    for ($i = 1; $i -le $Workbook.Worksheets.Count; $i++) {
        $ws = $Workbook.Worksheets.Item($i)
        try {
            $nombre = [string]$ws.Name
            if ($nombre -like "Rpt_SemanaldeSalas*") {
                return $ws
            }
        }
        finally {
            if ($null -ne $ws -and $ws.Name -notlike "Rpt_SemanaldeSalas*") {
                Release-ComObject $ws
            }
        }
    }

    # Si el nombre cambia, busca por encabezados caracteristicos.
    for ($i = 1; $i -le $Workbook.Worksheets.Count; $i++) {
        $ws = $Workbook.Worksheets.Item($i)
        $espacio = Normalize-Text ([string]$ws.Cells.Item(5, 8).Text)
        $modulo = Normalize-Text ([string]$ws.Cells.Item(5, 10).Text)
        $lunes = Normalize-Text ([string]$ws.Cells.Item(5, 13).Text)

        if ($espacio -eq "ESPACIO" -and $modulo -eq "MODULO" -and $lunes -like "LUNES*") {
            return $ws
        }

        Release-ComObject $ws
    }

    throw "No se encontro la hoja principal del reporte. Debe contener los encabezados Espacio, Modulo y Lunes."
}

function Convert-TimeToMinutes {
    param([string]$Hora)
    if ($Hora -notmatch '^(\d{1,2}):(\d{2})$') { return $null }
    return ([int]$Matches[1] * 60) + [int]$Matches[2]
}

function Get-EndModule {
    param(
        [string]$TextoReserva,
        [int]$ModuloInicial
    )

    $moduloFinal = $ModuloInicial

    if ($TextoReserva -match '\[(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\]\s*$') {
        $minutosFin = Convert-TimeToMinutes $Matches[2]

        if ($null -ne $minutosFin) {
            foreach ($modulo in 1..8) {
                if ($minutosFin -le [int]$script:ModuleEndMinutes[$modulo]) {
                    $moduloFinal = $modulo
                    break
                }
            }

            if ($minutosFin -gt [int]$script:ModuleEndMinutes[8]) {
                $moduloFinal = 8
            }
        }
    }

    if ($moduloFinal -lt $ModuloInicial) { $moduloFinal = $ModuloInicial }
    if ($moduloFinal -gt 8) { $moduloFinal = 8 }

    return $moduloFinal
}

function Get-ColorForReservation {
    param([string]$Texto)

    # Excel usa BGR internamente. La funcion RGB de PowerShell no existe,
    # por eso calculamos: R + (G * 256) + (B * 65536).
    if ($Texto -match '^\s*\(RLIB\)') {
        return (0 + (176 * 256) + (80 * 65536))       # Verde
    }

    if ($Texto -match '^\s*\((RFIJ|LIBE)\)') {
        return (255 + (153 * 256) + (0 * 65536))      # Naranjo
    }

    return 0  # Negro
}

function Set-WeekHeaders {
    param(
        $Worksheet,
        [datetime]$Lunes,
        [datetime]$Domingo
    )

    $Worksheet.Range("B6").Value2 = "{0} al {1}" -f $Lunes.ToString("dd/MM/yyyy"), $Domingo.ToString("dd/MM/yyyy")

    $miercoles = "Mi" + [char]0x00E9 + "rcoles"
    $sabado = "S" + [char]0x00E1 + "bado"
    $dias = @("Lunes", "Martes", $miercoles, "Jueves", "Viernes", $sabado)
    for ($i = 0; $i -lt 6; $i++) {
        $fecha = $Lunes.AddDays($i)
        $columna = 4 + $i  # D a I
        $Worksheet.Cells.Item(10, $columna).Value2 = "$($dias[$i])`n$($fecha.ToString('dd/MM/yyyy'))"
    }

    # Domingo no se utiliza: queda oculto y fuera del area de impresion.
    $Worksheet.Columns.Item(10).Hidden = $true

    $Worksheet.PageSetup.PrintArea = '$A$1:$I$27'
    $Worksheet.PageSetup.Orientation = 2       # xlLandscape
    $Worksheet.PageSetup.Zoom = $false
    $Worksheet.PageSetup.FitToPagesWide = 1
    $Worksheet.PageSetup.FitToPagesTall = 1
}

function Set-ModuleSchedule {
    param($Worksheet)

    for ($modulo = 1; $modulo -le 8; $modulo++) {
        $filaModulo = 12 + (2 * ($modulo - 1))
        $filaHorario = $filaModulo + 1

        $Worksheet.Cells.Item($filaModulo, 3).Value2 = $modulo
        $Worksheet.Cells.Item($filaHorario, 3).Value2 = [string]$script:ModuleSchedule[$modulo]
    }
}

function Reset-RoomSheet {
    param(
        $Worksheet,
        [string]$RoomDisplayName,
        [string]$RoomTitle,
        [int]$Capacity
    )

    # Borra las combinaciones variables de reservas anteriores.
    try { $Worksheet.Range("D12:J27").UnMerge() } catch {}

    # Limpia contenidos de lunes a sabado.
    $Worksheet.Range("D12:I27").ClearContents()

    # Copia la grilla base de la columna Domingo (vacia en la plantilla)
    # hacia cada dia de lunes a sabado. Se usa Copy(Destination) en vez de
    # PasteSpecial porque algunas versiones de Excel/PowerShell no exponen
    # correctamente Range.PasteSpecial mediante COM.
    $sourceTemplate = $Worksheet.Range("J12:J27")
    try {
        for ($col = 4; $col -le 9; $col++) {
            $destination = $Worksheet.Range(
                $Worksheet.Cells.Item(12, $col),
                $Worksheet.Cells.Item(27, $col)
            )
            try {
                $sourceTemplate.Copy($destination)
                $destination.ClearContents()
            }
            finally {
                Release-ComObject $destination
            }
        }
    }
    finally {
        Release-ComObject $sourceTemplate
    }

    # Restaura la grilla base: cada modulo ocupa dos filas.
    for ($col = 4; $col -le 9; $col++) {
        for ($fila = 12; $fila -le 26; $fila += 2) {
            $rango = $Worksheet.Range($Worksheet.Cells.Item($fila, $col), $Worksheet.Cells.Item($fila + 1, $col))
            $rango.Merge()
            $rango.HorizontalAlignment = -4108  # xlCenter
            $rango.VerticalAlignment = -4108
            $rango.WrapText = $true
            Release-ComObject $rango
        }
    }

    $Worksheet.Range("A12").Value2 = $RoomDisplayName
    $Worksheet.Range("B12").Value2 = $Capacity
    $Worksheet.Range("E4").Value2 = $RoomTitle

    # Actualiza los horarios de los modulos para que coincidan con el reporte principal.
    Set-ModuleSchedule -Worksheet $Worksheet

    # Limpia y oculta domingo.
    $Worksheet.Range("J12:J27").ClearContents()
    $Worksheet.Columns.Item(10).Hidden = $true
}

function Show-AllModules {
    param($Worksheet)

    $allModuleRows = $Worksheet.Range("A12:A27")
    try {
        $allModuleRows.EntireRow.Hidden = $false
    }
    finally {
        Release-ComObject $allModuleRows
    }
}

function Hide-EmptyModules {
    param(
        $Worksheet,
        $Events
    )

    # Primero deja visibles todos los modulos. Esto evita conservar filas
    # ocultas si la plantilla fue utilizada anteriormente.
    $allModuleRows = $Worksheet.Range("A12:A27")
    try {
        $allModuleRows.EntireRow.Hidden = $false
    }
    finally {
        Release-ComObject $allModuleRows
    }

    # Registra los modulos que realmente contienen al menos una reserva.
    $usedModules = @{}
    foreach ($event in $Events) {
        $firstModule = [int]$event.StartModule
        $lastModule = [int]$event.EndModule

        if ($firstModule -lt 1) { $firstModule = 1 }
        if ($lastModule -gt 8) { $lastModule = 8 }
        if ($lastModule -lt $firstModule) { $lastModule = $firstModule }

        for ($module = $firstModule; $module -le $lastModule; $module++) {
            $usedModules[$module] = $true
        }
    }

    # Cada modulo ocupa dos filas: numero de modulo y horario.
    # Si no tiene reservas en ningun dia, se ocultan ambas filas.
    for ($module = 1; $module -le 8; $module++) {
        $firstRow = 12 + (2 * ($module - 1))
        $lastRow = $firstRow + 1
        $rangeAddress = "A" + $firstRow + ":A" + $lastRow
        $moduleRows = $Worksheet.Range($rangeAddress)

        try {
            $moduleRows.EntireRow.Hidden = -not $usedModules.ContainsKey($module)
        }
        finally {
            Release-ComObject $moduleRows
        }
    }
}

function Add-Reservation {
    param(
        $Worksheet,
        [int]$DayIndex,
        [int]$StartModule,
        [int]$EndModule,
        [string]$Text
    )

    $col = 4 + $DayIndex  # 0=Lunes (D), 5=Sabado (I)
    $topRow = 12 + (2 * ($StartModule - 1))
    $bottomRow = 13 + (2 * ($EndModule - 1))

    if ($topRow -lt 12) { $topRow = 12 }
    if ($bottomRow -gt 27) { $bottomRow = 27 }

    $target = $Worksheet.Range($Worksheet.Cells.Item($topRow, $col), $Worksheet.Cells.Item($bottomRow, $col))

    # Descombina los modulos base que ocupara la reserva y crea una sola celda.
    try { $target.UnMerge() } catch {}
    $target.Merge()
    $target.Value2 = $Text
    $target.WrapText = $true
    $target.HorizontalAlignment = -4108
    $target.VerticalAlignment = -4108
    $target.Font.Name = "Arial"
    $target.Font.Size = 10
    $target.Font.Bold = $false
    $target.Font.Color = Get-ColorForReservation $Text

    # Borde exterior de la reserva.
    foreach ($borderIndex in @(7, 8, 9, 10)) { # izquierda, superior, inferior, derecha
        $border = $target.Borders.Item($borderIndex)
        $border.LineStyle = 1   # xlContinuous
        $border.Weight = 2      # xlThin
        Release-ComObject $border
    }

    Release-ComObject $target
}

# Mapeo entre nombre del reporte principal y hoja final.
$roomMap = @{
    "FLORIDA(S)8" = [PSCustomObject]@{ Sheet="Foyer -3"; Title="Foyer -3" }
    "LFAA1"        = [PSCustomObject]@{ Sheet="Aud 1"; Title="Auditorio 1" }
    "LFAA2"        = [PSCustomObject]@{ Sheet="Aud 2"; Title="Auditorio 2" }
    "LFAA3"        = [PSCustomObject]@{ Sheet="Aud 3"; Title="Auditorio 3" }
    "LFS5A"        = [PSCustomObject]@{ Sheet="Sala 5A"; Title="Sala 5A" }
    "LFS5B"        = [PSCustomObject]@{ Sheet="Sala 5B"; Title="Sala 5B" }
    "LFS5C"        = [PSCustomObject]@{ Sheet="Sala 5C"; Title="Sala 5C" }
}

$allowedOutputSheets = @("Foyer -3", "Aud 1", "Aud 2", "Aud 3", "2 norte", "Sala 5A", "Sala 5B", "Sala 5C")

$inputFiles = @(Get-ChildItem -Path $EntradaDir -File -Filter "*.xlsx" |
    Where-Object { $_.Name -notlike '~$*' } |
    Sort-Object LastWriteTime -Descending)

if ($inputFiles.Count -eq 0) {
    Write-Log "No hay archivos .xlsx en la carpeta Entrada."
    Write-Log "Deja alli el reporte semanal original y vuelve a ejecutar."
    exit 1
}

if (-not (Test-Path $PlantillaPath)) {
    Write-Log "No existe la plantilla: $PlantillaPath"
    exit 1
}

$inputFile = $inputFiles[0]
if ($inputFiles.Count -gt 1) {
    Write-Log "Hay varios Excel en Entrada. Se procesara el mas reciente: $($inputFile.Name)"
}

$semana = Get-NextWeekDates
$outputBaseName = "HORARIOS SEMANA {0} AL {1}" -f $semana.Lunes.ToString("dd-MM-yyyy"), $semana.Domingo.ToString("dd-MM-yyyy")
$outputPath = Join-Path $SalidaDir ($outputBaseName + ".xlsx")

if (Test-Path $outputPath) {
    $outputPath = Join-Path $SalidaDir ("{0}_REPROCESO_{1}.xlsx" -f $outputBaseName, (Get-Date -Format "HHmmss"))
}

# Version con todos los modulos visibles (mismo nombre + sufijo).
$outputPathTodos = Join-Path $SalidaDir (
    [IO.Path]::GetFileNameWithoutExtension($outputPath) + " (TODOS LOS MODULOS).xlsx"
)

Copy-Item -Path $PlantillaPath -Destination $outputPath -Force

$excel = $null
$sourceWb = $null
$outputWb = $null
$mainSheet = $null

try {
    Write-Log "Archivo de entrada: $($inputFile.FullName)"
    Write-Log "Semana de salida: $($semana.Lunes.ToString('dd/MM/yyyy')) al $($semana.Domingo.ToString('dd/MM/yyyy'))"

    $excel = New-Object -ComObject Excel.Application
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.ScreenUpdating = $false

    $sourceWb = $excel.Workbooks.Open($inputFile.FullName, 0, $true)
    $outputWb = $excel.Workbooks.Open($outputPath)

    $mainSheet = Find-MainSheet $sourceWb
    Write-Log "Hoja principal encontrada: $($mainSheet.Name)"
    Write-Log "Horarios de modulos aplicados: 08:30-09:40, 09:50-11:00, 11:10-12:20, 12:30-13:40, 13:50-15:00, 15:10-16:20, 16:30-17:40 y 17:50-19:00."

    # Borra de la salida cualquier hoja que no sea una de las hojas finales.
    for ($i = $outputWb.Worksheets.Count; $i -ge 1; $i--) {
        $wsTemp = $outputWb.Worksheets.Item($i)
        $nombreTemp = [string]$wsTemp.Name
        if ($allowedOutputSheets -notcontains $nombreTemp) {
            $wsTemp.Delete()
        }
        Release-ComObject $wsTemp
    }

    # Inicializa listas de eventos por hoja.
    $eventsBySheet = @{}
    $capacityBySheet = @{}
    $displayNameBySheet = @{}
    $recognizedSheets = @{}
    foreach ($mapEntry in $roomMap.GetEnumerator()) {
        $eventsBySheet[$mapEntry.Value.Sheet] = New-Object System.Collections.ArrayList
    }

    $lastRow = $mainSheet.UsedRange.Rows.Count
    $currentRoomKey = ""
    $currentRoomOriginal = ""
    $currentCapacity = 0

    for ($row = 6; $row -le $lastRow; $row++) {
        $roomText = ([string]$mainSheet.Cells.Item($row, 8).Text).Trim()

        if (-not [string]::IsNullOrWhiteSpace($roomText) -and $roomText -ne "43") {
            $currentRoomOriginal = $roomText
            $currentRoomKey = Get-RoomKey $roomText

            $capacityText = ([string]$mainSheet.Cells.Item($row, 9).Text).Trim()
            $parsedCapacity = 0
            [void][int]::TryParse($capacityText, [ref]$parsedCapacity)
            $currentCapacity = $parsedCapacity
        }

        if (-not $roomMap.ContainsKey($currentRoomKey)) { continue }

        $moduleText = ([string]$mainSheet.Cells.Item($row, 10).Text).Trim()
        if ($moduleText -notmatch '^\s*(\d+)') { continue }

        $startModule = [int]$Matches[1]
        if ($startModule -lt 1 -or $startModule -gt 8) { continue }

        $mapInfo = $roomMap[$currentRoomKey]
        $recognizedSheets[$mapInfo.Sheet] = $true
        $capacityBySheet[$mapInfo.Sheet] = $currentCapacity
        $displayNameBySheet[$mapInfo.Sheet] = $currentRoomOriginal

        for ($dayIndex = 0; $dayIndex -lt 6; $dayIndex++) {
            $sourceColumn = 13 + $dayIndex  # M a R
            $reservationText = ([string]$mainSheet.Cells.Item($row, $sourceColumn).Text).Trim()

            if ([string]::IsNullOrWhiteSpace($reservationText) -or $reservationText -eq "43") {
                continue
            }

            $endModule = $startModule

            $event = [PSCustomObject]@{
                DayIndex = $dayIndex
                StartModule = $startModule
                EndModule = $endModule
                Text = $reservationText
            }

            [void]$eventsBySheet[$mapInfo.Sheet].Add($event)
        }
    }

    if ($recognizedSheets.Count -ne $roomMap.Count) {
        $missingSheets = @(
            $roomMap.Values |
                ForEach-Object { $_.Sheet } |
                Where-Object { -not $recognizedSheets.ContainsKey($_) } |
                Sort-Object
        )
        throw "No se reconocieron todas las salas esperadas. Faltan: $($missingSheets -join ', '). Revisa si SMILE cambio los nombres del reporte."
    }

    Write-Log "Salas reconocidas: $($recognizedSheets.Count) de $($roomMap.Count)."

    # Completa hojas dinamicas.
    foreach ($mapEntry in $roomMap.GetEnumerator()) {
        $info = $mapEntry.Value
        $ws = $outputWb.Worksheets.Item($info.Sheet)

        $capacity = 0
        if ($capacityBySheet.ContainsKey($info.Sheet)) { $capacity = [int]$capacityBySheet[$info.Sheet] }

        $displayName = $mapEntry.Key
        if ($displayNameBySheet.ContainsKey($info.Sheet)) { $displayName = [string]$displayNameBySheet[$info.Sheet] }

        Reset-RoomSheet -Worksheet $ws -RoomDisplayName $displayName -RoomTitle $info.Title -Capacity $capacity
        Set-WeekHeaders -Worksheet $ws -Lunes $semana.Lunes -Domingo $semana.Domingo

        foreach ($event in $eventsBySheet[$info.Sheet]) {
            Add-Reservation -Worksheet $ws -DayIndex $event.DayIndex -StartModule $event.StartModule -EndModule $event.EndModule -Text $event.Text
        }

        # Primero quedan los 8 modulos visibles (version TODOS LOS MODULOS).
        # Los vacios se ocultan mas abajo, despues de guardar esa copia.
        Show-AllModules -Worksheet $ws

        $usedModuleCount = @(
            $eventsBySheet[$info.Sheet] |
                ForEach-Object { [int]$_.StartModule } |
                Sort-Object -Unique
        ).Count

        Write-Log "Hoja $($info.Sheet): $($eventsBySheet[$info.Sheet].Count) reservas en $usedModuleCount modulo(s)."
        Release-ComObject $ws
    }

    # 2 norte: contenido fijo; solo se actualizan fechas y se quita domingo.
    $norte = $outputWb.Worksheets.Item("2 norte")
    Set-WeekHeaders -Worksheet $norte -Lunes $semana.Lunes -Domingo $semana.Domingo
    Set-ModuleSchedule -Worksheet $norte
    $norte.Columns.Item(10).Hidden = $true
    $norte.PageSetup.PrintArea = '$A$1:$I$27'
    Write-Log "Hoja 2 norte conservada con contenido fijo."
    Release-ComObject $norte

    # 1) Copia con TODOS los modulos visibles.
    $outputWb.SaveCopyAs($outputPathTodos)
    Write-Log "Archivo generado (todos los modulos): $outputPathTodos"

    # 2) Archivo habitual: se ocultan los modulos sin reservas.
    foreach ($mapEntry in $roomMap.GetEnumerator()) {
        $info = $mapEntry.Value
        $ws = $outputWb.Worksheets.Item($info.Sheet)
        try {
            Hide-EmptyModules -Worksheet $ws -Events $eventsBySheet[$info.Sheet]
        }
        finally {
            Release-ComObject $ws
        }
    }
    Write-Log "Modulos vacios ocultos en el archivo habitual."

    # No se modifica CutCopyMode: PowerShell Interop solo acepta xlCopy/xlCut.
    $outputWb.Save()

    Write-Log "Archivo generado: $outputPath"

    # Cierra el archivo original antes de moverlo a Procesados.
    if ($null -ne $sourceWb) {
        $sourceWb.Close($false)
        Release-ComObject $sourceWb
        $sourceWb = $null
    }

    $processedName = "{0}_{1}{2}" -f $inputFile.BaseName, $timestamp, $inputFile.Extension
    $processedPath = Join-Path $ProcesadosDir $processedName
    Move-Item -Path $inputFile.FullName -Destination $processedPath -Force
    Write-Log "Original movido a Procesados: $processedPath"
}
catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    if (Test-Path $outputPath) {
        try { Remove-Item $outputPath -Force } catch {}
    }
    if ($outputPathTodos -and (Test-Path $outputPathTodos)) {
        try { Remove-Item $outputPathTodos -Force } catch {}
    }
    exit 1
}
finally {
    if ($null -ne $mainSheet) { Release-ComObject $mainSheet }

    if ($null -ne $sourceWb) {
        try { $sourceWb.Close($false) } catch {}
        Release-ComObject $sourceWb
    }

    if ($null -ne $outputWb) {
        try { $outputWb.Close($true) } catch {}
        Release-ComObject $outputWb
    }

    if ($null -ne $excel) {
        try { $excel.ScreenUpdating = $true } catch {}
        try { $excel.Quit() } catch {}
        Release-ComObject $excel
    }

    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}

Write-Log "Proceso completado correctamente."
exit 0
