"""PANIC Glue job: check incoming telemetry against the data contract, then load the Feature Store.

For every hour folder under landing/telemetry/ that has not been processed yet:
  1. Schema check: the file must have every column the level's model needs, or the whole file is quarantined.
  2. Row checks (the data contract):
       - entity_id present; event_time is ISO 8601 UTC and inside that hour
       - every feature is a finite number
       - error counts, flags and cell counts are whole numbers >= 0
       - power and temperature ratios are between 0 and 20
       - one record per entity per hour (duplicates rejected)
  3. Valid rows  -> features/level=.../validated.csv and the online + offline Feature Store (PutRecord)
     Bad rows    -> quarantine/level=.../rejected.csv with the reason
  4. Counts      -> CloudWatch metrics PANIC/DataQuality (RowsReceived, RowsValid, RowsQuarantined)
  5. The job FAILS if more than --max-bad-share of an hour's rows are bad, so bad data is never silent.

Runs as a Glue Python shell job (Python 3.9). Local test without AWS:
    python glue/validate_and_ingest.py --local-root build/sim
"""
import csv
import io
import json
import math
import re
import sys
from datetime import datetime, timedelta

LEVELS = ["row", "col", "bank"]
ID_COLUMNS = ["entity_id", "event_time", "server_id", "datacenter"]
RATIO_FEATURES = {"peak_power", "aver_power", "temp"}
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PART = re.compile(r"level=(\w+)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/")


def get_args():
    defaults = {"bucket": "panic-dev-data-701145280839", "region": "us-east-1",
                "max_bad_share": "0.2", "local_root": "", "feature_list": ""}
    if "--local-root" in sys.argv:
        args = dict(defaults)
        for i, tok in enumerate(sys.argv):
            if tok.startswith("--") and i + 1 < len(sys.argv):
                args[tok[2:].replace("-", "_")] = sys.argv[i + 1]
        return args
    from awsglue.utils import getResolvedOptions  # available inside Glue
    wanted = [k for k in ("bucket", "region", "max_bad_share") if f"--{k}" in sys.argv]
    args = dict(defaults)
    args.update(getResolvedOptions(sys.argv, wanted) if wanted else {})
    return args


class Store:
    """S3 in Glue; a local folder laid out like the bucket when testing."""

    def __init__(self, args):
        self.local = args["local_root"]
        self.bucket = args["bucket"]
        if not self.local:
            import boto3
            self.s3 = boto3.client("s3", region_name=args["region"])
            self.fs = boto3.client("sagemaker-featurestore-runtime", region_name=args["region"])
            self.cw = boto3.client("cloudwatch", region_name=args["region"])

    def keys(self, prefix):
        if self.local:
            import os
            base = os.path.join(self.local, *prefix.split("/"))
            for root, _, files in os.walk(base):
                for f in files:
                    yield os.path.relpath(os.path.join(root, f), self.local).replace("\\", "/")
            return
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                yield obj["Key"]

    def read(self, key):
        if self.local:
            import os
            with open(os.path.join(self.local, *key.split("/")), newline="") as f:
                return f.read()
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read().decode("utf-8")

    def write(self, key, text):
        if self.local:
            import os
            path = os.path.join(self.local, *key.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", newline="") as f:
                f.write(text)
            return
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=text.encode("utf-8"))

    def put_record(self, group, record):
        if self.local:
            return
        self.fs.put_record(FeatureGroupName=group,
                           Record=[{"FeatureName": k, "ValueAsString": str(v)} for k, v in record.items()])

    def metrics(self, level, received, valid, bad):
        if self.local:
            return
        dims = [{"Name": "Level", "Value": level}]
        self.cw.put_metric_data(Namespace="PANIC/DataQuality", MetricData=[
            {"MetricName": "RowsReceived", "Dimensions": dims, "Value": received, "Unit": "Count"},
            {"MetricName": "RowsValid", "Dimensions": dims, "Value": valid, "Unit": "Count"},
            {"MetricName": "RowsQuarantined", "Dimensions": dims, "Value": bad, "Unit": "Count"},
        ])


