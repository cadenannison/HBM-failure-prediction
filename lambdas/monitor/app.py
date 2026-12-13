"""PANIC monitor: feature drift and live model quality. Last step of every panic-hourly run.

1. Drift, right away. For each newly scored level-hour, the Population Stability Index (PSI) of the watched features in
   features/.../validated.csv against a reference: the held-out stretches in simulation/pool/<level>/sequence.csv
   (the distribution the models were tested on). PSI under 0.1 is stable, 0.1 to 0.25 is worth a look, over 0.25 means the inputs moved.
   Watched: temp, peak_power, aver_power and the level's correctable-error count (CE_COUNT).
2. Live quality, once the truth is knowable. A part's label is "fails in the next hour", so telemetry hour H can only
   be graded at H+2. Joins scores/.../scores.csv with simulation/truth/.../truth.csv and counts true and false
   positives and negatives at the alert threshold. Failing parts whose row was quarantined are counted separately.

3. Early warning. The fleet replays real component histories, so a failure has a run-up. For every failure onset
   (a part failing this hour that was healthy the hour before) it looks back WARNING_WINDOW hours at that part's
   alerts: was it flagged before it failed, and how many hours ahead? Alerts in that run-up count as false positives
   in step 2 but were really early warnings, so they are counted separately too.
4. Shadow model. If the scorer wrote shadow/scores/<part>scores.csv (a challenger running beside the live model),
   the same counts are made for it, so the two can be compared before a promotion.

Writes monitoring/drift/<part>drift.csv and monitoring/live_quality/<part>quality.csv (with a _DONE marker each), and
publishes PANIC/Monitoring metrics per Level: DriftPSI (worst watched feature), TruePositives, FalsePositives,
FalseNegatives, FailureOnsets, OnsetsWarned, WarningHours, EarlyWarnings, and Shadow* versions of the counts.
CloudWatch alarms and the PANIC dashboard read those.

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
WATCHED = os.environ.get("WATCHED_FEATURES", "")  # comma-separated; replaces the default list for every level
# The part's own correctable-error count: cells with a correctable error in the row, in the column, or in the bank.
CE_COUNT = {"row": "ce_row_cell_number", "col": "ce_col_cell_number", "bank": "ce_cell"}
BINS = int(os.environ.get("PSI_BINS", "10"))
MAX_PARTS = int(os.environ.get("MAX_PARTS", "200"))
WARNING_WINDOW = int(os.environ.get("WARNING_WINDOW", "24"))
LEVELS = ["row", "col", "bank"]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SCORED = re.compile(r"scores/(level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/)_SCORED$")
DONE = re.compile(r"monitoring/(drift|live_quality)/(level=\w+/dt=[\d-]+/hour=\d{2}/)_DONE$")

s3 = boto3.client("s3")
cloudwatch = boto3.client("cloudwatch")
_reference = {}  # kept between warm invocations
_cache = {}      # files read during one invocation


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


def watched(level):
    return WATCHED.split(",") if WATCHED else ["temp", "peak_power", "aver_power", CE_COUNT[level]]


def reference(level):
    """Per watched feature: quantile bin edges of the reference rows and the share of reference rows in each bin."""
    if level not in _reference:  # an empty reference would silently report no drift, so fail loudly instead
        rows = read_rows(f"simulation/pool/{level}/sequence.csv") or []
        ref = {}
        for feature in watched(level):
            values = sorted(numbers(rows, feature))
            if not values:
                continue
            edges = sorted({values[int(len(values) * q / BINS)] for q in range(1, BINS)})
            counts = bin_counts(values, edges)
            ref[feature] = (edges, [c / len(values) for c in counts])
        if not ref:
            raise RuntimeError(f"no drift reference for {level}: simulation/pool/{level}/sequence.csv missing or empty")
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


def cached_rows(key):
    if key not in _cache:
        _cache[key] = read_rows(key)
    return _cache[key]


def part_for(level, hour):
    return f"level={level}/dt={hour:%Y-%m-%d}/hour={hour:%H}/"


def counts(scores, failed):
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for s in scores:
        alert, fail = s["alert"] == "1", (s["entity_id"], s["event_time"]) in failed
        c["tp" if alert and fail else "fp" if alert else "fn" if fail else "tn"] += 1
    return c


def early_warning(level, hour, failing_now):
    """For failure onsets this hour: were they flagged in the WARNING_WINDOW hours before, and how far ahead?"""
    before = cached_rows(f"simulation/truth/{part_for(level, hour - timedelta(hours=1))}truth.csv") or []
    failing_before = {t["entity_id"] for t in before if t["failed_next_hour"] == "1"}
    onsets = failing_now - failing_before
    result = {"onsets": len(onsets), "warned": 0, "warning_hours": 0, "early_warnings": 0}
    for entity in onsets:
        first = None
        for back in range(WARNING_WINDOW, -1, -1):  # oldest first
            rows = cached_rows(f"scores/{part_for(level, hour - timedelta(hours=back))}scores.csv") or []
            if any(r["entity_id"] == entity and r["alert"] == "1" for r in rows):
                first = back if first is None else first
                result["early_warnings"] += back > 0
        if first is not None:
            result["warned"] += 1
            result["warning_hours"] += first + 1  # the label means "fails within the next hour"
    return result


def grade(level, part):
    scores = read_rows(f"scores/{part}scores.csv") or []
    truth = read_rows(f"simulation/truth/{part}truth.csv")
    if truth is None:
        return None  # nothing to grade against (hour loaded by hand, without a truth file)
    failed = {(t["entity_id"], t["event_time"]) for t in truth if t["failed_next_hour"] == "1"}
    c = counts(scores, failed)
    c["failures_not_scored"] = len(failed - {(s["entity_id"], s["event_time"]) for s in scores})
    hour = datetime.strptime(part.split("dt=")[1][:10] + part.split("hour=")[1][:2], "%Y-%m-%d%H").replace(tzinfo=timezone.utc)
    c.update(early_warning(level, hour, {e for e, _ in failed}))
    shadow_scores = read_rows(f"shadow/scores/{part}scores.csv")
    shadow = counts(shadow_scores, failed) if shadow_scores else None
    row = dict(level=level, hour=hour.strftime(TIME_FORMAT), scored=len(scores), **c,
               shadow_version=shadow_scores[0]["model_version"] if shadow_scores else "",
               **{f"shadow_{k}": (shadow or {}).get(k, "") for k in ("tp", "fp", "fn", "tn")})
    put_csv(f"monitoring/live_quality/{part}quality.csv", [row], list(row))
    s3.put_object(Bucket=BUCKET, Key=f"monitoring/live_quality/{part}_DONE", Body=b"")
    return c, shadow


def publish(data):
    for i in range(0, len(data), 500):
        cloudwatch.put_metric_data(Namespace="PANIC/Monitoring", MetricData=data[i:i + 500])


def handler(event, context):
    event = event or {}
    _cache.clear()  # a warm container must not reuse "file not there yet" from an earlier run
    now = (datetime.strptime(event["now"], TIME_FORMAT).replace(tzinfo=timezone.utc) if event.get("now")
           else datetime.now(timezone.utc))
    done = {(m.group(1), m.group(2)) for k in keys("monitoring/") for m in [DONE.search(k)] if m}
    scored = sorted((m.group(1), m.group(2), datetime.strptime(f"{m.group(3)}T{m.group(4)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc))
                    for k in keys("scores/") for m in [SCORED.search(k)] if m)

    metrics, drift, graded = [], {}, 0
    totals = dict.fromkeys(("tp", "fp", "fn", "tn", "failures_not_scored", "onsets", "warned", "warning_hours",
                            "early_warnings"), 0)
    shadow_totals = dict.fromkeys(("tp", "fp", "fn", "tn"), 0)
    todo_drift = [(p, lv) for p, lv, _ in scored if ("drift", p) not in done][:MAX_PARTS]
    todo_grade = [(p, lv) for p, lv, h in scored if ("live_quality", p) not in done and h + timedelta(hours=2) <= now][:MAX_PARTS]

    for part, level in todo_drift:
        worst = check_drift(level, part)
        drift[part] = worst
        metrics.append({"MetricName": "DriftPSI", "Dimensions": [{"Name": "Level", "Value": level}], "Value": worst})
    for part, level in todo_grade:
        graded_part = grade(level, part)
        if graded_part is None:
            continue
        c, shadow = graded_part
        graded += 1
        for k in totals:
            totals[k] += c[k]
        dims = [{"Name": "Level", "Value": level}]
        names = {"tp": "TruePositives", "fp": "FalsePositives", "fn": "FalseNegatives", "onsets": "FailureOnsets",
                 "warned": "OnsetsWarned", "warning_hours": "WarningHours", "early_warnings": "EarlyWarnings"}
        metrics += [{"MetricName": n, "Dimensions": dims, "Value": c[k], "Unit": "Count"} for k, n in names.items()]
        if shadow:
            for k in shadow_totals:
                shadow_totals[k] += shadow[k]
            metrics += [{"MetricName": f"Shadow{names[k]}", "Dimensions": dims, "Value": shadow[k], "Unit": "Count"}
                        for k in ("tp", "fp", "fn")]
    publish(metrics)

    def rates(t):
        tp, fp, fn = t["tp"], t["fp"], t["fn"]
        return {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
                "recall": round(tp / (tp + fn), 3) if tp + fn else None}

    result = {"drift_checked": len(drift), "worst_psi": round(max(drift.values(), default=0.0), 4),
              "hours_graded": graded, **totals, **rates(totals),
              "warned_share": round(totals["warned"] / totals["onsets"], 3) if totals["onsets"] else None,
              "shadow": {**shadow_totals, **rates(shadow_totals)} if any(shadow_totals.values()) else None}
    print(json.dumps(result))
    return result
