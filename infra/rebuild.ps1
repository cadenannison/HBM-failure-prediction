<#
  PANIC rebuild: bring the system back after infra\teardown.ps1. About 5 minutes, mostly waiting for endpoints.

  1. Endpoints come back on the exact model versions saved at teardown (s3://.../ops/paused-state.json).
     No saved state? It falls back to the versions in the scorer's settings (live, plus shadow if set).
  2. One hourly run by hand proves the whole chain works: simulate, Glue data contract, score, monitor.
     If it fails, the script stops and leaves the schedule off.
  3. Alarm emails back on.
  4. Hourly schedule back on: the next run is at minute 5 of the next hour (UTC).

  The fleet resumes at the current hour. The first run backfills the last 6 hours; older paused hours stay a gap,
  which the dashboard shows as missing points. Safe to run twice: anything already running is left alone.

  Run:   powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1
         add -NoTestRun to skip step 2, -AwsProfile <name> if your profile is not called panic
#>
param([switch]$NoTestRun, [string]$AwsProfile = "panic")

Set-Location (Split-Path $PSScriptRoot -Parent)   # repo root, so the file:// paths below resolve
$env:AWS_PROFILE = $AwsProfile
$env:AWS_DEFAULT_REGION = "us-east-1"
$Acct = "278634873542"
$B = "panic-dev-data-$Acct"
$Hourly = "arn:aws:states:us-east-1:${Acct}:stateMachine:panic-hourly"

$who = aws sts get-caller-identity --query Account --output text 2>$null
if ($LASTEXITCODE -ne 0) { Write-Host "Not signed in. Run: aws login --profile $AwsProfile"; exit 1 }
if ($who -ne $Acct) { Write-Host "Wrong account: $who (expected $Acct)"; exit 1 }

# ---- 1. Endpoints ----
Write-Host "1/4  Endpoints"
$raw = aws s3 cp "s3://$B/ops/paused-state.json" - 2>$null | Out-String
if ($LASTEXITCODE -eq 0 -and $raw.Trim()) {
  $snap = $raw | ConvertFrom-Json
  $plan = @($snap.endpoints)
  Write-Host "     restoring what was running when paused at $($snap.paused_at)"
} else {
  $versions = (aws lambda get-function-configuration --function-name panic-score-hour --query "Environment.Variables.[MODEL_VERSION,SHADOW_VERSION]" --output text) -split "\s+"
  $plan = @()
  foreach ($l in "row", "col", "bank") {
    $plan += @{ endpoint = "panic-$l"; config = "panic-$l-v$($versions[0])" }
    if ($versions[1] -and $versions[1] -ne "None") { $plan += @{ endpoint = "panic-$l-shadow"; config = "panic-$l-v$($versions[1])" } }
  }
  Write-Host "     no saved state; using the scorer's versions (live v$($versions[0]), shadow v$($versions[1]))"
}

$problem = $false
foreach ($p in $plan) {
  $status = aws sagemaker describe-endpoint --endpoint-name $p.endpoint --query EndpointStatus --output text 2>$null
  if ($LASTEXITCODE -eq 0 -and $status -eq "Deleting") {
    Write-Host "     $($p.endpoint) is still deleting; waiting"
    aws sagemaker wait endpoint-deleted --endpoint-name $p.endpoint
    $status = $null
  }
  if ($status) { Write-Host "     $($p.endpoint) already there ($status)"; continue }
  aws sagemaker describe-endpoint-config --endpoint-config-name $p.config --query EndpointConfigName --output text 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) {
    Write-Host "     $($p.config) no longer exists. Recreate it (infra\05 for live, infra\11 step 2 for shadow), then rerun."
    $problem = $true
    continue
  }
  aws sagemaker create-endpoint --endpoint-name $p.endpoint --endpoint-config-name $p.config --tags Key=project,Value=panic Key=course,Value=cs401r --query EndpointArn --output text | Out-Null
  Write-Host "     $($p.endpoint) starting on $($p.config)"
}
foreach ($p in $plan) {
  aws sagemaker wait endpoint-in-service --endpoint-name $p.endpoint 2>$null
  if ($LASTEXITCODE -eq 0) { Write-Host "     $($p.endpoint) InService" } else { Write-Host "     $($p.endpoint) FAILED: SageMaker AI > Endpoints shows why"; $problem = $true }
}
if ($problem) { Write-Host "Stopped: endpoints are not all up. Schedule and alarms left off."; exit 1 }

# ---- 2. One run by hand ----
if ($NoTestRun) {
  Write-Host "2/4  Test run skipped"
} else {
  Write-Host "2/4  One hourly run by hand (about 2 minutes; first model calls are cold starts)"
  $exec = aws stepfunctions start-execution --state-machine-arn $Hourly --query executionArn --output text
  do {
    Start-Sleep 15
    $s = aws stepfunctions describe-execution --execution-arn $exec --query status --output text
    Write-Host "     $(Get-Date -Format T)  $s"
  } while ($s -eq "RUNNING")
  if ($s -ne "SUCCEEDED") {
    Write-Host "Stopped: the test run ended $s. Schedule and alarms left off."
    Write-Host "Look at Step Functions > panic-hourly > $exec"
    exit 1
  }
  $out = aws stepfunctions describe-execution --execution-arn $exec --query output --output text | ConvertFrom-Json
  Write-Host "     hours simulated: $(@($out.simulated.hours).Count), scored: $($out.scored.hours_scored), alerts: $($out.scored.alerts), suppressed repeats: $($out.scored.actions_suppressed)"
}

# ---- 3. Alarm emails back on ----
Write-Host "3/4  Alarm emails on"
$alarms = aws cloudwatch describe-alarms --alarm-name-prefix panic- --query "MetricAlarms[].AlarmName" --output text
if ($alarms) { aws cloudwatch enable-alarm-actions --alarm-names ($alarms -split "\s+") }

# ---- 4. Hourly schedule back on ----
Write-Host "4/4  Hourly schedule on"
aws scheduler update-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --description "PANIC hourly tick: simulate, check and load, score" --state ENABLED --query ScheduleArn --output text | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "     Could not turn the schedule on. Everything else is up; rerun this script."; exit 1 }

Write-Host ""
Write-Host "PANIC is running."
aws sagemaker list-endpoints --name-contains panic --query "Endpoints[].[EndpointName,EndpointStatus]" --output table
Write-Host "  Schedule: $(aws scheduler get-schedule --name panic-hourly --query State --output text), next run at minute 5 of the hour (UTC)"
Write-Host "  Dashboard: CloudWatch > Dashboards > PANIC"
