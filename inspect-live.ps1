# RaterAgent AI — supervised, read-only live RaterHub inspector.
# Starts a dedicated Chromium profile. Never acquires or submits tasks.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {throw "Missing Python environment. Follow README installation steps."}
Write-Host "This will open a SEPARATE RaterHub browser profile." -ForegroundColor Cyan
Write-Host "Sign in manually, acquire a task yourself, then return here and press Enter."
Write-Host "Nothing is filled or submitted by this inspector."
& $python -m agent.live_adapter --url "https://www.raterhub.com/"
