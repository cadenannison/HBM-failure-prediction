"""PANIC promotion gate and rollback plan: is the shadow model ready to go live, and how do we undo it if not?

Read-only. It never changes AWS. It checks the gate, then writes a rollout record (what is live now, what would be
live after, the change for both directions) and prints the terraform.tfvars change for a person to apply.
Since Dec 9 Terraform owns the endpoints and the scorer settings (infra/terraform): promotion and rollback are edits
to infra/terraform/environments/dev/terraform.tfvars, then `tf.ps1 plan` and `tf.ps1 apply`. The record still lists
the equivalent AWS CLI changes as evidence of what the apply changes; running them by hand would be undone by the
next apply.

    python reliability/promote.py check --days 3
        Gate verdict per level from the monitor's live-quality files (shadow columns).
    python reliability/promote.py plan --version 4 --out build/rollout-v4.json
        Reads the live scorer settings, the endpoint configs and the new version's thresholds from the Model
        Registry, checks the gate, and prints the terraform.tfvars change to promote and to roll back. Exit 1 if the
        gate fails (add --force-plan to print the change anyway, e.g. for a rehearsal).

Gate (docs/slo.md, "Promotion gate"), per level, over the window, shadow model only:
  - at least MIN_HOURS graded hours with shadow scores
  - at least MIN_FAILURES real failures seen (tp + fn), so precision and recall mean something
  - shadow precision at or above the level's precision floor (the action-cost promise in ml/train.py)
  - shadow recall at or above MIN_RECALL
  - zero ShadowErrors on the scorer over the window (when CloudWatch is read)
It does not require the shadow to beat the live model: live v3 trained on most of the replayed stretches, so its
live numbers are inflated (docs/evaluation.md, section 5). Offline evaluation decides quality; the gate checks the
challenger behaves in operation.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ACCOUNT = "701145280839"
REGION = "us-east-1"
BUCKET = f"panic-dev-data-{ACCOUNT}"
SCORER = "panic-score-hour"
LEVELS = ("row", "col", "bank")
PRECISION_FLOOR = {"row": 0.10, "col": 0.10, "bank": 0.20}  # must match ml/train.py (a test checks)
MIN_HOURS = 24
MIN_FAILURES = 5
MIN_RECALL = 0.30
QUALITY_PATH = re.compile(r"monitoring/live_quality/level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/quality\.csv$")
SHADOW_KEYS = ("SHADOW_VERSION", "SHADOW_ROW_THRESHOLD", "SHADOW_COL_THRESHOLD", "SHADOW_BANK_THRESHOLD")


def gate(rows, shadow_errors=0, min_hours=MIN_HOURS, min_failures=MIN_FAILURES, min_recall=MIN_RECALL):
    """rows: live-quality rows. Returns {level: verdict} and an overall pass flag."""
    out = {}
    for level in LEVELS:
        mine = [r for r in rows if r["level"] == level and r.get("shadow_tp", "") != ""]
        tp = sum(int(r["shadow_tp"]) for r in mine)
        fp = sum(int(r["shadow_fp"]) for r in mine)
        fn = sum(int(r["shadow_fn"]) for r in mine)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        reasons = []
        if len(mine) < min_hours:
            reasons.append(f"only {len(mine)} graded shadow hours (need {min_hours})")
        if tp + fn < min_failures:
            reasons.append(f"only {tp + fn} real failures seen (need {min_failures})")
        if precision < PRECISION_FLOOR[level]:
            reasons.append(f"precision {precision:.2f} under the {PRECISION_FLOOR[level]:.2f} floor")
        if recall < min_recall:
            reasons.append(f"recall {recall:.2f} under {min_recall:.2f}")
        versions = sorted({r.get("shadow_version", "") for r in mine} - {""})
        out[level] = {"hours": len(mine), "tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 3),
                      "recall": round(recall, 3), "shadow_versions": versions, "pass": not reasons, "reasons": reasons}
    if shadow_errors:
        for v in out.values():
            v["pass"] = False
            v["reasons"].append(f"{shadow_errors} shadow scoring errors in the window")
    return out, all(v["pass"] for v in out.values())


def promoted_environment(current, version, thresholds):
    """The scorer's environment after promotion: new live version and thresholds, shadow switched off.

    Lambda replaces the environment as a whole, so every other variable (BUCKET, TABLE, DEDUP_HOURS...) is kept.
    """
    env = {k: v for k, v in current.items() if k not in SHADOW_KEYS}
    env["MODEL_VERSION"] = str(version)
    for level in LEVELS:
        env[f"{level.upper()}_THRESHOLD"] = f"{float(thresholds[level]):.4g}"
    return env


def env_document(env):
    """The --environment value for the AWS CLI. Passed as file:// so it works the same in PowerShell, bash and zsh."""
    return {"Variables": dict(sorted(env.items()))}


