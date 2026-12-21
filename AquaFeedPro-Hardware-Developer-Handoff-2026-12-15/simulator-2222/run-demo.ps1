# Launch PR #97 metric telemetry for the owner-approved simulator 2222.
param(
  [Parameter(Mandatory)][string]$SecretsDir,
  [Parameter(Mandatory)][string]$EnvFile,
  [Parameter(Mandatory)][string]$JournalDir,
  [ValidateRange(1, 2147483647)][int]$CapabilitiesRevision = 6,
  [string]$Scenario = "normal",
  [string]$TelemetryScenario = "valid"
)

$ErrorActionPreference = "Stop"
$deviceId = "22222222-2222-4222-8222-222222222222"
$journal = Join-Path $JournalDir "demo-$deviceId.sqlite3"
if (-not (Test-Path -LiteralPath $journal -PathType Leaf)) {
  throw "The existing journal for simulator 2222 was not found at $journal. Select the authoritative journal directory."
}

$launcher = Join-Path $PSScriptRoot "..\AquaFeedPro\supabase\scripts\run-demo.ps1"
& $launcher -SecretsDir $SecretsDir -EnvFile $EnvFile -JournalDir $JournalDir `
  -DeviceId $deviceId -CapabilitiesRevision $CapabilitiesRevision -MetricTelemetry `
  -Scenario $Scenario -TelemetryScenario $TelemetryScenario
exit $LASTEXITCODE
