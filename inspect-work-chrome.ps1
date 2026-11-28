# RaterAgent AI: read-only source export from the EXISTING signed-in Chrome window.
# Never touches login settings, task sliders, rating comments, or submission controls.
# Intended for a task the operator has already acquired and made visible.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
Add-Type -AssemblyName System.Windows.Forms
$w = New-Object -ComObject WScript.Shell
if (-not $w.AppActivate('Rater Hub Task')) { throw 'The acquired RaterHub task window is not visible.' }
Start-Sleep -Milliseconds 200
$originalClip = $null
try { if ([Windows.Forms.Clipboard]::ContainsText()) {$originalClip=[Windows.Forms.Clipboard]::GetText()} } catch {}
try {
    $w.SendKeys('^l')
    Start-Sleep -Milliseconds 250
    $w.SendKeys('^c')
    Start-Sleep -Milliseconds 350
    $url = [Windows.Forms.Clipboard]::GetText()
    $uri = [uri]$url
    if ($uri.Scheme -ne 'https' -or $uri.Host -notin @('raterhub.com','www.raterhub.com') -or
        $uri.AbsolutePath -notlike '/evaluation/rater/task/show*') {
        throw 'Only an existing signed-in RaterHub task tab can be inspected. Refusing to export other pages.'
    }
    Write-Host 'Verified the existing RaterHub task tab. Exporting read-only page source...' -ForegroundColor Cyan
    $w.SendKeys('{ESC}'); $w.SendKeys('^u')
    Start-Sleep -Milliseconds 700
    # The source tab is created by Chrome; do not touch the task itself.
    $sourceTab = $true
    $text = ''
    for ($attempt=0; $attempt -lt 10; $attempt++) {
        $w.SendKeys('^a'); $w.SendKeys('^c')
        Start-Sleep -Milliseconds 350
        $text = [Windows.Forms.Clipboard]::GetText()
        if ($text.Length -gt 1000 -and $text.Contains('ewok-task-form') -and
            $text.Contains('ewok-buds-card')) { break }
        Start-Sleep -Milliseconds 450
    }
    if ($text.Length -lt 1000 -or -not $text.Contains('ewok-task-form') -or
        -not $text.Contains('ewok-buds-card')) {
        throw 'RaterHub page source was unavailable. No task data was exported.'
    }
    $private = Join-Path $PSScriptRoot 'private_guidelines'
    New-Item -ItemType Directory -Force $private | Out-Null
    $file = Join-Path $private 'raterhub_live_source.html'
    [System.IO.File]::WriteAllText($file,$text,[System.Text.UTF8Encoding]::new($false))
    Write-Host "Saved private source file: $file"
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $python -m agent.raterhub_source $file --output (Join-Path $private 'raterhub_field_map_private.json')
    if ($LASTEXITCODE -ne 0) { throw 'Selector mapping failed validation.' }
    Write-Host 'RaterHub task was not modified or submitted.' -ForegroundColor Green
}
finally {
    # Return to task tab without closing either tab.
    if ($sourceTab) { $w.SendKeys('^+{TAB}') }
    if ($null -ne $originalClip) {
        try { [Windows.Forms.Clipboard]::SetText($originalClip) } catch {}
    }
}
