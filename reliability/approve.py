"""PANIC approval check: may this registry version be approved, and with what evidence?

Read-only. It never changes AWS. Caden approves model versions (decided Dec 8); this script reads the pending version
and the current champion from the Model Registry, checks the promotion rules from the proposal's XOps plan, and
prints the exact approve command with the evidence in --approval-description for a person to run.

    python reliability/approve.py check --level row --version 5
    python reliability/approve.py check --level row --version 5 --champion 4

Rules, per level (docs/slo.md, "Promotion gate"):
  - lift at least MIN_LIFT (the pipeline's own gate, checked again here)
  - the precision floor met on held-out episodes (meets_precision_floor in evaluation.json)
  - no regression against the champion: average precision at least the champion's minus TOLERANCE.
    A regression prints a WARNING line and fails. If the champion was evaluated with another recipe (v3's random
    split leaks, docs/evaluation.md), the two numbers do not compare: the check prints a WARNING and is advisory.
  - lineage recorded: git_commit and training_data in the version's CustomerMetadataProperties, from a clean tree
The champion is the newest Approved version below the challenger, unless --champion names one.
"""
import argparse
import json
import sys

ACCOUNT = "278634873542"
REGION = "us-east-1"
MIN_LIFT = 10.0
MIN_RECALL = 0.30       # recall floor, same default as the pipeline parameter MinRecall
TOLERANCE = 0.02


def package_arn(level, version):
    return f"arn:aws:sagemaker:{REGION}:{ACCOUNT}:model-package/panic-{level}/{version}"


def read_version(sagemaker, s3, level, version):
    """The registry record and its evaluation.json, flattened to what the rules need."""
    pkg = sagemaker.describe_model_package(ModelPackageName=package_arn(level, version))
    uri = pkg["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]
    bucket, key = uri[len("s3://"):].split("/", 1)
    report = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    return {"version": int(version), "status": pkg["ModelApprovalStatus"], "report": report,
            "lineage": pkg.get("CustomerMetadataProperties", {})}


def find_champion(sagemaker, level, below):
    """Newest Approved version in the group with a lower version number, or None for the first model."""
    found, token = [], None
    while True:
        kw = {"ModelPackageGroupName": f"panic-{level}", "ModelApprovalStatus": "Approved", "MaxResults": 100}
        if token:
            kw["NextToken"] = token
        resp = sagemaker.list_model_packages(**kw)
        found += [int(p["ModelPackageVersion"]) for p in resp["ModelPackageSummaryList"]
                  if int(p["ModelPackageVersion"]) < int(below)]
        token = resp.get("NextToken")
        if not token:
            return max(found) if found else None


def check(challenger, champion, min_lift=MIN_LIFT, tolerance=TOLERANCE, min_recall=MIN_RECALL):
    """Return (passed, lines). Lines are what a person reads before approving."""
    r = challenger["report"]
    lines, failed = [], []
    v = challenger["version"]
    if challenger["status"] != "PendingManualApproval":
        lines.append(f"NOTE: version {v} is {challenger['status']}, not PendingManualApproval")
    ok = r["lift"] >= min_lift
    lines.append(f"{'PASS' if ok else 'FAIL'} lift {r['lift']:.1f} (minimum {min_lift:g})")
    if not ok:
        failed.append("lift")
    ok = r["recall"] >= min_recall
    lines.append(f"{'PASS' if ok else 'FAIL'} recall {r['recall']:.2f} (floor {min_recall:.2f})")
    if not ok:
        failed.append("recall floor")
    ok = bool(r["meets_precision_floor"])
    lines.append(f"{'PASS' if ok else 'FAIL'} precision {r['precision']:.2f} against floor {r['precision_floor']:.2f}")
    if not ok:
        failed.append("precision floor")
    if champion is None:
        lines.append("PASS no approved champion yet: first model for this level")
    else:
        c = champion["report"]
        floor = c["average_precision"] - tolerance
        ok = r["average_precision"] >= floor
        comparable = c.get("recipe") == r.get("recipe")
        head = "PASS" if ok else ("FAIL" if comparable else "WARN")
        lines.append(f"{head} average precision {r['average_precision']:.3f} vs champion v{champion['version']} "
                     f"{c['average_precision']:.3f} (no lower than {floor:.3f})")
        if not ok:
            lines.append(f"WARNING: regression vs champion v{champion['version']}: average precision "
                         f"{r['average_precision']:.3f} < {c['average_precision']:.3f} - {tolerance:g}")
        if not comparable:
            lines.append(f"WARNING: champion v{champion['version']} was evaluated with recipe {c.get('recipe')}, "
                         f"this version with {r.get('recipe')}: the numbers do not compare, so this check is advisory")
        elif not ok:
            failed.append("regression")
    commit = challenger["lineage"].get("git_commit", "")
    ok = bool(commit) and commit != "unknown" and not commit.endswith("-dirty") and "training_data" in challenger["lineage"]
    lines.append(f"{'PASS' if ok else 'FAIL'} lineage: commit {commit or 'missing'}, "
                 f"data {challenger['lineage'].get('training_data', 'missing')}")
    if not ok:
        failed.append("lineage")
    return not failed, lines


def approval_description(challenger, champion, approver="Caden"):
    r = challenger["report"]
    vs = (f"AP {r['average_precision']:.3f} vs champion v{champion['version']} "
          f"{champion['report']['average_precision']:.3f}" if champion else "first model for this level")
    commit = challenger["lineage"].get("git_commit", "unknown")[:12]
    text = (f"Approved by {approver} after approve.py check: lift {r['lift']:.1f}, precision {r['precision']:.2f} "
            f"(floor {r['precision_floor']:.2f}), recall {r['recall']:.2f}, {vs}, commit {commit}")
    return text[:1024]


def approve_command(level, challenger, champion):
    return (f'aws sagemaker update-model-package --model-package-arn {package_arn(level, challenger["version"])} '
            f'--model-approval-status Approved --approval-description "{approval_description(challenger, champion)}"')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["check"])
    p.add_argument("--level", required=True, choices=["row", "col", "bank", "server"])
    p.add_argument("--version", required=True, type=int)
    p.add_argument("--champion", type=int, help="compare against this version instead of the newest approved")
    p.add_argument("--tolerance", type=float, default=TOLERANCE)
    p.add_argument("--min-recall", type=float, default=MIN_RECALL)
    p.add_argument("--profile", default="panic")
    a = p.parse_args(argv)

    import boto3
    session = boto3.Session(profile_name=a.profile, region_name=REGION)
    sm, s3 = session.client("sagemaker"), session.client("s3")
    challenger = read_version(sm, s3, a.level, a.version)
    champ_version = a.champion or find_champion(sm, a.level, a.version)
    champion = read_version(sm, s3, a.level, champ_version) if champ_version else None
    passed, lines = check(challenger, champion, tolerance=a.tolerance, min_recall=a.min_recall)
    print(f"panic-{a.level} version {a.version}")
    print("\n".join(lines))
    print("Approval check:", "PASSED" if passed else "FAILED")
    if passed:
        print("Run this to approve (it changes the registry):")
        print(approve_command(a.level, challenger, champion))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
