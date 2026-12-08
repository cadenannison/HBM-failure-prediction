"""PANIC SLO report: did the system keep its promises over the last N days, and how much error budget is left?

Read-only. Reads Step Functions execution history, the PANIC/DataQuality metrics and the monitor's live-quality
files, then prints one line per SLO. The targets and why they were chosen are in docs/slo.md.

    python reliability/slo_report.py --days 7                    # profile "panic", us-east-1
    python reliability/slo_report.py --days 30 --json build/slo.json --profile myprofile
    python reliability/slo_report.py --days 7 --strict           # count every empty hour as missed

Exit code 0 when every SLO is inside its budget, 1 when any is out (so a scheduled job or CI step can fail on it).

Paused hours: between work sessions the team pauses PANIC (infra/teardown.ps1), so no run is expected. A stretch
of PAUSE_GAP_HOURS or more hours in a row with no hourly execution at all is counted as paused, reported, and left
out of the freshness SLO. Shorter gaps count as missed hours. --strict counts every empty hour as missed.
"""
import argparse
import csv
import io
import json
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone

ACCOUNT = "278634873542"
REGION = "us-east-1"
BUCKET = f"panic-dev-data-{ACCOUNT}"
HOURLY_ARN = f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:panic-hourly"
ACTIONS_ARN = f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:panic-actions"
LEVELS = ("row", "col", "bank")
ROOT = pathlib.Path(__file__).resolve().parents[1]

SCHEDULE_MINUTE = 5          # EventBridge Scheduler: cron(5 * * * ? *)
DEADLINE_MINUTES = 15        # scores must be out within 15 minutes of the scheduled start
PAUSE_GAP_HOURS = 3          # this many empty hours in a row = the team paused the system
QUARANTINE_LIMIT_PCT = 5.0   # same limit as the panic-data-quality alarm
PRECISION_FLOOR = {"row": 0.10, "col": 0.10, "bank": 0.20}  # must match ml/train.py (a test checks)
RECALL_FLOOR = 0.50          # same limit as the panic-live-recall alarm

SLOS = {
    "freshness": {"target": 0.99, "what": "hours with a successful hourly run finished by minute 20"},
    "data_quality": {"target": 0.99, "what": f"hours with at most {QUARANTINE_LIMIT_PCT:g}% of telemetry quarantined"},
    "actions": {"target": 0.995, "what": "action workflows that ended without failing"},
}
QUALITY_PATH = re.compile(r"monitoring/live_quality/level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/quality\.csv$")


def hour_floor(t):
    return t.replace(minute=0, second=0, microsecond=0)


def hour_slots(start, end):
    """Every whole hour in [start, end) whose deadline has already passed at `end`."""
    t, out = hour_floor(start), []
    if t < start:
        t += timedelta(hours=1)
    while t + timedelta(minutes=SCHEDULE_MINUTE + DEADLINE_MINUTES) <= end:
        out.append(t)
        t += timedelta(hours=1)
    return out


def freshness(executions, start, end, strict=False):
    """SLO 1. executions: dicts with status, startDate, stopDate (datetimes, UTC).

    An hour is good when an execution that started in it SUCCEEDED and stopped by minute 5 + 15.
    Returns good, bad, paused counts and the list of bad hours.
    """
    by_hour = {}
    for e in executions:
        by_hour.setdefault(hour_floor(e["startDate"]), []).append(e)
    slots = hour_slots(start, end)
    empty = [s for s in slots if s not in by_hour]
    paused, run = set(), []
    if not strict:
        for s in slots:  # consecutive hours, so empty hours next to each other form one stretch
            if s not in by_hour:
                run.append(s)
                continue
            if len(run) >= PAUSE_GAP_HOURS:
                paused.update(run)
            run = []
        if len(run) >= PAUSE_GAP_HOURS:
            paused.update(run)
    good, bad_hours = 0, []
    for s in slots:
        if s in paused:
            continue
        deadline = s + timedelta(minutes=SCHEDULE_MINUTE + DEADLINE_MINUTES)
        ok = any(e["status"] == "SUCCEEDED" and e.get("stopDate") and e["stopDate"] <= deadline
                 for e in by_hour.get(s, []))
        if ok:
            good += 1
        else:
            bad_hours.append(s)
    return {"good": good, "bad": len(bad_hours), "paused": len(paused), "empty": len(empty),
            "bad_hours": [h.strftime("%Y-%m-%dT%H:00Z") for h in bad_hours]}


def data_quality(shares):
    """SLO 2. shares: {hour: quarantined percent}. Hours with no telemetry are not counted."""
    bad = sorted(h for h, v in shares.items() if v > QUARANTINE_LIMIT_PCT)
    return {"good": len(shares) - len(bad), "bad": len(bad), "bad_hours": [h.strftime("%Y-%m-%dT%H:00Z") for h in bad]}


def actions(executions):
    """SLO 3. Finished panic-actions executions; expired bank approvals end SUCCEEDED (the workflow catches the timeout)."""
    done = [e for e in executions if e["status"] != "RUNNING"]
    bad = [e for e in done if e["status"] in ("FAILED", "TIMED_OUT", "ABORTED")]
    return {"good": len(done) - len(bad), "bad": len(bad), "failed": [e.get("name", "") for e in bad][:20]}


