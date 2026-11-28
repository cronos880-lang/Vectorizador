$NombresPrograma = @('_internal', 'Vectorizador.exe')

function Obtener-RaizCopias {
    if (!$env:LOCALAPPDATA) { throw 'Windows no ha definido LOCALAPPDATA.' }
    Join-Path $env:LOCALAPPDATA 'Vectorizador\Copias_actualizacion_Precision'
}

function Reservar-Vectorizador {
    $creado = $false
    $reserva = [System.Threading.Mutex]::new($false, 'Local\Vectorizador_V2_6', [ref]$creado)
    if (!$creado -or (Get-Process -Name Vectorizador -ErrorAction SilentlyContinue)) {
        $reserva.Dispose()
        throw 'Cierra Vectorizador desde su icono V junto al reloj y vuelve a intentarlo.'
    }
    return $reserva
}

function Comprobar-Directorio([string]$Ruta) {
    $dir = Get-Item -LiteralPath $Ruta -Force
    if (!$dir.PSIsContainer -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Se requiere una carpeta local sin enlaces: $Ruta"
    }
    return $dir.FullName
}

function Comprobar-Programa([string]$Ruta, [switch]$PermitirAusentes) {
    $pendientes = New-Object System.Collections.Stack
    foreach ($nombre in $NombresPrograma) {
        $item = Get-Item -LiteralPath (Join-Path $Ruta $nombre) -Force -ErrorAction SilentlyContinue
        if (!$item) {
            if (!$PermitirAusentes) { throw "Falta $nombre en $Ruta." }
            continue
        }
        if ($item.PSIsContainer -ne ($nombre -eq '_internal')) {
            throw "Formato de instalacion incompatible: $nombre."
        }
        $pendientes.Push($item)
    }
    while ($pendientes.Count) {
        $item = $pendientes.Pop()
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "El programa contiene un enlace no compatible: $($item.FullName)"
        }
        if ($item.Name -ieq 'Archivos' -or $item.Extension -ieq '.vect') {
            throw "Se han encontrado datos dentro de la carpeta de programa: $($item.FullName)"
        }
        if ($item.PSIsContainer) {
            foreach ($hijo in Get-ChildItem -LiteralPath $item.FullName -Force) {
                $pendientes.Push($hijo)
            }
        }
    }
}

function Copiar-Programa([string]$Origen, [string]$Destino) {
    [void][IO.Directory]::CreateDirectory($Destino)
    foreach ($nombre in $NombresPrograma) {
        Copy-Item -LiteralPath (Join-Path $Origen $nombre) -Destination (Join-Path $Destino $nombre) -Recurse -Force
    }
}

function Sustituir-Programa([string]$Origen, [string]$Destino) {
    # Preparar en la misma unidad para mover las carpetas completas.
    $etapa = Join-Path $Destino ('.vectorizador_precision_' + [guid]::NewGuid().ToString('N'))
    $nuevo = Join-Path $etapa 'nuevo'
    $anterior = Join-Path $etapa 'anterior'
    $retirados = @()
    $colocados = @()
    $limpiar = $true
    try {
        Copiar-Programa $Origen $nuevo
        Comprobar-Programa $nuevo
        [void][IO.Directory]::CreateDirectory($anterior)
        foreach ($nombre in $NombresPrograma) {
            $actual = Join-Path $Destino $nombre
            if (Test-Path -LiteralPath $actual) {
                Move-Item -LiteralPath $actual -Destination (Join-Path $anterior $nombre)
                $retirados += $nombre
            }
        }
        foreach ($nombre in $NombresPrograma) {
            Move-Item -LiteralPath (Join-Path $nuevo $nombre) -Destination (Join-Path $Destino $nombre)
            $colocados += $nombre
        }
    }
    catch {
        $errorOriginal = $_
        $errores = @()
        foreach ($nombre in $colocados) {
            try {
                Move-Item -LiteralPath (Join-Path $Destino $nombre) -Destination (Join-Path $nuevo $nombre)
            }
            catch { $errores += $_.Exception.Message }
        }
        foreach ($nombre in $retirados) {
            try {
                Move-Item -LiteralPath (Join-Path $anterior $nombre) -Destination (Join-Path $Destino $nombre)
            }
            catch { $errores += $_.Exception.Message }
        }
        if ($errores.Count) {
            $limpiar = $false
            throw "Fallo: $($errorOriginal.Exception.Message). Recuperacion incompleta. Se conserva la carpeta $etapa. $($errores -join ' ')"
        }
        throw $errorOriginal
    }
    finally {
        if ($limpiar -and (Test-Path -LiteralPath $etapa)) {
            Remove-Item -LiteralPath $etapa -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
