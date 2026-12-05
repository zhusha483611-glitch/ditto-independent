<#
.SYNOPSIS
  Restores manifest dependencies and builds the x64 Windows solution.
.DESCRIPTION
  Run from an x64 Visual Studio 2022 developer shell with MSBuild on PATH.
  CI overrides the project's newer toolset without changing developer defaults.
#>
param(
  [ValidateSet('Debug', 'Release')]
  [string]$Configuration = 'Release',
  [string]$RepoRoot = (Split-Path $PSScriptRoot -Parent),
  [string]$VcpkgRoot = $env:VCPKG_ROOT,
  [string]$InstalledDir = (Join-Path $RepoRoot 'vcpkg_installed'),
  [ValidateRange(1, 64)]
  [int]$MaxNodeCount = [Environment]::ProcessorCount,
  [switch]$SkipDependencyInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-NativeCommand {
  param([string]$FilePath, [string[]]$Arguments)
  Write-Host ('> {0} {1}' -f $FilePath, ($Arguments -join ' '))
  & $FilePath @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw ('{0} failed with exit code {1}.' -f $FilePath, $LASTEXITCODE)
  }
}

if ($env:OS -ne 'Windows_NT') {
  throw 'Windows and the Visual Studio C++/MFC toolchain are required.'
}
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
if (-not [IO.Path]::IsPathRooted($InstalledDir)) {
  $InstalledDir = Join-Path $RepoRoot $InstalledDir
}
$InstalledDir = [IO.Path]::GetFullPath($InstalledDir)
if ([string]::IsNullOrWhiteSpace($VcpkgRoot)) {
  throw 'Pass -VcpkgRoot or set VCPKG_ROOT to the pinned vcpkg checkout.'
}
$VcpkgRoot = (Resolve-Path -LiteralPath $VcpkgRoot).Path
$vcpkg = Join-Path $VcpkgRoot 'vcpkg.exe'
if (-not (Test-Path -LiteralPath $vcpkg -PathType Leaf)) {
  throw ('vcpkg.exe is missing: {0}. Run bootstrap-vcpkg.bat first.' -f $vcpkg)
}
$msbuild = Get-Command 'msbuild.exe' -ErrorAction Stop
$null = Get-Command 'cl.exe' -ErrorAction Stop
if ([string]::IsNullOrWhiteSpace($env:VCToolsInstallDir)) {
  throw 'Initialize an x64 VS 2022 developer shell before invoking this script.'
}
$mfcHeader = Join-Path $env:VCToolsInstallDir 'atlmfc\include\afxwin.h'
$mfcLibrary = Join-Path $env:VCToolsInstallDir 'atlmfc\lib\x64\mfc140u.lib'
foreach ($inputPath in @($mfcHeader, $mfcLibrary)) {
  if (-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
    throw ('The selected MSVC toolchain lacks x64 MFC/ATL: {0}' -f $inputPath)
  }
}
foreach ($relativePath in @('CP_Main_10.sln', 'vcpkg.json', 'CP_Main.rc', 'resource.h')) {
  if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot $relativePath) -PathType Leaf)) {
    throw ('Required build input is missing: {0}' -f $relativePath)
  }
}

$logDirectory = Join-Path $RepoRoot 'artifacts\logs'
$null = New-Item -ItemType Directory -Path $logDirectory -Force
$env:VCPKG_ROOT = $VcpkgRoot
$env:VCPKG_DEFAULT_TRIPLET = 'x64-windows'
$env:VCPKG_DEFAULT_HOST_TRIPLET = 'x64-windows'

Push-Location $RepoRoot
try {
  if (-not $SkipDependencyInstall) {
    Invoke-NativeCommand $vcpkg @(
      'install', '--triplet=x64-windows',
      ('--x-manifest-root={0}' -f $RepoRoot),
      ('--x-install-root={0}' -f $InstalledDir)
    )
  }
  # Installs the MSBuild import; setting VcpkgRoot alone does not add it.
  Invoke-NativeCommand $vcpkg @('integrate', 'install')

  # Forward slashes keep trailing directory separators safe in native argument
  # quoting, including Windows PowerShell 5.1 and paths containing spaces.
  $vcpkgProperty = $VcpkgRoot.Replace('\', '/').TrimEnd('/') + '/'
  $installedProperty = $InstalledDir.Replace('\', '/').TrimEnd('/') + '/'
  $arguments = @(
    'CP_Main_10.sln', ('/m:{0}' -f $MaxNodeCount), '/nologo', '/verbosity:minimal',
    ('/p:Configuration={0}' -f $Configuration), '/p:Platform=x64',
    '/p:PlatformToolset=v143', '/p:WindowsTargetPlatformVersion=10.0',
    '/p:VcpkgEnabled=true', '/p:VcpkgEnableManifest=true',
    '/p:VcpkgTriplet=x64-windows', '/p:VcpkgHostTriplet=x64-windows',
    ('/p:VcpkgRoot={0}' -f $vcpkgProperty),
    ('/p:VcpkgInstalledDir={0}' -f $installedProperty),
    ('/bl:{0}' -f (Join-Path $logDirectory ('windows-x64-{0}.binlog' -f $Configuration)))
  )
  Invoke-NativeCommand $msbuild.Source $arguments

  $outputDirectory = Join-Path $RepoRoot ($Configuration + '64')
  foreach ($relativePath in @('Ditto.exe', 'ICU_Loader.dll', 'focus.dll', 'Addins\DittoUtil.dll')) {
    if (-not (Test-Path -LiteralPath (Join-Path $outputDirectory $relativePath) -PathType Leaf)) {
      throw ('Build completed without expected output: {0}\{1}' -f $outputDirectory, $relativePath)
    }
  }
  Write-Host ('Windows x64 {0} build verified: {1}' -f $Configuration, $outputDirectory)
}
finally {
  Pop-Location
}