def commands(endpoint_configs, env_file):
    """AWS CLI lines that put endpoint_configs live and set the scorer environment from env_file, in a safe order:
    endpoints first (the scorer keeps scoring through an update-endpoint), thresholds second."""
    lines = [f"aws sagemaker update-endpoint --endpoint-name panic-{lv} --endpoint-config-name {endpoint_configs[lv]}"
             for lv in LEVELS]
    lines += [f"aws sagemaker wait endpoint-in-service --endpoint-name panic-{lv}" for lv in LEVELS]
    lines.append(f"aws lambda update-function-configuration --function-name {SCORER} --environment file://{env_file}")
    lines.append(f"aws lambda wait function-updated --function-name {SCORER}")
    return lines


def terraform_change(live_version, version, thresholds):
    """terraform.tfvars lines that promote version, keeping live_version deployable for an instant rollback, and the
    lines that roll back. Thresholds go into model_thresholds next to the existing entries."""
    t = {lv: f"{float(thresholds[lv]):.4g}" for lv in LEVELS}
    promote = [f"live_model_version      = {version}",
               "shadow_model_version    = null",
               f"retained_model_versions = [{live_version}]",
               f'model_thresholds: add  "{version}" = {{ row = {t["row"]}, col = {t["col"]}, bank = {t["bank"]} }}']
    rollback = [f"live_model_version      = {live_version}",
                "shadow_model_version    = null",
                f"retained_model_versions = [{version}]"]
    return {"promote": promote, "rollback": rollback}


def plan_record(current_env, current_configs, version, thresholds, verdicts, passed, out_dir="build", now=None):
    """Everything a promotion needs, and its undo. The two env files are written next to the record."""
    new_configs = {lv: f"panic-{lv}-v{version}" for lv in LEVELS}
    after = promoted_environment(current_env, version, thresholds)
    promote_env = f"{out_dir}/rollout-v{version}-promote-env.json"
    rollback_env = f"{out_dir}/rollout-v{version}-rollback-env.json"
    return {
        "created": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "promote_version": str(version),
        "gate_passed": passed,
        "gate": verdicts,
        "before": {"endpoint_configs": current_configs, "scorer_environment": current_env},
        "after": {"endpoint_configs": new_configs, "scorer_environment": after},
        "env_files": {promote_env: env_document(after), rollback_env: env_document(current_env)},
        "terraform": terraform_change(current_env.get("MODEL_VERSION", "?"), version, thresholds),
        # The same change as AWS CLI lines, for the record. Don't run them: Terraform owns these resources.
        "promote_commands": commands(new_configs, promote_env),
        "rollback_commands": commands(current_configs, rollback_env),
    }


# ---------------- reading AWS (read-only calls only) ----------------

def live_quality_rows(s3, start, end, bucket=BUCKET):
    rows = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="monitoring/live_quality/"):
        for obj in page.get("Contents", []):
            m = QUALITY_PATH.search(obj["Key"])
            if not m:
                continue
            hour = datetime.strptime(f"{m.group(2)}T{m.group(3)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
            if start <= hour < end:
                text = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read().decode("utf-8")
                rows += list(csv.DictReader(io.StringIO(text)))
    return rows


def shadow_error_count(cloudwatch, start, end):
    queries = [{"Id": f"e{lv}", "ReturnData": True, "MetricStat": {"Period": 86400, "Stat": "Sum", "Metric": {
        "Namespace": "PANIC/Scoring", "MetricName": "ShadowErrors", "Dimensions": [{"Name": "Level", "Value": lv}]}}}
        for lv in LEVELS]
    resp = cloudwatch.get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end)
    return int(sum(sum(r["Values"]) for r in resp["MetricDataResults"]))


