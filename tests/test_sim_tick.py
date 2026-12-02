"""The hourly tick Lambda (lambdas/sim_tick), on fake S3."""
import csv
import hashlib
import io
import subprocess
import sys

import boto3

from conftest import ROOT, download_prefix, load, read_csv, upload_dir

BUCKET = "panic-test"


def setup(monkeypatch, pool, **env):
    monkeypatch.setenv("BUCKET", BUCKET)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket=BUCKET)
    upload_dir(s3, BUCKET, pool, "simulation/pool")
    return s3, load("lambdas/sim_tick/app.py", "sim_tick_app")


def rows(s3, key):
    return list(csv.DictReader(io.StringIO(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode())))


def test_fills_only_missing_hours_and_redoes_half_written_ones(aws, monkeypatch, pool):
    s3, tick = setup(monkeypatch, pool)
    for level in ("row", "col", "bank"):  # hour 00 fully landed
        s3.put_object(Bucket=BUCKET, Key=f"landing/telemetry/level={level}/dt=2026-12-02/hour=00/telemetry.csv", Body=b"x")
    s3.put_object(Bucket=BUCKET, Key="landing/telemetry/level=row/dt=2026-12-02/hour=01/telemetry.csv", Body=b"x")
    first = tick.handler({"now": "2026-12-02T06:05:00Z"}, None)
    assert first["hours"] == [f"2026-12-02T0{h}:00:00Z" for h in range(1, 6)]
    assert first["snapshots"] == 5 * (150 + 150 + 75)
    assert tick.handler({"now": "2026-12-02T06:50:00Z"}, None)["hours"] == []  # same hour: nothing new


def test_catches_up_at_most_six_hours(aws, monkeypatch, pool):
    _, tick = setup(monkeypatch, pool)
    assert len(tick.handler({"now": "2026-12-03T08:05:00Z"}, None)["hours"]) == 6


def test_a_rerun_writes_identical_files(aws, monkeypatch, pool):
    s3, tick = setup(monkeypatch, pool)
    tick.handler({"now": "2026-12-02T03:05:00Z"}, None)
    key = "landing/telemetry/level=bank/dt=2026-12-02/hour=01/telemetry.csv"
    before = hashlib.md5(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()).hexdigest()
    s3.delete_object(Bucket=BUCKET, Key=key)
    tick.handler({"now": "2026-12-02T03:05:00Z"}, None)
    assert hashlib.md5(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()).hexdigest() == before


def test_each_part_walks_one_row_further_every_hour(aws, monkeypatch, pool):
    s3, tick = setup(monkeypatch, pool, BAD_SHARE="0")
    tick.handler({"now": "2026-12-02T03:05:00Z"}, None)
    level_pool = tick.pool("row")
    members, length = tick.fleet(level_pool, "row"), len(level_pool["values"])
    for hour in ("01", "02"):
        reported = {r["entity_id"]: r for r in rows(s3, f"landing/telemetry/level=row/dt=2026-12-02/hour={hour}/telemetry.csv")}
        step = int(tick.datetime(2026, 12, 2, int(hour), tzinfo=tick.timezone.utc).timestamp()) // 3600
        for i, (entity_id, _, _) in enumerate(members):
            expected = level_pool["values"][(i * length // len(members) + step) % length]
            assert [reported[entity_id][f] for f in level_pool["features"]] == expected


def test_the_contract_quarantines_exactly_the_injected_faults(aws, monkeypatch, pool, tmp_path):
    s3, tick = setup(monkeypatch, pool)
    made = tick.handler({"now": "2026-12-02T06:05:00Z"}, None)
    download_prefix(s3, BUCKET, "landing/", tmp_path)
    subprocess.run([sys.executable, str(ROOT / "glue" / "validate_and_ingest.py"), "--local-root", str(tmp_path)],
                   check=True, capture_output=True)
    rejected = sum(len(read_csv(p)) for p in tmp_path.glob("quarantine/*/*/*/rejected.csv"))
    assert made["corrupted"] > 0 and rejected == made["corrupted"]


def test_drift_drill_scales_temperature(aws, monkeypatch, pool):
    s3, tick = setup(monkeypatch, pool, BAD_SHARE="0")
    tick.handler({"now": "2026-12-02T02:05:00Z"}, None)
    key = "landing/telemetry/level=row/dt=2026-12-02/hour=00/telemetry.csv"
    normal = {r["entity_id"]: float(r["temp"]) for r in rows(s3, key)}
    s3.delete_object(Bucket=BUCKET, Key=key)
    monkeypatch.setenv("TEMP_SHIFT", "1.5")
    load("lambdas/sim_tick/app.py", "sim_tick_hot").handler({"now": "2026-12-02T02:05:00Z"}, None)
    hot = {r["entity_id"]: float(r["temp"]) for r in rows(s3, key)}
    assert all(abs(hot[e] - normal[e] * 1.5) < 1e-5 for e in normal)
