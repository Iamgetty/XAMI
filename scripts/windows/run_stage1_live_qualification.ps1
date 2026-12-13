# XAMI Stage 1 - Windows live-source qualification runner
# Can be launched from any working directory; resolves the repository root from this script path.
# Requires authenticated Exness MT5 open and connected for the broker diagnostic.
# Read-only: no orders, account changes, or raw-observation persistence.
# TickFeed --sample-tick makes one historical-tick request; provider charges may apply.
# The API key is hidden at input, used only in this process, and cleared immediately.
$ErrorActionPreference = "Continue"
if (-not (Test-Path ".\app\data\exness_collection_diagnostic.py")) { throw "Run from the XAMI repository root." }
$py = Get-Command "py" -ErrorAction SilentlyContinue
if ($py) { $pythonCommand = "py"; $pythonPrefix = @("-3") } else {
  $py = Get-Command "python" -ErrorAction SilentlyContinue
  if (-not $py) { throw "Python 3 not found. Install Python 3 and MetaTrader5 package." }
  $pythonCommand = "python"; $pythonPrefix = @()
}
Write-Host "`n=== TickFeed qualification ===" -ForegroundColor Cyan
Write-Host "One historical-tick sample request will be made; provider usage charges may apply."
$secureKey = Read-Host "TickFeed API key (hidden)" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
  $env:TICKFEED_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  & $pythonCommand @pythonPrefix -m app.data.tickfeed_preflight --live-price --sample-tick
  $tickFeedExit = $LASTEXITCODE
} finally {
  Remove-Item Env:TICKFEED_API_KEY -ErrorAction SilentlyContinue
  if ($ptr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
  $secureKey.Dispose()
}
Write-Host "`nTickFeed exit code: $tickFeedExit"
if ($tickFeedExit -ne 0) { Write-Warning "TickFeed failed. Keep the sanitized error; never share the key." }
Write-Host "`n=== Exness MT5 qualification ===" -ForegroundColor Cyan
Write-Host "Ensure MT5 is logged in and connected; expected Market Watch symbol: XAUUSDm."
& $pythonCommand @pythonPrefix -m app.data.exness_collection_diagnostic --symbol XAUUSDm --samples 20 --interval-ms 1000 --overlap-seconds 5
$exnessExit = $LASTEXITCODE
Write-Host "`nExness exit code: $exnessExit"
if ($tickFeedExit -eq 0 -and $exnessExit -eq 0) {
  Write-Host "Both checks completed. This is evidence collection, not final Stage 1 acceptance." -ForegroundColor Green
  exit 0
}
Write-Warning "One or more checks failed. Share only sanitized JSON/errors."
exit 1
