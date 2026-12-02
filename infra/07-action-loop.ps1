<#
  PANIC step 07: the hourly score -> act loop.
  panic-score-hour (Lambda) -> panic-actions (Step Functions) -> panic-audit (DynamoDB), panic-alerts (SNS).
  Run Dec 1, 2026 (done): 6 loaded hours scored (18 level-hours), 6 alerts, 6 workflows SUCCEEDED,
  3 rows + 3 columns AUTO_ACTIONED. Scores matched the local test exactly.
  Run from the repo root. Replace the email address before running.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

# Audit table and alert topic
aws dynamodb create-table --cli-input-json file://infra/dynamodb/panic-audit.json --query TableDescription.TableStatus
aws dynamodb wait table-exists --table-name panic-audit
$Topic = aws sns create-topic --name panic-alerts --tags Key=project,Value=panic Key=course,Value=cs401r --query TopicArn --output text
aws sns subscribe --topic-arn $Topic --protocol email --notification-endpoint ON-CALL-EMAIL@example.com

# Roles: scoring Lambda, approval Lambdas, action workflow
$roles = @(@("panic-lambda-score","lambda-trust.json","lambda-score-policy.json"), @("panic-lambda-approval","lambda-trust.json","lambda-approval-policy.json"), @("panic-stepfunctions","states-trust.json","states-policy.json"))
foreach ($r in $roles) { aws iam create-role --role-name $r[0] --assume-role-policy-document "file://infra/iam/$($r[1])" --tags Key=project,Value=panic Key=course,Value=cs401r --query Role.Arn --output text; aws iam create-policy --policy-name $r[0] --policy-document "file://infra/iam/$($r[2])" --tags Key=project,Value=panic Key=course,Value=cs401r --query Policy.Arn --output text; aws iam attach-role-policy --role-name $r[0] --policy-arn "arn:aws:iam::278634873542:policy/$($r[0])" }
Start-Sleep 15

# Lambdas and the workflow
foreach ($f in "score_hour","request_approval","decide") { Compress-Archive -Path "lambdas\$f\app.py" -DestinationPath "build\$f.zip" -Force }
aws lambda create-function --function-name panic-request-approval --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-approval --zip-file fileb://build/request_approval.zip --timeout 30 --memory-size 128 --environment "Variables={TABLE=panic-audit,TOPIC_ARN=$Topic}" --tags project=panic,course=cs401r --query FunctionArn --output text
aws lambda create-function --function-name panic-decide --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-approval --zip-file fileb://build/decide.zip --timeout 30 --memory-size 128 --environment "Variables={TABLE=panic-audit}" --tags project=panic,course=cs401r --query FunctionArn --output text
aws stepfunctions create-state-machine --name panic-actions --type STANDARD --definition file://statemachine/panic-actions.asl.json --role-arn arn:aws:iam::278634873542:role/panic-stepfunctions --tags key=project,value=panic key=course,value=cs401r --query stateMachineArn --output text
aws lambda create-function --function-name panic-score-hour --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-score --zip-file fileb://build/score_hour.zip --timeout 300 --memory-size 512 --environment "Variables={BUCKET=panic-dev-data-278634873542,STATE_MACHINE_ARN=arn:aws:states:us-east-1:278634873542:stateMachine:panic-actions,MODEL_VERSION=3,ROW_THRESHOLD=0.95,COL_THRESHOLD=0.97,BANK_THRESHOLD=0.97}" --tags project=panic,course=cs401r --query FunctionArn --output text
# later code changes: aws lambda update-function-code --function-name <name> --zip-file fileb://build/<f>.zip

# Score every unscored hour and look at the result
aws lambda invoke --function-name panic-score-hour --cli-read-timeout 600 build\score-out.json | Out-Null; Get-Content build\score-out.json
aws stepfunctions list-executions --state-machine-arn arn:aws:states:us-east-1:278634873542:stateMachine:panic-actions --query "executions[].[name,status]" --output table
aws dynamodb scan --table-name panic-audit --query "Items[].[level.S,status.S,score.N,entity_id.S]" --output table
