Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$compilerProcesses = [int]$env:COMPILER_PROCESSES
if ($compilerProcesses -notin @(2, 3, 4)) {
  throw 'COMPILER_PROCESSES must be 2, 3, or 4.'
}
$logDirectory = Join-Path (Get-Location) 'artifacts/logs'
$null = New-Item -ItemType Directory -Path $logDirectory -Force
$metricsPath = Join-Path $logDirectory 'build-metrics.json'
$cpuModel = try {
  @((Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop).Name | Select-Object -Unique) -join '; '
}
catch { 'unavailable' }
$token = [Guid]::NewGuid().ToString('N')
$readyPath = Join-Path $env:RUNNER_TEMP "ditto-build-$token.ready"
$stopPath = Join-Path $env:RUNNER_TEMP "ditto-build-$token.stop"

$sampler = Start-Job -ArgumentList $readyPath, $stopPath -ScriptBlock {
  param($ReadyPath, $StopPath)
  Set-StrictMode -Version Latest
  $ErrorActionPreference = 'Stop'
  Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class DittoBenchmarkMemory {
    [StructLayout(LayoutKind.Sequential)]
    public struct Status {
        public uint Length;
        public uint Load;
        public ulong TotalPhysical;
        public ulong AvailablePhysical;
        public ulong TotalPageFile;
        public ulong AvailablePageFile;
        public ulong TotalVirtual;
        public ulong AvailableVirtual;
        public ulong AvailableExtendedVirtual;
    }
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GlobalMemoryStatusEx(ref Status status);
    public static Status Read() {
        Status status = new Status();
        status.Length = (uint)Marshal.SizeOf(typeof(Status));
        if (!GlobalMemoryStatusEx(ref status))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        return status;
    }
}
'@
  $cpuByProcess = @{}
  [long]$peakWorkingSet = 0
  [long]$peakPrivateBytes = 0
  [int]$peakProcessCount = 0
  [int]$sampleCount = 0
  $memory = [DittoBenchmarkMemory]::Read()
  [ulong]$totalPhysicalMemory = $memory.TotalPhysical
  [ulong]$minimumAvailableMemory = $memory.AvailablePhysical
  $null = New-Item -ItemType File -Path $ReadyPath -Force
  do {
    [long]$workingSet = 0
    [long]$privateBytes = 0
    [int]$processCount = 0
    foreach ($process in @(Get-Process -Name cl, c1, c1xx, c2, link, msbuild, mspdbsrv -ErrorAction SilentlyContinue)) {
      try {
        # A start-time suffix avoids counting a reused PID as the same process.
        $identity = '{0}:{1}' -f $process.Id, $process.StartTime.ToUniversalTime().Ticks
        $cpuByProcess[$identity] = $process.TotalProcessorTime.TotalSeconds
        $workingSet += $process.WorkingSet64
        $privateBytes += $process.PrivateMemorySize64
        $processCount++
      }
      catch {
        # A compiler can exit between enumeration and property access.
      }
      finally {
        $process.Dispose()
      }
    }
    $peakWorkingSet = [Math]::Max($peakWorkingSet, $workingSet)
    $peakPrivateBytes = [Math]::Max($peakPrivateBytes, $privateBytes)
    $peakProcessCount = [Math]::Max($peakProcessCount, $processCount)
    $memory = [DittoBenchmarkMemory]::Read()
    $minimumAvailableMemory = [Math]::Min($minimumAvailableMemory, $memory.AvailablePhysical)
    $sampleCount++
    if (-not (Test-Path -LiteralPath $StopPath)) {
      Start-Sleep -Seconds 1
    }
  } while (-not (Test-Path -LiteralPath $StopPath))
  [double]$cpuSeconds = 0
  foreach ($value in $cpuByProcess.Values) {
    $cpuSeconds += $value
  }
  [pscustomobject]@{
    sampledPeakAggregateWorkingSetBytes = $peakWorkingSet
    sampledPeakAggregatePrivateBytes = $peakPrivateBytes
    sampledPeakProcessCount = $peakProcessCount
    approximateObservedCpuSeconds = [Math]::Round($cpuSeconds, 3)
    sampleCount = $sampleCount
    totalPhysicalMemoryBytes = $totalPhysicalMemory
    minimumAvailablePhysicalMemoryBytes = $minimumAvailableMemory
  }
}

