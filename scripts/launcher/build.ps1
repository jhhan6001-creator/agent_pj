# Build on the development PC with .NET Framework 4.8.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
if ((Split-Path -Leaf $root) -ne 'agent_pj') { throw 'Build only in agent_pj' }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$common = @('/nologo', '/codepage:65001', '/r:System.Net.Http.dll', '/r:System.Runtime.Serialization.dll',
    '/r:System.Windows.Forms.dll', '/r:System.Drawing.dll', '/r:Microsoft.CSharp.dll',
    "/resource:$root\scripts\deploy_production.py,deploy.py", "$PSScriptRoot\RD-AX-Server-Launcher.cs")
$tests = Join-Path $env:TEMP "RD-AX-LauncherTests-$PID.exe"
& $csc @common /target:exe /main:LauncherTests "/out:$tests" "$PSScriptRoot\LauncherTests.cs"
if ($LASTEXITCODE) { throw 'Test compilation failed' }
& $tests
if ($LASTEXITCODE) { throw 'Launcher tests failed' }
& $csc @common /target:winexe "/out:$root\RD-AX-Server-Launcher-1.1.exe"
if ($LASTEXITCODE) { throw 'Build failed' }
