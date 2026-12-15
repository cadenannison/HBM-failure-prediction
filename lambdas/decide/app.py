"""PANIC decision: a person approves or rejects a pending bank action.

Looks up the pending request in the audit table and resumes the waiting Step Functions workflow with the
decision. The workflow then records the outcome. Works when invoked directly, or behind API Gateway
(POST /decisions with a JSON body).

Input: {"entity_id": "...", "event_time": "...", "decision": "approve" | "reject", "approver": "RJ", "note": "..."}
"""
import json
import os

import boto3
from botocore.exceptions import ClientError

TABLE = os.environ.get("TABLE", "panic-audit")
DEMO_CALLER = "panic-demo-app"  # IAM user made by infra/terraform/modules/api when demo_actions_enabled
dynamodb = boto3.client("dynamodb")
stepfunctions = boto3.client("stepfunctions")


def respond(api, status, body):
    if not api:
        return dict(body, statusCode=status)
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def handler(event, context):
    api = "body" in event or "requestContext" in event
    req = json.loads(event.get("body") or "{}") if api else event
    # Behind API Gateway with IAM auth, the approver is whoever signed the request, not what the body claims
    caller = (event.get("requestContext", {}).get("authorizer", {}).get("iam", {}) or {}).get("userArn")
    if api:
        if not isinstance(caller, str) or not caller or not caller.split("/")[-1]:
            return respond(True, 403, {"error": "authenticated AWS caller required"})
        req["approver"] = caller.split("/")[-1]
        # The shared demo identity (the hosted demo app's IAM user) may only decide demo requests, so leaked demo
        # keys cannot approve a real fleet bank. Named people keep deciding real ones.
        if req["approver"] == DEMO_CALLER and not str(req.get("entity_id", "")).startswith("demo-bank-"):
            return respond(True, 403, {"error": "the demo identity can only decide demo bank requests"})
    missing = [k for k in ("entity_id", "event_time", "decision", "approver") if not req.get(k)]
    if missing or req["decision"] not in ("approve", "reject"):
        return respond(api, 400, {"error": "need entity_id, event_time, approver and decision approve|reject",
                                  "missing": missing})
    item = dynamodb.get_item(TableName=TABLE, Key={"entity_id": {"S": req["entity_id"]},
                                                   "event_time": {"S": req["event_time"]}}).get("Item")
    if not item or item["status"]["S"] != "PENDING_APPROVAL":
        return respond(api, 409, {"error": "no pending request for that part and hour",
                                  "status": item["status"]["S"] if item else None})
    try:
        stepfunctions.send_task_success(taskToken=item["task_token"]["S"], output=json.dumps({
            "decision": req["decision"], "approver": req["approver"], "note": req.get("note", "")}))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("TaskTimedOut", "InvalidToken", "TaskDoesNotExist"):
            return respond(api, 409, {"error": "request expired or already decided"})
        raise
    return respond(api, 200, {"entity_id": req["entity_id"], "event_time": req["event_time"],
                              "decision": req["decision"], "approver": req["approver"]})
