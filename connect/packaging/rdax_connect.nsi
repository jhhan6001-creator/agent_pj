; RD-AX Connect 독립 Windows 설치 파일 스크립트 (NSIS 3.x / Unicode)
;
; 기준 문서: PROJECT_CONTEXT.md (Platform 1.5 / Connect 0.5: 서명된 설치 파일, 트레이, 자동 시작 선택, 업데이트)
;          docs/CONNECT_UX_PROPOSAL.md (설치기 4단계 + ⑥ 기기 등록 + 'RD-AX 대시보드' 바로가기)
;
; 특징:
; - 관리자 권한(UAC) 없이 사용자 프로필(%LOCALAPPDATA%\Programs\RD-AX Connect)에 설치 (RequestExecutionLevel user)
; - Windows '설치된 앱(프로그램 추가/제거)'(HKCU\...\Uninstall\RDAXConnect)에 등록 및 깔끔한 제거 지원
; - 설치 마지막 단계에서 기기 등록(4/4) 마법사를 실행해 대시보드(/connect/register)에서 이 PC를 승인·등록
; - 빌드 후 Azure Trusted Signing 또는 회사 Authenticode 인증서(signtool.exe)로 서명한다.

Unicode True

!ifndef APP_NAME
  !define APP_NAME "RD-AX Connect"
!endif
!ifndef APP_VERSION
  !define APP_VERSION "0.5.0"
!endif
!ifndef PUBLISHER
  !define PUBLISHER "Easytem R&D AX"
!endif
!ifndef DASHBOARD_URL
  !define DASHBOARD_URL "https://rd-ax.ziaco.dev"
!endif
!ifndef DIST_DIR
  !define DIST_DIR "..\..\dist\RD-AX-Connect"
!endif

Name "${APP_NAME}"
OutFile "..\..\dist\RD-AX-Connect-Setup-${APP_VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\RD-AX Connect"
InstallDirRegKey HKCU "Software\RD-AX\Connect" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!define MUI_ICON "icons\rdax_connect_app.ico"
!define MUI_UNICON "icons\rdax_connect_app.ico"
!define MUI_ABORTWARNING

; 4단계 설치 흐름: 1) 환영·환경 안내 → 2) 설치 경로·옵션(자동 시작 / 바탕화면 바로가기) → 3) 파일 설치 → 4) 완료 및 기기 등록
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES

!define MUI_FINISHPAGE_RUN "$INSTDIR\RD-AX-Connect.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "--register-wizard"
!define MUI_FINISHPAGE_RUN_TEXT "RD-AX Connect를 실행하고 이 PC를 내 계정에 등록합니다 (4/4)"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Korean"

Section "RD-AX Connect 본체 및 시스템 트레이 (필수)" SecCore
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "${DIST_DIR}\*.*"

  SetOutPath "$INSTDIR\icons"
  File "icons\*.ico"
  File "icons\*.svg"

  WriteRegStr HKCU "Software\RD-AX\Connect" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\RD-AX\Connect" "DashboardUrl" "${DASHBOARD_URL}"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  ; 시작 메뉴 바로가기 ('RD-AX Connect', 'RD-AX 대시보드')
  CreateDirectory "$SMPROGRAMS\RD-AX"
  CreateShortCut "$SMPROGRAMS\RD-AX\RD-AX Connect.lnk" "$INSTDIR\RD-AX-Connect.exe" "" "$INSTDIR\icons\rdax_connect_app.ico" 0
  WriteINIStr "$SMPROGRAMS\RD-AX\RD-AX 대시보드.url" "InternetShortcut" "URL" "${DASHBOARD_URL}"
  WriteINIStr "$SMPROGRAMS\RD-AX\RD-AX 대시보드.url" "InternetShortcut" "IconFile" "$INSTDIR\icons\rdax_connect_app.ico"
  WriteINIStr "$SMPROGRAMS\RD-AX\RD-AX 대시보드.url" "InternetShortcut" "IconIndex" "0"

  ; Windows '설치된 앱' 등록 (HKCU)
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "DisplayIcon" "$INSTDIR\icons\rdax_connect_app.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect" "NoRepair" 1
SectionEnd

Section "Windows 시작 시 Connect 자동 실행 (권장)" SecAutostart
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "RD-AX Connect" '"$INSTDIR\RD-AX-Connect.exe" --background'
SectionEnd

Section "바탕화면에 'RD-AX 대시보드' 바로가기 생성" SecDesktop
  WriteINIStr "$DESKTOP\RD-AX 대시보드.url" "InternetShortcut" "URL" "${DASHBOARD_URL}"
  WriteINIStr "$DESKTOP\RD-AX 대시보드.url" "InternetShortcut" "IconFile" "$INSTDIR\icons\rdax_connect_app.ico"
  WriteINIStr "$DESKTOP\RD-AX 대시보드.url" "InternetShortcut" "IconIndex" "0"
SectionEnd

Section "Uninstall"
  ; 실행 중인 트레이 종료 요청 후 정리
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "RD-AX Connect"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect"
  DeleteRegKey HKCU "Software\RD-AX\Connect"

  Delete "$DESKTOP\RD-AX 대시보드.url"
  Delete "$SMPROGRAMS\RD-AX\RD-AX Connect.lnk"
  Delete "$SMPROGRAMS\RD-AX\RD-AX 대시보드.url"
  RMDir "$SMPROGRAMS\RD-AX"

  RMDir /r "$INSTDIR\icons"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR"
SectionEnd