def registry_thresholds(sagemaker, s3, version):
    """alert_threshold from each level's evaluation.json, the file the pipeline attached to the model package."""
    out = {}
    for lv in LEVELS:
        pkg = sagemaker.describe_model_package(
            ModelPackageName=f"arn:aws:sagemaker:{REGION}:{ACCOUNT}:model-package/panic-{lv}/{version}")
        if pkg["ModelApprovalStatus"] != "Approved":
            raise SystemExit(f"panic-{lv} version {version} is {pkg['ModelApprovalStatus']}, not Approved")
        uri = pkg["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]
        bucket, key = uri[len("s3://"):].split("/", 1)
        out[lv] = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())["alert_threshold"]
    return out


def live_state(sagemaker, lam):
    configs = {lv: sagemaker.describe_endpoint(EndpointName=f"panic-{lv}")["EndpointConfigName"] for lv in LEVELS}
    env = lam.get_function_configuration(FunctionName=SCORER)["Environment"]["Variables"]
    return configs, env


def render_gate(verdicts):
    lines = []
    for lv, v in verdicts.items():
        head = "PASS" if v["pass"] else "FAIL"
        lines.append(f"{head} {lv:<5} {v['hours']} h, tp {v['tp']} fp {v['fp']} fn {v['fn']}, "
                     f"precision {v['precision']:.2f}, recall {v['recall']:.2f}")
        lines += [f"     - {r}" for r in v["reasons"]]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["check", "plan"])
    p.add_argument("--days", type=float, default=3)
    p.add_argument("--version", help="registry version to promote (plan)")
    p.add_argument("--out", default=None, help="rollout record path (plan); default build/rollout-v<version>.json")
    p.add_argument("--profile", default="panic")
    p.add_argument("--min-hours", type=int, default=MIN_HOURS)
    p.add_argument("--min-failures", type=int, default=MIN_FAILURES)
    p.add_argument("--min-recall", type=float, default=MIN_RECALL)
    p.add_argument("--force-plan", action="store_true", help="print the commands even if the gate fails")
    a = p.parse_args(argv)
    if a.command == "plan" and not a.version:
        p.error("plan needs --version")

    import boto3
    session = boto3.Session(profile_name=a.profile, region_name=REGION)
    s3, cw = session.client("s3"), session.client("cloudwatch")
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=a.days)
    verdicts, passed = gate(live_quality_rows(s3, start, end), shadow_error_count(cw, start, end),
                            a.min_hours, a.min_failures, a.min_recall)
    print(render_gate(verdicts))
    print("Gate:", "PASSED" if passed else "FAILED")
    if a.command == "check":
        return 0 if passed else 1
    if not passed and not a.force_plan:
        print("Not writing a promotion plan. Fix the reasons above, or add --force-plan for a rehearsal.")
        return 1
    sm = session.client("sagemaker")
    configs, env = live_state(sm, session.client("lambda"))
    out = a.out or f"build/rollout-v{a.version}.json"
    out_dir = os.path.dirname(out) or "."
    os.makedirs(out_dir, exist_ok=True)
    record = plan_record(env, configs, a.version, registry_thresholds(sm, s3, a.version), verdicts, passed,
                         out_dir=out_dir.replace(os.sep, "/"))
    for path, doc in record["env_files"].items():
        with open(path, "w") as f:
            json.dump(doc, f, indent=2)
    with open(out, "w") as f:
        json.dump(record, f, indent=2)
    tfvars = "infra/terraform/environments/dev/terraform.tfvars"
    print(f"\nRollout record: {out}  (commit it as evidence after the promotion)")
    print(f"\nPromote (one person, tell the team first): in {tfvars} set")
    print("\n".join("  " + line for line in record["terraform"]["promote"]))
    print("then: powershell -ExecutionPolicy Bypass -File infra\\terraform\\tf.ps1 plan, read it, then tf.ps1 apply")
    print(f"\nRollback: in {tfvars} set")
    print("\n".join("  " + line for line in record["terraform"]["rollback"]))
    print("then tf.ps1 apply (the old version's endpoint configs are still there while it is retained)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
