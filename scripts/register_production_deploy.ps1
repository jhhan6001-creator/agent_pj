param(
    [switch]$StartNow
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$deploy = Join-Path $PSScriptRoot "deploy_production.py"
if (-not (Test-Path $python) -or -not (Test-Path (Join-Path $root ".env"))) {
    throw "Use the existing production Git checkout with its .venv and .env."
}
& $python $deploy --check
if ($LASTEXITCODE -ne 0) {
    throw "Production checkout validation failed."
}

$name = "RD-AX-Production-Deploy"
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $python -Argument ('"{0}"' -f $deploy) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settingsParams = @{
    StartWhenAvailable = $true
    MultipleInstances = "IgnoreNew"
    ExecutionTimeLimit = New-TimeSpan -Minutes 30
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
}
$settings = New-ScheduledTaskSettingsSet @settingsParams
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$taskParams = @{
    TaskName = $name
    Action = $action
    Trigger = $trigger
    Settings = $settings
    Principal = $principal
    Force = $true
    Description = "Deploy verified RD-AX revisions from GitHub production."
}
Register-ScheduledTask @taskParams | Out-Null
if ($StartNow) {
    Start-ScheduledTask -TaskName $name
}
Write-Host "$name registered. Logs: logs\production-deploy.log"
