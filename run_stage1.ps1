# XAMI Stage 1 qualification launcher
# Run this file from the XAMI repository root:
#   .\run_stage1.ps1
# Or invoke it by full path from any PowerShell working directory.
$ErrorActionPreference = "Stop"
$runner = Join-Path $PSScriptRoot "scripts\windows\run_stage1_live_qualification.ps1"
if (-not (Test-Path $runner)) {
    throw "XAMI Stage 1 runner not found: $runner"
}
& $runner
exit $LASTEXITCODE
