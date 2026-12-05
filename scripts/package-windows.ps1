<#
.SYNOPSIS
  Creates an unsigned, self-contained x64 Release portable ZIP.
.DESCRIPTION
  Uses project outputs, vcpkg Release DLLs and the selected Visual Studio
  redistributable directory. Never copies runtime DLLs from Windows system dirs.
#>
param(
  [string]$RepoRoot = (Split-Path $PSScriptRoot -Parent),
  [string]$InstalledDir = (Join-Path $RepoRoot 'vcpkg_installed'),
  [string]$OutputDirectory = (Join-Path $RepoRoot 'artifacts'),
  [string]$RedistDir = $env:VCToolsRedistDir
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-RepositoryPath {
  param([string]$Path)
  if (-not [IO.Path]::IsPathRooted($Path)) { $Path = Join-Path $RepoRoot $Path }
  return [IO.Path]::GetFullPath($Path)
}

function Assert-X64Image {
  param([string]$Path)
  $bytes = [IO.File]::ReadAllBytes($Path)
  if ($bytes.Length -lt 64 -or $bytes[0] -ne 0x4d -or $bytes[1] -ne 0x5a) {
    throw ('Not a PE image: {0}' -f $Path)
  }
  $offset = [BitConverter]::ToInt32($bytes, 0x3c)
  if ($offset -lt 0 -or ($offset + 6) -gt $bytes.Length -or
      [BitConverter]::ToUInt32($bytes, $offset) -ne 0x00004550 -or
      [BitConverter]::ToUInt16($bytes, ($offset + 4)) -ne 0x8664) {
    throw ('Expected an x64 PE image: {0}' -f $Path)
  }
}

if ($env:OS -ne 'Windows_NT') {
  throw 'Package a Windows x64 Release build on Windows.'
}
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
$InstalledDir = Get-RepositoryPath $InstalledDir
$OutputDirectory = Get-RepositoryPath $OutputDirectory
$releaseDirectory = Join-Path $RepoRoot 'Release64'
$dependencyDirectory = Join-Path $InstalledDir 'x64-windows\bin'
foreach ($relativePath in @('Ditto.exe', 'ICU_Loader.dll', 'focus.dll', 'Addins\DittoUtil.dll')) {
  $inputPath = Join-Path $releaseDirectory $relativePath
  if (-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
    throw ('Required Release output is missing: {0}' -f $inputPath)
  }
}
if (-not (Test-Path -LiteralPath $dependencyDirectory -PathType Container)) {
  throw ('vcpkg Release DLL directory is missing: {0}' -f $dependencyDirectory)
}
if ([string]::IsNullOrWhiteSpace($RedistDir)) {
  throw 'Pass -RedistDir or initialize the VS developer shell to set VCToolsRedistDir.'
}
$RedistDir = (Resolve-Path -LiteralPath $RedistDir).Path
$redistArchitecture = Join-Path $RedistDir 'x64'
$runtimeDirectories = @(Get-ChildItem -LiteralPath $redistArchitecture -Directory |
  Where-Object { $_.Name -match '^Microsoft\.VC\d+\.(CRT|MFC)$' })
if ($runtimeDirectories.Count -ne 2) {
  throw ('Expected the selected toolchain CRT and MFC redistributables under {0}.' -f $redistArchitecture)
}

$null = New-Item -ItemType Directory -Path $OutputDirectory -Force
$stageDirectory = Join-Path $OutputDirectory ('ditto-package-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $stageDirectory
$zipPath = Join-Path $OutputDirectory 'ditto-windows-x64.zip'
try {
  Copy-Item -LiteralPath (Join-Path $releaseDirectory 'Ditto.exe') -Destination $stageDirectory
  # Includes focus.dll plus app-local DLLs emitted by MSBuild/vcpkg.
  Get-ChildItem -LiteralPath $releaseDirectory -Filter '*.dll' -File |
    Copy-Item -Destination $stageDirectory
  $addinDirectory = Join-Path $stageDirectory 'Addins'
  $null = New-Item -ItemType Directory -Path $addinDirectory
  Get-ChildItem -LiteralPath (Join-Path $releaseDirectory 'Addins') -Filter '*.dll' -File |
    Copy-Item -Destination $addinDirectory
  $dependencyDlls = @(Get-ChildItem -LiteralPath $dependencyDirectory -Filter '*.dll' -File)
  if ($dependencyDlls.Count -eq 0) { throw 'No vcpkg Release runtime DLLs were found.' }
  $dependencyDlls | Copy-Item -Destination $stageDirectory -Force
  foreach ($runtimeDirectory in $runtimeDirectories) {
    Get-ChildItem -LiteralPath $runtimeDirectory.FullName -Filter '*.dll' -File |
      Copy-Item -Destination $stageDirectory -Force
  }
  foreach ($relativePath in @('Debug\Language', 'Debug\Themes')) {
    $source = Join-Path $RepoRoot $relativePath
    if (@(Get-ChildItem -LiteralPath $source -Filter '*.xml' -File).Count -eq 0) {
      throw ('No XML assets found in {0}.' -f $source)
    }
    Copy-Item -LiteralPath $source -Destination $stageDirectory -Recurse
  }
  foreach ($relativePath in @('LICENSE', 'DittoSetup\portable')) {
    Copy-Item -LiteralPath (Join-Path $RepoRoot $relativePath) -Destination $stageDirectory
  }
  foreach ($fileName in @('tinyxml2.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll', 'mfc140u.dll')) {
    if (-not (Test-Path -LiteralPath (Join-Path $stageDirectory $fileName) -PathType Leaf)) {
      throw ('The portable package lacks required runtime {0}.' -f $fileName)
    }
  }
  foreach ($image in (Get-ChildItem -LiteralPath $stageDirectory -File -Recurse |
      Where-Object { $_.Extension -in @('.exe', '.dll') })) {
    Assert-X64Image $image.FullName
  }
  Compress-Archive -Path (Join-Path $stageDirectory '*') -DestinationPath $zipPath -Force
  $hash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
  Set-Content -LiteralPath ($zipPath + '.sha256') -Value ($hash + '  ' + [IO.Path]::GetFileName($zipPath)) -Encoding Ascii
  Write-Host ('Portable package verified: {0}' -f $zipPath)
  Write-Host ('SHA256: {0}' -f $hash)
}
finally {
  Remove-Item -LiteralPath $stageDirectory -Recurse -Force
}
