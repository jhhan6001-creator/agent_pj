# RD-AX Connect 독립 설치 파일(`RD-AX-Connect-Setup-<버전>.exe`) 빌드 및 코드 서명 스크립트.
#
# 단계:
# 1) 16·20·24·32px 다중 해상도 트레이 아이콘(.ico/.svg) 생성
# 2) PyInstaller 로 Python 미설치 PC 용 `dist\RD-AX-Connect\RD-AX-Connect.exe` 생성 (설치되어 있을 때)
# 3) NSIS (`makensis.exe`) 로 단일 설치 파일 `dist\RD-AX-Connect-Setup-<버전>.exe` 패키징
# 4) SIGNTOOL_ARGS 환경 변수가 있으면 `signtool.exe` 로 실행 파일 및 설치 파일 Authenticode 서명

param(
    [string]$DashboardUrl = "https://rd-ax.ziaco.dev",
    [string]$Version = "0.5.0",
    [switch]$IconsOnly
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$IconDir = Join-Path $PSScriptRoot "icons"
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }

Write-Host "[1/4] 16·20·24·32px 트레이 아이콘(.ico/.svg) 생성..."
& $PythonExe (Join-Path $RepoRoot "connect\tray.py") --export-icons $IconDir

if ($IconsOnly) {
    Write-Host "아이콘 팩 생성 완료: $IconDir"
    exit 0
}

Write-Host "[2/4] PyInstaller 독립 실행 번들 빌드..."
& $PythonExe -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "rdax_connect.spec")

$ConnectExe = Join-Path $RepoRoot "dist\RD-AX-Connect\RD-AX-Connect.exe"
if ($env:SIGNTOOL_ARGS -and (Test-Path $ConnectExe)) {
    Write-Host "[서명] RD-AX-Connect.exe 코드 서명..."
    Invoke-Expression "signtool.exe sign $env:SIGNTOOL_ARGS `"$ConnectExe`""
}

$Makensis = Get-Command "makensis.exe" -ErrorAction SilentlyContinue
if (-not $Makensis -and (Test-Path "C:\Program Files (x86)\NSIS\makensis.exe")) {
    $Makensis = "C:\Program Files (x86)\NSIS\makensis.exe"
}
if ($Makensis) {
    Write-Host "[3/4] NSIS 단일 설치 파일 패키징..."
    & $Makensis /DAPP_VERSION=$Version /DDASHBOARD_URL=$DashboardUrl (Join-Path $PSScriptRoot "rdax_connect.nsi")
    $SetupExe = Join-Path $RepoRoot "dist\RD-AX-Connect-Setup-$Version.exe"
    if ($env:SIGNTOOL_ARGS -and (Test-Path $SetupExe)) {
        Write-Host "[4/4] 설치 파일 Authenticode 서명..."
        Invoke-Expression "signtool.exe sign $env:SIGNTOOL_ARGS `"$SetupExe`""
    }
    Write-Host "완료: $SetupExe"
} else {
    Write-Warning "NSIS(makensis.exe)가 설치되어 있지 않아 설치 파일(.exe) 생성 단계는 건너뛰었습니다."
}
