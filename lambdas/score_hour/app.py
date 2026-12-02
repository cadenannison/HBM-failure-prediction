"""PANIC scoring Lambda: score every HBM part that reported in an hour, and act on the risky ones.

For each level (row, col, bank) and each hour that Glue has validated but nobody has scored yet:
  1. Read who reported that hour from features/.../validated.csv.
  2. Fetch their features from the Feature Store online store (BatchGetRecord). The online store keeps only
     the latest snapshot, so if it already holds a newer hour, the validated file for this hour is used instead.
  3. Score them in one call to the level's serverless endpoint (retrying the cold-start timeout).
  4. Write every score to scores/.../scores.csv (for monitoring) and mark the hour _SCORED.
  5. Start one Step Functions execution per part at or above the level's alert threshold.
  6. Publish counts to CloudWatch (PANIC/Scoring).

Event (optional): {"dt": "2026-12-01", "hour": "05"} scores just that hour; {} scores every unscored hour.
"""
import csv
import hashlib
import io
import json
import os
import re
import time

import boto3
from botocore.exceptions import ClientError

BUCKET = os.environ.get("BUCKET", "panic-dev-data-278634873542")
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
MODEL_VERSION = os.environ.get("MODEL_VERSION", "3")
THRESHOLDS = {
    "row": float(os.environ.get("ROW_THRESHOLD", "0.95")),
    "col": float(os.environ.get("COL_THRESHOLD", "0.97")),
    "bank": float(os.environ.get("BANK_THRESHOLD", "0.97")),
}
LEVELS = ["row", "col", "bank"]
MAX_HOURS = int(os.environ.get("MAX_HOURS_PER_RUN", "24"))
PART = re.compile(r"level=(\w+)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/")

s3 = boto3.client("s3")
featurestore = boto3.client("sagemaker-featurestore-runtime")
runtime = boto3.client("sagemaker-runtime")
stepfunctions = boto3.client("stepfunctions")
cloudwatch = boto3.client("cloudwatch")


def features_for(level):
    """Model input order (same as training): Calchas columns, lower case, spaces to underscores."""
    base = ["peak_power", "aver_power", "temp", "ce_row", "ce_col", "ce_cell", "uer_row", "uer_col", "uer_cell",
            "ueo_row", "ueo_col", "ueo_cell", "all_row", "all_col", "all_cell", "sid_0", "sid_1"]
    if level == "bank":
        return base
    unit = "row" if level == "row" else "col"
    return base + ["numtype"] + [f"{k}_{unit}_cell_number" for k in ("ce", "uer", "ueo", "all")]


def keys(prefix):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj["Key"]


def read_csv(key):
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(body)))


def unscored(level):
    done = {m.group(0) for k in keys(f"scores/level={level}/") if k.endswith("_SCORED") for m in [PART.search(k)] if m}
    ready = {m.group(0) for k in keys(f"features/level={level}/") if k.endswith("_SUCCESS") for m in [PART.search(k)] if m}
    return sorted(ready - done)


def online_records(level, ids):
    """Latest record per part from the online store, as {entity_id: {feature: value}}."""
    found = {}
    names = features_for(level) + ["entity_id", "event_time", "server_id"]
    for i in range(0, len(ids), 100):
        resp = featurestore.batch_get_record(Identifiers=[{
            "FeatureGroupName": f"panic-{level}-features",
            "RecordIdentifiersValueAsString": ids[i:i + 100],
            "FeatureNames": names,
        }])
        for rec in resp.get("Records", []):
            found[rec["RecordIdentifierValueAsString"]] = {f["FeatureName"]: f["ValueAsString"] for f in rec["Record"]}
    return found


