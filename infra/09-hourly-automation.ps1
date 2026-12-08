<#
  PANIC step 09: the fleet runs by itself, every hour.
  EventBridge Scheduler (minute 5, UTC) -> panic-hourly (Step Functions):
    SimulateFleet  panic-sim-tick Lambda writes telemetry + hidden truth for every ended hour not yet landed (max 6)
    CheckAndLoad   panic-validate-ingest Glue job (data contract, quarantine, Feature Store); the workflow waits for it
    Score          panic-score-hour Lambda scores new hours; alerts start panic-actions (step 07)
  Run Dec 1, 2026 (done): first manual execution SUCCEEDED in about 2 minutes. Simulated Dec 2 hours 00-04
  (1,875 snapshots, 19 corrupted on purpose), Glue loaded them, 15 level-hours scored, 8 alerts.
  Schedule panic-hourly turned on right after. Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

# Replay pool for the cloud tick: real addresses + held-out feature rows (about 3.5 MB)
python sim\fleet_simulator.py --export-pool build\pool
aws s3 sync build\pool s3://panic-dev-data-278634873542/simulation/pool

# Roles: tick Lambda, hourly workflow, scheduler
$roles = @(@("panic-lambda-sim","lambda-trust.json","lambda-sim-policy.json"), @("panic-hourly-states","states-trust.json","hourly-states-policy.json"), @("panic-scheduler","scheduler-trust.json","scheduler-policy.json"))
foreach ($r in $roles) { aws iam create-role --role-name $r[0] --assume-role-policy-document "file://infra/iam/$($r[1])" --tags Key=project,Value=panic Key=course,Value=cs401r --query Role.Arn --output text; aws iam create-policy --policy-name $r[0] --policy-document "file://infra/iam/$($r[2])" --tags Key=project,Value=panic Key=course,Value=cs401r --query Policy.Arn --output text; aws iam attach-role-policy --role-name $r[0] --policy-arn "arn:aws:iam::278634873542:policy/$($r[0])" }
Start-Sleep 15

# Tick Lambda
Compress-Archive -Path "lambdas\sim_tick\app.py" -DestinationPath "build\sim_tick.zip" -Force
aws lambda create-function --function-name panic-sim-tick --runtime python3.12 --handler app.handler --role arn:aws:iam::278634873542:role/panic-lambda-sim --zip-file fileb://build/sim_tick.zip --timeout 120 --memory-size 256 --environment "Variables={BUCKET=panic-dev-data-278634873542}" --tags project=panic,course=cs401r --query FunctionArn --output text

# Hourly workflow: check the definition, create it, run it once by hand
aws stepfunctions validate-state-machine-definition --definition file://statemachine/panic-hourly.asl.json --type STANDARD
aws stepfunctions create-state-machine --name panic-hourly --type STANDARD --definition file://statemachine/panic-hourly.asl.json --role-arn arn:aws:iam::278634873542:role/panic-hourly-states --tags key=project,value=panic key=course,value=cs401r --query stateMachineArn --output text
$Exec = aws stepfunctions start-execution --state-machine-arn arn:aws:states:us-east-1:278634873542:stateMachine:panic-hourly --query executionArn --output text
do { Start-Sleep 20; $s = aws stepfunctions describe-execution --execution-arn $Exec --query status --output text; "$(Get-Date -Format T)  $s" } while ($s -eq "RUNNING")
aws stepfunctions describe-execution --execution-arn $Exec --query output --output text

# Every hour at minute 5 (UTC)
aws scheduler create-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --description "PANIC hourly tick: simulate, check and load, score" --query ScheduleArn --output text
# pause: aws scheduler update-schedule --name panic-hourly --schedule-expression "cron(5 * * * ? *)" --flexible-time-window Mode=OFF --target file://infra/scheduler/panic-hourly-target.json --state DISABLED
# resume: the same command with --state ENABLED
