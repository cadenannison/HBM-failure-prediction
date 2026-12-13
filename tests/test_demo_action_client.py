"""Test dashboard requests without Streamlit, credentials or network access."""

import io
import json
from unittest.mock import Mock

import boto3
import pytest

from conftest import ROOT, load


@pytest.fixture
def client(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "app"))
    return load("app/demo_action_client.py", "demo_action_client_test")


def valid(client):
    from bank_scoring import BANK_FEATURES

    return {"entity_id": "demo-bank-01", "server_id": "demo-server-01", "event_time": "2026-12-12T12:00:00Z",
            "features": {name: 1 for name in BANK_FEATURES}}


def test_signed_operator_submits_features_without_a_client_score(client):
    send = Mock(return_value=(202, {"status": "STARTED"}))
    body = valid(client)
    assert client.submit_demo_action(send, signed=True, **body)[0] == 202
    send.assert_called_once_with("POST", "/demo/actions", body=body)
    assert "score" not in send.call_args.kwargs["body"]


def test_unsigned_operator_cannot_submit(client):
    send = Mock()
    with pytest.raises(ValueError, match="signed"):
        client.submit_demo_action(send, signed=False, **valid(client))
    send.assert_not_called()


@pytest.mark.parametrize("field,value", [("entity_id", "bank-1"), ("server_id", "real-server"),
                                          ("event_time", "tomorrow")])
def test_invalid_demo_identity_is_never_sent(client, field, value):
    body = valid(client)
    body[field] = value
    send = Mock()
    with pytest.raises(ValueError):
        client.submit_demo_action(send, signed=True, **body)
    send.assert_not_called()


def test_client_request_matches_action_handler_without_aws(client, monkeypatch):
    runtime, steps = Mock(), Mock()
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: {"sagemaker-runtime": runtime, "stepfunctions": steps}[service])
    for key, value in {"ENDPOINT_NAME": "panic-bank-demo", "STATE_MACHINE_ARN": "state-machine",
                       "MODEL_VERSION": "1", "BANK_THRESHOLD": "0.8"}.items():
        monkeypatch.setenv(key, value)
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"0.9")}
    steps.start_execution.return_value = {"executionArn": "test-execution"}
    handler = load("lambdas/demo_action/app.py", "demo_action_client_handler").handler

    def fake_api(method, path, body):
        assert method == "POST" and path == "/demo/actions"
        event = {"requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}},
                 "body": json.dumps(body)}
        result = handler(event, None)
        return result["statusCode"], json.loads(result["body"])

    status, result = client.submit_demo_action(fake_api, signed=True, **valid(client))
    assert status == 202 and result["status"] == "STARTED"
    steps.start_execution.assert_called_once()


def test_demo_alert_runs_notification_and_signed_operator_decision_offline(client, monkeypatch):
    runtime, steps, db, sns = Mock(), Mock(), Mock(), Mock()
    clients = {"sagemaker-runtime": runtime, "stepfunctions": steps, "dynamodb": db, "sns": sns}
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: clients[service])
    for key, value in {"ENDPOINT_NAME": "panic-bank-demo", "STATE_MACHINE_ARN": "state-machine",
                       "MODEL_VERSION": "1", "BANK_THRESHOLD": "0.8", "TABLE": "panic-audit",
                       "TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:panic-alerts"}.items():
        monkeypatch.setenv(key, value)
    runtime.invoke_endpoint.return_value = {"Body": io.BytesIO(b"0.9")}
    action = load("lambdas/demo_action/app.py", "demo_e2e_action")
    approval = load("lambdas/request_approval/app.py", "demo_e2e_approval")
    decision = load("lambdas/decide/app.py", "demo_e2e_decision")

    def fake_start(**kwargs):
        approval.handler({"token": "test-token", "alert": json.loads(kwargs["input"])}, None)
        return {"executionArn": "test-execution"}

    steps.start_execution.side_effect = fake_start
    signed_context = {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}}

    def fake_api(method, path, body):
        assert method == "POST" and path == "/demo/actions"
        result = action.handler({"requestContext": signed_context, "body": json.dumps(body)}, None)
        return result["statusCode"], json.loads(result["body"])

    body = valid(client)
    status, result = client.submit_demo_action(fake_api, signed=True, **body)
    assert status == 202 and result["status"] == "STARTED"
    item = db.put_item.call_args.kwargs["Item"]
    assert item["status"]["S"] == "PENDING_APPROVAL"
    assert "demo-bank-01" in sns.publish.call_args.kwargs["Message"]
    db.get_item.return_value = {"Item": item}
    request = {"entity_id": body["entity_id"], "event_time": body["event_time"], "decision": "approve"}
    result = decision.handler({"requestContext": signed_context, "body": json.dumps(request)}, None)
    assert result["statusCode"] == 200
    assert json.loads(steps.send_task_success.call_args.kwargs["output"])["approver"] == "joe"
