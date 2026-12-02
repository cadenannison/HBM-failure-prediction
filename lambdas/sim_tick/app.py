"""PANIC hourly tick: the simulated fleet reports the hours that just ended.

First step of the panic-hourly workflow (EventBridge Scheduler at minute 5 -> Step Functions). For every hour in
the last MAX_CATCHUP hours that has ended and has no telemetry yet, it writes, per level:
  landing/telemetry/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/telemetry.csv   what the fleet reports
  simulation/truth/level=<lv>/dt=<YYYY-MM-DD>/hour=<HH>/truth.csv        what really happened (scoring never reads it)

Same fleet and rules as sim/fleet_simulator.py: real Calchas addresses, feature rows replayed only from the held-out
test split (s3://<bucket>/simulation/pool/, written by `fleet_simulator.py --export-pool`), Poisson failures, and about
1% of rows corrupted so the data contract has something to catch. Standard library only. Each hour and level is
seeded by its timestamp, so a rerun writes identical files.

Drift drill: set the TEMP_SHIFT environment variable (for example 1.05) and every temperature reading is scaled by it;
the drift alarm should fire after three drifted hours. Remove it to go back to normal.

Event (optional): {"now": "2026-12-02T06:05:00Z"} to run as if at that time.
"""
import csv
import io
import json
import math
import os
import random
import re
from datetime import datetime, timedelta, timezone

import boto3

BUCKET = os.environ["BUCKET"]
ROWS_PER_HOUR = int(os.environ.get("ROWS_PER_HOUR", "150"))
FAILURES_PER_HOUR = float(os.environ.get("FAILURES_PER_HOUR", "1.0"))
BAD_SHARE = float(os.environ.get("BAD_SHARE", "0.01"))
MAX_CATCHUP = int(os.environ.get("MAX_CATCHUP", "6"))
SEED = os.environ.get("SEED", "panic-fleet")
TEMP_SHIFT = float(os.environ.get("TEMP_SHIFT", "1.0"))  # drift drill: e.g. 1.05 = a data hall running 5% hotter

LEVELS = ["row", "col", "bank"]
ID_COLUMNS = ["entity_id", "event_time", "server_id", "datacenter"]
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PART = re.compile(r"level=(row|col|bank)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/telemetry\.csv$")

s3 = boto3.client("s3")
_pool = {}  # kept between warm invocations


def read_csv(key):
    text = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode("utf-8")
    rows = list(csv.reader(io.StringIO(text)))
    return rows[0], rows[1:]


def pool(level):
    """(feature names, addresses, healthy rows, failing rows) for one level."""
    if level not in _pool:
        _, addresses = read_csv(f"simulation/pool/{level}/addresses.csv")
        features, healthy = read_csv(f"simulation/pool/{level}/healthy.csv")
        _, failing = read_csv(f"simulation/pool/{level}/failing.csv")
        _pool[level] = (features, addresses, healthy, failing)
    return _pool[level]


def landed_hours():
    """Hours that already have telemetry for all three levels."""
    seen = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix="landing/telemetry/"):
        for obj in page.get("Contents", []):
            m = PART.search(obj["Key"])
            if m:
                hour = datetime.strptime(f"{m.group(2)}T{m.group(3)}", "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
                seen.setdefault(hour, set()).add(m.group(1))
    return {h for h, levels in seen.items() if len(levels) == len(LEVELS)}


def poisson(rng, lam):
    """Knuth's method; fine for small rates."""
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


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


def to_csv(rows, columns):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def make_hour(level, hour):
    features, addresses, healthy, failing = pool(level)
    stamp = hour.strftime(TIME_FORMAT)
    rng = random.Random(f"{SEED}|{level}|{stamp}")
    per_hour = min(ROWS_PER_HOUR, len(addresses))  # only 75 real banks exist
    n_fail = min(poisson(rng, FAILURES_PER_HOUR), per_hour)
    picks = rng.sample(range(len(addresses)), per_hour)
    labels = [1] * n_fail + [0] * (per_hour - n_fail)
    rng.shuffle(labels)

    telemetry, truth, corrupted = [], [], 0
    for idx, label in zip(picks, labels):
        entity_id, server_id, datacenter = addresses[idx]
        row = {"entity_id": entity_id, "event_time": stamp, "server_id": server_id, "datacenter": datacenter}
        row.update(zip(features, rng.choice(failing if label else healthy)))
        if TEMP_SHIFT != 1.0:
            row["temp"] = str(round(float(row["temp"]) * TEMP_SHIFT, 6))
        if rng.random() < BAD_SHARE:
            corrupt(row, features, rng)
            corrupted += 1
        telemetry.append(row)
        truth.append({"entity_id": entity_id, "event_time": stamp, "failed_next_hour": label})

    part = f"level={level}/dt={hour:%Y-%m-%d}/hour={hour:%H}/"
    # truth first: once telemetry exists for an hour, its truth file does too
    s3.put_object(Bucket=BUCKET, Key=f"simulation/truth/{part}truth.csv",
                  Body=to_csv(truth, ["entity_id", "event_time", "failed_next_hour"]), ContentType="text/csv")
    s3.put_object(Bucket=BUCKET, Key=f"landing/telemetry/{part}telemetry.csv",
                  Body=to_csv(telemetry, ID_COLUMNS + features), ContentType="text/csv")
    return {"part": part, "rows": per_hour, "failures": n_fail, "corrupted": corrupted}


def handler(event, context):
    event = event or {}
    now = (datetime.strptime(event["now"], TIME_FORMAT).replace(tzinfo=timezone.utc) if event.get("now")
           else datetime.now(timezone.utc))
    this_hour = now.replace(minute=0, second=0, microsecond=0)
    done = landed_hours()
    todo = sorted(h for h in (this_hour - timedelta(hours=k) for k in range(1, MAX_CATCHUP + 1)) if h not in done)
    detail = [make_hour(level, hour) for hour in todo for level in LEVELS]
    result = {"hours": [h.strftime(TIME_FORMAT) for h in todo],
              "snapshots": sum(d["rows"] for d in detail),
              "real_failures": sum(d["failures"] for d in detail),
              "corrupted": sum(d["corrupted"] for d in detail),
              "detail": detail}
    print(json.dumps(result))
    return result
