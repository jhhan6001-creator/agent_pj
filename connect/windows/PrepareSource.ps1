param([string]$Destination)
$ErrorActionPreference = 'Stop'
$manifest = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '..\..\core\versions.toml')
if ($manifest -notmatch '(?m)^connect\s*=\s*"(\d+\.\d+\.\d+)"') { throw 'Missing Connect version' }
$code = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Connect.cs'))
[IO.File]::WriteAllText((Join-Path $PSScriptRoot $Destination), $code.Replace('__CONNECT_VERSION__', $Matches[1]), [Text.Encoding]::UTF8)
