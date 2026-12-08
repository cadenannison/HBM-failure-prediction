"""PANIC approval request: called by Step Functions for a risky bank, which then WAITS for a person.

Step Functions passes a task token. This Lambda records the pending decision (with the token) in the
DynamoDB audit table, pages the on-call engineer through SNS, and returns. The workflow stays paused until
someone approves or rejects through the decide Lambda (the dashboard's Approve / Reject buttons).
"""
import os
from datetime import datetime, timezone

import boto3

TABLE = os.environ.get("TABLE", "panic-audit")
TOPIC_ARN = os.environ.get("TOPIC_ARN", "")

dynamodb = boto3.client("dynamodb")
sns = boto3.client("sns")


def handler(event, context):
    token, alert = event["token"], event["alert"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dynamodb.put_item(TableName=TABLE, Item={
        "entity_id": {"S": alert["entity_id"]}, "event_time": {"S": alert["event_time"]},
        "level": {"S": alert["level"]}, "server_id": {"S": alert["server_id"]},
        "score": {"N": alert["score"]}, "threshold": {"N": alert["threshold"]},
        "model_version": {"S": alert["model_version"]},
        "action": {"S": "isolate bank (spare it, or offline its pages)"},
        "status": {"S": "PENDING_APPROVAL"}, "requested_at": {"S": now},
        "task_token": {"S": token},
    })
    if TOPIC_ARN:
        sns.publish(TopicArn=TOPIC_ARN, Subject=f"PANIC: approve isolating a bank on {alert['server_id']}"[:100], Message=(
            f"PANIC predicts an uncorrectable HBM failure.\n\n"
            f"Bank:       {alert['entity_id']}\n"
            f"Server:     {alert['server_id']}\n"
            f"Risk score: {float(alert['score']):.3f} (alert threshold {alert['threshold']}, model v{alert['model_version']})\n"
            f"Telemetry:  {alert['event_time']}\n\n"
            f"Proposed action: isolate the bank (spare it, or offline its pages). The workflow is waiting for a person.\n"
            f"Approve or reject in the PANIC dashboard. Requests expire after 24 hours."))
    return {"recorded": True}
