<#
  RD-AX Core 24H - Windows 작업 스케줄러 자동 등록 (명세서 v0.5 4.2)

  사용법 (프로젝트 폴더에서 PowerShell):
    powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1            # 등록
    powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -StartNow  # 등록 + 바로 시작
    powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -Unregister # 등록 해제

  등록 내용
    - 이름: RD-AX-Core-24H
    - 트리거: 현재 사용자 로그온 시 (30초 지연)
    - 동작: scripts\start_rd_ax_24h.bat (작업 폴더 = 프로젝트 루트)
    - 실행 시간 제한: 없음 (PT0S, 기본값 72시간 강제 종료 해제)
    - 실패 시 1분 간격 3회 재시작, 배터리 사용 중에도 시작/유지
    - 사용자 데스크톱 세션(Interactive)에서 실행 → PowerPoint COM 정상 동작
#>
param(
    [switch]$Unregister,
    [switch]$StartNow,
    [string]$TaskName = "RD-AX-Core-24H"
)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Bat = Join-Path $PSScriptRoot "start_rd_ax_24h.bat"
$UserId = "$env:USERDOMAIN\$env:USERNAME"

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "작업 '$TaskName' 등록을 해제했습니다." -ForegroundColor Yellow
    } else {
        Write-Host "작업 '$TaskName' 이 등록되어 있지 않습니다."
    }
    exit 0
}

if (-not (Test-Path $Bat)) {
    Write-Host "start_rd_ax_24h.bat 을 찾을 수 없습니다: $Bat" -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $Root ".venv\Scripts\python.exe"))) {
    Write-Host "경고: .venv 가상환경이 없습니다. 시스템 python 으로 실행됩니다." -ForegroundColor Yellow
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host "경고: .env 파일이 없습니다. API 키/Slack 토큰을 먼저 넣어 주세요." -ForegroundColor Yellow
}

$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"`"$Bat`"`"" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$Trigger.Delay = "PT30S"
$Settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -DontStopOnIdleEnd `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew
$Settings.ExecutionTimeLimit = "PT0S"   # 72시간 제한 해제 (무제한)
$Settings.DisallowStartIfOnBatteries = $false
$Settings.StopIfGoingOnBatteries = $false
$Principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Principal $Principal -Force `
    -Description "RD-AX Core 24H: MCP 게이트웨이 + 본체 감시·자동 복구 (scripts\supervisor.py)" | Out-Null

$Task = Get-ScheduledTask -TaskName $TaskName
Write-Host ""
Write-Host "작업 스케줄러 등록 완료: $TaskName" -ForegroundColor Green
Write-Host "  사용자         : $UserId (로그온 시 30초 뒤 실행)"
Write-Host "  실행 파일      : $Bat"
Write-Host "  실행 시간 제한 : $($Task.Settings.ExecutionTimeLimit)  (PT0S = 무제한)"
Write-Host "  실패 시 재시작 : $($Task.Settings.RestartCount)회, 간격 $($Task.Settings.RestartInterval)"
Write-Host "  배터리 사용 시 : 시작 허용=$(-not $Task.Settings.DisallowStartIfOnBatteries), 계속 실행=$(-not $Task.Settings.StopIfGoingOnBatteries)"

if ($StartNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host ""
    Write-Host "지금 시작했습니다. 1~2분 뒤 http://localhost:8000/health 를 열어 확인하세요." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "다음 로그온부터 자동 실행됩니다. 지금 바로 시작하려면: Start-ScheduledTask -TaskName $TaskName"
}
