param(
    [Parameter(Mandatory = $true)][int]$ClientProcessId,
    [Parameter(Mandatory = $true)][string]$ServerExecutable,
    [Parameter(Mandatory = $true)][string]$Output,
    [int]$IntervalMilliseconds = 1000
)

if ($IntervalMilliseconds -lt 250 -or $IntervalMilliseconds -gt 10000) {
    throw 'Use a bounded 250-10000 ms sampling interval.'
}
$serverPath = (Resolve-Path -LiteralPath $ServerExecutable).Path
if (Test-Path -LiteralPath $Output) { throw 'Output must be a new file.' }
while ($null -ne (Get-Process -Id $ClientProcessId -ErrorAction SilentlyContinue)) {
    $processes = @(Get-CimInstance Win32_Process)
    $servers = @($processes | Where-Object { $_.ExecutablePath -eq $serverPath })
    $clientIds = @($ClientProcessId)
    do {
        $previousCount = $clientIds.Count
        foreach ($item in $processes) {
            if ($item.ParentProcessId -in $clientIds -and
                $item.ProcessId -notin $clientIds -and $item.ExecutablePath -ne $serverPath) {
                $clientIds += $item.ProcessId
            }
        }
    } while ($clientIds.Count -gt $previousCount)
    $clients = @($processes | Where-Object { $_.ProcessId -in $clientIds })
    $records = @()
    foreach ($client in $clients) { $records += @{ role = 'client'; process = $client } }
    foreach ($server in $servers) { $records += @{ role = 'server'; process = $server } }
    foreach ($record in $records) {
        $item = $record.process
        $sample = [ordered]@{
            sampled_utc = [DateTime]::UtcNow.ToString('o')
            role = $record.role
            pid = $item.ProcessId
            parent_pid = $item.ParentProcessId
            working_set_bytes = $item.WorkingSetSize
            private_bytes = $item.PrivatePageCount
            user_cpu_100ns = $item.UserModeTime
            kernel_cpu_100ns = $item.KernelModeTime
            read_bytes = $item.ReadTransferCount
            write_bytes = $item.WriteTransferCount
            read_operations = $item.ReadOperationCount
            write_operations = $item.WriteOperationCount
        }
        $sample | ConvertTo-Json -Compress | Add-Content -LiteralPath $Output -Encoding utf8
    }
    Start-Sleep -Milliseconds $IntervalMilliseconds
}
