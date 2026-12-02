"""PANIC read API (behind API Gateway, IAM-authenticated). The dashboard calls these routes.

GET /summary            counts by status and level, plus per-hour scored/alert counts (last N hours)
GET /alerts?status=...  audit rows: PENDING_APPROVAL (default) or ALL (newest first)
GET /scores?level=row   the riskiest parts in the latest scored hour for a level

POST /decisions goes to the panic-decide Lambda, not here.
"""
import csv
import io
import json
import os
import re
from collections import Counter, defaultdict

import boto3

BUCKET = os.environ.get("BUCKET", "panic-dev-data-278634873542")
TABLE = os.environ.get("TABLE", "panic-audit")
LEVELS = ["row", "col", "bank"]
PART = re.compile(r"level=(\w+)/dt=(\d{4}-\d{2}-\d{2})/hour=(\d{2})/scores\.csv$")

s3 = boto3.client("s3")
dynamodb = boto3.client("dynamodb")


def ok(body, status=200):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def plain(item):
    return {k: next(iter(v.values())) for k, v in item.items() if k != "task_token"}


def audit_items(status=None):
    items, kwargs = [], {"TableName": TABLE}
    if status:
        kwargs.update(IndexName="status-index", KeyConditionExpression="#s = :s",
                      ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": {"S": status}})
    op = dynamodb.query if status else dynamodb.scan
    while True:
        resp = op(**kwargs)
        items += [plain(i) for i in resp.get("Items", [])]
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def score_files(level):
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=f"scores/level={level}/"):
        keys += [o["Key"] for o in page.get("Contents", []) if PART.search(o["Key"])]
    return sorted(keys)


def read_scores(key):
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(body)))


def summary(hours):
    items = audit_items()
    status = Counter(i["status"] for i in items)
    by_level = defaultdict(Counter)
    for i in items:
        by_level[i["level"]][i["status"]] += 1
    timeline = []
    for level in LEVELS:
        for key in score_files(level)[-hours:]:
            _, dt, hour = PART.search(key).groups()
            rows = read_scores(key)
            timeline.append({"level": level, "hour": f"{dt}T{hour}:00Z", "scored": len(rows),
                             "alerts": sum(int(r["alert"]) for r in rows)})
    servers = Counter(i["server_id"] for i in items)
    return {"status_counts": dict(status), "by_level": {k: dict(v) for k, v in by_level.items()},
            "timeline": sorted(timeline, key=lambda t: (t["hour"], t["level"])),
            "servers_with_actions": servers.most_common(10)}


def handler(event, context):
    route = event.get("routeKey", "")
    q = event.get("queryStringParameters") or {}
    if route == "GET /summary":
        return ok(summary(int(q.get("hours", "24"))))
    if route == "GET /alerts":
        status = q.get("status", "PENDING_APPROVAL")
        items = audit_items(None if status == "ALL" else status)
        items.sort(key=lambda i: (i.get("event_time", ""), i.get("score", "")), reverse=True)
        return ok({"status": status, "count": len(items), "items": items[: int(q.get("limit", "200"))]})
    if route == "GET /scores":
        level = q.get("level", "row")
        if level not in LEVELS:
            return ok({"error": "level must be row, col or bank"}, 400)
        files = score_files(level)
        if not files:
            return ok({"level": level, "hour": None, "items": []})
        rows = sorted(read_scores(files[-1]), key=lambda r: float(r["score"]), reverse=True)
        _, dt, hour = PART.search(files[-1]).groups()
        return ok({"level": level, "hour": f"{dt}T{hour}:00Z", "items": rows[: int(q.get("top", "15"))]})
    return ok({"error": f"no route {route}"}, 404)
