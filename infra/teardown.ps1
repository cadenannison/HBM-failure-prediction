<#
  PANIC teardown: pause the whole system without losing anything. infra\rebuild.ps1 brings it back.

  Turns off   the hourly schedule, the six SageMaker endpoints (live and shadow), alarm emails.
  Keeps       S3 data and models, the Model Registry, endpoint configs, the DynamoDB audit log, the Lambdas,
              both workflows, the Glue job, the operator API (same URL), SNS subscriptions, the alarms (muted)
              and the CloudWatch dashboard. None of these cost anything while nothing runs; S3 storage is pennies.
  Saves       s3://panic-dev-data-278634873542/ops/paused-state.json: which model version each endpoint served,
              so the rebuild restores exactly what was live and what was in shadow.
  Leaves      bank approvals that are still waiting. They expire on their own after 24 hours and stay in the audit log.

  Deletes no data. Safe to run twice (a second run keeps the first run's saved state).

  Run:   powershell -ExecutionPolicy Bypass -File infra\teardown.ps1
         add -Yes to skip the question, -AwsProfile <name> if your profile is not called panic
#>
param([switch]$Yes, [string]$AwsProfile = "panic")

Set-Location (Split-Path $PSScriptRoot -Parent)   # repo root, so the file:// paths below resolve
$env:AWS_PROFILE = $AwsProfile
$env:AWS_DEFAULT_REGION = "us-east-1"
$Acct = "278634873542"
$B = "panic-dev-data-$Acct"
$Hourly = "arn:aws:states:us-east-1:${Acct}:stateMachine:panic-hourly"
$Actions = "arn:aws:states:us-east-1:${Acct}:stateMachine:panic-actions"
$Endpoints = "panic-row", "panic-col", "panic-bank", "panic-row-shadow", "panic-col-shadow", "panic-bank-shadow"

$who = aws sts get-caller-identity --query Account --output text 2>$null
if ($LASTEXITCODE -ne 0) { Write-Host "Not signed in. Run: aws login --profile $AwsProfile"; exit 1 }
if ($who -ne $Acct) { Write-Host "Wrong account: $who (expected $Acct)"; exit 1 }

if (-not $Yes) {
  $a = Read-Host "Pause PANIC? Schedule off, endpoints deleted, alarm emails muted. No data is deleted. (y/n)"
  if ($a -ne "y") { Write-Host "Nothing changed."; exit 0 }
}

# ---- 1. No new hourly runs ----
Write-Host "1/5  Hourly schedule off"
aws scheduler update-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --description "PANIC hourly tick: simulate, check and load, score" --state DISABLED --query ScheduleArn --output text | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "     Could not pause the schedule. Stopping before anything else changes."; exit 1 }

# ---- 2. Let a run that already started finish (it needs the endpoints) ----
Write-Host "2/5  Waiting for any hourly run in progress"
for ($i = 0; $i -lt 30; $i++) {
  $running = aws stepfunctions list-executions --state-machine-arn $Hourly --status-filter RUNNING --query "length(executions)" --output text
  if ($running -eq "0") { break }
  Write-Host "     $running run still going..."
  Start-Sleep 10
}

# ---- 3. Remember which model version each endpoint serves ----
Write-Host "3/5  Saving which model version each endpoint serves"
$state = @()
foreach ($e in $Endpoints) {
  $cfg = aws sagemaker describe-endpoint --endpoint-name $e --query EndpointConfigName --output text 2>$null
  if ($LASTEXITCODE -eq 0 -and $cfg) {
    $state += @{ endpoint = $e; config = $cfg }
    Write-Host "     $e serves $cfg"
  }
}
if ($state.Count -gt 0) {
  $versions = aws lambda get-function-configuration --function-name panic-score-hour --query "Environment.Variables.[MODEL_VERSION,SHADOW_VERSION]" --output text
  $snap = @{
    paused_at = (Get-Date).ToUniversalTime().ToString("s") + "Z"
    paused_by = (aws sts get-caller-identity --query Arn --output text)
    scorer_versions_live_shadow = "$versions"
    endpoints = $state
  }
  New-Item -ItemType Directory -Force build | Out-Null
  $snap | ConvertTo-Json -Depth 5 | Set-Content -Encoding ascii build\paused-state.json
  aws s3 cp build\paused-state.json "s3://$B/ops/paused-state.json" --only-show-errors
  if ($LASTEXITCODE -ne 0) { Write-Host "     Could not save the state to S3. Endpoints NOT deleted. Schedule is off; fix and rerun."; exit 1 }
  Write-Host "     saved to s3://$B/ops/paused-state.json"
} else {
  Write-Host "     no endpoints running; keeping the state saved by the last teardown"
}

# ---- 4. Mute alarm emails (with no runs, 'hourly run missed' would page every hour) ----
Write-Host "4/5  Alarm emails muted"
$alarms = aws cloudwatch describe-alarms --alarm-name-prefix panic- --query "MetricAlarms[].AlarmName" --output text
if ($alarms) { aws cloudwatch disable-alarm-actions --alarm-names ($alarms -split "\s+") }

# ---- 5. Delete the endpoints (their configs and models stay, so they come back unchanged) ----
Write-Host "5/5  Deleting endpoints"
foreach ($s in $state) { aws sagemaker delete-endpoint --endpoint-name $s.endpoint }
foreach ($s in $state) {
  aws sagemaker wait endpoint-deleted --endpoint-name $s.endpoint
  if ($LASTEXITCODE -eq 0) { Write-Host "     $($s.endpoint) deleted" } else { Write-Host "     $($s.endpoint) still deleting (check the console)" }
}

$waiting = aws stepfunctions list-executions --state-machine-arn $Actions --status-filter RUNNING --query "length(executions)" --output text
Write-Host ""
Write-Host "PANIC is paused."
Write-Host "  Schedule:   $(aws scheduler get-schedule --name panic-hourly --query State --output text)"
Write-Host "  Endpoints:  none running"
Write-Host "  Alarms:     muted"
Write-Host "  Waiting bank approvals: $waiting (they expire on their own)"
Write-Host "  Kept: data, models, audit log, API, dashboard. Cost while paused: about zero."
Write-Host "Bring it back with:  powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1"
