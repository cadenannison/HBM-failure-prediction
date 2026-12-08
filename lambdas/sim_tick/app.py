"""PANIC hourly tick: the simulated fleet reports the hours that just ended.

First step of the panic-hourly workflow (EventBridge Scheduler at minute 5 -> Step Functions). For every hour in
the last MAX_CATCHUP hours that has ended and has no telemetry yet, it writes, per level:
  landing/telemetry/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/telemetry.csv   what the fleet reports
  simulation/truth/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/truth.csv        what really happened (scoring never reads it)

How the fleet behaves: a replay of real component histories.
  - A fixed set of real Calchas addresses reports every hour (ROWS_PER_HOUR per level; only 75 banks exist).
  - The replay pool, s3://<bucket>/simulation/pool/<level>/sequence.csv (written by
    `sim/fleet_simulator.py --export-pool`), is the stretches of the Calchas tables the v4 models never trained on,
    in file order. Neighbouring rows there are the same component an hour apart, so each address walks the sequence
    one row per hour: its error counts build up before a failure the way the real component's did, and failures
    arrive at the real rate.
  - About BAD_SHARE of rows are corrupted so the data contract has something to catch.
  - TEMP_SHIFT (drift drill): set it to, say, 1.05 and every temperature reading is scaled by it; the drift alarm
    should fire after three drifted hours. Remove it to go back to normal.
Standard library only. Everything is a function of the hour, so a rerun writes identical files.

Event (optional): {"now": "2026-12-02T06:05:00Z"} to run as if at that time.
"""
import csv
import io
import json
import os
import random
import re
from datetime import datetime, timedelta, timezone

LEVELS = ["row", "col", "bank"]
ID_COLUMNS = ["entity_id", "event_time", "server_id", "datacenter"]
TRUTH_COLUMNS = ["entity_id", "event_time", "failed_next_hour"]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PART = re.compile(r"level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/telemetry\.csv$")


def setting(name, default):
    return type(default)(os.environ.get(name, default))


def parse_csv(text):
    rows = list(csv.reader(io.StringIO(text)))
    return rows[0], rows[1:]


def load_pool(read_text, level):
    """The replay pool for one level. read_text(relative path) returns a file's text."""
    _, addresses = parse_csv(read_text(f"{level}/addresses.csv"))
    header, rows = parse_csv(read_text(f"{level}/sequence.csv"))
    return {"features": header[:-1], "addresses": [tuple(a) for a in addresses],
            "values": [r[:-1] for r in rows], "labels": [int(r[-1]) for r in rows]}


def fleet(pool, level):
    """The addresses that report every hour: a fixed, seeded sample of the real ones."""
    n = min(setting("ROWS_PER_HOUR", 150), len(pool["addresses"]))
    return random.Random(f"{setting('SEED', 'panic-fleet')}|fleet|{level}").sample(pool["addresses"], n)


def corrupt(row, features, rng):
    """Break one value the way real telemetry breaks."""
    kind = rng.randrange(4)
    if kind == 0:
        row["entity_id"] = ""
    elif kind == 1:
        row[features[3]] = str(-(abs(float(row[features[3]])) + 1))  # negative error count
    elif kind == 2:
        row["temp"] = "NaN"
    else:
        row["event_time"] = "yesterday"


def make_hour(pool, level, hour):
    """Telemetry rows, truth rows and counts for one level-hour. Pure: same inputs, same output."""
    features, values, labels = pool["features"], pool["values"], pool["labels"]
    members, length = fleet(pool, level), len(values)
    stamp = hour.strftime(TIME_FORMAT)
    step = int(hour.timestamp()) // 3600            # one row further along per hour
    rng = random.Random(f"{setting('SEED', 'panic-fleet')}|{level}|{stamp}")
    temp_shift = setting("TEMP_SHIFT", 1.0)
    bad_share = setting("BAD_SHARE", 0.01)
    telemetry, truth, corrupted = [], [], 0
    for i, (entity_id, server_id, datacenter) in enumerate(members):
        pos = (i * length // len(members) + step) % length   # addresses spread evenly along the sequence
        row = {"entity_id": entity_id, "event_time": stamp, "server_id": server_id, "datacenter": datacenter}
        row.update(zip(features, values[pos]))
        if temp_shift != 1.0:
            row["temp"] = str(round(float(row["temp"]) * temp_shift, 6))
        if rng.random() < bad_share:
            corrupt(row, features, rng)
            corrupted += 1
        telemetry.append(row)
        truth.append({"entity_id": entity_id, "event_time": stamp, "failed_next_hour": labels[pos]})
    stats = {"part": f"level={level}/dt={hour:%Y-%m-%d}/hour={hour:%H}/", "rows": len(members),
             "failures": sum(t["failed_next_hour"] for t in truth), "corrupted": corrupted}
    return telemetry, truth, stats


def to_csv(rows, columns):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


# ---- AWS side ---------------------------------------------------------------------------------------------------
_s3, _pools = None, {}  # kept between warm invocations


def s3():
    global _s3
    if _s3 is None:
        import boto3
        _s3 = boto3.client("s3")
    return _s3


def pool(level):
    if level not in _pools:
        bucket = os.environ["BUCKET"]
        _pools[level] = load_pool(lambda path: s3().get_object(
            Bucket=bucket, Key=f"simulation/pool/{path}")["Body"].read().decode("utf-8"), level)
    return _pools[level]


def landed_hours(bucket):
    """Hours that already have telemetry for all three levels."""
    seen = {}
    for page in s3().get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="landing/telemetry/"):
        for obj in page.get("Contents", []):
            m = PART.search(obj["Key"])
            if m:
                hour = datetime.strptime(f"{m.group(2)}T{m.group(3)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
                seen.setdefault(hour, set()).add(m.group(1))
    return {h for h, levels in seen.items() if len(levels) == len(LEVELS)}


def handler(event, context):
    event, bucket = event or {}, os.environ["BUCKET"]
    now = (datetime.strptime(event["now"], TIME_FORMAT).replace(tzinfo=timezone.utc) if event.get("now")
           else datetime.now(timezone.utc))
    this_hour = now.replace(minute=0, second=0, microsecond=0)
    done = landed_hours(bucket)
    max_catchup = setting("MAX_CATCHUP", 6)
    todo = sorted(h for h in (this_hour - timedelta(hours=k) for k in range(1, max_catchup + 1)) if h not in done)
    detail = []
    for hour in todo:
        for level in LEVELS:
            telemetry, truth, stats = make_hour(pool(level), level, hour)
            # truth first: once telemetry exists for an hour, its truth file does too
            s3().put_object(Bucket=bucket, Key=f"simulation/truth/{stats['part']}truth.csv",
                            Body=to_csv(truth, TRUTH_COLUMNS), ContentType="text/csv")
            s3().put_object(Bucket=bucket, Key=f"landing/telemetry/{stats['part']}telemetry.csv",
                            Body=to_csv(telemetry, ID_COLUMNS + pool(level)["features"]), ContentType="text/csv")
            detail.append(stats)
    result = {"hours": [h.strftime(TIME_FORMAT) for h in todo],
              "snapshots": sum(d["rows"] for d in detail),
              "real_failures": sum(d["failures"] for d in detail),
              "corrupted": sum(d["corrupted"] for d in detail),
              "detail": detail}
    print(json.dumps(result))
    return result
