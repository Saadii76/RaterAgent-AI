# Start the loopback-only agent bridge for the already signed-in Chrome Work extension.
# Never controls Google sign-in, task acquisition, or live submission.
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if(!(Test-Path $python)){throw 'Python environment is not installed'}
& $python -m agent.live_bridge --init
try{
  $response=Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3
  if($response.ok -eq $true){
    Write-Host 'RaterAgent Live Bridge already running on 127.0.0.1:8765.' -ForegroundColor Green
    return
  }
}catch{}
$env:RATERAGENT_LIVE_AUTOSTART='1'
Write-Host 'Starting supervised local RaterHub bridge with deadline-aware draft preparation...' -ForegroundColor Cyan
Write-Host 'Keep this console running while supervising a live rating task.'
& $python -m agent.live_bridge