$buildError = $null
$metricsError = $null
$sampled = $null
$stopwatch = [Diagnostics.Stopwatch]::new()
$startedAt = $null
try {
  $readyDeadline = [DateTime]::UtcNow.AddSeconds(30)
  while (-not (Test-Path -LiteralPath $readyPath)) {
    if ($sampler.State -in @('Failed', 'Completed', 'Stopped')) {
      throw ('Build sampler exited before becoming ready: {0}' -f $sampler.State)
    }
    if ([DateTime]::UtcNow -ge $readyDeadline) {
      throw 'Build sampler did not become ready within 30 seconds.'
    }
    Start-Sleep -Milliseconds 100
  }
  $startedAt = [DateTime]::UtcNow.ToString('o')
  $stopwatch.Start()
  & ./scripts/build-windows.ps1 -Configuration Release -VcpkgRoot $env:DITTO_VCPKG_ROOT -SkipDependencyInstall -MaxNodeCount 2
}
catch {
  $buildError = $_
}
finally {
  $stopwatch.Stop()
  try {
    $null = New-Item -ItemType File -Path $stopPath -Force
    $null = Wait-Job -Job $sampler -Timeout 15
    if ($sampler.State -ne 'Completed') {
      throw ('Build sampler did not complete successfully: {0}' -f $sampler.State)
    }
    $sampled = Receive-Job -Job $sampler -ErrorAction Stop
    if ($null -eq $sampled -or $sampled.sampleCount -lt 1) {
      throw 'Build sampler returned no measurements.'
    }
  }
  catch {
    $metricsError = $_
    Write-Warning ('Build metrics unavailable: {0}' -f $_.Exception.Message)
  }
  finally {
    if ($sampler.State -notin @('Completed', 'Failed', 'Stopped')) {
      Stop-Job -Job $sampler -ErrorAction SilentlyContinue
    }
    Remove-Job -Job $sampler -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $readyPath, $stopPath -Force -ErrorAction SilentlyContinue
  }
  $result = [ordered]@{
    configuration = 'Release'
    trial = $env:BENCHMARK_TRIAL
    compilerProcesses = $compilerProcesses
    maxNodeCount = 2
    processorCount = [Environment]::ProcessorCount
    cpuModel = $cpuModel
    startedAtUtc = $startedAt
    durationSeconds = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 3)
    buildSucceeded = $null -eq $buildError
    buildError = if ($null -ne $buildError) { $buildError.Exception.Message } else { $null }
    metricsError = if ($null -ne $metricsError) { $metricsError.Exception.Message } else { $null }
    toolsetVersion = $env:VCToolsVersion
    windowsSdkVersion = $env:WindowsSDKVersion
    runnerImage = $env:ImageOS
    runnerImageVersion = $env:ImageVersion
    commit = $env:GITHUB_SHA
    measurements = $sampled
    sampledProcessNames = @('cl', 'c1', 'c1xx', 'c2', 'link', 'msbuild', 'mspdbsrv')
    measurementNotes = 'One-second sampling across the runner. Short-lived processes and between-sample peaks may be missed; aggregate working sets double-count shared pages. CPU time is approximate, not a utilization counter.'
  }
  try {
    $result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $metricsPath -Encoding utf8
    Write-Host ('Build benchmark: /MP{0}, {1:N3}s; metrics: {2}' -f $compilerProcesses, $stopwatch.Elapsed.TotalSeconds, $metricsPath)
    if (-not [string]::IsNullOrWhiteSpace($env:GITHUB_STEP_SUMMARY)) {
      $summary = @(
        ('### Release x64 /MP{0}' -f $compilerProcesses),
        '',
        ('Build duration: **{0:N3}s**; runner logical CPUs: **{1}**; build passed: **{2}**.' -f $stopwatch.Elapsed.TotalSeconds, [Environment]::ProcessorCount, ($null -eq $buildError))
      )
      if ($null -ne $sampled) {
        $summary += ('Sampled peak aggregate process working set: **{0:N2} GiB**; minimum available physical memory: **{1:N2} GiB**; approximate observed process CPU: **{2:N1}s**.' -f ($sampled.sampledPeakAggregateWorkingSetBytes / 1GB), ($sampled.minimumAvailablePhysicalMemoryBytes / 1GB), $sampled.approximateObservedCpuSeconds)
      }
      $summary += ''
      $summary += 'Full metrics and sampling caveats are in artifacts/logs/build-metrics.json.'
      $summary -join "`n" | Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Encoding utf8
    }
  }
  catch {
    if ($null -eq $metricsError) { $metricsError = $_ }
    Write-Warning ('Could not write build metrics: {0}' -f $_.Exception.Message)
  }
}

if ($null -ne $buildError) { throw $buildError }
if ($null -ne $metricsError) { throw $metricsError }
