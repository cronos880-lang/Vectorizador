param(
    [string]$RutaInstalacion = '',
    [string]$PaqueteLocal = '',
    [string]$Sha256Paquete = '',
    [switch]$SinConfirmar
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. (Join-Path $PSScriptRoot 'Comunes_Vectorizador_Precision.ps1')

$repo = 'cronos880-lang/Vectorizador'
$tag = 'precision-geometrica-prueba-03-reparacion-01'
$asset = 'Vectorizador_Precision_Geometrica_Windows_Portable_Prueba_03.zip'
$trabajo = Join-Path $env:TEMP ('Vectorizador_Precision_' + [guid]::NewGuid().ToString('N'))
$reserva = $null
$copia = $null

function Encontrar-Instalacion {
    $candidatos = @()
    foreach ($clave in @(
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )) {
        $candidatos += @(Get-ItemProperty -Path $clave -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -match '^Vectorizador\b' -and $_.InstallLocation } |
            ForEach-Object { $_.InstallLocation })
    }
    $candidatos += @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Vectorizador'),
        (Join-Path $env:ProgramFiles 'Vectorizador'),
        (Join-Path $env:LOCALAPPDATA 'Vectorizador'),
        'C:\Vectorizador'
    )
    foreach ($ruta in ($candidatos | Select-Object -Unique)) {
        if ((Test-Path -LiteralPath (Join-Path $ruta 'Vectorizador.exe') -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $ruta '_internal') -PathType Container)) {
            return $ruta
        }
    }
}

function Extraer-Paquete([string]$Zip, [string]$Destino) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archivo = [IO.Compression.ZipFile]::OpenRead($Zip)
    try {
        $exe = $false
        $librerias = $false
        foreach ($entrada in $archivo.Entries) {
            $ruta = $entrada.FullName.Replace('\', '/')
            $partes = $ruta.TrimEnd('/').Split('/')
            foreach ($parte in $partes) {
                if (!$parte -or $parte -match '[<>:"|?*\x00-\x1f]|[. ]$' -or
                    $parte -match '^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)' -or
                    $parte -ieq 'Archivos' -or $parte -like '*.vect') {
                    throw "Ruta inesperada en el ZIP: $ruta"
                }
            }
            if ($ruta -ieq 'Vectorizador.exe' -and !$exe) {
                $exe = $true
            }
            elseif ($ruta -ieq '_internal/') {
                continue
            }
            elseif ($partes.Count -ge 2 -and $partes[0] -ieq '_internal') {
                if (!$ruta.EndsWith('/')) { $librerias = $true }
            }
            else {
                throw "El ZIP contiene una entrada ajena al programa o duplicada: $ruta"
            }
        }
        if (!$exe -or !$librerias) { throw 'El ZIP no contiene Vectorizador.exe y sus librerias.' }
    }
    finally {
        $archivo.Dispose()
    }
    Expand-Archive -LiteralPath $Zip -DestinationPath $Destino
    Comprobar-Programa $Destino
}

try {
    Write-Host 'Vectorizador V2.6 - Precision geometrica PRUEBA 03'
    if ($PaqueteLocal) {
        if ($Sha256Paquete -notmatch '^[0-9a-fA-F]{64}$') {
            throw 'El paquete local requiere -Sha256Paquete con el SHA-256 del ZIP.'
        }
    }
    elseif ($Sha256Paquete) {
        throw '-Sha256Paquete se usa solo con -PaqueteLocal.'
    }
    if ($SinConfirmar -and !$RutaInstalacion) {
        throw '-SinConfirmar requiere -RutaInstalacion.'
    }
    if (!$RutaInstalacion) {
        $RutaInstalacion = Encontrar-Instalacion
        if ($RutaInstalacion) {
            $respuesta = Read-Host "Usar la instalacion $RutaInstalacion (S/N)"
            if ($respuesta -ine 'S') { $RutaInstalacion = '' }
        }
        if (!$RutaInstalacion) {
            $RutaInstalacion = Read-Host 'Escribe la carpeta que contiene Vectorizador.exe'
        }
    }
    elseif (!$SinConfirmar) {
        if ((Read-Host "Actualizar la instalacion $RutaInstalacion (S/N)") -ine 'S') { exit 0 }
    }
    $RutaInstalacion = Comprobar-Directorio $RutaInstalacion.Trim('"')
    Comprobar-Programa $RutaInstalacion
    $reserva = Reservar-Vectorizador

    [void][IO.Directory]::CreateDirectory($trabajo)
    $zip = Join-Path $trabajo $asset
    if ($PaqueteLocal) {
        Copy-Item -LiteralPath $PaqueteLocal -Destination $zip
    }
    else {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/tags/$tag" -TimeoutSec 45 -Headers @{'User-Agent'='Vectorizador-Updater'}
        $registro = @($release.assets | Where-Object { $_.name -ceq $asset })
        if ($registro.Count -ne 1 -or $registro[0].digest -notmatch '^sha256:([0-9a-fA-F]{64})$') {
            throw 'GitHub no ofrece el paquete y su SHA-256 verificado para esta prueba.'
        }
        $Sha256Paquete = $Matches[1]
        $descarga = "https://github.com/$repo/releases/download/$tag/$asset"
        Write-Host 'Descargando el paquete de GitHub...'
        $curl = Get-Command curl.exe -CommandType Application -ErrorAction SilentlyContinue
        if ($curl) {
            & $curl.Source --fail --location --progress-bar --connect-timeout 30 --max-time 900 --output $zip $descarga
            if ($LASTEXITCODE -ne 0) { throw 'No se pudo completar la descarga de GitHub.' }
        }
        else {
            Invoke-WebRequest -Uri $descarga -OutFile $zip -UseBasicParsing -TimeoutSec 900
        }
    }
    Write-Host 'Comprobando el SHA-256...'
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ine $Sha256Paquete) {
        throw 'El SHA-256 del ZIP no coincide. Se cancela la actualizacion.'
    }
    $programa = Join-Path $trabajo 'programa'
    Write-Host 'Extrayendo el programa...'
    Extraer-Paquete $zip $programa

    $nombreCopia = 'Antes_Precision_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N')
    $copia = Join-Path (Obtener-RaizCopias) $nombreCopia
    Write-Host 'Guardando copia y sustituyendo los archivos del programa...'
    Copiar-Programa $RutaInstalacion $copia
    Comprobar-Programa $copia
    @{ ubicacion = $RutaInstalacion; fecha = (Get-Date -Format 's'); prueba = $tag } |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $copia 'info_actualizacion.json') -Encoding UTF8
    Sustituir-Programa $programa $RutaInstalacion
    Write-Host "Actualizacion de prueba instalada en $RutaInstalacion" -ForegroundColor Green
    Write-Host "Copia de recuperacion: $copia"
}
catch {
    Write-Host ("Error: " + $_.Exception.Message) -ForegroundColor Red
    if ($copia -and (Test-Path -LiteralPath (Join-Path $copia 'info_actualizacion.json') -PathType Leaf)) {
        Write-Host "Copia de recuperacion: $copia"
    }
    exit 1
}
finally {
    if ($reserva) { $reserva.Dispose() }
    if (Test-Path -LiteralPath $trabajo) {
        Remove-Item -LiteralPath $trabajo -Recurse -Force -ErrorAction SilentlyContinue
    }
}
