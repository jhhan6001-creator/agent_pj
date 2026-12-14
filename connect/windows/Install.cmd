@echo off
setlocal
cd /d "%~dp0"
set "APP=%LOCALAPPDATA%\RD-AX Connect"
set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%APP%" mkdir "%APP%" || goto fail
if exist "RD-AX Connect.exe" (
  copy /y "RD-AX Connect.exe" "%APP%\RD-AX Connect.exe" >nul || goto fail
) else (
  "%CSC%" /nologo /langversion:5 /codepage:65001 /target:winexe /optimize+ /out:"%APP%\RD-AX Connect.exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Net.Http.dll /r:System.Runtime.Serialization.dll /r:System.Security.dll Connect.cs || goto fail
)
if exist "server.txt" copy /y "server.txt" "%APP%\server.txt" >nul || goto fail
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Programs'),'RD-AX Connect.lnk')); $s.TargetPath=[IO.Path]::Combine($env:APP,'RD-AX Connect.exe'); $s.Save()"
start "" "%APP%\RD-AX Connect.exe"
exit /b 0
:fail
echo Installation failed. Extract the ZIP, close RD-AX Connect and check .NET Framework 4.8.
pause
exit /b 1
