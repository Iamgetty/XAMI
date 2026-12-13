param(
  [Parameter(Mandatory = $true)]
  [string]$StartTime,
  [string]$EndTime = "",
  [string]$Database = "data/stage1/tickfeed.sqlite",
  [ValidateRange(1, 1000)]
  [int]$PageLimit = 1000,
  [ValidateRange(1, 5)]
  [int]$MaxRequests = 5
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot

$python = Get-Command "py" -ErrorAction SilentlyContinue
if ($python) {
  $pythonCommand = "py"
  $pythonPrefix = @("-3")
} else {
  $python = Get-Command "python" -ErrorAction SilentlyContinue
  if (-not $python) { throw "Python 3 was not found." }
  $pythonCommand = "python"
  $pythonPrefix = @()
}

Write-Host "TickFeed historical archive qualification" -ForegroundColor Cyan
Write-Host "Read-only; at most $MaxRequests historical API requests; no orders or account changes."
Write-Host "Archive database: $Database"
$secureKey = Read-Host "TickFeed API key (hidden)" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
  $env:TICKFEED_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  $arguments = @("-m", "app.data.tickfeed_archive_qualification", "--start-time", $StartTime,
    "--database", $Database, "--page-limit", "$PageLimit", "--max-requests", "$MaxRequests")
  if ($EndTime) { $arguments += @("--end-time", $EndTime) }
  & $pythonCommand @pythonPrefix @arguments
  if ($LASTEXITCODE -ne 0) { throw "TickFeed archive qualification failed with exit code $LASTEXITCODE." }
} finally {
  Remove-Item Env:TICKFEED_API_KEY -ErrorAction SilentlyContinue
  if ($ptr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
  $secureKey.Dispose()
}
