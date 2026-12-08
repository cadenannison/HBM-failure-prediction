<#
  PANIC step 10: monitoring.
  panic-monitor (Lambda), the new last step of panic-hourly:
    drift         PSI of temp, peak_power, aver_power per level-hour vs the held-out test rows (10 quantile bins)
    live quality  scores joined with the hidden truth once it is knowable (hour H is graded at H+2): TP, FP, FN, TN
  Results: s3://panic-dev-data-278634873542/monitoring/ and CloudWatch namespace PANIC/Monitoring.
  Eight alarms email panic-alerts (P1 to P4, tier first in each description): alert storm (over 10% of parts alerting,
  the rollback trigger), hourly run failed, hourly run missed, hourly run slow (>15 min), action workflow failed, data quality (>5% rows
  quarantined), live recall (<0.5 over a day), drift (PSI >0.25 three hours running). Dashboard: CloudWatch > PANIC.
  Not yet run. Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

# Tick Lambda gets the drift-drill switch (TEMP_SHIFT)
Compress-Archive -Path "lambdas\sim_tick\app.py" -DestinationPath "build\sim_tick.zip" -Force
aws lambda update-function-code --function-name panic-sim-tick --zip-file fileb://build/sim_tick.zip --query LastModified --output text

# Monitor role and Lambda
aws iam create-role --role-name panic-lambda-monitor --assume-role-policy-document file://infra/iam/lambda-trust.json --tags Key=project,Value=panic Key=course,Value=cs401r --query Role.Arn --output text
aws iam create-policy --policy-name panic-lambda-monitor --policy-document file://infra/iam/lambda-monitor-policy.json --tags Key=project,Value=panic Key=course,Value=cs401r --query Policy.Arn --output text
aws iam attach-role-policy --role-name panic-lambda-monitor --policy-arn arn:aws:iam::278634873542:policy/panic-lambda-monitor
Start-Sleep 15
Compress-Archive -Path "lambdas\monitor\app.py" -DestinationPath "build\monitor.zip" -Force
aws lambda create-function --function-name panic-monitor --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-monitor --zip-file fileb://build/monitor.zip --timeout 300 --memory-size 512 --environment "Variables={BUCKET=panic-dev-data-278634873542}" --tags project=panic,course=cs401r --query FunctionArn --output text

# First run by hand: grades every hour scored so far
aws lambda invoke --function-name panic-monitor --cli-read-timeout 400 build\monitor-out.json | Out-Null; Get-Content build\monitor-out.json

# Add the Monitor step to the hourly workflow
aws iam create-policy-version --policy-arn arn:aws:iam::278634873542:policy/panic-hourly-states --policy-document file://infra/iam/hourly-states-policy.json --set-as-default --query PolicyVersion.VersionId --output text
aws stepfunctions validate-state-machine-definition --definition file://statemachine/panic-hourly.asl.json --type STANDARD --query result --output text
aws stepfunctions update-state-machine --state-machine-arn arn:aws:states:us-east-1:278634873542:stateMachine:panic-hourly --definition file://statemachine/panic-hourly.asl.json --query updateDate --output text

# Alarms and dashboard
Get-ChildItem infra\monitoring\alarms\*.json | ForEach-Object { aws cloudwatch put-metric-alarm --cli-input-json "file://infra/monitoring/alarms/$($_.Name)"; "$($_.BaseName) set" }
aws cloudwatch put-dashboard --dashboard-name PANIC --dashboard-body file://infra/monitoring/dashboard.json
aws cloudwatch describe-alarms --alarm-name-prefix panic- --query "MetricAlarms[].[AlarmName,StateValue]" --output table

# Drift drill (optional): a data hall runs 5% hotter. Expect panic-drift to fire after three drifted hours.
#   aws lambda update-function-configuration --function-name panic-sim-tick --environment "Variables={BUCKET=panic-dev-data-278634873542,TEMP_SHIFT=1.05}" --query LastUpdateStatus --output text
# End the drill:
#   aws lambda update-function-configuration --function-name panic-sim-tick --environment "Variables={BUCKET=panic-dev-data-278634873542}" --query LastUpdateStatus --output text