def expected_features(level):
    """The model's feature names, as the Feature Store spells them."""
    base = ["peak_power", "aver_power", "temp", "ce_row", "ce_col", "ce_cell", "uer_row", "uer_col", "uer_cell",
            "ueo_row", "ueo_col", "ueo_cell", "all_row", "all_col", "all_cell", "sid_0", "sid_1"]
    if level == "bank":
        return base
    unit = "row" if level == "row" else "col"
    return base + ["numtype"] + [f"{k}_{unit}_cell_number" for k in ("ce", "uer", "ueo", "all")]


def check_row(row, features, hour_start, seen):
    """Return the reason a row breaks the contract, or None if it is valid."""
    if not row.get("entity_id", "").strip():
        return "missing entity_id"
    try:
        t = datetime.strptime(row.get("event_time", ""), TIME_FORMAT)
    except ValueError:
        return "event_time not ISO 8601 UTC"
    if not hour_start <= t < hour_start + timedelta(hours=1):
        return "event_time outside the hour"
    for f in features:
        try:
            v = float(row.get(f, ""))
        except ValueError:
            return f"{f} not a number"
        if not math.isfinite(v):
            return f"{f} not finite"
        if f in RATIO_FEATURES:
            if not 0 <= v <= 20:
                return f"{f} out of range 0-20"
        elif v < 0 or v != int(v):
            return f"{f} must be a whole number >= 0"
    key = (row["entity_id"], row["event_time"])
    if key in seen:
        return "duplicate entity_id and event_time"
    seen.add(key)
    return None


def to_csv(rows, columns):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def main():
    args = get_args()
    store = Store(args)
    max_bad = float(args["max_bad_share"])
    done = {m.group(0) for k in store.keys("features/") if k.endswith("_SUCCESS") for m in [PART.search(k)] if m}
    pending = sorted({m.group(0) for k in store.keys("landing/telemetry/") for m in [PART.search(k)] if m} - done)
    if not pending:
        print("No new hours to process.")
        return
    summary, failures = [], []
    for part in pending:
        level, dt, hour = PART.search(part).groups()
        if level not in LEVELS:
            continue
        features = expected_features(level)
        hour_start = datetime.strptime(f"{dt}T{hour}:00:00Z", TIME_FORMAT)
        valid, rejected, seen = [], [], set()
        for key in [k for k in store.keys(f"landing/telemetry/{part}") if k.endswith(".csv")]:
            reader = csv.DictReader(io.StringIO(store.read(key)))
            missing = [c for c in ID_COLUMNS + features if c not in (reader.fieldnames or [])]
            for row in reader:
                reason = f"file missing columns: {', '.join(missing)}" if missing else check_row(row, features, hour_start, seen)
                if reason:
                    rejected.append(dict(row, reason=reason, source_file=key))
                else:
                    valid.append(row)
        for row in valid:
            store.put_record(f"panic-{level}-features", {c: row[c] for c in ID_COLUMNS + features})
        store.write(f"features/{part}validated.csv", to_csv(valid, ID_COLUMNS + features))
        if rejected:
            store.write(f"quarantine/{part}rejected.csv",
                        to_csv(rejected, ["reason", "source_file"] + ID_COLUMNS + features))
        received = len(valid) + len(rejected)
        store.metrics(level, received, len(valid), len(rejected))
        store.write(f"features/{part}_SUCCESS", json.dumps({"received": received, "valid": len(valid),
                                                             "quarantined": len(rejected)}))
        share = len(rejected) / received if received else 1.0
        summary.append(f"{part:38s} received {received:4d}  valid {len(valid):4d}  quarantined {len(rejected):3d}")
        if share > max_bad:
            failures.append(f"{part}: {share:.0%} of rows broke the contract (limit {max_bad:.0%})")
    print("\n".join(summary))
    if failures:
        raise SystemExit("DATA CONTRACT FAILED\n" + "\n".join(failures))
    print(f"Processed {len(summary)} hour folders; Feature Store updated.")


if __name__ == "__main__":
    main()
