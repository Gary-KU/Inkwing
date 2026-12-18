# Build an offline-capable Windows x64 distribution from an existing OCR runtime.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$RuntimeSource,
    [Parameter(Mandatory)][string]$Output
)
$ErrorActionPreference = 'Stop'
$Project = Split-Path -Parent $PSScriptRoot
$Python = (Resolve-Path -LiteralPath $Python).Path
$RuntimeSource = (Resolve-Path -LiteralPath $RuntimeSource).Path
$Icon = Join-Path $PSScriptRoot 'crow.ico'
$Companions = Join-Path $PSScriptRoot 'companions'
$Glossaries = Join-Path $PSScriptRoot 'glossaries'
foreach ($Pack in @('names','business','software','electronics','embedded','ai','research')) {
    if (-not (Test-Path -LiteralPath (Join-Path $Glossaries "$Pack.json") -PathType Leaf)) {
        throw "Missing glossary $Pack"
    }
}
foreach ($Asset in @('naiwa.png','naiwa-laugh.webp','naiwa-laugh.wav')) {
    if (-not (Test-Path -LiteralPath (Join-Path $Companions $Asset) -PathType Leaf)) {
        throw "Missing desktop companion asset $Asset"
    }
}
foreach ($File in @('runtime/tesseract54.dll','runtime/tessdata/eng.traineddata',
                    'runtime/tessdata/chi_sim.traineddata','notices')) {
    if (-not (Test-Path -LiteralPath (Join-Path $RuntimeSource $File))) {
        throw "Missing OCR component $File"
    }
}
if (Test-Path -LiteralPath $Output) {
    throw 'Use a new output directory to avoid overwriting an existing distribution.'
}
$Output = (New-Item -ItemType Directory -Path $Output).FullName
$Dist = Join-Path $Output 'dist/CrowOverlay'
$Build = Join-Path $Output 'build'
New-Item -ItemType Directory -Path $Build | Out-Null
& $Python -B -m PyInstaller --log-level WARN --onedir --windowed --name CrowOverlay `
    --icon $Icon --version-file (Join-Path $PSScriptRoot "version.txt") --add-data "$Icon;packaging" --paths $Project `
    --add-data "$Companions;packaging/companions" --add-data "$Glossaries;packaging/glossaries" `
    --hidden-import tests.smoke --hidden-import concurrent.futures.thread --hidden-import PIL.WebPImagePlugin `
    --distpath (Join-Path $Output 'dist') --workpath $Build --specpath $Build `
    (Join-Path $Project 'crow_overlay.pyw')
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
foreach ($Folder in @('runtime','notices')) {
    Copy-Item -LiteralPath (Join-Path $RuntimeSource $Folder) -Destination $Dist -Recurse
}
foreach ($Arguments in @('--verify --offline', '--verify --offline --single')) {
    $Check = Start-Process -FilePath (Join-Path $Dist 'CrowOverlay.exe') -WorkingDirectory $Dist `
        -WindowStyle Hidden -ArgumentList $Arguments -Wait -PassThru
    Write-Output "$Arguments returned $($Check.ExitCode)"
    if ($Check.ExitCode -ne 0) { throw 'Offline verification failed' }
}
Get-FileHash -LiteralPath (Join-Path $Dist 'CrowOverlay.exe') -Algorithm SHA256
