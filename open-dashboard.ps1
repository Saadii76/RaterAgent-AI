# Open the RaterAgent AI synthetic operator dashboard on the current PC.
# Starts the localhost application only; the autonomous worker requires Start in dashboard.
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$python=Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if(-not (Test-Path $python)){throw "Run the README installation steps first: missing project Python virtual environment."}
$running=$false
try{
    $r=Invoke-RestMethod 'http://127.0.0.1:8000/api/runner' -TimeoutSec 3
    $running=$true
}catch{}
if(-not $running){
    $env:RATERAGENT_ALLOW_RUNNER="1"
    Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000")
    Start-Sleep -Seconds 3
    $r=Invoke-RestMethod 'http://127.0.0.1:8000/api/runner' -TimeoutSec 5
}
Start-Process 'http://127.0.0.1:8000/dashboard'
Write-Output "Dashboard opened. Agent is NOT automatically started."
