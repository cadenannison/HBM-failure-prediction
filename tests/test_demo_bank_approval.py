"""Exercise the existing bank notification and operator decision without AWS."""

import json
from unittest.mock import Mock

import boto3
import pytest

from conftest import load


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_bank_request_notifies_and_signed_operator_decides(monkeypatch, decision):
    db, sns, steps = Mock(), Mock(), Mock()
    clients = {"dynamodb": db, "sns": sns, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service: clients[service])
    monkeypatch.setenv("TABLE", "panic-audit")
    monkeypatch.setenv("TOPIC_ARN", "arn:aws:sns:us-east-1:123456789012:panic-alerts")
    approval = load("lambdas/request_approval/app.py", "demo_request_approval")
    decide = load("lambdas/decide/app.py", "demo_operator_decide")
    alert = {"entity_id": "bank-1", "event_time": "2026-12-12T12:00:00Z", "level": "bank",
             "server_id": "server-1", "score": "0.99", "threshold": "0.98", "model_version": "1"}

    assert approval.handler({"token": "private-task-token", "alert": alert}, None) == {"recorded": True}
    item = db.put_item.call_args.kwargs["Item"]
    assert item["status"]["S"] == "PENDING_APPROVAL"
    message = sns.publish.call_args.kwargs["Message"]
    assert "bank-1" in message and "server-1" in message
    assert "private-task-token" not in message
    db.get_item.return_value = {"Item": item}
    event = {"requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}},
             "body": json.dumps({"entity_id": "bank-1", "event_time": alert["event_time"],
                                 "decision": decision, "approver": "somebody-else", "note": "demo"})}

    assert decide.handler(event, None)["statusCode"] == 200
    result = steps.send_task_success.call_args.kwargs
    assert result["taskToken"] == "private-task-token"
    assert json.loads(result["output"]) == {"decision": decision, "approver": "joe", "note": "demo"}


def test_api_does_not_accept_a_claimed_approver_without_signed_identity(monkeypatch):
    db, steps = Mock(), Mock()
    clients = {"dynamodb": db, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service: clients[service])
    decide = load("lambdas/decide/app.py", "demo_unsigned_decide")
    event = {"requestContext": {}, "body": json.dumps({
        "entity_id": "bank-1", "event_time": "2026-12-12T12:00:00Z",
        "decision": "approve", "approver": "claimed-operator",
    })}

    response = decide.handler(event, None)
    assert response["statusCode"] == 403
    db.get_item.assert_not_called()
    steps.send_task_success.assert_not_called()
