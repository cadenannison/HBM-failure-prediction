<#
  PANIC step 06: data pipeline. Fleet simulator -> landing/ -> Glue data contract -> Feature Store.
  Run Dec 1, 2026 (done): 6 simulated hours, 2,250 snapshots; Glue run jr_7577fe12... took ~30 s,
  loaded 2,230 records, quarantined 20 (missing entity_id, bad event_time, non-finite temp, negative counts).
  The simulator is seeded: the same command gives the same fleet on any machine.
  Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }
$B = "panic-dev-data-278634873542"

# Permissions (one time): SageMaker role v2 adds the Feature Store offline store; new Glue role
aws iam create-policy-version --policy-arn arn:aws:iam::278634873542:policy/panic-sagemaker-execution --policy-document file://infra/iam/sagemaker-execution-policy.json --set-as-default
aws iam create-role --role-name panic-glue-etl --assume-role-policy-document file://infra/iam/glue-trust.json --description "PANIC Glue job: check incoming telemetry, load Feature Store" --tags Key=project,Value=panic Key=course,Value=cs401r
aws iam create-policy --policy-name panic-glue-etl --policy-document file://infra/iam/glue-etl-policy.json --description "Least-privilege access for the PANIC Glue job" --tags Key=project,Value=panic Key=course,Value=cs401r
aws iam attach-role-policy --role-name panic-glue-etl --policy-arn arn:aws:iam::278634873542:policy/panic-glue-etl

# Feature Store (one time)
foreach ($l in "row","col","bank") { aws sagemaker create-feature-group --cli-input-json "file://infra/featurestore/panic-$l-features.json" }
foreach ($l in "row","col","bank") { do { Start-Sleep 10; $s = aws sagemaker describe-feature-group --feature-group-name "panic-$l-features" --query FeatureGroupStatus --output text; "panic-$l-features  $s" } while ($s -eq "Creating") }

# Simulate, upload, check and load
python sim\fleet_simulator.py --start 2026-12-01T00:00:00Z --hours 6 --out build\sim
aws s3 sync build\sim\landing "s3://$B/landing"
aws s3 sync build\sim\simulation "s3://$B/simulation"
aws s3 cp glue\validate_and_ingest.py "s3://$B/artifacts/code/glue/validate_and_ingest.py"
aws glue create-job --cli-input-json file://infra/glue/panic-validate-ingest.json
$JobRun = aws glue start-job-run --job-name panic-validate-ingest --query JobRunId --output text; $JobRun
do { Start-Sleep 20; $s = aws glue get-job-run --job-name panic-validate-ingest --run-id $JobRun --query JobRun.JobRunState --output text; "$(Get-Date -Format T)  $s" } while ($s -in "STARTING","RUNNING","WAITING","STOPPING")
aws logs tail /aws-glue/python-jobs/output --log-stream-name-prefix $JobRun --since 1h
