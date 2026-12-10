<#
  RD-AX 일일 자동 백업 - Windows 작업 스케줄러 등록 (명세서 v0.61 3.3)

  사용법 (프로젝트 폴더에서 PowerShell):
    powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1              # 매일 03:00 등록
    powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1 -At 02:30    # 시각 바꾸기
    powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1 -RunNow      # 등록 + 지금 한 번 실행
    powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1 -Unregister  # 등록 해제

  등록 내용
    - 이름: RD-AX-Daily-Backup
    - 트리거: 매일 03:00 (PC 가 꺼져 있었으면 켜진 뒤 바로 실행)
    - 동작: python scripts\backup.py  (.venv 가 있으면 그 python)
    - 저장 위치: .env 의 BACKUP_DIR (없으면 프로젝트 폴더\backups), 최근 14일 보관
    - 기록: logs\backup.log
#>
param(
    [switch]$Unregister,
    [switch]$RunNow,
    [string]$At = "03:00",
    [string]$TaskName = "RD-AX-Daily-Backup"
)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $PSScriptRoot "backup.py"
$UserId = "$env:USERDOMAIN\$env:USERNAME"

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "작업 '$TaskName' 등록을 해제했습니다." -ForegroundColor Yellow
    } else {
        Write-Host "작업 '$TaskName' 이 등록되어 있지 않습니다."
    }
    exit 0
}

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Host "경고: .venv 가상환경이 없습니다. 시스템 python 으로 실행됩니다." -ForegroundColor Yellow
    $Py = "python"
}

$Action = New-ScheduledTaskAction -Execute $Py -Argument "`"$Script`"" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Daily -At $At
$Settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew
$Principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Principal $Principal -Force `
    -Description "RD-AX 일일 백업: blackboard.db(VACUUM INTO) + qdrant_local + workspace + 권한표 (scripts\backup.py)" | Out-Null

Write-Host ""
Write-Host "작업 스케줄러 등록 완료: $TaskName" -ForegroundColor Green
Write-Host "  실행 시각 : 매일 $At (PC 가 꺼져 있었으면 켜진 뒤 실행)"
Write-Host "  실행 파일 : $Py $Script"
Write-Host "  기록      : $Root\logs\backup.log"

if ($RunNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "지금 한 번 실행했습니다. 1~2분 뒤 'python scripts\backup.py --list' 로 확인하세요." -ForegroundColor Cyan
}
