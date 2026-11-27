# RaterAgent AI: local synthetic demo launcher (no third-party automation).
param(
    [switch]$Fixture,
    [switch]$Headed,
    [switch]$Monitor,
    [string]$Model = "qwen3.5:4b",
    [string]$GuidelinesUrl = "",
    [string]$Instructions = ""
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    py -3 -m venv .venv
    & $python -m pip install -r requirements.txt
    & $python -m playwright install chromium
}
try {
    $null = Invoke-RestMethod "http://127.0.0.1:8000/audit" -TimeoutSec 2
} catch {
    Start-Process -FilePath $python -ArgumentList @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000") -WorkingDirectory $PSScriptRoot
    Start-Sleep -Seconds 3
}
if (-not $Fixture) {
    try {
        $null = Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 4
    } catch {
        throw "Start Ollama locally before running AI evaluation."
    }
}
$argsList = @("-m","agent.runner","--evaluator",$(if($Fixture){"fixture"}else{"ollama"}),"--model",$Model)
if ($Headed) { $argsList += "--headed" }
if ($Monitor) { $argsList += @("--monitor","--interval","600") }
if ($GuidelinesUrl) { $argsList += @("--guidelines-url",$GuidelinesUrl) }
if ($Instructions) { $argsList += @("--instructions",$Instructions) }
Write-Output "Running only against synthetic localhost demo http://127.0.0.1:8000"
& $python @argsList
exit $LASTEXITCODE
