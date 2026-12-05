# Builds "Chess Screen AI.exe" and the release .zip.
# Usage (from this folder, in PowerShell):   .\build.ps1
# Needs: Python 3.12+ with the packages in requirements.txt plus pyinstaller,
#        and the engine in an "engine" folder next to this script (see README).

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$work = Join-Path $env:TEMP "chess-screen-ai-build"

# PyInstaller prints its progress to stderr, which Windows PowerShell would treat as an error
$ErrorActionPreference = "Continue"
python -m PyInstaller --noconfirm --onefile --windowed --name "Chess Screen AI" `
    --icon "$PSScriptRoot\icon.ico" --add-data "$PSScriptRoot\icon.ico;." `
    --exclude-module pygame --collect-all winrt --log-level WARN `
    --distpath "$PSScriptRoot\dist" --workpath $work --specpath $work app.py 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
$ErrorActionPreference = "Stop"

# Release folder: the app + the engine (with its license) + a short guide
$release = Join-Path $PSScriptRoot "dist\Chess Screen AI"
if (Test-Path $release) { Remove-Item -Recurse -Force $release }
New-Item -ItemType Directory -Force "$release\engine" | Out-Null
Copy-Item "$PSScriptRoot\dist\Chess Screen AI.exe" $release
Copy-Item "$PSScriptRoot\test_bot.html" $release
Copy-Item "$PSScriptRoot\RELEASE_README.txt" "$release\README.txt"
Copy-Item "$PSScriptRoot\LICENSE" "$release\LICENSE.txt"
# Engine: an "engine" folder here, or else an "instalaciones" folder in a parent folder
$engineExe = Get-ChildItem -Path "$PSScriptRoot\engine" -Filter "stockfish*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $engineExe) {
    $dir = $PSScriptRoot
    for ($i = 0; $i -lt 4 -and -not $engineExe; $i++) {
        $engineExe = Get-ChildItem -Path (Join-Path $dir "instalaciones") -Filter "stockfish*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        $dir = Split-Path $dir -Parent
    }
}
if (-not $engineExe) { throw "Engine not found: put stockfish*.exe in an 'engine' folder (see README)." }
Copy-Item $engineExe.FullName "$release\engine\stockfish.exe"
foreach ($f in "Copying.txt", "AUTHORS", "README.md") {
    $src = Get-ChildItem -Path $engineExe.Directory.FullName -Filter $f -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($src) { Copy-Item $src.FullName "$release\engine\$f" }
}
Set-Content -Encoding utf8 "$release\engine\SOURCE.txt" @"
This folder contains Stockfish, a free and open-source chess engine (GNU GPL v3, see Copying.txt).
Official website: https://stockfishchess.org
Source code:      https://github.com/official-stockfish/Stockfish
"@

$zip = Join-Path $PSScriptRoot "dist\Chess-Screen-AI-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $release -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Done: $zip"
