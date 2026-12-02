"""The monitor Lambda (lambdas/monitor): exact live-quality counts, the two-hour wait, and drift."""
import csv
import io
import random

import boto3

from conftest import load, read_csv, upload_dir

BUCKET = "panic-test"
PART = "level=row/dt=2026-12-02/hour=03/"


def put_csv(s3, key, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    s3.put_object(Bucket=BUCKET, Key=key, Body=buf.getvalue().encode())


def setup(monkeypatch, pool, temp_scale=1.0):
    monkeypatch.setenv("BUCKET", BUCKET)
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket=BUCKET)
    upload_dir(s3, BUCKET, pool, "simulation/pool")
    # one scored hour: 2 caught, 1 false alarm, 1 missed, 146 quiet
    outcomes = ["tp"] * 2 + ["fp"] + ["fn"] + ["tn"] * 146
    rows = random.Random(0).sample(read_csv(pool / "row" / "healthy.csv"), len(outcomes))
    t = "2026-12-02T03:00:00Z"
    features, scores, truth = [], [], []
    for i, (o, r) in enumerate(zip(outcomes, rows)):
        eid = f"part-{i}"
        r = dict(r, temp=str(float(r["temp"]) * temp_scale))
        features.append({"entity_id": eid, "event_time": t, "server_id": "s", "datacenter": "dc", **r})
        scores.append({"entity_id": eid, "event_time": t, "server_id": "s", "score": "0.5", "threshold": "0.95",
                       "alert": int(o in ("tp", "fp")), "model_version": "3"})
        truth.append({"entity_id": eid, "event_time": t, "failed_next_hour": int(o in ("tp", "fn"))})
    truth.append({"entity_id": "quarantined-part", "event_time": t, "failed_next_hour": 1})
    put_csv(s3, f"features/{PART}validated.csv", features)
    put_csv(s3, f"scores/{PART}scores.csv", scores)
    s3.put_object(Bucket=BUCKET, Key=f"scores/{PART}_SCORED", Body=b"")
    put_csv(s3, f"simulation/truth/{PART}truth.csv", truth)
    return s3, load("lambdas/monitor/app.py", f"monitor_app_{temp_scale}")


def test_grading_waits_until_the_truth_is_knowable(aws, monkeypatch, pool):
    _, monitor = setup(monkeypatch, pool)
    early = monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)  # hour 03 can only be graded at 05:00
    assert early["drift_checked"] == 1 and early["hours_graded"] == 0


def test_live_quality_counts_are_exact_and_graded_once(aws, monkeypatch, pool):
    s3, monitor = setup(monkeypatch, pool)
    r = monitor.handler({"now": "2026-12-02T05:07:00Z"}, None)
    assert (r["tp"], r["fp"], r["fn"], r["tn"], r["failures_not_scored"]) == (2, 1, 1, 146, 1)
    assert r["precision"] == round(2 / 3, 3) and r["recall"] == round(2 / 3, 3)
    assert monitor.handler({"now": "2026-12-02T06:07:00Z"}, None)["hours_graded"] == 0
    saved = s3.get_object(Bucket=BUCKET, Key=f"monitoring/live_quality/{PART}quality.csv")["Body"].read().decode()
    assert "2026-12-02T03:00:00Z" in saved
    metrics = boto3.client("cloudwatch").list_metrics(Namespace="PANIC/Monitoring")["Metrics"]
    assert {m["MetricName"] for m in metrics} == {"DriftPSI", "TruePositives", "FalsePositives", "FalseNegatives"}


def test_drift_is_quiet_on_normal_data(aws, monkeypatch, pool):
    _, monitor = setup(monkeypatch, pool)
    assert monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)["worst_psi"] < 0.25


def test_drift_fires_when_temperature_shifts(aws, monkeypatch, pool):
    _, monitor = setup(monkeypatch, pool, temp_scale=1.05)
    assert monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)["worst_psi"] > 1.0
