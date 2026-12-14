# Windows PowerShell 5.1. Supply an approved code signing certificate from CurrentUser\My.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{40}$')][string]$Thumbprint,
    [Parameter(Mandatory)][ValidatePattern('^https://')][string]$TimestampServer
)
$ErrorActionPreference = 'Stop'
$manifest = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '..\..\core\versions.toml')
if ($manifest -notmatch '(?m)^connect\s*=\s*"(\d+\.\d+\.\d+)"') { throw 'Missing Connect version' }
$version = $Matches[1]
$certificate = Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint"
if (-not $certificate.HasPrivateKey) { throw 'Missing signing key' }
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$temp = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
[IO.Directory]::CreateDirectory($temp) | Out-Null
try {
    $source = Join-Path $temp 'Connect.cs'
    $exe = Join-Path $temp "RD-AX-Connect-$version-Setup.exe"
    $code = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Connect.cs'))
    [IO.File]::WriteAllText($source, $code.Replace('__CONNECT_VERSION__', $version), [Text.Encoding]::UTF8)
    $icon = Join-Path $PSScriptRoot 'Connect.ico'
    & $compiler /nologo /langversion:5 /codepage:65001 /target:winexe /optimize+ "/out:$exe" "/win32icon:$icon" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Net.Http.dll /r:System.Runtime.Serialization.dll /r:System.Security.dll $source
    if ($LASTEXITCODE -ne 0) { throw 'Compilation failed' }
    Set-AuthenticodeSignature -FilePath $exe -Certificate $certificate -HashAlgorithm SHA256 -TimestampServer $TimestampServer | Out-Null
    $signature = Get-AuthenticodeSignature -FilePath $exe
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $Thumbprint -or -not $signature.TimeStamperCertificate) {
        throw 'Invalid or untimestamped signature'
    }
    $release = Join-Path $PSScriptRoot 'release'
    [IO.Directory]::CreateDirectory($release) | Out-Null
    Copy-Item -LiteralPath $exe -Destination $release -Force
    Write-Output "CONNECT_SETUP_SHA256=$((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash)"
} finally {
    [IO.Directory]::Delete($temp, $true)
}
