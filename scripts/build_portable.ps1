<#
    Builds the portable single-folder Windows app:
    dist\Universal Web Media Extractor Portable\

    The result is copy-and-run: no installer, no admin rights, no Python. FFmpeg is copied in
    from vendor\, and discovery uses the Microsoft Edge that ships with Windows 11 unless
    -WithChromium is passed, which also bundles the Playwright Chromium build from
    %LOCALAPPDATA%\ms-playwright (about 450 MB more).
#>
param([switch]$WithChromium)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
$out = Join-Path $root "dist\Universal Web Media Extractor Portable"

Write-Host "Portable build" -ForegroundColor Cyan
if (-not (Test-Path $python)) {
    throw "Virtual environment missing. Run install.bat first."
}

Write-Host "[1/5] Installing build tooling ..."
& $python -m pip install --quiet --upgrade -r (Join-Path $root "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install PyInstaller." }

Write-Host "[2/5] Cleaning previous output ..."
foreach ($dir in @("build", "dist")) {
    $path = Join-Path $root $dir
    if (-not (Test-Path $path)) { continue }
    try {
        Remove-Item $path -Recurse -Force
    } catch {
        throw "Could not clear $dir - close any running copy of the app (its data\logs files are locked) and run the build again."
    }
}

Write-Host "[3/5] Freezing the app (this takes a few minutes) ..."
& $python -m PyInstaller (Join-Path $root "packaging\portable.spec") --noconfirm `
    --distpath (Join-Path $root "dist") --workpath (Join-Path $root "build")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
if (-not (Test-Path $out)) { throw "The build folder was not created." }

Write-Host "[4/5] Adding FFmpeg and browser ..."
$ffmpegBin = Join-Path $root "vendor\ffmpeg\bin"
if (Test-Path (Join-Path $ffmpegBin "ffmpeg.exe")) {
    $dest = Join-Path $out "ffmpeg\bin"
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Copy-Item (Join-Path $ffmpegBin "ffmpeg.exe") $dest -Force
    Write-Host "  FFmpeg copied from vendor\ffmpeg\bin"
} else {
    Write-Host "  FFmpeg missing: run scripts\install_ffmpeg.ps1 first to bundle it." -ForegroundColor Yellow
}

if ($WithChromium) {
    $playwrightRoot = Join-Path $env:LOCALAPPDATA "ms-playwright"
    if (Test-Path $playwrightRoot) {
        $browsers = Join-Path $out "browsers"
        New-Item -ItemType Directory -Force -Path $browsers | Out-Null
        $wanted = Get-ChildItem $playwrightRoot -Directory |
            Where-Object { $_.Name -match '^(chromium|chromium_headless_shell|winldd)-\d+$' }
        foreach ($dir in $wanted) {
            Copy-Item $dir.FullName (Join-Path $browsers $dir.Name) -Recurse -Force
            Write-Host "  Chromium: $($dir.Name)"
        }
    } else {
        Write-Host "  Chromium missing: install it first to bundle it." -ForegroundColor Yellow
    }
} else {
    Write-Host "  Browser: none bundled, discovery uses the installed Edge or Chrome"
}

Copy-Item (Join-Path $root "docs\PORTABLE.txt") $out -Force
# Streamlit reads the Material theme from the working directory, which is the folder beside
# the exe when frozen.
Copy-Item (Join-Path $root ".streamlit") $out -Recurse -Force

Write-Host "[5/5] Done ..."
$size = [math]::Round(((Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 0)
Write-Host "  $out ($size MB)" -ForegroundColor Green
Write-Host "  Run: `"$out\Universal Web Media Extractor.exe`""
