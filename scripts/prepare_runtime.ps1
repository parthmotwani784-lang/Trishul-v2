[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content -LiteralPath (Join-Path $root '.python-version')).Trim()
$release = '20261211'

if ($version -ne '3.14.11') {
    throw 'The interpreter pin requires a matching reviewed archive and hash.'
}
if ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'The runtime is pinned for x86-64 hosts.'
}
if ($IsWindows) {
    $platform = 'x86_64-pc-windows-msvc'
    $hash = '5247f95c0eb3fa100b7b74257a224e4a82678c3454f006128c52ddff3ac22b50'
    $binary = 'python/python.exe'
} elseif ($IsLinux) {
    $platform = 'x86_64-unknown-linux-gnu'
    $hash = 'aaa35bdf0d0e1319bebdeb87b480c990ad47aecf3d76ac20bcfcb4f482907aaa'
    $binary = 'python/bin/python3.14'
} else {
    throw 'The pinned interpreter supports Windows and Linux.'
}

$destination = Join-Path $root ".foundation/cpython-$version-$release"
if (Test-Path -LiteralPath $destination) {
    throw 'Provision the runtime into a fresh checkout or move the existing runtime directory.'
}
$null = New-Item -ItemType Directory -Path $destination -Force
$archive = Join-Path $destination 'cpython.tar.gz'
$url = "https://github.com/astral-sh/python-build-standalone/releases/download/$release/cpython-$version%2B$release-$platform-install_only_stripped.tar.gz"
Invoke-WebRequest -Uri $url -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $hash) {
    throw "Pinned CPython archive SHA-256 mismatch for $platform."
}
tar -xzf $archive -C $destination
$python = Join-Path $destination $binary
$runtime = & $python -I -B -c 'import sqlite3, sys, sysconfig; assert sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 14, 11) and sys.version_info.releaselevel == "final" and not sysconfig.get_config_var("Py_GIL_DISABLED") and sys._is_gil_enabled() and not sys._jit.is_available(); print(sys.version.split()[0], sqlite3.sqlite_version)'
Write-Host "Verified archive SHA-256 $hash. CPython and SQLite versions: $runtime"
$python
