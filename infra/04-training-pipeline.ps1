<#
  PANIC step 04: SageMaker Pipeline (train, evaluate, gate, register) for all 4 levels.
  Run Dec 1, 2026 (done): execution 1ik93wx452ra succeeded in about 9 minutes;
  row, col and bank registered (PendingManualApproval); server blocked by the F1 >= 0.40 gate.
  Quotas checked first: 10 spot ml.m5.large trainings, 10 ml.t3.medium processing jobs.
  Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

# One-time: registry groups
foreach ($l in "row","col","bank","server") { aws sagemaker create-model-package-group --model-package-group-name "panic-$l" --model-package-group-description "PANIC $l-level HBM failure predictor" --tags Key=project,Value=panic Key=course,Value=cs401r }

# Code the pipeline steps run
New-Item -ItemType Directory -Force build | Out-Null
tar -czf build\sourcedir.tar.gz -C ml train.py
aws s3 cp build\sourcedir.tar.gz s3://panic-dev-data-278634873542/artifacts/code/sourcedir.tar.gz
aws s3 cp ml\evaluate.py s3://panic-dev-data-278634873542/artifacts/code/evaluate.py

# Build, create (or update) and run the pipeline
python ml\make_pipeline.py --processing-instance ml.t3.medium
aws sagemaker create-pipeline --pipeline-name panic-training --pipeline-definition file://build/pipeline.json --role-arn arn:aws:iam::278634873542:role/panic-sagemaker-execution --pipeline-description "PANIC: train, evaluate, gate and register the 4 HBM failure predictors" --tags Key=project,Value=panic Key=course,Value=cs401r
# later changes: aws sagemaker update-pipeline --pipeline-name panic-training --pipeline-definition file://build/pipeline.json --role-arn arn:aws:iam::278634873542:role/panic-sagemaker-execution
$Run = aws sagemaker start-pipeline-execution --pipeline-name panic-training --query PipelineExecutionArn --output text; $Run
do { Start-Sleep 30; $s = aws sagemaker describe-pipeline-execution --pipeline-execution-arn $Run --query PipelineExecutionStatus --output text; "$(Get-Date -Format T)  $s" } while ($s -eq "Executing")
aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn $Run --query "PipelineExecutionSteps[].[StepName,StepStatus,FailureReason]" --output table
foreach ($l in "row","col","bank","server") { aws sagemaker list-model-packages --model-package-group-name "panic-$l" --query "ModelPackageSummaryList[].[ModelPackageGroupName,ModelPackageVersion,ModelApprovalStatus]" --output text }
