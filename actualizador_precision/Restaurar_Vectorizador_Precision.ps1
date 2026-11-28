param(
    [string]$RutaCopia = '',
    [switch]$SinConfirmar
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Comunes_Vectorizador_Precision.ps1')

$reserva = $null
try {
    $raizCopias = Comprobar-Directorio (Obtener-RaizCopias)
    if (!$RutaCopia) {
        if ($SinConfirmar) { throw '-SinConfirmar requiere -RutaCopia.' }
        $copias = @(Get-ChildItem -LiteralPath $raizCopias -Directory |
            Where-Object {
                $_.Name -like 'Antes_Precision_*' -and
                (Test-Path -LiteralPath (Join-Path $_.FullName 'info_actualizacion.json') -PathType Leaf)
            } |
            Sort-Object Name -Descending)
        if (!$copias.Count) { throw 'No hay copias completas de esta actualizacion.' }
        for ($i = 0; $i -lt $copias.Count; $i++) {
            Write-Host "[$($i + 1)] $($copias[$i].Name)"
        }
        $respuesta = Read-Host 'Numero de copia (0 para cancelar)'
        $numero = 0
        if (![int]::TryParse($respuesta, [ref]$numero) -or $numero -lt 0 -or $numero -gt $copias.Count) {
            throw 'Numero de copia incorrecto.'
        }
        if ($numero -eq 0) { exit 0 }
        $RutaCopia = $copias[$numero - 1].FullName
    }
    $RutaCopia = Comprobar-Directorio $RutaCopia
    if ((Split-Path -Parent $RutaCopia) -ine $raizCopias) {
        throw 'Selecciona una copia creada dentro de Copias_actualizacion_Precision.'
    }
    $info = Get-Content -LiteralPath (Join-Path $RutaCopia 'info_actualizacion.json') -Raw | ConvertFrom-Json
    $pruebas = @('precision-geometrica-prueba-03', 'precision-geometrica-prueba-03-reparacion-01',
                 'precision-geometrica-prueba-03-reparacion-02')
    if ($info.prueba -notin $pruebas -or !$info.ubicacion) {
        throw 'Metadatos de la copia incompatibles.'
    }
    Comprobar-Programa $RutaCopia
    $destino = Comprobar-Directorio $info.ubicacion
    if (!$SinConfirmar -and (Read-Host "Restaurar $RutaCopia en $destino (S/N)") -ine 'S') { exit 0 }
    $reserva = Reservar-Vectorizador
    Comprobar-Programa $destino -PermitirAusentes
    Sustituir-Programa $RutaCopia $destino
    Write-Host "Version anterior restaurada en $destino." -ForegroundColor Green
}
catch {
    Write-Host ("Error: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
finally {
    if ($reserva) { $reserva.Dispose() }
}
