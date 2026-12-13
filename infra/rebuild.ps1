<#
  PANIC rebuild: bring the system back after infra\teardown.ps1. About 5 minutes, mostly waiting for endpoints.
  Since Dec 9 this is Terraform: it sets `paused = false` in infra/terraform/environments/dev/terraform.tfvars and
  runs `terraform apply` (you see the plan and type yes), which recreates the endpoints on the model versions in
  terraform.tfvars, turns the hourly schedule, the daily drift report and alarm emails back on.
  Then it does one hourly run by hand to prove the chain works: simulate, Glue data contract, score, monitor.

  The fleet resumes at the current hour. The first run backfills the last 6 hours; older paused hours stay a gap.
  The optional -EnableDemoActions switch also enables the demo action Lambda and route. Set demo_endpoint = true
  and the approved model thresholds first. Without the switch, rebuild leaves the demo-action setting unchanged.

  Run:   powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1        (add -NoTestRun to skip the test run)
  Then commit terraform.tfvars, so the repo says the system is running.
#>
param([switch]$NoTestRun, [switch]$EnableDemoActions)
$TfVars = Join-Path $PSScriptRoot "terraform\environments\dev\terraform.tfvars"
(Get-Content $TfVars) -replace '^paused\s*=.*$', 'paused = false' | Set-Content $TfVars -Encoding ascii
if ($EnableDemoActions) {
  (Get-Content $TfVars) -replace '^demo_actions_enabled\s*=.*$', 'demo_actions_enabled = true' | Set-Content $TfVars -Encoding ascii
}
Write-Host "terraform.tfvars: paused = false. Review the plan: endpoints created, schedules enabled, alarms on."
& (Join-Path $PSScriptRoot "terraform\tf.ps1") apply
if ($LASTEXITCODE -ne 0) { Write-Host "Apply did not finish. Fix and rerun (it is safe to run twice)."; exit 1 }

if (-not $NoTestRun) {
  Write-Host "One hourly run by hand (about 2 minutes; first model calls are cold starts)"
  $Hourly = "arn:aws:states:us-east-1:701145280839:stateMachine:panic-hourly"
  $exec = aws stepfunctions start-execution --state-machine-arn $Hourly --region us-east-1 --query executionArn --output text
  do {
    Start-Sleep 15
    $s = aws stepfunctions describe-execution --execution-arn $exec --region us-east-1 --query status --output text
    Write-Host "  $(Get-Date -Format T)  $s"
  } while ($s -eq "RUNNING")
  if ($s -ne "SUCCEEDED") { Write-Host "Test run ended $s. Look at Step Functions > panic-hourly > $exec"; exit 1 }
  $out = aws stepfunctions describe-execution --execution-arn $exec --region us-east-1 --query output --output text | ConvertFrom-Json
  Write-Host "  hours simulated: $(@($out.simulated.hours).Count), scored: $($out.scored.hours_scored), alerts: $($out.scored.alerts), suppressed repeats: $($out.scored.actions_suppressed)"
}
Write-Host ""
Write-Host "PANIC is running. Commit infra/terraform/environments/dev/terraform.tfvars."
& (Join-Path $PSScriptRoot "terraform\tf.ps1") output endpoints
