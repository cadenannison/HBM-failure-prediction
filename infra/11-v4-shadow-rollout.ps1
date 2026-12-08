<#
  PANIC step 11: model v4, realistic replay, dedup, and a shadow rollout.
  Why: ml/evaluation_study.py showed v3's random split leaked failure episodes (other hours of 55-84% of test
  failures were in training) and the paper's scores need a thinned test set. v4 trains on an episode-safe split with
  monotone, regularized trees and precision-floor thresholds; the registry gate is now lift >= 10.
  Order keeps the live system safe: v4 is trained and served in shadow (scored, graded, never acted on) before it
  is promoted. Run from the repo root.
  Run Dec 2, 2026 (done through step 4):
    1. Pipeline execution aqesvw1ywugx, 9 minutes. Row, col and bank registered as version 4 with lift 167 / 126 / 78
       (gate: 10), test precision 0.26 / 0.14 / 0.33, recall 0.64 / 0.70 / 0.39, thresholds 0.96 / 0.95 / 0.98.
       Server blocked by the gate. Reviewed, then approved for shadow.
    2. panic-row-shadow, panic-col-shadow, panic-bank-shadow InService.
    3. Replay pool v2 (held-out stretches as component histories) uploaded; score and monitor policies at v2; tick,
       scorer and monitor code swapped at 20:13 UTC; scorer keeps v3 live with dedup on and v4 in shadow.
    4. Hourly workflow output now carries suppressed repeats, early warning and the shadow block; dashboard updated.
       First hourly run on the new code: 21:05 UTC.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }
$B = "panic-dev-data-278634873542"
$Pkg = "arn:aws:sagemaker:us-east-1:278634873542:model-package"
$Role = "arn:aws:iam::278634873542:role/panic-sagemaker-execution"

# ---- 1. Train, gate and register v4 (no effect on the live system) ----
tar -czf build\sourcedir.tar.gz -C ml train.py
aws s3 cp build\sourcedir.tar.gz "s3://$B/artifacts/code/sourcedir.tar.gz"
aws s3 cp ml\evaluate.py "s3://$B/artifacts/code/evaluate.py"
python ml\make_pipeline.py --processing-instance ml.t3.medium
aws sagemaker update-pipeline --pipeline-name panic-training --pipeline-definition file://build/pipeline.json --role-arn $Role --pipeline-description "PANIC: train (recipe v4), evaluate, gate on lift >= 10 and register the HBM failure predictors"
$Run = aws sagemaker start-pipeline-execution --pipeline-name panic-training --query PipelineExecutionArn --output text; $Run
do { Start-Sleep 30; $s = aws sagemaker describe-pipeline-execution --pipeline-execution-arn $Run --query PipelineExecutionStatus --output text; "$(Get-Date -Format T)  $s" } while ($s -eq "Executing")
aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn $Run --query "PipelineExecutionSteps[].[StepName,StepStatus]" --output table
$V = 4   # the new registry version: check the list below
foreach ($l in "row","col","bank") { $u = aws sagemaker describe-model-package --model-package-name "$Pkg/panic-$l/$V" --query ModelMetrics.ModelQuality.Statistics.S3Uri --output text; (aws s3 cp $u - | Out-String) | ConvertFrom-Json | Select-Object level,recipe,lift,precision,recall,alert_threshold }
foreach ($l in "row","col","bank") { aws sagemaker update-model-package --model-package-arn "$Pkg/panic-$l/$V" --model-approval-status Approved --approval-description "Approved for shadow: recipe v4, episode-safe split, lift above 10, precision floor met on held-out episodes" }

# ---- 2. Shadow endpoints with v4 (scored beside v3, never acted on) ----
foreach ($l in "row","col","bank") { aws sagemaker create-model --model-name "panic-$l-v$V" --execution-role-arn $Role --primary-container "ModelPackageName=$Pkg/panic-$l/$V" --tags Key=project,Value=panic Key=course,Value=cs401r --query ModelArn --output text }
foreach ($l in "row","col","bank") { aws sagemaker create-endpoint-config --endpoint-config-name "panic-$l-v$V" --production-variants "VariantName=AllTraffic,ModelName=panic-$l-v$V,ServerlessConfig={MemorySizeInMB=2048,MaxConcurrency=5}" --tags Key=project,Value=panic Key=course,Value=cs401r --query EndpointConfigArn --output text }
foreach ($l in "row","col","bank") { aws sagemaker create-endpoint --endpoint-name "panic-$l-shadow" --endpoint-config-name "panic-$l-v$V" --tags Key=project,Value=panic Key=course,Value=cs401r --query EndpointArn --output text }
foreach ($l in "row","col","bank") { aws sagemaker wait endpoint-in-service --endpoint-name "panic-$l-shadow"; if ($LASTEXITCODE -eq 0) { "panic-$l-shadow is InService" } else { "panic-$l-shadow FAILED" } }
$T = @{}; foreach ($l in "row","col","bank") { $u = aws sagemaker describe-model-package --model-package-name "$Pkg/panic-$l/$V" --query ModelMetrics.ModelQuality.Statistics.S3Uri --output text; $T[$l] = ((aws s3 cp $u - | Out-String) | ConvertFrom-Json).alert_threshold }; $T

