"""The monitor Lambda (lambdas/monitor): exact live counts, the two-hour wait, early warning, shadow, and drift."""
import csv
import io
import random

import boto3
import pytest

from conftest import load, read_csv, upload_dir

BUCKET = "panic-test"


def part(hour):
    return f"level=row/dt=2026-12-02/hour={hour:02d}/"


def put_csv(s3, key, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    s3.put_object(Bucket=BUCKET, Key=key, Body=buf.getvalue().encode())


def put_hour(s3, pool_rows, hour, outcomes, temp_scale=1.0, shadow_alerts=None, prefix="part"):
    """One scored hour. outcomes: list of 'tp', 'fp', 'fn', 'tn' per part (part-0, part-1, ...)."""
    t = f"2026-12-02T{hour:02d}:00:00Z"
    features, scores, truth, shadow = [], [], [], []
    for i, o in enumerate(outcomes):
        eid = f"{prefix}-{i}"
        r = dict(pool_rows[i], temp=str(float(pool_rows[i]["temp"]) * temp_scale))
        r.pop("failed_next_hour", None)
        features.append({"entity_id": eid, "event_time": t, "server_id": "s", "datacenter": "dc", **r})
        scores.append({"entity_id": eid, "event_time": t, "server_id": "s", "score": "0.5", "threshold": "0.95",
                       "alert": int(o in ("tp", "fp")), "model_version": "3"})
        truth.append({"entity_id": eid, "event_time": t, "failed_next_hour": int(o in ("tp", "fn"))})
        if shadow_alerts is not None:
            shadow.append(dict(scores[-1], alert=int(i in shadow_alerts), model_version="4"))
    put_csv(s3, f"features/{part(hour)}validated.csv", features)
    put_csv(s3, f"scores/{part(hour)}scores.csv", scores)
    s3.put_object(Bucket=BUCKET, Key=f"scores/{part(hour)}_SCORED", Body=b"")
    put_csv(s3, f"simulation/truth/{part(hour)}truth.csv", truth)
    if shadow:
        put_csv(s3, f"shadow/scores/{part(hour)}scores.csv", shadow)
    return truth


def setup(monkeypatch, pool, name="monitor_app"):
    monkeypatch.setenv("BUCKET", BUCKET)
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket=BUCKET)
    upload_dir(s3, BUCKET, pool, "simulation/pool")
    rows = random.Random(0).sample(read_csv(pool / "row" / "sequence.csv"), 150)
    return s3, rows, load("lambdas/monitor/app.py", name)


def test_grading_waits_until_the_truth_is_knowable(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool)
    put_hour(s3, rows, 3, ["tn"] * 150)
    early = monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)  # hour 03 can only be graded at 05:00
    assert early["drift_checked"] == 1 and early["hours_graded"] == 0


def test_live_counts_are_exact_and_graded_once(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool)
    put_hour(s3, rows, 3, ["tp"] * 2 + ["fp"] + ["fn"] + ["tn"] * 146)
    r = monitor.handler({"now": "2026-12-02T05:07:00Z"}, None)
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (2, 1, 1, 146)
    assert r["precision"] == round(2 / 3, 3) and r["recall"] == round(2 / 3, 3)
    assert monitor.handler({"now": "2026-12-02T06:07:00Z"}, None)["hours_graded"] == 0
    names = {m["MetricName"] for m in boto3.client("cloudwatch").list_metrics(Namespace="PANIC/Monitoring")["Metrics"]}
    assert {"DriftPSI", "TruePositives", "FalsePositives", "FalseNegatives", "FailureOnsets", "OnsetsWarned"} <= names


def test_early_warning_counts_how_far_ahead_a_failure_was_flagged(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool)
    # part-0 is flagged at hours 01 and 02 (still healthy), then fails at 03: an onset warned 3 hours ahead.
    # part-1 fails at 03 with no alert at all: an onset that was missed.
    put_hour(s3, rows, 1, ["fp", "tn"] + ["tn"] * 148)
    put_hour(s3, rows, 2, ["fp", "tn"] + ["tn"] * 148)
    put_hour(s3, rows, 3, ["tp", "fn"] + ["tn"] * 148)
    r = monitor.handler({"now": "2026-12-02T05:07:00Z"}, None)
    assert (r["onsets"], r["warned"], r["warning_hours"], r["early_warnings"]) == (2, 1, 3, 2)
    assert r["warned_share"] == 0.5


