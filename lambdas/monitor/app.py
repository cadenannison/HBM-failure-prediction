"""PANIC monitor: feature drift and live model quality. Last step of every panic-hourly run.

1. Drift, right away. For each newly scored level-hour, the Population Stability Index (PSI) of the watched features in
   features/.../validated.csv against a reference: the held-out test rows in simulation/pool/ (the distribution the
   models were tested on). PSI under 0.1 is stable, 0.1 to 0.25 is worth a look, over 0.25 means the inputs moved.
2. Live quality, once the truth is knowable. A part's label is "fails in the next hour", so telemetry hour H can only
   be graded at H+2. Joins scores/.../scores.csv with simulation/truth/.../truth.csv and counts true and false
   positives and negatives at the alert threshold. Failing parts whose row was quarantined are counted separately.

Writes monitoring/drift/<part>drift.csv and monitoring/live_quality/<part>quality.csv (with a _DONE marker each), and
publishes PANIC/Monitoring metrics per Level: DriftPSI (worst watched feature), TruePositives, FalsePositives,
FalseNegatives. CloudWatch alarms and the PANIC dashboard read those.

Event (optional): {"now": "2026-12-02T08:07:00Z"} to run as if at that time.
"""
import bisect
import csv
import io
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone

import boto3

BUCKET = os.environ["BUCKET"]
WATCHED = os.environ.get("WATCHED_FEATURES", "temp,peak_power,aver_power").split(",")
BINS = int(os.environ.get("PSI_BINS", "10"))
MAX_PARTS = int(os.environ.get("MAX_PARTS", "200"))
LEVELS = ["row", "col", "bank"]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SCORED = re.compile(r"scores/(level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/)_SCORED$")
DONE = re.compile(r"monitoring/(drift|live_quality)/(level=\w+/dt=[\d-]+/hour=\d{2}/)_DONE$")

s3 = boto3.client("s3")
cloudwatch = boto3.client("cloudwatch")
_reference = {}  # kept between warm invocations


def keys(prefix):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj["Key"]


def read_rows(key):
    try:
        text = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode("utf-8")
    except s3.exceptions.NoSuchKey:
        return None
    return list(csv.DictReader(io.StringIO(text)))


def put_csv(key, rows, columns):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    s3.put_object(Bucket=BUCKET, Key=key, Body=buf.getvalue().encode("utf-8"), ContentType="text/csv")


def numbers(rows, feature):
    out = []
    for r in rows:
        try:
            v = float(r[feature])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(v):
            out.append(v)
    return out


def bin_counts(values, edges):
    counts = [0] * (len(edges) + 1)
    for v in values:
        counts[bisect.bisect_right(edges, v)] += 1
    return counts


def reference(level):
    """Per watched feature: quantile bin edges of the reference rows and the share of reference rows in each bin."""
    if level not in _reference:
        rows = (read_rows(f"simulation/pool/{level}/healthy.csv") or []) + (read_rows(f"simulation/pool/{level}/failing.csv") or [])
        ref = {}
        for feature in WATCHED:
            values = sorted(numbers(rows, feature))
            if not values:
                continue
            edges = sorted({values[int(len(values) * q / BINS)] for q in range(1, BINS)})
            counts = bin_counts(values, edges)
            ref[feature] = (edges, [c / len(values) for c in counts])
        _reference[level] = ref
    return _reference[level]


def psi(expected, values, edges, floor=1e-4):
    counts = bin_counts(values, edges)
    actual = [c / len(values) for c in counts]
    return sum((max(a, floor) - max(e, floor)) * math.log(max(a, floor) / max(e, floor)) for a, e in zip(actual, expected))


def check_drift(level, part):
    rows = read_rows(f"features/{part}validated.csv") or []
    result = []
    for feature, (edges, expected) in reference(level).items():
        values = numbers(rows, feature)
        if values:
            result.append({"feature": feature, "psi": round(psi(expected, values, edges), 4), "rows": len(values)})
    put_csv(f"monitoring/drift/{part}drift.csv", result, ["feature", "psi", "rows"])
    s3.put_object(Bucket=BUCKET, Key=f"monitoring/drift/{part}_DONE", Body=b"")
    return max((r["psi"] for r in result), default=0.0)


def grade(level, part):
    scores = read_rows(f"scores/{part}scores.csv") or []
    truth = read_rows(f"simulation/truth/{part}truth.csv")
    if truth is None:
        return None  # nothing to grade against (hour loaded by hand, without a truth file)
    failed = {(t["entity_id"], t["event_time"]) for t in truth if t["failed_next_hour"] == "1"}
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    graded = set()
    for s in scores:
        key = (s["entity_id"], s["event_time"])
        graded.add(key)
        alert, fail = s["alert"] == "1", key in failed
        c["tp" if alert and fail else "fp" if alert else "fn" if fail else "tn"] += 1
    c["failures_not_scored"] = len(failed - graded)
    hour = part.split("dt=")[1].replace("/hour=", "T").rstrip("/") + ":00:00Z"
    put_csv(f"monitoring/live_quality/{part}quality.csv", [dict(level=level, hour=hour, scored=len(scores), **c)],
            ["level", "hour", "scored", "tp", "fp", "fn", "tn", "failures_not_scored"])
    s3.put_object(Bucket=BUCKET, Key=f"monitoring/live_quality/{part}_DONE", Body=b"")
    return c


def publish(data):
    for i in range(0, len(data), 500):
        cloudwatch.put_metric_data(Namespace="PANIC/Monitoring", MetricData=data[i:i + 500])


def handler(event, context):
    event = event or {}
    now = (datetime.strptime(event["now"], TIME_FORMAT).replace(tzinfo=timezone.utc) if event.get("now")
           else datetime.now(timezone.utc))
    done = {(m.group(1), m.group(2)) for k in keys("monitoring/") for m in [DONE.search(k)] if m}
    scored = sorted((m.group(1), m.group(2), datetime.strptime(f"{m.group(3)}T{m.group(4)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc))
                    for k in keys("scores/") for m in [SCORED.search(k)] if m)

    metrics, drift, totals, graded = [], {}, {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "failures_not_scored": 0}, 0
    todo_drift = [(p, lv) for p, lv, _ in scored if ("drift", p) not in done][:MAX_PARTS]
    todo_grade = [(p, lv) for p, lv, h in scored if ("live_quality", p) not in done and h + timedelta(hours=2) <= now][:MAX_PARTS]

    for part, level in todo_drift:
        worst = check_drift(level, part)
        drift[part] = worst
        metrics.append({"MetricName": "DriftPSI", "Dimensions": [{"Name": "Level", "Value": level}], "Value": worst})
    for part, level in todo_grade:
        c = grade(level, part)
        if c is None:
            continue
        graded += 1
        for k in totals:
            totals[k] += c[k]
        dims = [{"Name": "Level", "Value": level}]
        metrics += [{"MetricName": "TruePositives", "Dimensions": dims, "Value": c["tp"], "Unit": "Count"},
                    {"MetricName": "FalsePositives", "Dimensions": dims, "Value": c["fp"], "Unit": "Count"},
                    {"MetricName": "FalseNegatives", "Dimensions": dims, "Value": c["fn"], "Unit": "Count"}]
    publish(metrics)

    tp, fp, fn = totals["tp"], totals["fp"], totals["fn"]
    result = {"drift_checked": len(drift), "worst_psi": round(max(drift.values(), default=0.0), 4),
              "hours_graded": graded, **totals,
              "precision": round(tp / (tp + fp), 3) if tp + fp else None,
              "recall": round(tp / (tp + fn), 3) if tp + fn else None}
    print(json.dumps(result))
    return result
