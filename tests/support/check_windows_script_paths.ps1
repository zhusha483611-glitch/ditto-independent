param([string]$Repository, [string]$WorkingDirectory)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-EqualPath {
  param([string]$Actual, [string]$Expected)
  if ($Actual -ne [IO.Path]::GetFullPath($Expected)) {
    throw ('Path mismatch: actual {0}, expected {1}' -f $Actual, $Expected)
  }
}

function Get-PathProbe {
  param([string]$File, [bool]$Package)
  $tokens = $null
  $errors = $null
  $ast = [Management.Automation.Language.Parser]::ParseFile($File, [ref]$tokens, [ref]$errors)
  if ($errors.Count) { throw ($errors | Out-String) }
  $defaults = @{}
  foreach ($parameter in $ast.ParamBlock.Parameters) {
    if ($null -ne $parameter.DefaultValue) {
      $defaults[$parameter.Name.VariablePath.UserPath] = $parameter.DefaultValue.Extent.Text
    }
  }
  $source = [IO.File]::ReadAllText($File)
  $start = $source.IndexOf('$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path')
  $endMarker = 'if ([string]::IsNullOrWhiteSpace($VcpkgRoot))'
  $helper = ''
  $parameters = 'param([string]$RepoRoot, [string]$InstalledDir = ' + $defaults['InstalledDir']
  if ($Package) {
    $parameters += ', [string]$OutputDirectory = ' + $defaults['OutputDirectory']
    $endMarker = '$releaseDirectory ='
    $function = $ast.Find({ param($node)
      $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
      $node.Name -eq 'Get-RepositoryPath'
    }, $true)
    if ($null -eq $function) { throw 'Missing production Get-RepositoryPath' }
    $helper = $function.Extent.Text
  }
  $parameters += ')'
  $end = $source.IndexOf($endMarker, [Math]::Max(0, $start))
  if ($start -lt 0 -or $end -le $start) { throw 'Missing production path-resolution block' }
  $result = '[pscustomobject]@{ RepoRoot=$RepoRoot; InstalledDir=$InstalledDir'
  if ($Package) { $result += '; OutputDirectory=$OutputDirectory' }
  $result += ' }'
  return [scriptblock]::Create($parameters + "`n" + $helper + "`n" +
    $source.Substring($start, $end - $start) + "`n" + $result)
}

$checkout = Join-Path $WorkingDirectory 'checkout with spaces'
$null = New-Item -ItemType Directory -Path $checkout
$absoluteCustom = Join-Path $WorkingDirectory 'external dependencies'
Push-Location $WorkingDirectory
try {
  foreach ($scriptName in @('build-windows.ps1', 'package-windows.ps1')) {
    $package = $scriptName -eq 'package-windows.ps1'
    $probe = Get-PathProbe (Join-Path $Repository ('scripts/' + $scriptName)) $package
    foreach ($repoPath in @('checkout with spaces', $checkout, '.')) {
      $expectedRoot = (Resolve-Path -LiteralPath $repoPath).Path
      $actual = & $probe -RepoRoot $repoPath
      Assert-EqualPath $actual.RepoRoot $expectedRoot
      Assert-EqualPath $actual.InstalledDir (Join-Path $expectedRoot 'vcpkg_installed')
      if ($package) { Assert-EqualPath $actual.OutputDirectory (Join-Path $expectedRoot 'artifacts') }
      foreach ($custom in @('custom dependencies', $absoluteCustom)) {
        $arguments = @{ RepoRoot=$repoPath; InstalledDir=$custom }
        if ($package) { $arguments['OutputDirectory'] = $custom }
        $actual = & $probe @arguments
        $expected = $custom
        if (-not [IO.Path]::IsPathRooted($custom)) { $expected = Join-Path $expectedRoot $custom }
        Assert-EqualPath $actual.InstalledDir $expected
        if ($package) { Assert-EqualPath $actual.OutputDirectory $expected }
      }
    }
    Write-Output ($scriptName + ': default, relative and absolute directory cases passed')
  }
}
finally { Pop-Location }
