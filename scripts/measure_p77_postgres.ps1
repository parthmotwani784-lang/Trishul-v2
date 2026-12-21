param(
    [Parameter(Mandatory = $true)][int]$ClientProcessId,
    [Parameter(Mandatory = $true)][string]$ServerExecutable,
    [Parameter(Mandatory = $true)][string]$Output,
    [Parameter(Mandatory = $true)][string]$HostOutput,
    [Parameter(Mandatory = $true)][string]$StopFile,
    [int]$IntervalMilliseconds = 1000
)

$ErrorActionPreference = 'Stop'
if ($IntervalMilliseconds -lt 250 -or $IntervalMilliseconds -gt 10000) {
    throw 'Use a bounded 250-10000 ms sampling interval.'
}
$serverPath = (Resolve-Path -LiteralPath $ServerExecutable).Path
if ((Test-Path -LiteralPath $Output) -or (Test-Path -LiteralPath $HostOutput)) {
    throw 'Telemetry outputs must be new files.'
}
$previous = @{}
$previousStart = $null
$unsafeCount = 0
try {
    do {
        $alive = $null -ne (Get-Process -Id $ClientProcessId -ErrorAction SilentlyContinue)
        $startedMs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
        $startedMonoMs = [math]::Floor([double][Diagnostics.Stopwatch]::GetTimestamp() * 1000.0 / [Diagnostics.Stopwatch]::Frequency)
        $processes = @(Get-CimInstance Win32_Process)
        $servers = @($processes | Where-Object { $_.ExecutablePath -eq $serverPath })
        $clientIds = @($ClientProcessId, $PID)
        do {
            $previousCount = $clientIds.Count
            foreach ($item in $processes) {
                if ($item.ParentProcessId -in $clientIds -and
                    $item.ProcessId -notin $clientIds -and $item.ExecutablePath -ne $serverPath) {
                    $clientIds += $item.ProcessId
                }
            }
        } while ($clientIds.Count -gt $previousCount)
        $clients = @($processes | Where-Object { $_.ProcessId -in $clientIds -and $_.ProcessId -ne $PID })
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
        $foreign = @()
        foreach ($item in $processes) {
            if ($item.ProcessId -eq 0 -or $item.ProcessId -in $clientIds -or
                $item.ExecutablePath -eq $serverPath) { continue }
            $id = [int]$item.ProcessId
            $cpu = [double]$item.UserModeTime + [double]$item.KernelModeTime
            $io = [double]$item.ReadTransferCount + [double]$item.WriteTransferCount
            if ($previous.ContainsKey($id) -and $startedMs -gt $previous[$id].at) {
                $seconds = ($startedMs - $previous[$id].at) / 1000.0
                $corePercent = ($cpu - $previous[$id].cpu) / 10000000.0 / $seconds * 100.0
                $ioPerSec = ($io - $previous[$id].io) / $seconds
                if ($corePercent -ge 25 -or $ioPerSec -ge 10485760) {
                    $foreign += [ordered]@{ pid = $id; name = $item.Name; core_percent = $corePercent; io_bytes_per_sec = $ioPerSec }
                }
            }
            $previous[$id] = @{ cpu = $cpu; io = $io; at = $startedMs }
        }
        $cpu = (Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'").PercentProcessorTime
        $memory = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
        $disk = Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk -Filter "Name='_Total'"
        $freeKiB = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
        $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot((Resolve-Path -LiteralPath (Split-Path -Parent $HostOutput)).Path))
        $freeBytes = $drive.AvailableFreeSpace
        $endedMs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
        $hostSample = [ordered]@{
            interval_start_ms = $previousStart
            interval_end_ms = $endedMs
            sample_start_ms = $startedMs
            sample_monotonic_ms = $startedMonoMs
            cpu_percent = $cpu
            available_kib = $freeKiB
            page_input_per_sec = $memory.PagesInputPersec
            page_output_per_sec = $memory.PagesOutputPersec
            disk_bytes_per_sec = $disk.DiskBytesPersec
            disk_queue = $disk.CurrentDiskQueueLength
            disk_free_bytes = $freeBytes
            foreign = $foreign
        }
        $hostSample | ConvertTo-Json -Depth 5 -Compress | Add-Content -LiteralPath $HostOutput -Encoding utf8
        $previousStart = $startedMs
        if ([double]$freeKiB -lt 1048576 -or $freeBytes -lt 2147483648 -or
            ([double]$freeKiB -lt 2097152 -and [double]$memory.PagesInputPersec -ge 2000)) {
            $unsafeCount++
        } else { $unsafeCount = 0 }
        if ($unsafeCount -ge 2 -and -not (Test-Path -LiteralPath $StopFile)) {
            [IO.File]::WriteAllText($StopFile, 'Unsafe memory, paging or storage; stop at boundary.')
        }
        if ($alive) { Start-Sleep -Milliseconds $IntervalMilliseconds }
    } while ($alive)
} catch {
    if (-not (Test-Path -LiteralPath $StopFile)) {
        [IO.File]::WriteAllText($StopFile, 'Host sampler failed; stop at boundary.')
    }
    throw
}
