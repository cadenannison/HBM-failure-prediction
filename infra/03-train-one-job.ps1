<#
  PANIC step 03: one SageMaker training job (row level). Run Dec 1, 2026 (done):
  panic-train-row-20261201-205332, F1 0.83, 52 billed seconds.
  Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

New-Item -ItemType Directory -Force build | Out-Null
tar -czf build\sourcedir.tar.gz -C ml train.py
aws s3 cp build\sourcedir.tar.gz s3://panic-dev-data-278634873542/artifacts/code/sourcedir.tar.gz

$Job = "panic-train-row-" + (Get-Date -Format "yyyyMMdd-HHmmss"); $Job
aws sagemaker create-training-job --cli-input-json file://infra/sagemaker/training-job.json --training-job-name $Job
aws sagemaker wait training-job-completed-or-stopped --training-job-name $Job
aws sagemaker describe-training-job --training-job-name $Job --query "{Status:TrainingJobStatus,Why:FailureReason,Model:ModelArtifacts.S3ModelArtifacts,BilledSeconds:BillableTimeInSeconds}"
aws logs tail /aws/sagemaker/TrainingJobs --log-stream-name-prefix $Job --since 1h | Select-String "test_|threshold="
