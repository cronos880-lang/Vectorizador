param(
    [switch]$Restaurar,
    [string]$RutaInstalacion = '',
    [string]$RutaCopia = '',
    [switch]$SinConfirmar
)
$ErrorActionPreference = 'Stop'
$nombres = @('Vectorizador.html', 'editor.js', 'mejoras.js')
$raizCopias = Join-Path $env:LOCALAPPDATA 'Vectorizador\Copias_edicion_CAD'
$manifiesto = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'manifiesto.json') | ConvertFrom-Json
$paquete = Join-Path $PSScriptRoot 'Programa'
$reserva = $null
$copia = $null
$confirmada = $false

function Directorio-Local([string]$Ruta) {
    $item = Get-Item -LiteralPath $Ruta -Force
    if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Carpeta insuficiente o enlazada: $Ruta"
    }
    return $item.FullName
}

function Huella([string]$Ruta) {
    $item = Get-Item -LiteralPath $Ruta -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Archivo de programa incompatible: $Ruta"
    }
    return (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
}

function Comprobar-Archivos([string]$Carpeta, [string]$Version, [switch]$Mixto) {
    foreach ($nombre in $nombres) {
        $real = Huella (Join-Path $Carpeta $nombre)
        $firmas = $manifiesto.archivos.$nombre
        if ($real -ine $firmas.$Version -and !($Mixto -and $real -ieq $firmas.nuevo)) {
            throw "Archivo incompatible: $nombre. Esta actualizacion requiere la PRUEBA 03, reparacion 02, de Windows."
        }
    }
}

function Copiar-Archivos([string]$Origen, [string]$Destino) {
    [void][IO.Directory]::CreateDirectory($Destino)
    foreach ($nombre in $nombres) {
        Copy-Item -LiteralPath (Join-Path $Origen $nombre) -Destination (Join-Path $Destino $nombre)
    }
}

