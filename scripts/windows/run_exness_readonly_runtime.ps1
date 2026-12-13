param(
  [Parameter(Mandatory = $true)]
  [string]$VerifiedSpecification,
  [string]$Database = "data/stage1/exness-mt5.sqlite",
  [ValidateRange(1, 3600)]
  [int]$DurationSeconds = 300,
  [ValidateRange(0.1, 5.0)]
  [double]$PollIntervalSeconds = 0.25,
  [ValidateRange(1, 3600)]
  [int]$InitialHistorySeconds = 60
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot
$specPath = Resolve-Path $VerifiedSpecification -ErrorAction Stop
Write-Host "XAMI Exness read-only collection qualification" -ForegroundColor Cyan
Write-Host "Verify the JSON contract values against the applicable Exness specification before proceeding."
Write-Host "This process only collects ticks and emits paper decisions. It cannot place or modify orders."
$confirmation = Read-Host "Have you independently verified every contract field against Exness? Type YES"
if ($confirmation -cne "YES") { throw "Specification verification was not confirmed; stopping." }
$arguments = @("-m", "app.data.exness_readonly_runtime", "--verified-specification", $specPath,
  "--confirm-specification-verified", "--database", $Database,
  "--duration-seconds", "$DurationSeconds", "--poll-interval-seconds", "$PollIntervalSeconds",
  "--initial-history-seconds", "$InitialHistorySeconds")
$python = Get-Command "py" -ErrorAction SilentlyContinue
if ($python) { & py -3 @arguments } else {
  $python = Get-Command "python" -ErrorAction SilentlyContinue
  if (-not $python) { throw "Python 3 was not found." }
  & python @arguments
}
if ($LASTEXITCODE -ne 0) { throw "Exness read-only runtime qualification failed with exit code $LASTEXITCODE." }