def test_shadow_model_is_graded_beside_the_live_one(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool)
    put_hour(s3, rows, 3, ["tp"] * 2 + ["fp"] + ["fn"] + ["tn"] * 146, shadow_alerts={0, 1, 3})
    r = monitor.handler({"now": "2026-12-02T05:07:00Z"}, None)
    assert r["shadow"]["tp"] == 3 and r["shadow"]["fp"] == 0 and r["shadow"]["fn"] == 0
    saved = s3.get_object(Bucket=BUCKET, Key=f"monitoring/live_quality/{part(3)}quality.csv")["Body"].read().decode()
    assert "shadow_tp" in saved and ",4," in saved


def test_drift_is_quiet_on_normal_data(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool)
    put_hour(s3, rows, 3, ["tn"] * 150)
    assert monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)["worst_psi"] < 0.25


def test_drift_fires_when_temperature_shifts(aws, monkeypatch, pool):
    s3, rows, monitor = setup(monkeypatch, pool, "monitor_app_hot")
    put_hour(s3, rows, 3, ["tn"] * 150, temp_scale=1.05)
    assert monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)["worst_psi"] > 1.0


CE_COUNT = {"row": "ce_row_cell_number", "col": "ce_col_cell_number", "bank": "ce_cell"}


def ce_drift(s3, monitor, pool, level, change=lambda v: v):
    """Score one hour of `level` with its correctable-error count changed; return drift.csv as {feature: psi}."""
    column = CE_COUNT[level]
    rows = random.Random(0).sample(read_csv(pool / level / "sequence.csv"), 150)
    where = f"level={level}/dt=2026-12-02/hour=03/"
    put_csv(s3, f"features/{where}validated.csv", [dict(r, **{column: str(change(int(r[column])))}) for r in rows])
    s3.put_object(Bucket=BUCKET, Key=f"scores/{where}_SCORED", Body=b"")
    result = monitor.handler({"now": "2026-12-02T04:07:00Z"}, None)
    body = s3.get_object(Bucket=BUCKET, Key=f"monitoring/drift/{where}drift.csv")["Body"].read().decode()
    psi = {r["feature"]: float(r["psi"]) for r in csv.DictReader(io.StringIO(body))}
    assert result["worst_psi"] == max(psi.values())  # the CE row feeds the same DriftPSI the alarm reads
    return psi


@pytest.mark.parametrize("level", ["row", "col", "bank"])
def test_unshifted_correctable_error_count_is_quiet(aws, monkeypatch, pool, level):
    monkeypatch.delenv("WATCHED_FEATURES", raising=False)
    s3, _, monitor = setup(monkeypatch, pool, f"monitor_app_ce_quiet_{level}")
    psi = ce_drift(s3, monitor, pool, level)
    assert set(psi) == {"temp", "peak_power", "aver_power", CE_COUNT[level]}
    assert psi[CE_COUNT[level]] < 0.1


@pytest.mark.parametrize("level, change", [("row", lambda v: v + 1), ("col", lambda v: v + 1), ("bank", lambda v: v * 3)])
def test_correctable_error_count_shifted_up_is_drift(aws, monkeypatch, pool, level, change):
    monkeypatch.delenv("WATCHED_FEATURES", raising=False)
    s3, _, monitor = setup(monkeypatch, pool, f"monitor_app_ce_up_{level}")
    assert ce_drift(s3, monitor, pool, level, change)[CE_COUNT[level]] > 0.25


def test_watched_features_override_replaces_the_default(aws, monkeypatch, pool):
    monkeypatch.setenv("WATCHED_FEATURES", "temp")
    s3, _, monitor = setup(monkeypatch, pool, "monitor_app_override")
    assert set(ce_drift(s3, monitor, pool, "row")) == {"temp"}