function Cambiar-Archivos([string]$Origen, [string]$Destino, [string]$Version) {
    $etapa = Join-Path $Destino ('.edicion_cad_' + [guid]::NewGuid().ToString('N'))
    $nuevos = Join-Path $etapa 'nuevos'
    $anteriores = Join-Path $etapa 'anteriores'
    $cambiados = @()
    $limpiar = $true
    try {
        Copiar-Archivos $Origen $nuevos
        Comprobar-Archivos $nuevos $Version
        [void][IO.Directory]::CreateDirectory($anteriores)
        foreach ($nombre in $nombres) {
            [IO.File]::Replace((Join-Path $nuevos $nombre), (Join-Path $Destino $nombre),
                               (Join-Path $anteriores $nombre))
            $cambiados += $nombre
        }
        Comprobar-Archivos $Destino $Version
    }
    catch {
        $fallo = $_
        foreach ($nombre in $cambiados) {
            try {
                [IO.File]::Replace((Join-Path $anteriores $nombre), (Join-Path $Destino $nombre),
                                   (Join-Path $nuevos $nombre))
            }
            catch { $limpiar = $false; Write-Host $_.Exception.Message -ForegroundColor Red }
        }
        if (!$limpiar) { Write-Host "Conserva esta carpeta para recuperar archivos: $etapa" }
        throw $fallo
    }
    finally {
        if ($limpiar -and (Test-Path -LiteralPath $etapa)) {
            Remove-Item -LiteralPath $etapa -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    Write-Host 'Vectorizador V2.6 - Edicion CAD, PRUEBA 01'
    if ($Restaurar) {
        $raizCopias = Directorio-Local $raizCopias
        if (!$RutaCopia) {
            if ($SinConfirmar) { throw 'Indica -RutaCopia para restaurar sin confirmacion.' }
            $copias = @(Get-ChildItem -LiteralPath $raizCopias -Directory | Where-Object {
                Test-Path -LiteralPath (Join-Path $_.FullName 'instalacion.txt') -PathType Leaf
            } | Sort-Object Name -Descending)
            if (!$copias.Count) { throw 'No se han encontrado copias de Edicion CAD.' }
            for ($i=0; $i -lt $copias.Count; $i++) { Write-Host "[$($i+1)] $($copias[$i].Name)" }
            $numero = 0
            $eleccion = Read-Host 'Elige una copia (0 para cancelar)'
            if (![int]::TryParse($eleccion, [ref]$numero) -or $numero -lt 0 -or $numero -gt $copias.Count) {
                throw 'El numero de copia no es valido.'
            }
            if (!$numero) { exit 0 }
            $RutaCopia = $copias[$numero-1].FullName
        }
        $copia = Directorio-Local $RutaCopia
        if ((Split-Path -Parent $copia) -ine $raizCopias) { throw 'La copia debe estar en Copias_edicion_CAD.' }
        $RutaInstalacion = (Get-Content -LiteralPath (Join-Path $copia 'instalacion.txt') -Raw).Trim()
    }
    elseif (!$RutaInstalacion) {
        if ($SinConfirmar) { throw 'Indica -RutaInstalacion para actualizar sin confirmacion.' }
        $predeterminada = Join-Path $env:LOCALAPPDATA 'Programs\Vectorizador'
        if ((Test-Path -LiteralPath (Join-Path $predeterminada 'Vectorizador.exe') -PathType Leaf) -and
            (Read-Host "Usar la instalacion $predeterminada (S/N)") -ieq 'S') {
            $RutaInstalacion = $predeterminada
            $confirmada = $true
        }
        else { $RutaInstalacion = Read-Host 'Escribe la carpeta que contiene Vectorizador.exe' }
    }
    $RutaInstalacion = Directorio-Local $RutaInstalacion.Trim('"')
    if (!(Test-Path -LiteralPath (Join-Path $RutaInstalacion 'Vectorizador.exe') -PathType Leaf)) {
        throw 'Falta Vectorizador.exe en la carpeta elegida.'
    }
    if (!$SinConfirmar -and !$confirmada) {
        $accion = if ($Restaurar) { 'Restaurar' } else { 'Actualizar' }
        if ((Read-Host "$accion en $RutaInstalacion (S/N)") -ine 'S') { exit 0 }
    }
    $interna = Directorio-Local (Join-Path $RutaInstalacion '_internal')
    $creado = $false
    $reserva = [System.Threading.Mutex]::new($false, 'Local\Vectorizador_V2_6', [ref]$creado)
    if (!$creado -or (Get-Process -Name Vectorizador -ErrorAction SilentlyContinue)) {
        throw 'Cierra Vectorizador desde el icono V junto al reloj y vuelve a intentarlo.'
    }
    if ($Restaurar) {
        Comprobar-Archivos $copia 'base'
        Comprobar-Archivos $interna 'base' -Mixto
        Cambiar-Archivos $copia $interna 'base'
        Write-Host 'Editor anterior restaurado.' -ForegroundColor Green
    }
    else {
        Comprobar-Archivos (Directorio-Local $paquete) 'nuevo'
        Comprobar-Archivos $interna 'base'
        $nombre = 'Antes_Edicion_CAD_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N')
        [void][IO.Directory]::CreateDirectory($raizCopias)
        $copia = Join-Path (Directorio-Local $raizCopias) $nombre
        Copiar-Archivos $interna $copia
        Comprobar-Archivos $copia 'base'
        Set-Content -LiteralPath (Join-Path $copia 'instalacion.txt') -Value $RutaInstalacion -Encoding UTF8
        Cambiar-Archivos $paquete $interna 'nuevo'
        Write-Host 'Actualizacion de Edicion CAD instalada.' -ForegroundColor Green
        Write-Host "Copia de recuperacion: $copia"
    }
}
catch {
    Write-Host ('Error: ' + $_.Exception.Message) -ForegroundColor Red
    if ($copia -and (Test-Path -LiteralPath (Join-Path $copia 'instalacion.txt'))) { Write-Host "Copia: $copia" }
    exit 1
}
finally {
    if ($reserva) { $reserva.Dispose() }
}