def budget(good, bad, target):
    """Error budget for one SLO: how many bad events the target allows in this window, and how many are left."""
    total = good + bad
    allowed = (1 - target) * total
    return {"total": total, "attainment": round(good / total, 4) if total else None, "target": target,
            "budget_allowed": round(allowed, 2), "budget_used": bad,
            "budget_left": round(allowed - bad, 2),
            "within": bad <= allowed}


def model_quality(rows):
    """SLO 4 (guardrail). rows: live-quality rows (level, tp, fp, fn). Precision floor and recall floor per level."""
    out = {}
    for level in LEVELS:
        tp = sum(int(r["tp"]) for r in rows if r["level"] == level)
        fp = sum(int(r["fp"]) for r in rows if r["level"] == level)
        fn = sum(int(r["fn"]) for r in rows if r["level"] == level)
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        out[level] = {"hours": sum(r["level"] == level for r in rows), "tp": tp, "fp": fp, "fn": fn,
                      "precision": None if precision is None else round(precision, 3),
                      "recall": None if recall is None else round(recall, 3),
                      "precision_floor": PRECISION_FLOOR[level], "recall_floor": RECALL_FLOOR,
                      "within": (precision is None or precision >= PRECISION_FLOOR[level])
                      and (recall is None or recall >= RECALL_FLOOR)}
    return out


# ---------------- reading AWS (read-only calls only) ----------------

def list_executions(sfn, arn, start):
    out = []
    for page in sfn.get_paginator("list_executions").paginate(stateMachineArn=arn):
        stop = False
        for e in page["executions"]:
            if e["startDate"] < start:
                stop = True  # newest first, so everything after this is older
                break
            out.append({k: e.get(k) for k in ("name", "status", "startDate", "stopDate")})
        if stop:
            break
    return out


def quarantine_shares(cloudwatch, start, end, alarm_file=ROOT / "infra" / "monitoring" / "alarms" / "panic-data-quality.json"):
    """The same metric math the panic-data-quality alarm uses, one value per hour."""
    with open(alarm_file) as f:
        queries = json.load(f)["Metrics"]
    resp = cloudwatch.get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end)
    result = next(r for r in resp["MetricDataResults"] if r["Id"] == "share")
    return {hour_floor(t): v for t, v in zip(result["Timestamps"], result["Values"])}


def live_quality_rows(s3, start, end, bucket=BUCKET):
    rows = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="monitoring/live_quality/"):
        for obj in page.get("Contents", []):
            m = QUALITY_PATH.search(obj["Key"])
            if not m:
                continue
            hour = datetime.strptime(f"{m.group(2)}T{m.group(3)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
            if not start <= hour < end:
                continue
            text = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read().decode("utf-8")
            rows += list(csv.DictReader(io.StringIO(text)))
    return rows


def build_report(sfn, cloudwatch, s3, days, now=None, strict=False):
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    fresh = freshness(list_executions(sfn, HOURLY_ARN, start), start, end, strict)
    dq = data_quality(quarantine_shares(cloudwatch, start, end))
    act = actions(list_executions(sfn, ACTIONS_ARN, start))
    report = {"window": {"start": start.strftime("%Y-%m-%dT%H:%MZ"), "end": end.strftime("%Y-%m-%dT%H:%MZ"), "days": days},
              "slos": {}}
    for name, detail in (("freshness", fresh), ("data_quality", dq), ("actions", act)):
        report["slos"][name] = {**SLOS[name], **budget(detail["good"], detail["bad"], SLOS[name]["target"]), "detail": detail}
    report["model_quality"] = model_quality(live_quality_rows(s3, start, end))
    report["all_within"] = all(s["within"] for s in report["slos"].values()) and \
        all(q["within"] for q in report["model_quality"].values())
    return report


def render(report):
    w = report["window"]
    lines = [f"PANIC SLO report, {w['start']} to {w['end']} ({w['days']} days)", ""]
    for name, s in report["slos"].items():
        att = "no data" if s["attainment"] is None else f"{100 * s['attainment']:.2f}%"
        state = "OK " if s["within"] else "OUT"
        lines.append(f"{state} {name:<13} {att:>8} of {s['total']} vs target {100 * s['target']:g}%  "
                     f"budget used {s['budget_used']} of {s['budget_allowed']}  ({s['what']})")
    if report["slos"]["freshness"]["detail"]["paused"]:
        lines.append(f"    freshness: {report['slos']['freshness']['detail']['paused']} hours treated as paused")
    lines.append("")
    for level, q in report["model_quality"].items():
        state = "OK " if q["within"] else "OUT"
        p = "n/a" if q["precision"] is None else f"{q['precision']:.2f}"
        r = "n/a" if q["recall"] is None else f"{q['recall']:.2f}"
        lines.append(f"{state} model {level:<5} precision {p} (floor {q['precision_floor']:.2f})  recall {r} "
                     f"(floor {q['recall_floor']:.2f})  over {q['hours']} graded hours")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--profile", default="panic")
    p.add_argument("--strict", action="store_true", help="count every empty hour as a missed hour")
    p.add_argument("--json", help="also write the full report here")
    a = p.parse_args(argv)
    import boto3
    session = boto3.Session(profile_name=a.profile, region_name=REGION)
    report = build_report(session.client("stepfunctions"), session.client("cloudwatch"), session.client("s3"),
                          a.days, strict=a.strict)
    print(render(report))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(report, f, indent=2, default=str)
    return 0 if report["all_within"] else 1


if __name__ == "__main__":
    sys.exit(main())
