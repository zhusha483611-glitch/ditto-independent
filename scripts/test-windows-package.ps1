<#
.SYNOPSIS
  Verify the final ZIP, launch its original PID, and prove bounded GUI readiness and clean exit.
.DESCRIPTION
  A CI startup smoke test, NOT a clean Windows 10/11 clipboard acceptance report.
#>
param(
  [Parameter(Mandatory = $true)][string]$PackageDirectory,
  [string]$ReportDirectory = 'artifacts/validation'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows is required for launch smoke testing.' }
if (@(Get-Process -Name Ditto -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Smoke test requires a session without an existing Ditto process.' }
$null = New-Item -ItemType Directory -Path $ReportDirectory -Force
$ReportDirectory = (Resolve-Path -LiteralPath $ReportDirectory).Path
& python (Join-Path $PSScriptRoot 'verify_windows_package.py') --directory $PackageDirectory
if ($LASTEXITCODE -ne 0) { throw 'Package static verification failed.' }
$manifest = Get-Content -LiteralPath (Join-Path $PackageDirectory 'release-manifest.json') -Raw | ConvertFrom-Json
$temporaryDirectory = Join-Path ([IO.Path]::GetTempPath()) ('ditto-smoke-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $temporaryDirectory
$process = $null
$control = $null
$oldPath = $env:PATH
$report = [ordered]@{ status = 'failed'; commit = $manifest.commit; run_id = $manifest.run_id; run_attempt = $manifest.run_attempt; zip_sha256 = $manifest.package.sha256; pid = $null; error = $null; ready = $false; survived_seconds = 0; exited = $false }

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class DittoSmokeWindows {
  public delegate bool EnumWindowProc(IntPtr window, IntPtr argument);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowProc callback, IntPtr argument);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr window, System.Text.StringBuilder name, int count);
  [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SendMessageTimeout(IntPtr window, uint message, IntPtr wparam, IntPtr lparam, uint flags, uint timeout, out IntPtr result);
  public static bool Ready(int pid) {
    bool ready = false;
    EnumWindows((window, ignored) => {
      uint owner; GetWindowThreadProcessId(window, out owner);
      if (owner != pid) return true;
      var name = new System.Text.StringBuilder(256);
      GetClassName(window, name, name.Capacity);
      if (name.ToString() != "Ditto") return true;
      IntPtr result;
      ready = SendMessageTimeout(window, 0, IntPtr.Zero, IntPtr.Zero, 2, 1000, out result) != IntPtr.Zero;
      return !ready;
    }, IntPtr.Zero);
    return ready;
  }
}
'@
try {
  Expand-Archive -LiteralPath (Join-Path $PackageDirectory $manifest.zip_name) -DestinationPath $temporaryDirectory
  $executable = Join-Path $temporaryDirectory 'Ditto.exe'
  $env:PATH = ($temporaryDirectory + ';' + $env:SystemRoot + ';' + (Join-Path $env:SystemRoot 'System32'))
  $process = Start-Process -FilePath $executable -WorkingDirectory $temporaryDirectory -PassThru
  $report.pid = $process.Id
  $deadline = [DateTime]::UtcNow.AddSeconds(30)
  $ready = $false
  do {
    $process.Refresh()
    if ($process.HasExited) { throw ('Original Ditto PID {0} exited before readiness: {1}' -f $process.Id, $process.ExitCode) }
    $database = Join-Path $temporaryDirectory 'Ditto.db'
    $ready = [DittoSmokeWindows]::Ready($process.Id) -and (Test-Path -LiteralPath $database -PathType Leaf)
    if ($ready) {
      $stream = [IO.File]::Open($database, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
      try { $header = New-Object byte[] 16; $count = $stream.Read($header, 0, 16) }
      finally { $stream.Dispose() }
      $ready = $count -eq 16 -and [Text.Encoding]::ASCII.GetString($header) -eq "SQLite format 3`0"
    }
    if (-not $ready) { Start-Sleep -Milliseconds 250 }
  } while (-not $ready -and [DateTime]::UtcNow -lt $deadline)
  if (-not $ready) { throw 'Original Ditto PID did not create its responsive Ditto window and portable database before timeout.' }
  $report.ready = $true
  $survival = [Diagnostics.Stopwatch]::StartNew()
  while ($survival.Elapsed.TotalSeconds -lt 30) {
    $process.Refresh()
    if ($process.HasExited -or -not [DittoSmokeWindows]::Ready($process.Id)) { throw 'Original PID exited or stopped responding during 30-second observation.' }
    Start-Sleep -Milliseconds 250
  }
  $report.survived_seconds = [int]$survival.Elapsed.TotalSeconds
  # The /exit helper is only a control process. Success requires the ORIGINAL PID to exit.
  $control = Start-Process -FilePath $executable -ArgumentList '/exit' -WorkingDirectory $temporaryDirectory -PassThru
  if (-not $control.WaitForExit(10000)) { throw 'Ditto /exit controller timed out.' }
  if ($control.ExitCode -ne 0) { throw ('Ditto /exit controller failed: {0}' -f $control.ExitCode) }
  if (-not $process.WaitForExit(10000)) { throw 'Original Ditto PID did not exit normally.' }
  if ($process.ExitCode -ne 0) { throw ('Original Ditto PID failed on exit: {0}' -f $process.ExitCode) }
  $report.exited = $true
  $report.status = 'passed'
  Write-Host ('Startup smoke passed for original PID {0}; clean-machine functional acceptance remains pending.' -f $process.Id)
}
catch {
  $report.error = $_.Exception.Message
  throw
}
finally {
  $env:PATH = $oldPath
  $report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $ReportDirectory 'package-smoke.json') -Encoding utf8
  foreach ($owned in @($control, $process)) {
    if ($null -ne $owned) {
      $owned.Refresh()
      if (-not $owned.HasExited) { $owned.Kill(); $null = $owned.WaitForExit(5000) }
      $owned.Dispose()
    }
  }
  Remove-Item -LiteralPath $temporaryDirectory -Recurse -Force
}
