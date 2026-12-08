<#
  PANIC step 02: SageMaker execution role. Run Dec 1, 2026 (done).
  Least-privilege, following the Lab 1 IAM module. Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

aws iam create-role --role-name panic-sagemaker-execution --assume-role-policy-document file://infra/iam/sagemaker-trust.json --description "PANIC SageMaker jobs: read the PANIC bucket, write outputs" --tags Key=project,Value=panic Key=course,Value=cs401r
aws iam create-policy --policy-name panic-sagemaker-execution --policy-document file://infra/iam/sagemaker-execution-policy.json --description "Least-privilege access for PANIC SageMaker jobs" --tags Key=project,Value=panic Key=course,Value=cs401r
aws iam attach-role-policy --role-name panic-sagemaker-execution --policy-arn arn:aws:iam::278634873542:policy/panic-sagemaker-execution
aws iam list-attached-role-policies --role-name panic-sagemaker-execution
