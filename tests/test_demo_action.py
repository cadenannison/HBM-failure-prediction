"""The demo action boundary can be tested without a live model or AWS."""

import io
import json
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ClientError

from conftest import load


@pytest.fixture
def action(monkeypatch):
    runtime, steps = Mock(), Mock()
    clients = {"sagemaker-runtime": runtime, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: clients[service])
    for key, value in {"ENDPOINT_NAME": "panic-bank-demo", "STATE_MACHINE_ARN": "state-machine",
                       "MODEL_VERSION": "1", "BANK_THRESHOLD": "0.8"}.items():
        monkeypatch.setenv(key, value)
    module = load("lambdas/demo_action/app.py", "demo_action")
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.9")}
    steps.start_execution.return_value = {"executionArn": "execution-arn"}
    body = {"entity_id": "demo-bank-01", "server_id": "demo-server-01", "event_time": "2026-12-12T12:00:00Z",
            "features": {name: index for index, name in enumerate(module.FEATURES)}}
    event = {"requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}},
             "body": json.dumps(body)}
    return module, runtime, steps, event, body


def test_high_score_starts_demo_bank_approval_with_server_computed_score(action):
    module, runtime, steps, event, body = action
    result = module.handler(event, None)
    assert result["statusCode"] == 202
    assert json.loads(result["body"])["status"] == "STARTED"
    call = runtime.invoke_endpoint.call_args.kwargs
    assert call["EndpointName"] == "panic-bank-demo" and call["ContentType"] == "text/csv"
    assert call["Body"] == ",".join(str(body["features"][name]) for name in module.FEATURES).encode()
    request = steps.start_execution.call_args.kwargs
    payload = json.loads(request["input"])
    assert payload == {"entity_id": "demo-bank-01", "server_id": "demo-server-01", "level": "bank",
                       "event_time": body["event_time"], "score": "0.9", "threshold": "0.8", "model_version": "1"}
    module.handler(event, None)
    assert steps.start_execution.call_args_list[0].kwargs == steps.start_execution.call_args_list[1].kwargs


def test_below_threshold_does_not_start_workflow(action):
    module, runtime, steps, event, _ = action
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.7")}
    result = module.handler(event, None)
    assert result["statusCode"] == 200 and json.loads(result["body"])["alert"] is False
    steps.start_execution.assert_not_called()


@pytest.mark.parametrize("case", ["unsigned", "real_identity", "forged_score", "missing_feature", "bad_time"])
def test_rejects_untrusted_requests_before_prediction(action, case):
    module, runtime, steps, event, body = action
    if case == "unsigned":
        event["requestContext"] = {}
    elif case == "real_identity":
        body["entity_id"] = "real-bank-01"
    elif case == "forged_score":
        body["score"] = 0.99
    elif case == "missing_feature":
        del body["features"]["temp"]
    else:
        body["event_time"] = "tomorrow"
    event["body"] = json.dumps(body)
    assert module.handler(event, None)["statusCode"] in (400, 403)
    runtime.invoke_endpoint.assert_not_called()
    steps.start_execution.assert_not_called()


def test_invalid_prediction_and_duplicate_do_not_start_new_execution(action):
    module, runtime, steps, event, _ = action
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"nan")}
    assert module.handler(event, None)["statusCode"] == 503
    steps.start_execution.assert_not_called()
    runtime.invoke_endpoint.side_effect = lambda **kwargs: {"Body": io.BytesIO(b"0.9")}
    steps.start_execution.side_effect = ClientError({"Error": {"Code": "ExecutionAlreadyExists"}}, "StartExecution")
    assert module.handler(event, None)["statusCode"] == 409


def test_scored_demo_alert_can_feed_existing_approval_workflow(action, monkeypatch):
    module, _, steps, event, _ = action
    assert module.handler(event, None)["statusCode"] == 202
    alert = json.loads(steps.start_execution.call_args.kwargs["input"])
    db, sns = Mock(), Mock()
    clients = {"dynamodb": db, "sns": sns, "stepfunctions": steps}
    monkeypatch.setattr(boto3, "client", lambda service: clients[service])
    monkeypatch.setenv("TABLE", "panic-audit")
    monkeypatch.setenv("TOPIC_ARN", "arn:aws:sns:us-east-1:123456789012:panic-alerts")
    approval = load("lambdas/request_approval/app.py", "demo_action_request_approval")
    decision = load("lambdas/decide/app.py", "demo_action_decision")
    approval.handler({"token": "test-token", "alert": alert}, None)
    item = db.put_item.call_args.kwargs["Item"]
    db.get_item.return_value = {"Item": item}
    assert item["status"]["S"] == "PENDING_APPROVAL"
    assert "demo-bank-01" in sns.publish.call_args.kwargs["Message"]
    decision_event = {"requestContext": {"authorizer": {"iam": {"userArn": "arn:aws:iam::123456789012:user/joe"}}},
                      "body": json.dumps({"entity_id": alert["entity_id"], "event_time": alert["event_time"],
                                          "decision": "approve"})}
    assert decision.handler(decision_event, None)["statusCode"] == 200
    result = steps.send_task_success.call_args.kwargs
    assert result["taskToken"] == "test-token" and json.loads(result["output"])["approver"] == "joe"
