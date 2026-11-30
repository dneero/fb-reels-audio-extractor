<#
    Downloads a static FFmpeg build for Windows into vendor\ffmpeg\bin.
    Safe to re-run: it does nothing when ffmpeg.exe already exists.
#>
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "vendor\ffmpeg"
$binPath = Join-Path $dest "bin\ffmpeg.exe"

Write-Host "FFmpeg setup" -ForegroundColor Cyan

if (Test-Path $binPath) {
    Write-Host "FFmpeg is already installed at $binPath"
    & $binPath -version | Select-Object -First 1
    exit 0
}

$url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
$zip = Join-Path $env:TEMP ("ffmpeg-essentials-" + [guid]::NewGuid().ToString("N") + ".zip")
$tmp = Join-Path $env:TEMP ("ffmpeg-extract-" + [guid]::NewGuid().ToString("N"))

Write-Host "Downloading FFmpeg from $url ..."
$downloaded = $false
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing -TimeoutSec 900
    $downloaded = $true
} catch {
    Write-Host "Invoke-WebRequest failed ($($_.Exception.Message)); retrying with curl.exe..." -ForegroundColor Yellow
    try {
        & curl.exe -L --fail --retry 3 -o $zip $url
        if ($LASTEXITCODE -eq 0) { $downloaded = $true }
    } catch {
        $downloaded = $false
    }
}

if (-not $downloaded -or -not (Test-Path $zip)) {
    Write-Host "Could not download FFmpeg. Install it manually with 'winget install Gyan.FFmpeg' and re-run install.bat." -ForegroundColor Red
    exit 1
}

Write-Host "Extracting..."
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
Expand-Archive -Path $zip -DestinationPath $tmp -Force

$inner = Get-ChildItem -Path $tmp -Directory | Select-Object -First 1
if (-not $inner) {
    Write-Host "The FFmpeg archive did not contain a build folder." -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item -Path (Join-Path $inner.FullName "bin") -Destination $dest -Recurse -Force

Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path $zip -Force -ErrorAction SilentlyContinue

if (-not (Test-Path $binPath)) {
    Write-Host "FFmpeg extraction failed: $binPath is missing." -ForegroundColor Red
    exit 1
}

Write-Host "FFmpeg installed:" -ForegroundColor Green
& $binPath -version | Select-Object -First 1
exit 0
