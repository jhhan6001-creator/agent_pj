$ErrorActionPreference = 'Stop'
$manifest = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '..\..\core\versions.toml')
if ($manifest -notmatch '(?m)^connect\s*=\s*"(\d+\.\d+\.\d+)"') { throw 'Missing Connect version' }
$version = $Matches[1]
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$work = Join-Path ([IO.Path]::GetTempPath()) ('rdax-connect-test-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($work) | Out-Null
try {
    $src = Join-Path $work 'Connect.cs'
    $bin = Join-Path $work 'RD-AX Connect.exe'
    $tests = Join-Path $work 'UpdateTests.exe'
    $script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Connect.cs'))
    [IO.File]::WriteAllText($src, $script.Replace('__CONNECT_VERSION__', $version), [Text.Encoding]::UTF8)
    $refs = @('/r:System.Windows.Forms.dll', '/r:System.Drawing.dll', '/r:System.Net.Http.dll',
              '/r:System.Runtime.Serialization.dll', '/r:System.Security.dll')
    $icon = Join-Path $PSScriptRoot 'Connect.ico'
    & $compiler /nologo /langversion:5 /codepage:65001 /target:winexe "/out:$bin" "/win32icon:$icon" @refs $src
    if ($LASTEXITCODE -ne 0) { throw 'Connect compilation failed' }
    & $compiler /nologo /langversion:5 /codepage:65001 /target:exe /main:ConnectUpdateTests "/out:$tests" @refs $src (Join-Path $PSScriptRoot 'UpdateTests.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Update tests compilation failed' }
    & $tests $bin $src
    if ($LASTEXITCODE -ne 0) { throw 'Update tests failed' }
    & $compiler /nologo /langversion:5 /codepage:65001 /target:exe /main:AgyTests "/out:$tests" @refs $src (Join-Path $PSScriptRoot 'AgyTests.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Provider and file tests compilation failed' }
    & $tests
    if ($LASTEXITCODE -ne 0) { throw 'Provider and file tests failed' }
    $fake = Join-Path $work 'FakeOpenOcd.exe'
    & $compiler /nologo /langversion:5 /codepage:65001 /target:exe "/out:$fake" (Join-Path $PSScriptRoot 'FakeOpenOcd.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Board engine stand-in compilation failed' }
    & $compiler /nologo /langversion:5 /codepage:65001 /target:exe /main:BoardTests "/out:$tests" @refs $src (Join-Path $PSScriptRoot 'BoardTests.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Board writing tests compilation failed' }
    & $tests $fake
    if ($LASTEXITCODE -ne 0) { throw 'Board writing tests failed' }
} finally {
    [IO.Directory]::Delete($work, $true)
}