def score(level, rows):
    """One endpoint call for the whole hour. Serverless endpoints can time out on the first call after idle."""
    body = "\n".join(",".join(r[f] for f in features_for(level)) for r in rows)
    for attempt in range(4):
        try:
            resp = runtime.invoke_endpoint(EndpointName=f"panic-{level}", ContentType="text/csv", Body=body)
            text = resp["Body"].read().decode("utf-8")
            values = [float(v) for v in re.split(r"[,\s]+", text.strip()) if v]
            if len(values) != len(rows):
                raise RuntimeError(f"endpoint returned {len(values)} scores for {len(rows)} rows")
            return values, attempt
        except ClientError as e:
            if attempt == 3 or e.response["Error"]["Code"] not in ("ModelError", "ThrottlingException", "ServiceUnavailable"):
                raise
            time.sleep(5 * (attempt + 1))


def start_action(level, row, value, part):
    """One Step Functions execution per risky part. The name makes it idempotent: rescoring never double-acts."""
    tag = part.split("/")[1][3:].replace("-", "") + "T" + part.split("/")[2][5:]
    name = f"{level}-{tag}-{hashlib.sha1(row['entity_id'].encode()).hexdigest()[:16]}"
    payload = {"entity_id": row["entity_id"], "event_time": row["event_time"], "server_id": row["server_id"],
               "level": level, "score": f"{value:.6f}", "threshold": f"{THRESHOLDS[level]:.2f}",
               "model_version": MODEL_VERSION}
    try:
        stepfunctions.start_execution(stateMachineArn=STATE_MACHINE_ARN, name=name, input=json.dumps(payload))
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ExecutionAlreadyExists":
            return False
        raise


def handler(event, context):
    event = event or {}
    summary = []
    for level in LEVELS:
        parts = unscored(level)
        if event.get("dt") and event.get("hour"):
            parts = [p for p in parts if f"dt={event['dt']}/hour={event['hour']}/" in p]
        for part in parts[:MAX_HOURS]:
            hour_rows = read_csv(f"features/{part}validated.csv")
            if not hour_rows:
                continue
            online = online_records(level, [r["entity_id"] for r in hour_rows])
            rows, from_online = [], 0
            for r in hour_rows:
                o = online.get(r["entity_id"])
                if o and o.get("event_time") == r["event_time"]:
                    rows.append(o)
                    from_online += 1
                else:
                    rows.append(r)  # online store already moved on to a newer hour
            values, retries = score(level, rows)
            alerts = started = 0
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["entity_id", "event_time", "server_id", "score", "threshold", "alert", "model_version"])
            for r, v in zip(rows, values):
                alert = v >= THRESHOLDS[level]
                w.writerow([r["entity_id"], r["event_time"], r["server_id"], f"{v:.6f}", THRESHOLDS[level], int(alert), MODEL_VERSION])
                if alert:
                    alerts += 1
                    started += start_action(level, r, v, part)
            s3.put_object(Bucket=BUCKET, Key=f"scores/{part}scores.csv", Body=out.getvalue().encode("utf-8"))
            s3.put_object(Bucket=BUCKET, Key=f"scores/{part}_SCORED", Body=b"")
            dims = [{"Name": "Level", "Value": level}]
            cloudwatch.put_metric_data(Namespace="PANIC/Scoring", MetricData=[
                {"MetricName": "PartsScored", "Dimensions": dims, "Value": len(rows), "Unit": "Count"},
                {"MetricName": "Alerts", "Dimensions": dims, "Value": alerts, "Unit": "Count"},
                {"MetricName": "OnlineStoreHits", "Dimensions": dims, "Value": from_online, "Unit": "Count"},
                {"MetricName": "EndpointRetries", "Dimensions": dims, "Value": retries, "Unit": "Count"},
            ])
            summary.append({"part": part, "scored": len(rows), "from_online_store": from_online,
                            "alerts": alerts, "actions_started": started, "endpoint_retries": retries})
            print(json.dumps(summary[-1]))
    return {"hours_scored": len(summary), "alerts": sum(s["alerts"] for s in summary), "detail": summary}
