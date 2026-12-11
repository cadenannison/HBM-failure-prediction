<#
  PANIC training run by hand: package the training code, run the SageMaker pipeline Terraform deployed
  (panic-training: train, evaluate, gate on lift and recall, register as PendingManualApproval) and print what to do
  next. The same steps as the GitHub Train workflow (infra/ci/train.yml), for when you want to watch it locally or
  CI is not set up yet. About 15 to 25 minutes. Every run is also logged to the MLflow App (experiment panic-training).

  Needs: `tf.ps1 apply` done at least once (it creates the pipeline, the bucket and the training data in S3) and an
  AWS CLI sign-in (aws login --profile panic, or set PANIC_AWS_PROFILE).

  Run from the repo root:   powershell -ExecutionPolicy Bypass -File infra\train.ps1

  It never approves anything. A person checks each new version and approves it (reliability/approve.py prints the
  checks and the exact approve command), then puts the version and its thresholds in terraform.tfvars.
#>
$Account = "701145280839"
$Region = "us-east-1"
$Bucket = "panic-dev-data-$Account"
$Pipeline = "panic-training"
$AwsProfile = if ($env:PANIC_AWS_PROFILE) { $env:PANIC_AWS_PROFILE } else { "panic" }
$Aws = @("--profile", $AwsProfile, "--region", $Region)
$RepoRoot = Split-Path $PSScriptRoot -Parent

function Invoke-Aws {
  $out = aws @args @Aws
  if ($LASTEXITCODE -ne 0) { throw "aws $($args[0..1] -join ' ') failed. Signed in? Run: aws login --profile $AwsProfile" }
  return $out
}

$who = Invoke-Aws sts get-caller-identity --query Account --output text
if ($who -ne $Account) { Write-Host "Signed in to account $who, not $Account (the PANIC host). Stopping."; exit 1 }

# 1. Package and upload the training code (the pipeline reads artifacts/code/)
$Build = Join-Path $RepoRoot "build"
New-Item -ItemType Directory -Force $Build | Out-Null
$Tar = Join-Path $Build "sourcedir.tar.gz"
tar -czf $Tar -C (Join-Path $RepoRoot "ml") train.py tracking.py
if ($LASTEXITCODE -ne 0) { throw "tar failed (Windows 10 and later include tar.exe)" }
Invoke-Aws s3 cp $Tar "s3://$Bucket/artifacts/code/sourcedir.tar.gz" | Out-Null
Invoke-Aws s3 cp (Join-Path $RepoRoot "ml\prep.py") "s3://$Bucket/artifacts/code/prep.py" | Out-Null
Invoke-Aws s3 cp (Join-Path $RepoRoot "ml\evaluate.py") "s3://$Bucket/artifacts/code/evaluate.py" | Out-Null
Write-Host "Uploaded ml/train.py, ml/tracking.py, ml/prep.py and ml/evaluate.py to s3://$Bucket/artifacts/code/"

# 2. Run the pipeline and wait
$sha = (git -C $RepoRoot rev-parse --short HEAD 2>$null)
$arn = Invoke-Aws sagemaker start-pipeline-execution --pipeline-name $Pipeline `
  --pipeline-execution-description "infra/train.ps1 at $sha" --query PipelineExecutionArn --output text
Write-Host "Pipeline execution: $arn"
$started = [datetime](Invoke-Aws sagemaker describe-pipeline-execution --pipeline-execution-arn $arn `
    --query CreationTime --output text)
do {
  Start-Sleep 30
  $status = Invoke-Aws sagemaker describe-pipeline-execution --pipeline-execution-arn $arn `
    --query PipelineExecutionStatus --output text
  Write-Host "  $(Get-Date -Format T)  $status"
} while ($status -eq "Executing")
Invoke-Aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn $arn `
  --query "PipelineExecutionSteps[].[StepName,StepStatus,FailureReason]" --output table
if ($status -ne "Succeeded") {
  Write-Host "The pipeline ended $status. The table above names the failed step; ResourceLimitExceeded means a"
  Write-Host "SageMaker quota (infra/terraform/README.md, Troubleshooting)."
  exit 1
}

# 3. What each level registered, with its held-out numbers (a level that missed the gate registers nothing)
$versions = @{}
$thresholds = @{}
foreach ($level in "row", "col", "bank", "server") {
  $pkg = Invoke-Aws sagemaker list-model-packages --model-package-group-name "panic-$level" `
    --sort-by CreationTime --sort-order Descending --max-results 1 --output json | ConvertFrom-Json
  $latest = @($pkg.ModelPackageSummaryList)[0]
  if (-not $latest -or [datetime]$latest.CreationTime -lt $started) {
    Write-Host ("{0,-6} no new version: it did not pass the gate (lift >= 10 and recall >= 0.30)" -f $level)
    continue
  }
  $v = $latest.ModelPackageVersion
  $desc = Invoke-Aws sagemaker describe-model-package --model-package-name $latest.ModelPackageArn --output json | ConvertFrom-Json
  $uri = $desc.ModelMetrics.ModelQuality.Statistics.S3Uri
  $report = (Invoke-Aws s3 cp $uri - | Out-String) | ConvertFrom-Json
  $versions[$level] = $v
  $thresholds[$level] = ([double]$report.alert_threshold).ToString([Globalization.CultureInfo]::InvariantCulture)
  Write-Host ("{0,-6} version {1}: lift {2:N1}, precision {3:N2}, recall {4:N2}, alert threshold {5:N4}, commit {6}" -f `
      $level, $v, $report.lift, $report.precision, $report.recall, $report.alert_threshold, $desc.CustomerMetadataProperties.git_commit)
}

# 4. Next steps. Terraform serves one version number across row, col and bank.
$served = @("row", "col", "bank")
$missing = @($served | Where-Object { -not $versions.ContainsKey($_) })
$numbers = @($served | Where-Object { $versions.ContainsKey($_) } | ForEach-Object { $versions[$_] } | Sort-Object -Unique)
Write-Host ""
if ($missing.Count -gt 0) {
  Write-Host "Not ready to serve: $($missing -join ', ') registered nothing this run. Look at its Evaluate step and MLflow."
  exit 1
}
if ($numbers.Count -gt 1) {
  Write-Host "Row, col and bank got different version numbers ($($numbers -join ', ')). Terraform serves one number"
  Write-Host "for all three, so tell the team before setting live_model_version."
}
$n = $numbers[0]
Write-Host "Next:"
Write-Host "  1. The approver checks each version (read-only; prints the approve command with its evidence):"
foreach ($level in $served) { Write-Host "       python reliability/approve.py check --level $level --version $($versions[$level])" }
Write-Host "  2. After approval, in infra/terraform/environments/dev/terraform.tfvars:"
Write-Host "       live_model_version = $n"
Write-Host "       model_thresholds = {"
Write-Host ("         `"{0}`" = {{ row = {1}, col = {2}, bank = {3} }}" -f $n, $thresholds["row"], $thresholds["col"], $thresholds["bank"])
Write-Host "       }"
Write-Host "  3. Start PANIC:  powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1"
Write-Host "     For the demo app's POST /predict only: demo_endpoint = true, then tf.ps1 apply (stays paused)."
