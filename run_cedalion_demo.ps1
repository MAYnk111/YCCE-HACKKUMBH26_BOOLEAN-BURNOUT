<#
.SYNOPSIS
    Starts the standalone Cedalion MED-04 Two-Way ISL Telehealth Demo server on port 8767.
.DESCRIPTION
    Configures required environment variables for OpenHands SL-GCN (CUDA), Faster-Whisper,
    MediaPipe, and Sign-Kit demo mode, validates local caches and port availability, prints
    demo URLs, and runs uvicorn in the foreground until stopped with Ctrl+C.
.PARAMETER Port
    TCP port to bind the local server on (default: 8767).
.PARAMETER HostAddress
    Bind host address (default: 127.0.0.1).
.PARAMETER SessionId
    Default consultation session ID printed in the demo URLs (default: cedalion-demo-01).
.PARAMETER OpenBrowser
    Optionally opens Patient and Doctor tabs in your default browser once launched.
#>
param(
    [int]$Port = 8767,
    [string]$HostAddress = "127.0.0.1",
    [string]$SessionId = "cedalion-demo-01",
    [switch]$OpenBrowser
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Cedalion MED-04 Standalone ML Demo Launcher ===" -ForegroundColor Cyan

# 1. Configure required environment variables
$env:PYTHONPATH = "src"
if (-not $env:CEDALION_DATA_DIR) {
    $env:CEDALION_DATA_DIR = "C:\Users\ADMIN\cedalion_data"
}
$env:CEDALION_AUTH_MODE = "disabled"
$env:CEDALION_RECOGNIZER_BACKEND = "openhands_slgcn"
if (-not $env:CEDALION_DEVICE) {
    $env:CEDALION_DEVICE = "cuda"
}

# 2. Validate project & cached model assets
$requiredPaths = @(
    @{ Label = "Backend entrypoint"; Path = (Join-Path $PSScriptRoot "src\cedalion\main.py") },
    @{ Label = "Data directory (CEDALION_DATA_DIR)"; Path = $env:CEDALION_DATA_DIR },
    @{ Label = "OpenHands isolated venv Python"; Path = (Join-Path $env:CEDALION_DATA_DIR ".venv_openhands\Scripts\python.exe") },
    @{ Label = "OpenHands SL-GCN checkpoint"; Path = (Join-Path $env:CEDALION_DATA_DIR "models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt") },
    @{ Label = "MediaPipe Holistic landmarker"; Path = (Join-Path $env:CEDALION_DATA_DIR "models\mediapipe\holistic_landmarker.task") },
    @{ Label = "Faster-Whisper base.en cache"; Path = (Join-Path $env:CEDALION_DATA_DIR "models\whisper\models--Systran--faster-whisper-base.en") },
    @{ Label = "Sign-Kit GLB assets"; Path = (Join-Path $PSScriptRoot "external\Sign-Kit\client\src\Models\ybot\ybot.glb") }
)

$missing = @()
foreach ($item in $requiredPaths) {
    if (-not (Test-Path $item.Path)) {
        $missing += "$($item.Label): $($item.Path)"
    }
}
if ($missing.Count -gt 0) {
    Write-Host "`n[ERROR] Missing required Cedalion demo files/caches:" -ForegroundColor Red
    foreach ($m in $missing) {
        Write-Host "  - $m" -ForegroundColor Red
    }
    Write-Host "`nVerify CEDALION_DATA_DIR or external/Sign-Kit before starting." -ForegroundColor Yellow
    exit 1
}

# 3. Verify Python + uvicorn availability
$pythonExe = $null
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $pythonExe = $venvPython
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonExe = (Get-Command python).Source
} else {
    Write-Host "[ERROR] Python executable not found in .venv or PATH." -ForegroundColor Red
    exit 1
}

& $pythonExe -c "import fastapi, uvicorn, mediapipe, faster_whisper, torch" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Python environment '$pythonExe' is missing required packages (fastapi, uvicorn, mediapipe, faster_whisper, torch)." -ForegroundColor Red
    exit 1
}

# 4. Check port availability
$portInUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portInUse) {
    Write-Host "[ERROR] Port $Port is already in use by PID $($portInUse[0].OwningProcess)." -ForegroundColor Red
    Write-Host "Stop the existing process or pass -Port <other_port>." -ForegroundColor Yellow
    exit 1
}

# 5. Print demo URLs
$baseUrl = "http://$($HostAddress):$Port/api/v1/ai"
$launcherUrl = "$baseUrl/demo"
$patientUrl = "$baseUrl/demo/patient?session=$SessionId"
$doctorUrl = "$baseUrl/demo/doctor?session=$SessionId"

Write-Host "`nEnvironment Configuration:" -ForegroundColor Green
Write-Host "  Python:                       $pythonExe"
Write-Host "  PYTHONPATH:                   $env:PYTHONPATH"
Write-Host "  CEDALION_DATA_DIR:            $env:CEDALION_DATA_DIR"
Write-Host "  CEDALION_AUTH_MODE:           $env:CEDALION_AUTH_MODE"
Write-Host "  CEDALION_RECOGNIZER_BACKEND:  $env:CEDALION_RECOGNIZER_BACKEND"
Write-Host "  CEDALION_DEVICE:              $env:CEDALION_DEVICE"

Write-Host "`nDemo URLs (shared session '$SessionId'):" -ForegroundColor Cyan
Write-Host "  Launcher: $launcherUrl" -ForegroundColor White
Write-Host "  Patient:  $patientUrl" -ForegroundColor White
Write-Host "  Doctor:   $doctorUrl" -ForegroundColor White
Write-Host "`nStarting uvicorn server (press Ctrl+C to stop)..." -ForegroundColor Yellow

if ($OpenBrowser) {
    Start-Process $patientUrl | Out-Null
    Start-Process $doctorUrl | Out-Null
}

& $pythonExe -m uvicorn cedalion.main:app --host $HostAddress --port $Port
exit $LASTEXITCODE
