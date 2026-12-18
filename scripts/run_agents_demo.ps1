<#
.SYNOPSIS
    Starts the standalone Cedalion MED-04 Post-Consultation Agentic AI server on port 8768.
.DESCRIPTION
    Preserves the existing ML/avatar demo on port 8767 while exposing /api/v1/agents/*
    and the interactive browser demo at http://127.0.0.1:8768/api/v1/agents/demo.
#>
param(
    [int]$Port = 8768,
    [string]$HostAddress = "127.0.0.1"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

$env:PYTHONPATH = "src"
if (-not $env:CEDALION_AUTH_MODE) {
    $env:CEDALION_AUTH_MODE = "disabled"
}
if (-not $env:APP_TIMEZONE) {
    $env:APP_TIMEZONE = "Asia/Kolkata"
}

Write-Host "=== Cedalion MED-04 Post-Consultation Agentic AI (Port $Port) ===" -ForegroundColor Cyan
Write-Host "Browser Demo : http://${HostAddress}:${Port}/api/v1/agents/demo" -ForegroundColor Green
Write-Host "Agents Health: http://${HostAddress}:${Port}/api/v1/agents/health" -ForegroundColor Green
Write-Host "Preserving existing ML/Sign-Kit demo on port 8767." -ForegroundColor Yellow

python -m uvicorn cedalion.main:app --host $HostAddress --port $Port
