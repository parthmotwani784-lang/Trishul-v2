# Apply executable-scoped egress blocks only on the disposable hosted runner.
param(
    [Parameter(Mandatory)][string]$Uv,
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Bundle
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'The Windows firewall wrapper requires a disposable hosted runner.'
}
if (@(Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object Enabled -ne 'True').Count) {
    throw 'Every Windows Firewall profile must be enabled.'
}

$basePython = & $Python -I -B -c 'import sys; print(sys._base_executable)'
$scripts = Split-Path -Parent $Python
$executables = @($Uv, $Python, $basePython, (Join-Path $scripts 'ruff.exe')) |
    Sort-Object -Unique
$created = [System.Collections.Generic.List[string]]::new()
try {
    foreach ($program in $executables) {
        $name = 'trishul-foundation-' + [guid]::NewGuid().ToString()
        New-NetFirewallRule -Name $name -DisplayName $name -Direction Outbound -Action Block `
            -Enabled True -Profile Any -Program $program | Out-Null
        $created.Add($name)
        $rule = Get-NetFirewallRule -PolicyStore ActiveStore -Name $name
        $application = $rule | Get-NetFirewallApplicationFilter
        if ($rule.Enabled -ne 'True' -or $rule.Action -ne 'Block' -or
            $rule.Direction -ne 'Outbound' -or $application.Program -ne $program) {
            throw 'Expected outbound program rule is not active.'
        }
    }
    Write-Output "Verified $($created.Count) active executable-scoped outbound blocking rules."
    & $Python -I -B scripts/accept_foundation.py --uv $Uv --bundle $Bundle
}
finally {
    foreach ($name in $created) {
        Remove-NetFirewallRule -Name $name
    }
}
