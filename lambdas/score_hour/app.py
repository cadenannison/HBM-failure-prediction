"""PANIC scoring Lambda: score every HBM part that reported in an hour, and act on the risky ones.

For each level (row, col, bank) and each hour that Glue has validated but nobody has scored yet:
  1. Read who reported that hour from features/.../validated.csv.
  2. Fetch their features from the Feature Store online store (BatchGetRecord). The online store keeps only
     the latest snapshot, so if it already holds a newer hour, the validated file for this hour is used instead.
  3. Score them in one call to the level's serverless endpoint (retrying the cold-start timeout).
  4. Write every score to scores/.../scores.csv (for monitoring) and mark the hour _SCORED.
  5. Start one Step Functions execution per part at or above the level's alert threshold, unless that part was
     already actioned or is awaiting a decision in the last DEDUP_HOURS (neighbouring hours of a risky part look
     alike, so without this it would raise the same alarm every hour).
  6. Shadow mode: if SHADOW_VERSION is set, also score the hour with the challenger endpoint panic-<level>-shadow and
     write shadow/scores/.../scores.csv. Shadow scores never trigger actions, and a shadow failure never stops the
     live scoring. The monitor grades both, so a new model can prove itself before it is promoted.
  7. Publish counts to CloudWatch (PANIC/Scoring).

Event (optional): {"dt": "2026-12-01", "hour": "05"} scores just that hour; {} scores every unscored hour.
"""
import csv
import hashlib
import io
import json
import os
import re
import time
from datetime import datetime, timedelta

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
TABLE = os.environ.get("TABLE", "panic-audit")
DEDUP_HOURS = int(os.environ.get("DEDUP_HOURS", "24"))
SHADOW_VERSION = os.environ.get("SHADOW_VERSION", "")
SHADOW_THRESHOLDS = {lv: float(os.environ.get(f"SHADOW_{lv.upper()}_THRESHOLD", "0.5")) for lv in ("row", "col", "bank")}
PART = re.compile(r"level=(\w+)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/")

s3 = boto3.client("s3")
featurestore = boto3.client("sagemaker-featurestore-runtime")
runtime = boto3.client("sagemaker-runtime")
stepfunctions = boto3.client("stepfunctions")
cloudwatch = boto3.client("cloudwatch")
dynamodb = boto3.client("dynamodb")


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


def score(level, rows, endpoint=None):
    """One endpoint call for the whole hour. Serverless endpoints can time out on the first call after idle."""
    body = "\n".join(",".join(r[f] for f in features_for(level)) for r in rows)
    for attempt in range(4):
        try:
            resp = runtime.invoke_endpoint(EndpointName=endpoint or f"panic-{level}", ContentType="text/csv", Body=body)
            text = resp["Body"].read().decode("utf-8")
            values = [float(v) for v in re.split(r"[,\s]+", text.strip()) if v]
            if len(values) != len(rows):
                raise RuntimeError(f"endpoint returned {len(values)} scores for {len(rows)} rows")
            return values, attempt
        except ClientError as e:
            if attempt == 3 or e.response["Error"]["Code"] not in ("ModelError", "ThrottlingException", "ServiceUnavailable"):
                raise
            time.sleep(5 * (attempt + 1))


def recently_actioned(entity_id, event_time):
    """True if the audit log already has this part within DEDUP_HOURS before this hour (any status)."""
    t = datetime.strptime(event_time, "%Y-%m-%dT%H:%M:%SZ")
    since = (t - timedelta(hours=DEDUP_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = dynamodb.query(TableName=TABLE, Limit=1, ProjectionExpression="entity_id",
                          KeyConditionExpression="entity_id = :e AND event_time BETWEEN :a AND :b",
                          ExpressionAttributeValues={":e": {"S": entity_id}, ":a": {"S": since},
                                                     ":b": {"S": event_time}})
    return bool(resp.get("Items"))


def write_scores(key, rows, values, threshold, version):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["entity_id", "event_time", "server_id", "score", "threshold", "alert", "model_version"])
    for r, v in zip(rows, values):
        w.writerow([r["entity_id"], r["event_time"], r["server_id"], f"{v:.6f}", threshold, int(v >= threshold), version])
    s3.put_object(Bucket=BUCKET, Key=key, Body=out.getvalue().encode("utf-8"))


def shadow_score(level, rows, part):
    """Challenger scores for the same rows, written beside the live ones. Never acts; never fails the run."""
    try:
        values, _ = score(level, rows, endpoint=f"panic-{level}-shadow")
        write_scores(f"shadow/scores/{part}scores.csv", rows, values, SHADOW_THRESHOLDS[level], SHADOW_VERSION)
        return sum(v >= SHADOW_THRESHOLDS[level] for v in values), 0
    except Exception as e:  # noqa: BLE001 - the shadow model must never take the live path down
        print(json.dumps({"shadow_error": str(e), "part": part}))
        return 0, 1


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
    summary, acted = [], set()  # acted: parts actioned earlier in this same run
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
            write_scores(f"scores/{part}scores.csv", rows, values, THRESHOLDS[level], MODEL_VERSION)
            alerts = started = suppressed = 0
            for r, v in zip(rows, values):
                if v < THRESHOLDS[level]:
                    continue
                alerts += 1
                if r["entity_id"] in acted or recently_actioned(r["entity_id"], r["event_time"]):
                    suppressed += 1
                    continue
                acted.add(r["entity_id"])
                started += start_action(level, r, v, part)
            shadow_alerts, shadow_errors = shadow_score(level, rows, part) if SHADOW_VERSION else (0, 0)
            s3.put_object(Bucket=BUCKET, Key=f"scores/{part}_SCORED", Body=b"")
            dims = [{"Name": "Level", "Value": level}]
            cloudwatch.put_metric_data(Namespace="PANIC/Scoring", MetricData=[
                {"MetricName": "PartsScored", "Dimensions": dims, "Value": len(rows), "Unit": "Count"},
                {"MetricName": "Alerts", "Dimensions": dims, "Value": alerts, "Unit": "Count"},
                {"MetricName": "ActionsSuppressed", "Dimensions": dims, "Value": suppressed, "Unit": "Count"},
                {"MetricName": "OnlineStoreHits", "Dimensions": dims, "Value": from_online, "Unit": "Count"},
                {"MetricName": "EndpointRetries", "Dimensions": dims, "Value": retries, "Unit": "Count"},
            ] + ([{"MetricName": "ShadowAlerts", "Dimensions": dims, "Value": shadow_alerts, "Unit": "Count"},
                  {"MetricName": "ShadowErrors", "Dimensions": dims, "Value": shadow_errors, "Unit": "Count"}]
                 if SHADOW_VERSION else []))
            summary.append({"part": part, "scored": len(rows), "from_online_store": from_online,
                            "alerts": alerts, "actions_started": started, "actions_suppressed": suppressed,
                            "shadow_alerts": shadow_alerts, "endpoint_retries": retries})
            print(json.dumps(summary[-1]))
    return {"hours_scored": len(summary), "alerts": sum(s["alerts"] for s in summary),
            "actions_suppressed": sum(s["actions_suppressed"] for s in summary), "detail": summary}