# ---- 3. Replay pool, permissions, and the new Lambda code ----
if (Test-Path build\pool) { Remove-Item -Recurse -Force build\pool }
python sim\fleet_simulator.py --export-pool build\pool
aws s3 sync build\pool "s3://$B/simulation/pool"
aws iam create-policy-version --policy-arn arn:aws:iam::278634873542:policy/panic-lambda-score --policy-document file://infra/iam/lambda-score-policy.json --set-as-default --query PolicyVersion.VersionId --output text
aws iam create-policy-version --policy-arn arn:aws:iam::278634873542:policy/panic-lambda-monitor --policy-document file://infra/iam/lambda-monitor-policy.json --set-as-default --query PolicyVersion.VersionId --output text
foreach ($f in "sim_tick","score_hour","monitor") { Compress-Archive -Path "lambdas\$f\app.py" -DestinationPath "build\$f.zip" -Force }
aws lambda update-function-code --function-name panic-sim-tick --zip-file fileb://build/sim_tick.zip --query LastModified --output text
aws lambda update-function-code --function-name panic-monitor --zip-file fileb://build/monitor.zip --query LastModified --output text
aws lambda update-function-code --function-name panic-score-hour --zip-file fileb://build/score_hour.zip --query LastModified --output text
aws lambda wait function-updated --function-name panic-score-hour
aws lambda update-function-configuration --function-name panic-score-hour --environment "Variables={BUCKET=$B,STATE_MACHINE_ARN=arn:aws:states:us-east-1:278634873542:stateMachine:panic-actions,TABLE=panic-audit,MODEL_VERSION=3,ROW_THRESHOLD=0.95,COL_THRESHOLD=0.97,BANK_THRESHOLD=0.97,DEDUP_HOURS=24,SHADOW_VERSION=$V,SHADOW_ROW_THRESHOLD=$($T.row),SHADOW_COL_THRESHOLD=$($T.col),SHADOW_BANK_THRESHOLD=$($T.bank)}" --query LastUpdateStatus --output text
aws stepfunctions validate-state-machine-definition --definition file://statemachine/panic-hourly.asl.json --type STANDARD --query result --output text
aws stepfunctions update-state-machine --state-machine-arn arn:aws:states:us-east-1:278634873542:stateMachine:panic-hourly --definition file://statemachine/panic-hourly.asl.json --query updateDate --output text
aws cloudwatch put-dashboard --dashboard-name PANIC --dashboard-body file://infra/monitoring/dashboard.json

# ---- 4. Check the next hourly run (one started by hand finds nothing new if every ended hour is already there) ----
$Last = aws stepfunctions list-executions --state-machine-arn arn:aws:states:us-east-1:278634873542:stateMachine:panic-hourly --max-results 1 --no-paginate --query "executions[0].executionArn" --output text
aws stepfunctions describe-execution --execution-arn $Last --query "[status,output]" --output text

# ---- 5. Later (after the shadow has run a while): promote v4 ----
# Compare: CloudWatch > Dashboards > PANIC ("Live vs shadow model"), or the monitor output's "shadow" block.
# foreach ($l in "row","col","bank") { aws sagemaker update-endpoint --endpoint-name "panic-$l" --endpoint-config-name "panic-$l-v$V" }
# foreach ($l in "row","col","bank") { aws sagemaker wait endpoint-in-service --endpoint-name "panic-$l" }
# aws lambda update-function-configuration --function-name panic-score-hour --environment "Variables={BUCKET=$B,STATE_MACHINE_ARN=arn:aws:states:us-east-1:278634873542:stateMachine:panic-actions,TABLE=panic-audit,MODEL_VERSION=$V,ROW_THRESHOLD=$($T.row),COL_THRESHOLD=$($T.col),BANK_THRESHOLD=$($T.bank),DEDUP_HOURS=24}"
# Rollback is the same update-endpoint with the previous config (panic-<level>-v3) and the old thresholds.
