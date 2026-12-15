"""PANIC deployment check: is what Terraform built really there, in the state we expect? Read-only.

The class's verify pattern (scripts/verify-lab2.sh, scripts/verify-lab6-teardown.py): one line per check,
PASS / WARN / FAIL with the value actually observed, saved as evidence next to the docs.

    python scripts/verify.py --expect running --out docs/evidence/final-verify-running.txt
    python scripts/verify.py --expect paused  --out docs/evidence/final-verify-paused.txt   # after infra\\teardown.ps1

--expect running   schedules on, alarms armed, a live endpoint per served level (WARN if none is deployed yet)
--expect paused    the teardown check: schedules off, alarms muted, no served endpoints, no jobs or builds running,
                   and everything that holds data still there (bucket, audit log, registry, Feature Store)
Exit code 1 if any check FAILs; WARN is reported but does not fail. Names come from the same files Terraform
reads (infra/monitoring/alarms, infra/featurestore, infra/glue), so the two cannot drift apart.
AWS profile: --profile, else $PANIC_AWS_PROFILE, else "panic" (as infra/terraform/tf.ps1).
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACCOUNT = "701145280839"
REGION = "us-east-1"
DATA_BUCKET = f"panic-dev-data-{ACCOUNT}"
STATE_BUCKET = f"panic-tfstate-{ACCOUNT}"
SERVED = ("row", "col", "bank")                       # local.levels in infra/terraform/environments/dev/main.tf
REGISTRY = ("row", "col", "bank", "server")
LAMBDAS = ("panic-sim-tick", "panic-score-hour", "panic-monitor", "panic-request-approval", "panic-decide",
           "panic-api", "panic-predict")
STATE_MACHINES = ("panic-hourly", "panic-actions")
SCHEDULES = ("panic-hourly", "panic-drift-report")


def names_in(folder, key):
    return sorted(json.loads(p.read_text(encoding="utf-8"))[key] for p in (ROOT / folder).glob("*.json"))


ALARMS = names_in("infra/monitoring/alarms", "AlarmName")
FEATURE_GROUPS = names_in("infra/featurestore", "FeatureGroupName")
GLUE_JOBS = names_in("infra/glue", "Name")


class Report:
    def __init__(self):
        self.lines, self.failed, self.warned = [], 0, 0

    def add(self, status, check, observed):
        self.lines.append(f"{status:<4}  {check}: {observed}")
        self.failed += status == "FAIL"
        self.warned += status == "WARN"

    def check(self, ok, check, observed, warn_only=False):
        self.add("PASS" if ok else ("WARN" if warn_only else "FAIL"), check, observed)

    def section(self, title):
        self.lines.append(f"\n== {title}")

    def guard(self, check, fn):
        """Run one check; an AWS error is a FAIL with the error, not a crash that hides the rest."""
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - every error becomes a visible FAIL line
            code = getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)
            self.add("FAIL", check, f"{code}: {str(e)[:160]}")


def not_found(e):
    code = getattr(e, "response", {}).get("Error", {}).get("Code", "")
    return code in ("ResourceNotFoundException", "ResourceNotFound", "ValidationException", "NoSuchEntity",
                    "404", "NoSuchBucket", "NotFoundException")


def run(clients, expect, report=None):
    """All checks. `clients(name)` returns a boto3 client. Returns the Report."""
    r = report or Report()
    running = expect == "running"
    sm, s3 = clients("sagemaker"), clients("s3")

    r.section("Account")

    def account():
        who = clients("sts").get_caller_identity()
        r.check(who["Account"] == ACCOUNT, "account", who["Account"])
        r.check(not who["Arn"].endswith(":root"), "signed in as an IAM user, not root", who["Arn"], warn_only=True)
    r.guard("account", account)

    r.section("Storage (Lab 2)")

    def data_bucket():
        s3.head_bucket(Bucket=DATA_BUCKET)
        versioning = s3.get_bucket_versioning(Bucket=DATA_BUCKET).get("Status", "Disabled")
        r.check(versioning == "Enabled", f"{DATA_BUCKET} versioning", versioning)
        block = s3.get_public_access_block(Bucket=DATA_BUCKET)["PublicAccessBlockConfiguration"]
        r.check(all(block.values()), f"{DATA_BUCKET} public access blocked", f"{sum(block.values())}/4 settings on")
        rule = s3.get_bucket_encryption(Bucket=DATA_BUCKET)["ServerSideEncryptionConfiguration"]["Rules"][0]
        r.check(True, f"{DATA_BUCKET} encryption", rule["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"])
    r.guard(DATA_BUCKET, data_bucket)
    r.guard(STATE_BUCKET, lambda: (s3.head_bucket(Bucket=STATE_BUCKET), r.check(True, "Terraform state bucket", STATE_BUCKET)))

    def audit():
        status = clients("dynamodb").describe_table(TableName="panic-audit")["Table"]["TableStatus"]
        r.check(status == "ACTIVE", "DynamoDB panic-audit", status)
    r.guard("DynamoDB panic-audit", audit)

    r.section("Data contract and Feature Store (Lab 2)")
    for job in GLUE_JOBS:
        r.guard(f"Glue job {job}", lambda job=job: (clients("glue").get_job(JobName=job),
                                                     r.check(True, f"Glue job {job}", "exists")))
    for group in FEATURE_GROUPS:
        def feature_group(group=group):
            status = sm.describe_feature_group(FeatureGroupName=group)["FeatureGroupStatus"]
            r.check(status == "Created", f"feature group {group}", status)
        r.guard(f"feature group {group}", feature_group)

    r.section("Training, tracking, registry (Labs 3, 4)")

    def mlflow():
        apps = [a for a in sm.list_mlflow_apps().get("Summaries", []) if a["Name"] == "panic-mlflow"]
        status = apps[0]["Status"] if apps else "missing"
        r.check(status == "Created", "MLflow App panic-mlflow", status)
    r.guard("MLflow App panic-mlflow", mlflow)

    def pipeline():
        p = sm.describe_pipeline(PipelineName="panic-training")
        r.check(p["PipelineStatus"] == "Active", "SageMaker pipeline panic-training", p["PipelineStatus"])
        runs = sm.list_pipeline_executions(PipelineName="panic-training", SortBy="CreationTime", SortOrder="Descending",
                                           MaxResults=1)["PipelineExecutionSummaries"]
        last = (f"{runs[0]['PipelineExecutionStatus']} {runs[0]['StartTime']:%Y-%m-%d %H:%M}Z" if runs else "never run")
        r.check(bool(runs) and runs[0]["PipelineExecutionStatus"] != "Failed", "last training run", last, warn_only=True)
    r.guard("SageMaker pipeline panic-training", pipeline)

    for level in REGISTRY:
        def group(level=level):
            counts = {}
            kw = {"ModelPackageGroupName": f"panic-{level}", "MaxResults": 100}
            while True:
                page = sm.list_model_packages(**kw)
                for p in page["ModelPackageSummaryList"]:
                    counts[p["ModelApprovalStatus"]] = counts.get(p["ModelApprovalStatus"], 0) + 1
                if not page.get("NextToken"):
                    break
                kw["NextToken"] = page["NextToken"]
            shown = ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "no versions yet"
            needs_approved = level in SERVED and running
            r.check(counts.get("Approved", 0) > 0 or not needs_approved, f"registry panic-{level}", shown, warn_only=True)
        r.guard(f"registry panic-{level}", group)

    r.section("Serving (Lab 5)")
    for level in SERVED:
        def endpoint(level=level):
            name = f"panic-{level}"
            try:
                status = sm.describe_endpoint(EndpointName=name)["EndpointStatus"]
            except Exception as e:  # noqa: BLE001
                if not not_found(e):
                    raise
                status = None
            if running:
                if status is None:
                    r.add("WARN", f"endpoint {name}", "none: no approved version deployed yet (live_model_version)")
                else:
                    r.check(status == "InService", f"endpoint {name}", status)
            else:
                r.check(status is None, f"endpoint {name} removed while paused", status or "gone")
        r.guard(f"endpoint panic-{level}", endpoint)

    r.section("Workflows and API")
    lam = clients("lambda")
    for fn in LAMBDAS:
        def function(fn=fn):
            state = lam.get_function_configuration(FunctionName=fn).get("State", "Active")
            r.check(state == "Active", f"Lambda {fn}", state)
        r.guard(f"Lambda {fn}", function)

    def machines():
        found = {m["name"] for m in clients("stepfunctions").list_state_machines()["stateMachines"]}
        for m in STATE_MACHINES:
            r.check(m in found, f"state machine {m}", "exists" if m in found else "missing")
    r.guard("state machines", machines)
    scheduler = clients("scheduler")
    for name in SCHEDULES:
        def schedule(name=name):
            state = scheduler.get_schedule(Name=name, GroupName="default")["State"]
            r.check(state == ("ENABLED" if running else "DISABLED"), f"schedule {name}", state)
        r.guard(f"schedule {name}", schedule)

    def api():
        apis = [a for a in clients("apigatewayv2").get_apis()["Items"] if a["Name"] == "panic-api"]
        r.check(bool(apis), "HTTP API panic-api", apis[0]["ApiEndpoint"] if apis else "missing")
    r.guard("HTTP API panic-api", api)

    r.section("Monitoring (Lab 6)")

    def topic():
        sns = clients("sns")
        alerts = next((t["TopicArn"] for t in sns.list_topics()["Topics"] if t["TopicArn"].endswith(":panic-alerts")), None)
        r.check(alerts is not None, "SNS panic-alerts", alerts or "missing")
        if alerts:
            subs = sns.list_subscriptions_by_topic(TopicArn=alerts)["Subscriptions"]
            confirmed = [s for s in subs if s["SubscriptionArn"].startswith("arn:")]
            r.check(bool(confirmed), "panic-alerts confirmed subscriptions",
                    f"{len(confirmed)} confirmed of {len(subs)}", warn_only=True)
    r.guard("SNS panic-alerts", topic)
    cw = clients("cloudwatch")

    def alarms():
        found = {a["AlarmName"]: a for a in cw.describe_alarms(AlarmNames=ALARMS)["MetricAlarms"]}
        r.check(set(found) == set(ALARMS), "alarms", f"{len(found)} of {len(ALARMS)} exist")
        armed = [n for n, a in found.items() if a["ActionsEnabled"]]
        r.check(len(armed) == (len(found) if running else 0), "alarm actions " + ("armed" if running else "muted"),
                f"{len(armed)} of {len(found)} armed")
        firing = sorted(n for n, a in found.items() if a["StateValue"] == "ALARM")
        if running:
            r.check(not firing, "alarms in ALARM", ", ".join(firing) or "none", warn_only=True)
    r.guard("alarms", alarms)
    r.guard("dashboard PANIC", lambda: (cw.get_dashboard(DashboardName="PANIC"),
                                        r.check(True, "dashboard PANIC", "exists")))

    r.section("CI/CD (Lab 4)")

    def cicd():
        stack = clients("cloudformation").describe_stacks(StackName="panic-cicd")["Stacks"][0]
        r.check(stack["StackStatus"].endswith("_COMPLETE") and "ROLLBACK" not in stack["StackStatus"],
                "CloudFormation panic-cicd", stack["StackStatus"])
        conns = [c for c in clients("codeconnections").list_connections()["Connections"]
                 if c["ConnectionName"] == "panic-github"]
        status = conns[0]["ConnectionStatus"] if conns else "missing"
        r.check(status == "AVAILABLE", "GitHub connection panic-github", status, warn_only=status == "PENDING")
        cb = clients("codebuild")
        ids = cb.list_builds_for_project(projectName="panic-ci", sortOrder="DESCENDING").get("ids", [])[:1]
        builds = cb.batch_get_builds(ids=ids)["builds"] if ids else []
        last = f"{builds[0]['buildStatus']} {builds[0]['startTime']:%Y-%m-%d %H:%M}Z" if builds else "no builds yet"
        if running:
            r.check(bool(builds) and builds[0]["buildStatus"] in ("SUCCEEDED", "IN_PROGRESS"), "last CodeBuild run",
                    last, warn_only=True)
        else:
            r.check(not builds or builds[0]["buildStatus"] != "IN_PROGRESS", "no CodeBuild run in progress", last)
    r.guard("CloudFormation panic-cicd", cicd)

    if not running:
        r.section("Nothing left running (teardown)")
        for kind, lister, key, field in (
                ("training jobs", sm.list_training_jobs, "TrainingJobSummaries", "TrainingJobName"),
                ("processing jobs", sm.list_processing_jobs, "ProcessingJobSummaries", "ProcessingJobName")):
            def jobs(kind=kind, lister=lister, key=key, field=field):
                live = [j[field] for j in lister(StatusEquals="InProgress", MaxResults=100)[key]
                        if j[field].startswith(("panic", "pipelines-"))]
                r.check(not live, f"no {kind} in progress", ", ".join(live) or "none")
            r.guard(f"no {kind} in progress", jobs)

    return r


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--expect", choices=["running", "paused"], required=True)
    p.add_argument("--profile", default=os.environ.get("PANIC_AWS_PROFILE", "panic"))
    p.add_argument("--out", help="also write the report here (evidence)")
    a = p.parse_args(argv)
    import boto3
    session = boto3.Session(profile_name=a.profile, region_name=REGION)
    report = run(lambda name: session.client(name), a.expect)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head = f"PANIC verify --expect {a.expect}, account {ACCOUNT}, {stamp}"
    tail = (f"\nResult: {'FAILED' if report.failed else 'PASSED'} "
            f"({report.failed} fail, {report.warned} warn, {len(report.lines)} lines)")
    text = "\n".join([head, *report.lines, tail]) + "\n"
    print(text)
    if a.out:
        out = pathlib.Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Saved {out}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
