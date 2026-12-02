<#
  PANIC step 05: approve and deploy the registered models as serverless endpoints.
  Run Dec 1, 2026 (done). History, kept for the governance section:
    v1: approved, endpoints failed (metadata.json in the model bundle root; the XGBoost
        container loads every top-level file as a model). Rejected.
    v2: built from the old train.py by mistake, same failure. Rejected.
    v3: bundle checked before deploy, approved, panic-row / panic-col / panic-bank InService.
  Serverless cold start: the first call after idle can time out; the scoring Lambda retries.
  Run from the repo root. Set $V to the approved registry version.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }
$V = 3
$Role = "arn:aws:iam::278634873542:role/panic-sagemaker-execution"
$Pkg = "arn:aws:sagemaker:us-east-1:278634873542:model-package"

# Check the bundle: xgboost-model at the top, metadata only under panic/
$m = aws sagemaker describe-model-package --model-package-name "$Pkg/panic-row/$V" --query "InferenceSpecification.Containers[0].ModelDataUrl" --output text
aws s3 cp $m build\model-row-v$V.tar.gz; tar -tzf build\model-row-v$V.tar.gz

# Review, then approve
foreach ($l in "row","col","bank") { $u = aws sagemaker describe-model-package --model-package-name "$Pkg/panic-$l/$V" --query ModelMetrics.ModelQuality.Statistics.S3Uri --output text; (aws s3 cp $u - | Out-String) | ConvertFrom-Json | Select-Object level,f1,precision,recall }
foreach ($l in "row","col","bank") { aws sagemaker update-model-package --model-package-arn "$Pkg/panic-$l/$V" --model-approval-status Approved --approval-description "Approved: test F1 above the 0.40 gate; bundle checked before deploy" }

# Deploy (first time: create-endpoint; later versions: update-endpoint switches with no downtime)
foreach ($l in "row","col","bank") { aws sagemaker create-model --model-name "panic-$l-v$V" --execution-role-arn $Role --primary-container "ModelPackageName=$Pkg/panic-$l/$V" --tags Key=project,Value=panic Key=course,Value=cs401r }
foreach ($l in "row","col","bank") { aws sagemaker create-endpoint-config --endpoint-config-name "panic-$l-v$V" --production-variants "VariantName=AllTraffic,ModelName=panic-$l-v$V,ServerlessConfig={MemorySizeInMB=2048,MaxConcurrency=5}" --tags Key=project,Value=panic Key=course,Value=cs401r }
foreach ($l in "row","col","bank") { aws sagemaker create-endpoint --endpoint-name "panic-$l" --endpoint-config-name "panic-$l-v$V" --tags Key=project,Value=panic Key=course,Value=cs401r }
# later: aws sagemaker update-endpoint --endpoint-name "panic-$l" --endpoint-config-name "panic-$l-v$V"
foreach ($l in "row","col","bank") { aws sagemaker wait endpoint-in-service --endpoint-name "panic-$l"; if ($LASTEXITCODE -eq 0) { "panic-$l is InService" } else { "panic-$l FAILED" } }

# Smoke test: a row that failed (expect ~1.0) and a healthy row (expect ~0)
aws sagemaker-runtime invoke-endpoint --endpoint-name panic-row --content-type text/csv --cli-binary-format raw-in-base64-out --body "1,1,1,2,5,77,1,1,2,0,0,0,2,5,79,0,1,2,3,1,0,3" build\failing.txt; Get-Content build\failing.txt
aws sagemaker-runtime invoke-endpoint --endpoint-name panic-row --content-type text/csv --cli-binary-format raw-in-base64-out --body "1.036084317,1.035273663,0.992717644,1,1,3,0,0,0,0,0,0,1,1,3,1,0,1,1,0,0,1" build\healthy.txt; Get-Content build\healthy.txt
