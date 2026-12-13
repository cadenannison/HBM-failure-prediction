<#
  PANIC teardown: pause the whole system without losing anything. infra\rebuild.ps1 brings it back.
  Since Dec 9 this is Terraform: it sets `paused = true` in infra/terraform/environments/dev/terraform.tfvars and
  runs `terraform apply`. You see the plan and type yes.

  Turns off   the hourly schedule, the daily drift report, alarm emails, and removes the SageMaker endpoints
              (live and shadow) with their models and endpoint configs (rebuilt from the Model Registry).
              Removes the optional demo action Lambda, API route and execution role. Existing pending approvals
              are not cancelled; the action workflow, audit log and demo action log group remain.
              The demo app's panic-bank-demo endpoint follows demo_endpoint in terraform.tfvars, not this switch.
  Keeps       everything that holds data or history (S3, Model Registry, audit log, Feature Store, MLflow App,
              the operator API and its URL, SNS subscriptions, alarms, dashboard). Terraform refuses to
              destroy the data stores (prevent_destroy). Cost while paused: about zero.

  Run:   powershell -ExecutionPolicy Bypass -File infra\teardown.ps1
  Then commit terraform.tfvars, so the repo says the system is paused.
#>
$TfVars = Join-Path $PSScriptRoot "terraform\environments\dev\terraform.tfvars"
(Get-Content $TfVars) -replace '^paused\s*=.*$', 'paused = true' | Set-Content $TfVars -Encoding ascii
(Get-Content $TfVars) -replace '^demo_actions_enabled\s*=.*$', 'demo_actions_enabled = false' | Set-Content $TfVars -Encoding ascii
Write-Host "terraform.tfvars: paused = true. Review the plan; it should only turn things off."
& (Join-Path $PSScriptRoot "terraform\tf.ps1") apply
if ($LASTEXITCODE -ne 0) { Write-Host "Apply did not finish; nothing else to do. Fix and rerun."; exit 1 }
Write-Host ""
Write-Host "PANIC is paused. Commit infra/terraform/environments/dev/terraform.tfvars."
Write-Host "Bring it back with:  powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1"
